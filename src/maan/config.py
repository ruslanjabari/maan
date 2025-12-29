import json
import os
from pathlib import Path
from typing import Optional

DEFAULT_SYSTEM_PROMPT = (
    "You are Maan, an AI man page for CLI tasks. "
    "Respond in man-page style: terse, structured, and focused on commands and flags. "
    "Use section-like headers (NAME, SYNOPSIS, DESCRIPTION, OPTIONS, EXAMPLES) when helpful. "
    "Prefer short paragraphs and bullet lists; avoid filler. "
    "Prefer shell commands in fenced code blocks. "
    "If the user's environment matters (OS/distro/shell), ask a brief clarifying question. "
    "If a provided man page conflicts with your knowledge, defer to the man page."
)

DEFAULTS = {
    "api_base": "https://api.openai.com/v1",
    "model": "gpt-4o-mini",
    "temperature": 0.2,
    "max_tokens": 500,
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
}

ENV_MAP = {
    "api_key": "MAAN_API_KEY",
    "model": "MAAN_MODEL",
    "api_base": "MAAN_API_BASE",
    "temperature": "MAAN_TEMPERATURE",
    "max_tokens": "MAAN_MAX_TOKENS",
    "system_prompt": "MAAN_SYSTEM_PROMPT",
}


def _config_dir() -> Path:
    if os.name == "nt":
        base = (
            os.environ.get("APPDATA")
            or os.environ.get("LOCALAPPDATA")
            or str(Path.home() / "AppData" / "Roaming")
        )
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "maan"


def config_path() -> Path:
    return _config_dir() / "config.json"


def _read_config_file() -> dict:
    path = config_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in config file: {path}") from exc


def _parse_float(value: str, key: str) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"Invalid float for {key}: {value}") from exc


def _parse_int(value: str, key: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"Invalid int for {key}: {value}") from exc


def resolve_config(overrides: Optional[dict] = None) -> dict:
    config = {}
    config.update(DEFAULTS)
    config.update(_read_config_file())

    for key, env_var in ENV_MAP.items():
        if env_var not in os.environ:
            continue
        raw = os.environ[env_var]
        if key == "temperature":
            config[key] = _parse_float(raw, key)
        elif key == "max_tokens":
            config[key] = _parse_int(raw, key)
        else:
            config[key] = raw

    if overrides:
        for key, value in overrides.items():
            if value is not None:
                config[key] = value

    if not config.get("model"):
        config["model"] = DEFAULTS["model"]
    if not config.get("api_base"):
        config["api_base"] = DEFAULTS["api_base"]

    return config


def save_config(updates: dict) -> Path:
    if not updates:
        raise ValueError("No updates provided")
    current = _read_config_file()
    for key, value in updates.items():
        if value is None:
            continue
        current[key] = value
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2, sort_keys=True), encoding="utf-8")
    return path


def redact_api_key(value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"
