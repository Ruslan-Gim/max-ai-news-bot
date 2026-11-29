"""Шаг 4. Проверка отбора: собрать новости за неделю и выбрать 3 через GigaChat.

Запуск из корня проекта:  python -m scripts.select_news
Ничего не отправляет в MAX — только печатает выбор и расход токенов.
"""

import sys

from newsbot.config import (GIGACHAT_BASE_URL, GIGACHAT_CREDENTIALS,
                            GIGACHAT_MODELS, GIGACHAT_SCOPE)
from newsbot.max_client import build_ssl_context
from newsbot.rss import collect_news
from newsbot.selector import build_user_prompt, select_news


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    items, _ = collect_news(days=7)
    prompt_len = len(build_user_prompt(items))
    print(f"Собрано новостей: {len(items)}, длина списка для модели: {prompt_len} символов")
    print(f"Модели по порядку: {', '.join(GIGACHAT_MODELS)}\n")

    sel = select_news(items, GIGACHAT_CREDENTIALS, GIGACHAT_SCOPE, GIGACHAT_MODELS,
                      base_url=GIGACHAT_BASE_URL, ssl_context=build_ssl_context())

    for err in sel.errors:
        print(f"⚠️  {err}")
    if sel.is_fallback:
        print("❗ Сработал фолбэк: топ Хабра без резюме\n")
    else:
        print(f"✅ Выбрала модель {sel.model}, токенов: {sel.tokens}\n")

    for n, pick in enumerate(sel.picks, 1):
        it = pick.item
        print(f"{n}. [{it.source}, {it.published:%d.%m}] {it.title}")
        if pick.summary:
            print(f"   {pick.summary}")
        print(f"   {it.link}\n")


if __name__ == "__main__":
    main()
