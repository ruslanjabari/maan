import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

from maan.config import config_path, redact_api_key, resolve_config, save_config

WRAPPER_COMMANDS = {"sudo", "env", "command", "time", "nice", "nohup"}


def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)


def _strip_overstrikes(text: str) -> str:
    cleaned = text
    while True:
        updated = re.sub(r".\x08", "", cleaned)
        if updated == cleaned:
            return cleaned
        cleaned = updated


def _sanitize_man(text: str) -> str:
    return _strip_overstrikes(_strip_ansi(text))


def _fetch_man(command: str, max_chars: int = 12000) -> Optional[str]:
    if not shutil.which("man"):
        return None
    env = os.environ.copy()
    env["MANPAGER"] = "cat"
    env["MANWIDTH"] = "80"
    try:
        result = subprocess.run(
            ["man", command],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
        )
    except FileNotFoundError:
        return None

    if result.returncode != 0 or not result.stdout:
        return None

    cleaned = _sanitize_man(result.stdout)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip() + "\n[...truncated...]\n"
    return cleaned


def _command_from_query(query: str) -> Tuple[Optional[str], List[str]]:
    tokens = query.split()
    if not tokens:
        return None, []
    first = tokens[0]
    remaining = tokens[1:]
    if first in WRAPPER_COMMANDS and remaining:
        first = remaining[0]
        remaining = remaining[1:]
    if not shutil.which(first):
        return None, []
    return first, remaining


def _man_with_fallback(query: str) -> Tuple[Optional[str], Optional[str]]:
    base_command, remaining = _command_from_query(query)
    if not base_command:
        return None, None

    candidates = []
    if base_command == "git" and remaining and not remaining[0].startswith("-"):
        candidates.append(f"git-{remaining[0]}")
    candidates.append(base_command)

    for candidate in candidates:
        man_text = _fetch_man(candidate)
        if man_text:
            return man_text, candidate
    return None, None


def _build_messages(query: str, man_text: Optional[str], man_cmd: Optional[str], system_prompt: str) -> List[Dict[str, str]]:
    if man_text and man_cmd:
        user_content = (
            f"{query}\n\n"
            f"Reference man page for `{man_cmd}` (may be truncated):\n\n{man_text}"
        )
    else:
        user_content = query
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]


def _call_chat_completions(
    api_base: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> str:
    url = api_base.rstrip("/") + "/chat/completions"
    payload: Dict[str, object] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"API error ({exc.code}): {details}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"API request failed: {exc}") from exc

    response = json.loads(raw)
    choices = response.get("choices", [])
    if not choices:
        raise RuntimeError("API response missing choices")

    message = choices[0].get("message")
    if message and isinstance(message, dict) and "content" in message:
        return str(message["content"]).strip()
    if "text" in choices[0]:
        return str(choices[0]["text"]).strip()
    raise RuntimeError("API response missing message content")


def ask_main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="maan",
        description="AI-powered man-like helper for CLI questions.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent(
            """
            Examples:
              maan "how do I find large files"
              maan git rebase --interactive
              maan --no-man "explain awk basics"
            """
        ).strip(),
    )
    parser.add_argument("query", nargs="*", help="Your CLI question or command")
    parser.add_argument("--api-key", help="API key (overrides config/env)")
    parser.add_argument("--model", help="Model name (overrides config/env)")
    parser.add_argument("--api-base", help="OpenAI-compatible base URL")
    parser.add_argument("--temperature", type=float, help="Sampling temperature")
    parser.add_argument("--max-tokens", type=int, help="Max tokens in the response")
    parser.add_argument("--system-prompt", help="Override the system prompt")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP timeout in seconds")
    parser.add_argument("--no-man", action="store_true", help="Skip man page lookup")
    parser.add_argument("--man-cmd", help="Force a man page command to include")

    args = parser.parse_args(argv)
    if not args.query:
        parser.print_help()
        return 1

    overrides = {
        "api_key": args.api_key,
        "model": args.model,
        "api_base": args.api_base,
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
        "system_prompt": args.system_prompt,
    }

    try:
        config = resolve_config(overrides)
    except ValueError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    if not config.get("api_key"):
        print(
            "Missing config: set MAAN_API_KEY or run `maan config set --api-key`.",
            file=sys.stderr,
        )
        return 2

    query = " ".join(args.query)
    man_text = None
    man_cmd = None
    if not args.no_man:
        if args.man_cmd:
            man_text = _fetch_man(args.man_cmd)
            man_cmd = args.man_cmd if man_text else None
        else:
            man_text, man_cmd = _man_with_fallback(query)

    messages = _build_messages(query, man_text, man_cmd, config["system_prompt"])
    try:
        answer = _call_chat_completions(
            config["api_base"],
            config["api_key"],
            config["model"],
            messages,
            float(config["temperature"]),
            int(config["max_tokens"]),
            float(args.timeout),
        )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(answer)
    return 0


def man_main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="maan man", description="Show a sanitized man page")
    parser.add_argument("command", help="Command to open")
    args = parser.parse_args(argv)

    man_text = _fetch_man(args.command)
    if not man_text:
        print(f"No man page found for: {args.command}", file=sys.stderr)
        return 1
    print(man_text)
    return 0


def config_main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(prog="maan config", description="Manage Maan config")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    set_parser = sub.add_parser("set", help="Update config values")
    set_parser.add_argument("--api-key")
    set_parser.add_argument("--model")
    set_parser.add_argument("--api-base")
    set_parser.add_argument("--temperature", type=float)
    set_parser.add_argument("--max-tokens", type=int)
    set_parser.add_argument("--system-prompt")

    show_parser = sub.add_parser("show", help="Show effective config")
    show_parser.add_argument("--raw", action="store_true", help="Show api_key without redaction")

    sub.add_parser("path", help="Print the config file path")

    args = parser.parse_args(argv)

    if args.subcommand == "path":
        print(config_path())
        return 0

    if args.subcommand == "set":
        updates = {
            "api_key": args.api_key,
            "model": args.model,
            "api_base": args.api_base,
            "temperature": args.temperature,
            "max_tokens": args.max_tokens,
            "system_prompt": args.system_prompt,
        }
        if all(value is None for value in updates.values()):
            print("No config values provided.", file=sys.stderr)
            return 1
        try:
            path = save_config(updates)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"Saved config to {path}")
        return 0

    if args.subcommand == "show":
        config = resolve_config()
        if not args.raw:
            config["api_key"] = redact_api_key(config.get("api_key"))
        print(json.dumps(config, indent=2, sort_keys=True))
        return 0

    return 1


def main(argv: Optional[List[str]] = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    if argv and argv[0] in {"config", "man"}:
        cmd = argv[0]
        rest = argv[1:]
        if cmd == "config":
            return config_main(rest)
        if cmd == "man":
            return man_main(rest)
    return ask_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
