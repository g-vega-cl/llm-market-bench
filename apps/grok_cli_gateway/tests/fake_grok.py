#!/usr/bin/env python3
"""Stand-in for the `grok` CLI. Behaviour is chosen with FAKE_GROK_MODE."""

from __future__ import annotations

import json
import os
import sys
import time


def emit(payload: dict) -> None:
    print(json.dumps(payload), flush=True)


def main() -> int:
    args = sys.argv[1:]
    mode = os.environ.get("FAKE_GROK_MODE", "ok")

    argv_file = os.environ.get("FAKE_GROK_ARGV_FILE")
    if argv_file:
        prompt_mode = None
        if "--prompt-file" in args:
            prompt_path = args[args.index("--prompt-file") + 1]
            prompt_mode = oct(os.stat(prompt_path).st_mode & 0o777)
        with open(argv_file, "w", encoding="utf-8") as handle:
            json.dump({"argv": args, "prompt_mode": prompt_mode}, handle)
    env_file = os.environ.get("FAKE_GROK_ENV_FILE")
    if env_file:
        with open(env_file, "w", encoding="utf-8") as handle:
            json.dump(dict(os.environ), handle)

    if "models" in args:
        if mode == "models_fail":
            print("not signed in", file=sys.stderr)
            return 3
        print("You are logged in with cursor.com.")
        print("")
        print("Default model: grok-4.7")
        print("")
        print("Available models:")
        print("  * grok-4.7 (default)")
        print("  - grok-4.6")
        print("  - composer-2.5")
        print("  - some-unknown-model")
        return 0

    if mode == "slow":
        time.sleep(30)

    if mode == "crash_ratelimit":
        print("error: usage limit reached for this account, resets at 3pm", file=sys.stderr)
        return 1

    emit({"type": "available_commands", "tools": ["write", "run_terminal_command"]})
    emit({"type": "thought", "data": "one moment"})
    emit({"type": "text", "data": "pong"})
    emit({"type": "usage", "usage": {"input_tokens": 100, "output_tokens": 2}})
    end = {
        "type": "end",
        "stopReason": "max_tokens" if mode == "truncated" else "end_turn",
        "sessionId": "session-1",
        "usage": {
            "input_tokens": 120,
            "output_tokens": 3,
            "reasoning_tokens": 1,
            "cache_read_input_tokens": 40,
        },
        "duration_ms": 5,
        "modelUsage": {"grok-4.7": {"inputTokens": 120, "outputTokens": 3}},
    }
    if mode == "is_error":
        end["is_error"] = True
        end["result"] = "upstream refused the request"
    if mode == "empty":
        end["stopReason"] = "end_turn"
    emit(end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
