"""Отбор 3 главных новостей недели через GigaChat.

Как работает:
1. Нумеруем новости и отправляем модели короткий список (заголовок + начало описания).
2. Просим вернуть строго JSON: номера 3 новостей и резюме к каждой.
3. Проверяем ответ (номера существуют и не повторяются, резюме не пустые).
4. Если модель вернула ошибку или кривой ответ — пробуем следующую из списка.
5. Если не справилась ни одна — фолбэк: топ-3 ленты Хабра без резюме.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from gigachat import GigaChat

from newsbot.rss import NewsItem, norm_title

PICK_COUNT = 3            # сколько новостей в выпуске
DESC_LEN = 400            # сколько символов описания показываем модели (~12 тыс. токенов на запрос)
SUMMARY_MAX_LEN = 450     # резюме длиннее — считаем ответ некорректным

SYSTEM_PROMPT = """\
Ты — редактор еженедельного дайджеста об искусственном интеллекте и машинном обучении.
Тебе дают пронумерованный список публикаций за неделю.

Выбери ровно 3 самые значимые НОВОСТИ недели — то, что специалист по ИИ
обязательно должен знать в понедельник утром.

Значимость (от высшей к низшей):
1. выход новых моделей и продуктов крупных разработчиков, важные обновления;
2. заметные исследования и результаты, которые меняют возможности ИИ;
3. крупные события отрасли: регулирование, сделки, громкие инциденты.
Курьёзы, любопытные эксперименты и локальные внедрения в отдельных компаниях
(«банк внедрил ИИ-помощника») — низкий приоритет, бери их только если нет лучшего.

Не выбирай: туториалы и инструкции, обзоры «как я сделал», колонки
с мнениями и рассуждениями, рекламу, анонсы конференций и митапов,
меморандумы и партнёрства.

Три новости должны быть о РАЗНЫХ событиях. Если одно событие описано
в нескольких публикациях, выбери ту, что сообщает о нём как новость,
а не колонку или разбор. Подробности для резюме можно брать из всех
публикаций об этом событии.

К каждой новости напиши резюме на русском: 2–3 полных предложения,
150–350 символов. Первое — что произошло и кто это сделал. Второе-третье —
ключевые подробности (цифры, возможности, сроки) и чем это важно.
Не повторяй заголовок дословно. Только факты из списка, без оценок и восклицаний.

Для каждой выбранной новости скопируй её заголовок ТОЧНО как в списке —
по нему проверяется, что номер и резюме относятся к одной новости.

Ответь ТОЛЬКО JSON без пояснений и без markdown, в таком формате:
{"items": [{"index": <номер>, "title": "<заголовок из списка>", "summary": "<резюме>"}, ...]}"""


@dataclass
class Pick:
    item: NewsItem
    summary: str          # пустая строка — резюме нет (фолбэк)
    title: str = ""       # заголовок для поста, если исходный переписан (tone.py)


@dataclass
class Selection:
    picks: list[Pick]
    model: str            # какая модель выбрала, или "fallback"
    tokens: int = 0       # потрачено токенов на успешный запрос
    errors: list[str] = field(default_factory=list)  # что пошло не так по пути

    @property
    def is_fallback(self) -> bool:
        return self.model == "fallback"


# ---------- промпт и разбор ответа ----------

def build_user_prompt(items: list[NewsItem]) -> str:
    """Пронумерованный список новостей для модели."""
    lines = []
    for i, it in enumerate(items, 1):
        desc = it.summary[:DESC_LEN]
        lines.append(f"[{i}] ({it.source}, {it.published:%d.%m}) {it.title}\n{desc}")
    return "\n\n".join(lines)


TITLE_MATCH = 0.75  # насколько заголовок из ответа должен совпасть с заголовком из списка


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, norm_title(a), norm_title(b)).ratio()


def resolve_index(index: int | None, title: object, items: list[NewsItem]) -> int:
    """Найти новость по заголовку, который вернула модель, и сверить с номером.

    Модели путают номера в длинных списках: резюме про одну новость,
    а номер — другой. Заголовок модель копирует надёжнее, поэтому верим ему:
    - заголовок совпадает с новостью под этим номером → берём номер;
    - не совпадает → ищем новость с таким заголовком во всём списке;
    - не нашли нигде → ответ некорректный (ValueError).
    """
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"нет заголовка у номера {index}")
    if index is not None and _similarity(title, items[index - 1].title) >= TITLE_MATCH:
        return index
    best = max(range(len(items)), key=lambda i: _similarity(title, items[i].title))
    if _similarity(title, items[best].title) >= TITLE_MATCH:
        return best + 1
    raise ValueError(f"заголовок не найден в списке: {title[:60]!r}")


def parse_answer(text: str, items: list[NewsItem]) -> list[Pick]:
    """Разобрать и проверить JSON-ответ модели. При любой проблеме — ValueError."""
    # Модели иногда оборачивают JSON в ```json ... ``` — берём от первой { до последней }
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("в ответе нет JSON")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ValueError(f"битый JSON: {exc}") from exc

    raw = data.get("items") if isinstance(data, dict) else None
    if not isinstance(raw, list) or len(raw) != PICK_COUNT:
        raise ValueError(f"ожидали список из {PICK_COUNT} элементов")

    picks: list[Pick] = []
    seen: set[int] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("элемент списка — не объект")
        index, summary = entry.get("index"), entry.get("summary")
        if isinstance(index, str) and index.strip().isdigit():
            index = int(index)  # «"5"» вместо 5 — простим
        if not isinstance(index, int) or not 1 <= index <= len(items):
            index = None
        index = resolve_index(index, entry.get("title"), items)
        if index in seen:
            raise ValueError(f"номер повторяется: {index}")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError(f"пустое резюме у номера {index}")
        if len(summary) > SUMMARY_MAX_LEN:
            raise ValueError(f"слишком длинное резюме у номера {index}")
        seen.add(index)
        picks.append(Pick(item=items[index - 1], summary=summary.strip()))
    return picks


# ---------- фолбэк ----------

def fallback_picks(items: list[NewsItem]) -> list[Pick]:
    """Топ-3 Хабра по позиции в ленте «лучшее за неделю», без резюме.

    Если Хабра почему-то нет — просто 3 самые свежие записи.
    """
    habr = sorted((it for it in items if it.source == "Хабр"), key=lambda it: it.rank)
    chosen = habr[:PICK_COUNT] or items[:PICK_COUNT]
    return [Pick(item=it, summary="") for it in chosen]


# ---------- основная функция ----------

def select_news(items: list[NewsItem], credentials: str, scope: str,
                models: list[str], base_url: str | None = None,
                ssl_context=None) -> Selection:
    """Выбрать 3 главные новости. Никогда не падает: в худшем случае — фолбэк."""
    errors: list[str] = []
    if len(items) <= PICK_COUNT:
        return Selection(fallback_picks(items), "fallback", errors=["слишком мало новостей"])
    if not credentials:
        return Selection(fallback_picks(items), "fallback", errors=["нет GIGACHAT_CREDENTIALS"])

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(items)},
    ]
    try:
        giga = GigaChat(credentials=credentials, scope=scope, base_url=base_url,
                        ssl_context=ssl_context, timeout=120)
    except Exception as exc:
        errors.append(f"клиент GigaChat: {exc.__class__.__name__}: {exc}")
        return Selection(fallback_picks(items), "fallback", errors=errors)

    with giga:
        # Токен общий для всех моделей: если ключ не принят, перебирать модели бессмысленно
        try:
            giga.get_token()
        except Exception as exc:
            errors.append(f"авторизация: {exc.__class__.__name__}: {str(exc)[:200]}")
            return Selection(fallback_picks(items), "fallback", errors=errors)

        for model in models:
            try:
                resp = giga.chat({"model": model, "messages": messages, "temperature": 0.2})
                picks = parse_answer(resp.choices[0].message.content, items)
                return Selection(picks, model, resp.usage.total_tokens, errors)
            except Exception as exc:  # сеть, лимиты, кривой JSON — идём к следующей модели
                errors.append(f"{model}: {exc.__class__.__name__}: {str(exc)[:200]}")

    return Selection(fallback_picks(items), "fallback", errors=errors)
