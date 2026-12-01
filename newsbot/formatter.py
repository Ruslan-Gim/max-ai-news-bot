"""Сборка текста поста в markdown для MAX.

Вид поста (без эмодзи и картинок, только текст):

    **Главное в ИИ за 23–29 ноября**

    **1. Заголовок новости**
    Резюме в 2–3 предложения.
    Источник: [Хабр](https://...)

    ...
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from newsbot.max_client import MAX_TEXT_LEN
from newsbot.selector import Selection

MSK = timezone(timedelta(hours=3))

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]


def week_range(now: datetime, days: int = 7) -> tuple[date, date]:
    """Неделя выпуска: последние days дней, не включая сегодняшний (по Москве).

    Запуск в понедельник 30 ноября → 23–29 ноября.
    """
    today = now.astimezone(MSK).date()
    return today - timedelta(days=days), today - timedelta(days=1)


def format_dates(start: date, end: date) -> str:
    """23–29 ноября / 28 ноября – 4 декабря / 29 декабря 2026 – 4 января 2027."""
    if start.year != end.year:
        return (f"{start.day} {MONTHS[start.month - 1]} {start.year} – "
                f"{end.day} {MONTHS[end.month - 1]} {end.year}")
    if start.month != end.month:
        return f"{start.day} {MONTHS[start.month - 1]} – {end.day} {MONTHS[end.month - 1]}"
    return f"{start.day}–{end.day} {MONTHS[end.month - 1]}"


def clean_title(title: str) -> str:
    """Убрать из заголовка символы разметки, которые сломают жирный шрифт."""
    return title.replace("*", "").replace("`", "").replace("_", " ").strip()


def _shorten(text: str, limit: int) -> str:
    """Обрезать по границе слова и поставить многоточие."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def build_post(selection: Selection, now: datetime | None = None, days: int = 7) -> str:
    """Собрать текст поста. Гарантированно не длиннее MAX_TEXT_LEN символов."""
    now = now or datetime.now(timezone.utc)
    header = f"**Главное в ИИ за {format_dates(*week_range(now, days))}**"

    def render(summary_limit: int | None) -> str:
        blocks = [header]
        for n, pick in enumerate(selection.picks, 1):
            title = pick.title or pick.item.title   # переписанный заголовок, если есть
            lines = [f"**{n}. {clean_title(title)}**"]
            if pick.summary and summary_limit != 0:  # 0 — совсем без резюме
                summary = pick.summary if summary_limit is None else _shorten(pick.summary, summary_limit)
                lines.append(summary)
            lines.append(f"Источник: [{pick.item.source}]({pick.item.link})")
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    # Обычно пост ~1500 символов. Если вдруг длиннее лимита — урезаем резюме.
    text = render(None)
    for limit in (300, 200, 120, 0):
        if len(text) <= MAX_TEXT_LEN:
            break
        text = render(limit)
    return text[:MAX_TEXT_LEN]
