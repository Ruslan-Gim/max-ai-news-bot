"""Шаг 3. Проверка сбора RSS: сколько записей пришло и что осталось после фильтров.

Запуск из корня проекта:  python -m scripts.fetch_news
Ничего никуда не отправляет — только печатает.
"""

import sys

from newsbot.rss import collect_news


def main() -> None:
    # В консоли Windows эмодзи и кириллица иногда ломают вывод — страхуемся
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    items, report = collect_news(days=7)

    print("Ленты:")
    for url, status in report.items():
        print(f"  {status:<35} {url}")

    print(f"\nПосле фильтра по дате и удаления дублей: {len(items)} записей\n")
    for i, it in enumerate(items, 1):
        print(f"{i:3}. [{it.source}] {it.published:%d.%m %H:%M} {it.title}")
        print(f"     {it.link}")


if __name__ == "__main__":
    main()
