"""Hermetic unit tests for the quote-aware shell segment scanner."""

import pytest

from shell_scanner import (
    MAX_SCAN_DEPTH,
    REDIR_HERESTRING,
    ScanError,
    scan_shell_inputs,
    scan_shell_list,
    scan_shell_pipeline,
    split_shell_words,
)


def test_splits_top_level_operators_and_preserves_quoted_metacharacters():
    segs, _ = scan_shell_list('git commit -m "a; b | c & d\ne" && git status --short')
    assert segs == ['git commit -m "a; b | c & d\ne"', "git status --short"]


def test_strips_line_continuations_and_comments_without_midword_hash_false_positive():
    segs, _ = scan_shell_list("git \\\n  add . # trailing apostrophe don't")
    assert segs == ["git   add ."]

    midword, _ = scan_shell_list("echo $(true)# ; echo \\ # ; git add .")
    assert "git add ." in midword


def test_distinguishes_quoted_and_unquoted_heredocs():
    quoted, _ = scan_shell_list("cat <<'EOF'\n$(git add .)\nEOF")
    assert len(quoted) == 1
    assert "git add ." not in quoted[0]

    unquoted, _ = scan_shell_list("cat <<-EOF\n\t$(git add .)\n\t`cat .env`\nEOF")
    assert "git add ." in unquoted
    assert "cat .env" in unquoted


def test_handles_ansi_single_quotes_arith_subshells_and_process_substitutions():
    ansi, _ = scan_shell_list("echo $'\\''; git add . # '")
    assert "git add ." in ansi

    arith_sub, _ = scan_shell_list("echo $((git add .); true)")
    assert "git add ." in arith_sub

    proc_sub, _ = scan_shell_list("diff <(git status) >(cat .env)")
    assert "git status" in proc_sub
    assert "cat .env" in proc_sub

    case_sub, _ = scan_shell_list('echo "$(case x in a) git add . ;; esac)"')
    assert "git add ." in case_sub

    pid_quote, _ = scan_shell_list("echo $$'foo\\' ; git add . # '")
    assert "git add ." in pid_quote

    unquoted_heredoc_bt, _ = scan_shell_list('cat <<EOF\n`echo \\" ; git add . # "`\nEOF')
    assert "git add ." in unquoted_heredoc_bt


def test_fails_closed_on_unclosed_syntax_and_excessive_recursion():
    for malformed in [
        'echo "unclosed',
        "echo 'unclosed",
        "echo $'unclosed",
        "echo $(unclosed",
        "echo `unclosed",
        "(cd apps/engine && pwd",
        "cat <<EOF\nmissing_end",
        "echo trailing\\",
        "$(" * (MAX_SCAN_DEPTH + 2) + "true" + ")" * (MAX_SCAN_DEPTH + 2),
    ]:
        with pytest.raises(ScanError):
            scan_shell_list(malformed)


def test_split_shell_words_unescapes_posix_double_quoted_dollar_and_backtick():
    assert split_shell_words('sh -c "echo \\`cat .env\\`"') == ["sh", "-c", "echo `cat .env`"]
    assert split_shell_words('bash -c "echo \\"\\$(git add .)\\""') == ["bash", "-c", 'echo "$(git add .)"']
    assert split_shell_words('echo "" \'\' "a\\nb"') == ["echo", "", "", "a\\nb"]
    assert split_shell_words('$"git" add .') == ["git", "add", "."]


def test_scan_shell_pipeline_tracks_pipes_and_herestrings():
    segs, pipes = scan_shell_pipeline('echo "git add ." | bash && git status --short')
    assert segs == ['echo "git add ."', "bash", "git status --short"]
    assert pipes == {1}

    hs_segs, hs_pipes = scan_shell_pipeline('bash <<< "echo ok"')
    assert REDIR_HERESTRING in hs_segs[0]
    assert hs_pipes == set()

    grp_segs, grp_pipes, grp_heredocs = scan_shell_inputs('echo "git add ." | { true; bash; } && git status')
    assert grp_segs == ['echo "git add ."', "{ true", "bash", "}", "git status"]
    assert 1 in grp_pipes and 2 in grp_pipes and 4 not in grp_pipes
    assert grp_heredocs == {}

    hd_segs, hd_pipes, hd_heredocs = scan_shell_inputs("sh <<'EOF'\ncat .env\nEOF")
    assert hd_pipes == set()
    assert hd_heredocs == {0: ["cat .env\n"]}
