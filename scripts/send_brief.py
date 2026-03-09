#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

TELEGRAM_TEXT_LIMIT = 4096
DEFAULT_PREFERRED_BODY_LENGTH = 3900
DEFAULT_TIMEOUT_SECONDS = 30.0
API_BASE_URL = "https://api.telegram.org"


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_chat_id: str
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send a briefing text file to Telegram.")
    parser.add_argument("--message-file", type=Path, required=True, help="Path to the UTF-8 text file to send.")
    parser.add_argument("--dotenv", type=Path, default=None, help="Optional .env file to load before reading TELEGRAM_* variables. Defaults to <workspace>/.env inferred from --message-file.")
    parser.add_argument("--bot-token", default="", help="Override TELEGRAM_BOT_TOKEN.")
    parser.add_argument("--chat-id", default="", help="Override TELEGRAM_CHAT_ID.")
    parser.add_argument("--timeout-seconds", type=float, default=None, help="Override TELEGRAM_TIMEOUT_SECONDS.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        message_path = args.message_file.expanduser().resolve()
        if not message_path.is_file():
            raise FileNotFoundError(f"Message file not found: {message_path}")

        settings = load_settings(
            dotenv_path=args.dotenv or infer_default_dotenv(message_path),
            bot_token=args.bot_token,
            chat_id=args.chat_id,
            timeout_seconds=args.timeout_seconds,
        )
        content = message_path.read_text(encoding="utf-8")
        result = send_text(settings, content)
        print(
            "Telegram send completed successfully. "
            f"message_count={result['message_count']} "
            f"last_message_id={result['last_message_id']}"
        )
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1


def load_settings(
    *,
    dotenv_path: Path | None,
    bot_token: str,
    chat_id: str,
    timeout_seconds: float | None,
) -> Settings:
    if dotenv_path:
        load_dotenv(dotenv_path)

    resolved_bot_token = (bot_token or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    resolved_chat_id = (chat_id or os.getenv("TELEGRAM_CHAT_ID", "")).strip()

    if timeout_seconds is None:
        raw_timeout = os.getenv("TELEGRAM_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS)).strip()
        try:
            resolved_timeout = float(raw_timeout)
        except ValueError as exc:
            raise ValueError("TELEGRAM_TIMEOUT_SECONDS must be a positive number.") from exc
    else:
        resolved_timeout = timeout_seconds

    if resolved_timeout <= 0:
        raise ValueError("TELEGRAM_TIMEOUT_SECONDS must be greater than 0.")

    missing: list[str] = []
    if not resolved_bot_token:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not resolved_chat_id:
        missing.append("TELEGRAM_CHAT_ID")
    if missing:
        raise ValueError(f"Missing required environment variable(s): {', '.join(missing)}")

    return Settings(
        telegram_bot_token=resolved_bot_token,
        telegram_chat_id=resolved_chat_id,
        timeout_seconds=resolved_timeout,
    )


def infer_default_dotenv(message_path: Path) -> Path:
    normalized_parts = [part.lower() for part in message_path.parts]
    if len(normalized_parts) >= 3 and normalized_parts[-3:] == ["output", "briefings", message_path.name.lower()]:
        return message_path.parent.parent.parent / ".env"
    return message_path.parent / ".env"


def load_dotenv(path: Path) -> None:
    env_path = path.expanduser().resolve()
    if not env_path.is_file():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def send_text(settings: Settings, text: str) -> dict[str, Any]:
    content = text.strip()
    if not content:
        raise ValueError("Message text cannot be empty.")

    session = requests.Session()
    responses = []
    try:
        for chunk in split_text_for_telegram(content):
            responses.append(
                post_telegram(
                    session=session,
                    settings=settings,
                    endpoint="sendMessage",
                    data={
                        "chat_id": settings.telegram_chat_id,
                        "text": chunk,
                    },
                )
            )
    finally:
        session.close()

    last_message_id = responses[-1].get("result", {}).get("message_id", "unknown")
    return {
        "ok": True,
        "message_count": len(responses),
        "last_message_id": last_message_id,
    }


def post_telegram(
    *,
    session: requests.Session,
    settings: Settings,
    endpoint: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    url = f"{API_BASE_URL}/bot{settings.telegram_bot_token}/{endpoint}"
    try:
        response = session.post(
            url,
            data=data,
            timeout=settings.timeout_seconds,
        )
        response.raise_for_status()
    except requests.Timeout as exc:
        raise RuntimeError(
            f"Telegram request timed out after {settings.timeout_seconds} seconds."
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(build_request_error(exc)) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("Telegram returned a non-JSON response.") from exc

    if not payload.get("ok", False):
        description = payload.get("description", "Unknown Telegram API error.")
        raise RuntimeError(f"Telegram API error: {description}")

    return payload


def build_request_error(exc: requests.RequestException) -> str:
    response = getattr(exc, "response", None)
    if response is None:
        return f"Telegram request failed: {exc}"

    response_body = response.text.strip()
    if response_body:
        return f"Telegram request failed with HTTP {response.status_code}: {response_body}"
    return f"Telegram request failed with HTTP {response.status_code}."


def split_text_for_telegram(
    text: str,
    *,
    max_message_length: int = TELEGRAM_TEXT_LIMIT,
    preferred_body_length: int = DEFAULT_PREFERRED_BODY_LENGTH,
) -> list[str]:
    content = text.replace("\r\n", "\n").strip()
    if not content:
        raise ValueError("Message text cannot be empty.")
    if max_message_length <= 0:
        raise ValueError("max_message_length must be greater than 0.")
    if len(content) <= max_message_length:
        return [content]

    reserved_header_length = max(8, min(32, max_message_length // 8))
    body_limit = max(1, min(preferred_body_length, max_message_length - reserved_header_length))

    chunks = split_content(content, body_limit)
    if len(chunks) == 1:
        return chunks

    total = len(chunks)
    return [f"[{index}/{total}]\n{chunk}" for index, chunk in enumerate(chunks, start=1)]


def split_content(content: str, limit: int) -> list[str]:
    remaining = content.strip()
    chunks: list[str] = []

    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break

        candidate = remaining[: limit + 1]
        split_index = find_split_index(candidate, limit)
        if split_index is None:
            chunk = remaining[:limit]
            remaining = remaining[limit:]
        else:
            chunk = remaining[:split_index]
            remaining = remaining[split_index:]

        chunks.append(chunk.rstrip())
        remaining = remaining.lstrip()

    return [chunk for chunk in chunks if chunk]


def find_split_index(candidate: str, limit: int) -> int | None:
    minimum_break_index = max(1, limit // 2)
    for separator in ("\n\n", "\n", " "):
        index = candidate.rfind(separator)
        if index >= minimum_break_index:
            return index
    return None


if __name__ == "__main__":
    raise SystemExit(main())
