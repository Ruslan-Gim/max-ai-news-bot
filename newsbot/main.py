"""Точка входа: собрать новости, выбрать 3 главные, отправить пост в MAX.

Запуск из корня проекта:
    python -m newsbot.main            # собрать и отправить в беседу
    python -m newsbot.main --dry-run  # только напечатать пост, ничего не отправлять

Логика живёт в модулях rss / selector / formatter / max_client, а здесь только
порядок шагов — так при переезде (например, в Yandex Cloud Functions) нужно
будет переписать лишь этот файл.
"""

from __future__ import annotations

import argparse
import sys

import httpx

from newsbot import config
from newsbot.formatter import build_post
from newsbot.max_client import MaxClient, MaxError, build_ssl_context
from newsbot.rss import collect_news
from newsbot.selector import select_news
from newsbot.tone import neutralize_picks


def run(dry_run: bool = False, days: int = 7) -> int:
    """Один выпуск дайджеста. Возвращает код выхода: 0 — успех."""
    # 1. Сбор новостей
    items, report = collect_news(days=days)
    for url, status in report.items():
        print(f"[rss] {status} — {url}")
    if not items:
        print("[rss] Новостей нет — выпуск пропущен.")
        return 1

    # 2. Отбор через GigaChat (при любой ошибке — фолбэк, выпуск всё равно будет)
    selection = select_news(items, config.GIGACHAT_CREDENTIALS, config.GIGACHAT_SCOPE,
                            config.GIGACHAT_MODELS, base_url=config.GIGACHAT_BASE_URL,
                            ssl_context=build_ssl_context())
    for err in selection.errors:
        print(f"[llm] ошибка: {err}")
    print(f"[llm] выбрала: {selection.model}, токенов: {selection.tokens}")

    # 2а. Фильтр негативной окраски в заголовках (векторы слов + подтверждение GigaChat)
    for line in neutralize_picks(selection.picks, config.GIGACHAT_CREDENTIALS,
                                 config.GIGACHAT_SCOPE, config.GIGACHAT_MODELS,
                                 base_url=config.GIGACHAT_BASE_URL,
                                 ssl_context=build_ssl_context()):
        print(f"[tone] {line}")

    # 3. Текст поста
    post = build_post(selection, days=days)
    print(f"[post] длина {len(post)} символов")

    if dry_run:
        print("\n----- пост (dry-run, не отправлен) -----\n")
        print(post)
        return 0

    # 4. Отправка
    if not config.MAX_CHAT_ID:
        print("[max] Не задан MAX_CHAT_ID.")
        return 1
    try:
        with MaxClient(config.MAX_BOT_TOKEN) as bot:
            bot.send_message(int(config.MAX_CHAT_ID), post)
    except httpx.ConnectError as exc:
        # Соединение оборвалось до ответа сервера. На домашнем компьютере
        # почти всегда виноват VPN: MAX обрывает такие подключения.
        print(f"[max] Не удалось подключиться к MAX: {exc}")
        print("[max] Если включён VPN — выключите его или добавьте max.ru в исключения.")
        print("\n----- пост, который не ушёл -----\n")
        print(post)
        return 1
    except (httpx.HTTPError, MaxError) as exc:
        print(f"[max] Ошибка отправки: {exc}")
        return 1
    print("[max] Пост отправлен.")
    return 0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Еженедельный дайджест новостей ИИ в MAX")
    parser.add_argument("--dry-run", action="store_true",
                        help="напечатать пост, ничего не отправляя")
    parser.add_argument("--days", type=int, default=7, help="за сколько дней брать новости")
    args = parser.parse_args()
    sys.exit(run(dry_run=args.dry_run, days=args.days))


if __name__ == "__main__":
    main()
