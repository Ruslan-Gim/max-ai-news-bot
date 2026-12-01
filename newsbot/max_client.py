"""Минимальный клиент MAX Bot API (https://dev.max.ru/docs-api).

Особенности MAX:
- домен API: platform-api2.max.ru;
- сертификат выдан НУЦ Минцифры, поэтому к стандартному набору
  доверенных сертификатов добавляем файлы из папки certs/;
- токен передаётся в заголовке Authorization без префикса Bearer.
"""

from __future__ import annotations

import ssl
from pathlib import Path
from typing import Any

import certifi
import httpx

API_BASE = "https://platform-api2.max.ru"
CERTS_DIR = Path(__file__).resolve().parent.parent / "certs"
MAX_TEXT_LEN = 4000  # лимит длины текста сообщения в MAX


def build_ssl_context(certs_dir: Path = CERTS_DIR) -> ssl.SSLContext:
    """Стандартные сертификаты (certifi) + сертификаты Минцифры из certs/."""
    ctx = ssl.create_default_context(cafile=certifi.where())
    found = 0
    for path in sorted(certs_dir.glob("*")):
        if path.suffix.lower() not in {".crt", ".cer", ".pem"}:
            continue
        data = path.read_bytes()
        if b"-----BEGIN CERTIFICATE-----" in data:
            ctx.load_verify_locations(cadata=data.decode("ascii"))  # PEM
        else:
            ctx.load_verify_locations(cadata=data)  # DER (.cer для Windows)
        found += 1
    if found == 0:
        raise FileNotFoundError(
            f"В папке {certs_dir} нет сертификатов Минцифры. "
            "Скачайте их с https://www.gosuslugi.ru/crt (см. certs/README.md)."
        )
    return ctx


class MaxError(RuntimeError):
    pass


class MaxClient:
    def __init__(self, token: str, timeout: float = 60.0):
        if not token:
            raise ValueError("Не задан токен бота (MAX_BOT_TOKEN).")
        self._http = httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": token},
            verify=build_ssl_context(),
            timeout=timeout,
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> dict:
        resp = self._http.request(method, path, **kwargs)
        if resp.status_code != 200:
            raise MaxError(f"{method} {path} -> HTTP {resp.status_code}: {resp.text[:500]}")
        return resp.json()

    def get_me(self) -> dict:
        """Информация о боте — простой способ проверить токен и доступ к API."""
        return self._request("GET", "/me")

    def get_updates(self, marker: int | None = None, timeout: int = 30,
                    types: list[str] | None = None) -> dict:
        """Long polling: события бота (например, bot_added — бота добавили в чат)."""
        params: dict[str, Any] = {"timeout": timeout}
        if marker is not None:
            params["marker"] = marker
        if types:
            params["types"] = ",".join(types)
        return self._request("GET", "/updates", params=params)

    def get_chat(self, chat_id: int) -> dict:
        """Информация о беседе (название, тип, число участников и т.п.)."""
        return self._request("GET", f"/chats/{chat_id}")

    def get_members(self, chat_id: int, marker: int | None = None, count: int = 100) -> dict:
        """Список участников беседы порциями по count; marker — с какого места продолжать."""
        params: dict[str, Any] = {"count": count}
        if marker is not None:
            params["marker"] = marker
        return self._request("GET", f"/chats/{chat_id}/members", params=params)

    def send_message(self, chat_id: int, text: str, fmt: str | None = "markdown",
                     disable_link_preview: bool = True) -> dict:
        """Отправить текстовое сообщение в групповой чат или канал."""
        if len(text) > MAX_TEXT_LEN:
            raise ValueError(f"Текст длиннее {MAX_TEXT_LEN} символов ({len(text)}).")
        body: dict[str, Any] = {"text": text}
        if fmt:
            body["format"] = fmt
        params = {"chat_id": chat_id,
                  "disable_link_preview": str(disable_link_preview).lower()}
        return self._request("POST", "/messages", params=params, json=body)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "MaxClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
