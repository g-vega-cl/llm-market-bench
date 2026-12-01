"""Quote-aware POSIX/bash shell segment and word scanner for PreToolUse safety gates."""

import re
import shlex
from enum import StrEnum

MAX_SCAN_DEPTH = 32
REDIR_IN = "__BENCH_REDIR_IN__"
REDIR_OUT = "__BENCH_REDIR_OUT__"
REDIR_HERESTRING = "__BENCH_REDIR_HS__"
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
    return word in CMD_PREFIX_WORDS or ("=" in word and bool(ENV_NAME_RE.match(word.partition("=")[0])))


class _ShellScanner:
    def __init__(self, text: str, *, stop_at_rparen: bool, allow_heredoc: bool, depth: int) -> None:
        self.text, self.stop_at_rparen, self.allow_heredoc, self.depth = text, stop_at_rparen, allow_heredoc, depth
        self.mode, self.paren_depth, self.case_depth, self.brace_depth = QuoteMode.UNQUOTED, 0, 0, 0
        self.at_cmd_pos, self.expect_redir_target, self.word_quoted = True, False, False
        self.pipe_active, self.pipe_base_depth = False, (0, 0)
        self.word_chars, self.buf, self.segments, self.nested = [], [], [], []
        self.pipe_targets: set[int] = set()
        self.heredocs: list[tuple[int, str, bool, bool]] = []
        self.heredoc_stdin: dict[int, list[str]] = {}

    def finish_word(self) -> None:
        if not self.word_chars and not self.word_quoted:
            return
        if self.expect_redir_target:
            self.expect_redir_target = False
        elif not self.word_quoted and self.at_cmd_pos:
            word = "".join(self.word_chars)
            if word == "case":
                self.case_depth += 1
            elif word == "esac" and self.case_depth > 0:
                self.case_depth -= 1
            elif word == "{":
                self.brace_depth += 1
            elif word == "}" and self.brace_depth > 0:
                self.brace_depth -= 1
            self.at_cmd_pos = _is_cmd_prefix_word(word) and word not in ("case", "esac")
        else:
            self.at_cmd_pos = False
        self.word_chars.clear()
        self.word_quoted = False

    def flush(self, *, next_pipe: bool | None = None) -> None:
        self.finish_word()
        self.expect_redir_target = False
        seg = "".join(self.buf).strip()
        self.buf.clear()
        if seg:
            if self.pipe_active:
                self.pipe_targets.add(len(self.segments))
            self.segments.append(seg)
        if next_pipe is not None:
            self.pipe_active = next_pipe
        self.at_cmd_pos = True

    def consume_sub(self, pos: int, *, in_double: bool) -> int:
        self.word_quoted = True
        if self.text.startswith("$(", pos):
            is_arith = self.text.startswith("$((", pos)
            segs, nxt, pipes, heredocs = _scan_impl(
                self.text, pos + 2, stop_at_rparen=True, allow_heredoc=not is_arith, depth=self.depth + 1
            )
        else:
            inner, nxt = _extract_backtick(self.text, pos + 1, in_double=in_double)
            segs, _, pipes, heredocs = _scan_impl(inner, 0, depth=self.depth + 1)
        self.nested.append((segs, pipes, heredocs))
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
        for seg_idx, delim, strip_tabs, expand in self.heredocs:
            body_start, matched, lines = i, False, []
            while i <= len(self.text):
                nl = self.text.find("\n", i)
                end = len(self.text) if nl == -1 else nl
                candidate = self.text[i:end].lstrip("\t") if strip_tabs else self.text[i:end]
                if candidate == delim:
                    if expand:
                        self.scan_heredoc_expansions(self.text[body_start:i])
                    self.heredoc_stdin.setdefault(seg_idx, []).append("".join(f"{ln}\n" for ln in lines))
                    i, matched = (len(self.text) if nl == -1 else nl + 1), True
                    break
                lines.append(candidate)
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

    def emit_redir(self, tok: str, next_pos: int, *, pop_io: bool = True) -> int:
        if pop_io:
            _pop_trailing_io_number(self.buf)
        self.finish_word()
        self.expect_redir_target = True
        self.buf.append(f" {tok} ")
        return next_pos

    def step_heredoc_or_op(self, pos: int) -> int | None:
        ch = self.text[pos]
        if self.text.startswith("<<<", pos):
            return self.emit_redir(REDIR_HERESTRING, pos + 3)
        if self.allow_heredoc and self.text.startswith("<<", pos):
            _pop_trailing_io_number(self.buf)
            self.finish_word()
            i = pos + 2 + int(pos + 2 < len(self.text) and self.text[pos + 2] == "-")
            strip_tabs = i > pos + 2
            while i < len(self.text) and self.text[i] in (" ", "\t"):
                i += 1
            delim, expand, nxt = _read_heredoc_delim(self.text, i)
            self.heredocs.append((len(self.segments), delim, strip_tabs, expand))
            self.buf.append(f" {REDIR_OUT} {shlex.quote(delim)} ")
            return nxt
        if self.text.startswith(("&>>", "&>"), pos):
            return self.emit_redir(REDIR_OUT, pos + (3 if self.text.startswith("&>>", pos) else 2), pop_io=False)
        if ch in ";\n&|":
            self.finish_word()
            is_pipe = self.text.startswith("|&", pos) or (ch == "|" and not self.text.startswith("||", pos))
            if is_pipe:
                self.pipe_base_depth = (self.paren_depth, self.brace_depth)
                self.flush(next_pipe=True)
            else:
                keep = self.pipe_active and (self.paren_depth, self.brace_depth) > self.pipe_base_depth
                self.flush(next_pipe=keep)
            nxt = pos + (2 if self.text.startswith(("&&", "||", "|&"), pos) else 1)
            return self.consume_heredoc_bodies(nxt) if ch == "\n" and self.heredocs else nxt
        if ch in "<>":
            is_two = self.text.startswith(("<<", "<>", "<&", ">>", ">&", ">|"), pos)
            tok = REDIR_IN if ch == "<" and not self.text.startswith(("<&", "<<"), pos) else REDIR_OUT
            return self.emit_redir(tok, pos + (2 if is_two else 1))
        return None

    def step_sub_or_paren(self, pos: int) -> tuple[int, bool] | None:
        ch = self.text[pos]
        if ch == "`" or self.text.startswith("$(", pos):
            return self.consume_sub(pos, in_double=False), False
        if self.text.startswith(("<(", ">("), pos):
            self.word_quoted = True
            segs, nxt, pipes, heredocs = _scan_impl(self.text, pos + 2, stop_at_rparen=True, depth=self.depth + 1)
            self.nested.append((segs, pipes, heredocs))
            self.buf.append("__CMD_SUB__")
            return nxt, False
        if ch in ("(", ")"):
            self.finish_word()
            if ch == ")" and self.paren_depth == 0 and self.case_depth == 0 and self.stop_at_rparen:
                self.flush(next_pipe=False)
                return pos + 1, True
            self.flush()
            self.paren_depth += 1 if ch == "(" else -int(self.paren_depth > 0)
            self.pipe_active = self.pipe_active and (self.paren_depth, self.brace_depth) > self.pipe_base_depth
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
        if ch in ("'", '"') or self.text.startswith('$"', pos):
            self.word_quoted = True
            self.mode = QuoteMode.SINGLE if ch == "'" else QuoteMode.DOUBLE
            self.buf.append("'" if ch == "'" else '"')
            return pos + (2 if ch == "$" else 1)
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

    def result(self, pos: int) -> tuple[list[str], int, set[int], dict[int, list[str]]]:
        all_segs, all_pipes = list(self.segments), set(self.pipe_targets)
        all_heredocs = {k: list(v) for k, v in self.heredoc_stdin.items()}
        for sub_segs, sub_pipes, sub_heredocs in self.nested:
            offset = len(all_segs)
            all_segs.extend(sub_segs)
            all_pipes.update(offset + p for p in sub_pipes)
            for k, v in sub_heredocs.items():
                all_heredocs.setdefault(offset + k, []).extend(v)
        return all_segs, pos, all_pipes, all_heredocs

    def run(self, start: int) -> tuple[list[str], int, set[int], dict[int, list[str]]]:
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
                    return self.result(i)
        self.finish_word()
        unclosed = self.mode != QuoteMode.UNQUOTED or self.stop_at_rparen or bool(self.heredocs)
        if unclosed or self.paren_depth or self.case_depth:
            raise ScanError
        self.flush()
        return self.result(i)


def _scan_impl(
    text: str, pos: int = 0, *, stop_at_rparen: bool = False, allow_heredoc: bool = True, depth: int = 0
) -> tuple[list[str], int, set[int], dict[int, list[str]]]:
    if depth > MAX_SCAN_DEPTH or (depth == 0 and "__BENCH_REDIR_" in text):
        raise ScanError
    return _ShellScanner(text, stop_at_rparen=stop_at_rparen, allow_heredoc=allow_heredoc, depth=depth).run(pos)


def scan_shell_list(
    text: str, pos: int = 0, *, stop_at_rparen: bool = False, allow_heredoc: bool = True, depth: int = 0
) -> tuple[list[str], int]:
    """Split shell text into quote-aware command segments plus nested substitution segments."""
    segs, end, _, _ = _scan_impl(text, pos, stop_at_rparen=stop_at_rparen, allow_heredoc=allow_heredoc, depth=depth)
    return segs, end


def scan_shell_pipeline(text: str) -> tuple[list[str], set[int]]:
    """Split shell text into segments plus indices of segments receiving piped stdin."""
    segs, _, pipes, _ = _scan_impl(text, 0)
    return segs, pipes


def scan_shell_inputs(text: str) -> tuple[list[str], set[int], dict[int, list[str]]]:
    """Split shell text into segments, piped-stdin indices, and per-segment heredoc stdin bodies."""
    segs, _, pipes, heredocs = _scan_impl(text, 0)
    return segs, pipes, heredocs


def _step_word_double(text: str, pos: int, cur: list[str]) -> tuple[QuoteMode, int]:
    ch = text[pos]
    if ch == '"':
        return QuoteMode.UNQUOTED, pos + 1
    if ch == "\\":
        if pos + 1 >= len(text):
            raise ScanError
        nxt = text[pos + 1]
        if nxt != "\n":
            cur.append(nxt if nxt in ("$", "`", '"', "\\") else text[pos : pos + 2])
        return QuoteMode.DOUBLE, pos + 2
    cur.append(ch)
    return QuoteMode.DOUBLE, pos + 1


def _step_word_unquoted(
    text: str, pos: int, cur: list[str], words: list[str], *, in_word: bool
) -> tuple[QuoteMode, int, bool]:
    if text.startswith("\\\n", pos):
        return QuoteMode.UNQUOTED, pos + 2, in_word
    if text.startswith("$$", pos):
        cur.append("$$")
        return QuoteMode.UNQUOTED, pos + 2, True
    ch = text[pos]
    if ch in (" ", "\t", "\n"):
        if in_word:
            words.append("".join(cur))
            cur.clear()
        return QuoteMode.UNQUOTED, pos + 1, False
    if ch in ("'", '"') or text.startswith('$"', pos):
        return (QuoteMode.SINGLE if ch == "'" else QuoteMode.DOUBLE), pos + (2 if ch == "$" else 1), True
    if ch == "\\":
        if pos + 1 >= len(text):
            raise ScanError
        cur.append(text[pos + 1])
        return QuoteMode.UNQUOTED, pos + 2, True
    cur.append(ch)
    return QuoteMode.UNQUOTED, pos + 1, True


def split_shell_words(segment: str) -> list[str]:
    """Tokenize a shell segment into words using POSIX single and double-quote escaping rules."""
    mode, in_word, i = QuoteMode.UNQUOTED, False, 0
    words, cur = [], []
    while i < len(segment):
        if mode == QuoteMode.SINGLE:
            mode, i = (QuoteMode.UNQUOTED, i + 1) if segment[i] == "'" else (cur.append(segment[i]) or mode, i + 1)
        elif mode == QuoteMode.DOUBLE:
            mode, i = _step_word_double(segment, i, cur)
        else:
            mode, i, in_word = _step_word_unquoted(segment, i, cur, words, in_word=in_word)
    if mode != QuoteMode.UNQUOTED:
        raise ScanError
    if in_word:
        words.append("".join(cur))
    return words
