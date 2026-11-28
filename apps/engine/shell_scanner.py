"""Quote-aware POSIX/bash shell segment scanner for PreToolUse safety gates.

Splits shell command strings on top-level unquoted operators (; \\n & && | || ( ))
while preserving quoted strings, stripping \\<newline> continuations and comments,
handling quoted vs unquoted heredocs, tracking case/esac blocks, normalizing unquoted
redirections, and recursively extracting nested command and process substitutions.
"""

import re
import shlex
from enum import StrEnum

MAX_SCAN_DEPTH = 32
REDIR_IN = "__BENCH_REDIR_IN__"
REDIR_OUT = "__BENCH_REDIR_OUT__"
HEREDOC_STOP_CHARS = frozenset(" \t\n;&|<>()")
CMD_PREFIX_WORDS = frozenset({"{", "}", "!", "if", "then", "elif", "else", "while", "until", "do", "time"})
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ScanError(Exception):
    """Raised when shell syntax is unclosed, malformed, or exceeds safe nesting depth."""


class QuoteMode(StrEnum):
    UNQUOTED = "unquoted"
    SINGLE = "single"
    DOUBLE = "double"


def _consume_ansi_single(text: str, pos: int) -> tuple[str, int]:
    chars: list[str] = []
    i = pos + 2
    while i < len(text):
        if text[i] == "'":
            return shlex.quote("".join(chars)), i + 1
        if text[i] == "\\":
            if i + 1 >= len(text):
                raise ScanError
            chars.append({"n": "\n", "r": "\r", "t": "\t"}.get(text[i + 1], text[i + 1]))
            i += 2
        else:
            chars.append(text[i])
            i += 1
    raise ScanError


def _read_heredoc_delim(text: str, pos: int) -> tuple[str, bool, int]:
    chars: list[str] = []
    quote: str | None = None
    expand, i = True, pos
    while i < len(text) and not (quote is None and text[i] in HEREDOC_STOP_CHARS):
        if quote != "'" and text.startswith("\\\n", i):
            i += 2
            continue
        ch = text[i]
        if ch == "\\" and quote != "'":
            if i + 1 >= len(text):
                raise ScanError
            expand = False
            chars.append(text[i + 1])
            i += 2
            continue
        if quote is None and ch in ("'", '"'):
            quote, expand = ch, False
        elif ch == quote:
            quote = None
        else:
            chars.append(ch)
        i += 1
    delim = "".join(chars)
    if quote is not None or not delim:
        raise ScanError
    return delim, expand, i


def _extract_backtick(text: str, pos: int, *, in_double: bool) -> tuple[str, int]:
    chars: list[str] = []
    escapable = ("`", "\\", "$", '"') if in_double else ("`", "\\", "$")
    i = pos
    while i < len(text):
        if text.startswith("\\\n", i):
            i += 2
        elif text[i] == "\\":
            if i + 1 >= len(text):
                raise ScanError
            chars.append(text[i + 1] if text[i + 1] in escapable else text[i : i + 2])
            i += 2
        elif text[i] == "`":
            return "".join(chars), i + 1
        else:
            chars.append(text[i])
            i += 1
    raise ScanError


def _pop_trailing_io_number(buf: list[str]) -> None:
    k = len(buf) - 1
    while k >= 0 and len(buf[k]) == 1 and buf[k].isdigit():
        k -= 1
    if k < len(buf) - 1 and (k < 0 or (len(buf[k]) == 1 and buf[k] in " \t\n;&|()<>")):
        del buf[k + 1 :]


def _is_cmd_prefix_word(word: str) -> bool:
    if word in CMD_PREFIX_WORDS:
        return True
    return "=" in word and bool(ENV_NAME_RE.match(word.partition("=")[0]))


class _ShellScanner:
    def __init__(self, text: str, *, stop_at_rparen: bool, allow_heredoc: bool, depth: int) -> None:
        self.text = text
        self.stop_at_rparen = stop_at_rparen
        self.allow_heredoc = allow_heredoc
        self.depth = depth
        self.mode = QuoteMode.UNQUOTED
        self.paren_depth = 0
        self.case_depth = 0
        self.at_cmd_pos = True
        self.expect_redir_target = False
        self.word_chars: list[str] = []
        self.word_quoted = False
        self.buf: list[str] = []
        self.segments: list[str] = []
        self.nested: list[str] = []
        self.heredocs: list[tuple[str, bool, bool]] = []

    def finish_word(self) -> None:
        if not self.word_chars and not self.word_quoted:
            return
        if self.expect_redir_target:
            self.expect_redir_target = False
        elif not self.word_quoted and self.at_cmd_pos:
            word = "".join(self.word_chars)
            if word == "case":
                self.case_depth += 1
                self.at_cmd_pos = False
            elif word == "esac" and self.case_depth > 0:
                self.case_depth -= 1
                self.at_cmd_pos = False
            elif not _is_cmd_prefix_word(word):
                self.at_cmd_pos = False
        else:
            self.at_cmd_pos = False
        self.word_chars.clear()
        self.word_quoted = False

    def flush(self) -> None:
        self.finish_word()
        self.expect_redir_target = False
        seg = "".join(self.buf).strip()
        self.buf.clear()
        if seg:
            self.segments.append(seg)
        self.at_cmd_pos = True

    def consume_sub(self, pos: int, *, in_double: bool) -> int:
        self.word_quoted = True
        if self.text.startswith("$(", pos):
            is_arith = self.text.startswith("$((", pos)
            segs, nxt = scan_shell_list(
                self.text, pos + 2, stop_at_rparen=True, allow_heredoc=not is_arith, depth=self.depth + 1
            )
        else:
            inner, nxt = _extract_backtick(self.text, pos + 1, in_double=in_double)
            segs, _ = scan_shell_list(inner, 0, depth=self.depth + 1)
        self.nested.extend(segs)
        self.buf.append("__CMD_SUB__")
        return nxt

    def scan_heredoc_expansions(self, body: str) -> None:
        i = 0
        while i < len(body):
            if body.startswith("\\\n", i):
                i += 2
            elif body[i] == "\\":
                i += 2 if i + 1 < len(body) and body[i + 1] in ("$", "`", "\\") else 1
            elif body[i] == "`" or body.startswith("$(", i):
                sub = _ShellScanner(body, stop_at_rparen=False, allow_heredoc=True, depth=self.depth + 1)
                i = sub.consume_sub(i, in_double=False)
                self.nested.extend(sub.nested)
            else:
                i += 1

    def consume_heredoc_bodies(self, pos: int) -> int:
        i = pos
        for delim, strip_tabs, expand in self.heredocs:
            body_start, matched = i, False
            while i <= len(self.text):
                nl = self.text.find("\n", i)
                end = len(self.text) if nl == -1 else nl
                candidate = self.text[i:end].lstrip("\t") if strip_tabs else self.text[i:end]
                if candidate == delim:
                    if expand:
                        self.scan_heredoc_expansions(self.text[body_start:i])
                    i, matched = (len(self.text) if nl == -1 else nl + 1), True
                    break
                if nl == -1:
                    break
                i = nl + 1
            if not matched:
                raise ScanError
        self.heredocs.clear()
        return i

    def step_double(self, pos: int) -> int:
        if self.text.startswith("\\\n", pos):
            return pos + 2
        ch = self.text[pos]
        if ch == "\\":
            if pos + 1 >= len(self.text):
                raise ScanError
            self.buf.append(self.text[pos : pos + 2])
            return pos + 2
        if ch == "`" or self.text.startswith("$(", pos):
            return self.consume_sub(pos, in_double=True)
        self.buf.append(ch)
        if ch == '"':
            self.mode = QuoteMode.UNQUOTED
        return pos + 1

    def step_heredoc_or_op(self, pos: int) -> int | None:
        ch = self.text[pos]
        if self.text.startswith("<<<", pos):
            _pop_trailing_io_number(self.buf)
            self.finish_word()
            self.expect_redir_target = True
            self.buf.append(f" {REDIR_OUT} ")
            return pos + 3
        if self.allow_heredoc and self.text.startswith("<<", pos):
            _pop_trailing_io_number(self.buf)
            self.finish_word()
            i = pos + 2
            strip_tabs = i < len(self.text) and self.text[i] == "-"
            i += int(strip_tabs)
            while i < len(self.text) and self.text[i] in (" ", "\t"):
                i += 1
            delim, expand, nxt = _read_heredoc_delim(self.text, i)
            self.heredocs.append((delim, strip_tabs, expand))
            self.buf.append(f" {REDIR_OUT} {shlex.quote(delim)} ")
            return nxt
        if self.text.startswith(("&>>", "&>"), pos):
            self.finish_word()
            self.expect_redir_target = True
            self.buf.append(f" {REDIR_OUT} ")
            return pos + (3 if self.text.startswith("&>>", pos) else 2)
        if ch in ";\n&|":
            self.flush()
            nxt = pos + (2 if self.text.startswith(("&&", "||"), pos) else 1)
            return self.consume_heredoc_bodies(nxt) if ch == "\n" and self.heredocs else nxt
        if ch in "<>":
            _pop_trailing_io_number(self.buf)
            self.finish_word()
            self.expect_redir_target = True
            is_two = self.text.startswith(("<<", "<>", "<&", ">>", ">&", ">|"), pos)
            tok = REDIR_IN if ch == "<" and not self.text.startswith(("<&", "<<"), pos) else REDIR_OUT
            self.buf.append(f" {tok} ")
            return pos + (2 if is_two else 1)
        return None

    def step_sub_or_paren(self, pos: int) -> tuple[int, bool] | None:
        ch = self.text[pos]
        if ch == "`" or self.text.startswith("$(", pos):
            return self.consume_sub(pos, in_double=False), False
        if self.text.startswith(("<(", ">("), pos):
            self.word_quoted = True
            segs, nxt = scan_shell_list(self.text, pos + 2, stop_at_rparen=True, depth=self.depth + 1)
            self.nested.extend(segs)
            self.buf.append("__CMD_SUB__")
            return nxt, False
        if ch in ("(", ")"):
            self.finish_word()
            if ch == ")" and self.paren_depth == 0 and self.case_depth == 0 and self.stop_at_rparen:
                self.flush()
                return pos + 1, True
            if ch == "(":
                self.paren_depth += 1
            elif self.paren_depth > 0:
                self.paren_depth -= 1
            self.flush()
            return pos + 1, False
        return None

    def step_unquoted_quote_or_escape(self, pos: int) -> int | None:
        if self.text.startswith("\\\n", pos):
            return pos + 2
        if self.text.startswith("$$", pos):
            self.word_quoted = True
            self.buf.append("$$")
            return pos + 2
        if self.text.startswith("$'", pos):
            self.word_quoted = True
            tok, nxt = _consume_ansi_single(self.text, pos)
            self.buf.append(tok)
            return nxt
        ch = self.text[pos]
        if ch in ("'", '"'):
            self.word_quoted = True
            self.mode = QuoteMode.SINGLE if ch == "'" else QuoteMode.DOUBLE
            self.buf.append(ch)
            return pos + 1
        if ch == "\\":
            if pos + 1 >= len(self.text):
                raise ScanError
            self.word_quoted = True
            self.buf.append(self.text[pos : pos + 2])
            return pos + 2
        return None

    def step_unquoted(self, pos: int) -> tuple[int, bool]:
        q_nxt = self.step_unquoted_quote_or_escape(pos)
        if q_nxt is not None:
            return q_nxt, False
        ch = self.text[pos]
        if ch == "#" and (not self.buf or (len(self.buf[-1]) == 1 and self.buf[-1] in " \t\n;&|()<>")):
            self.finish_word()
            nl = self.text.find("\n", pos)
            return (len(self.text) if nl == -1 else nl), False
        sub_step = self.step_sub_or_paren(pos)
        if sub_step is not None:
            return sub_step
        op_nxt = self.step_heredoc_or_op(pos)
        if op_nxt is not None:
            return op_nxt, False
        if ch in (" ", "\t"):
            self.finish_word()
        else:
            self.word_chars.append(ch)
        self.buf.append(ch)
        return pos + 1, False

    def run(self, start: int) -> tuple[list[str], int]:
        i = start
        while i < len(self.text):
            if self.mode == QuoteMode.SINGLE:
                self.buf.append(self.text[i])
                if self.text[i] == "'":
                    self.mode = QuoteMode.UNQUOTED
                i += 1
            elif self.mode == QuoteMode.DOUBLE:
                i = self.step_double(i)
            else:
                i, closed = self.step_unquoted(i)
                if closed:
                    return [*self.segments, *self.nested], i
        self.finish_word()
        if (
            self.mode != QuoteMode.UNQUOTED
            or self.stop_at_rparen
            or self.heredocs
            or self.paren_depth > 0
            or self.case_depth > 0
        ):
            raise ScanError
        self.flush()
        return [*self.segments, *self.nested], i


def scan_shell_list(
    text: str, pos: int = 0, *, stop_at_rparen: bool = False, allow_heredoc: bool = True, depth: int = 0
) -> tuple[list[str], int]:
    """Split shell text into quote-aware command segments plus nested substitution segments."""
    if depth > MAX_SCAN_DEPTH or (depth == 0 and "__BENCH_REDIR_" in text):
        raise ScanError
    return _ShellScanner(text, stop_at_rparen=stop_at_rparen, allow_heredoc=allow_heredoc, depth=depth).run(pos)
