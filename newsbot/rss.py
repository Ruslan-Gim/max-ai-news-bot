"""Сбор новостей из RSS-лент.

Что делает модуль:
1. скачивает ленты из SOURCES;
2. разбирает RSS 2.0 стандартной библиотекой (xml.etree);
3. оставляет записи за последние N дней;
4. приводит их к одному виду (NewsItem): заголовок, ссылка, текст без HTML, дата, источник;
5. для общих лент (CNews) оставляет только записи про ИИ/ML;
6. удаляет дубли — по ссылке и по похожим заголовкам.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

# Регулярка «про ИИ/ML» — для общих лент, где много постороннего.
AI_KEYWORDS = re.compile(
    r"\bИИ\b|\bAI\b|\bML\b|\bLLM|нейросет|нейронн|искусственн\w*\s+интеллект"
    r"|машинн\w*\s+обучени|генеративн|чат-?бот|GPT|OpenAI|Anthropic|Claude"
    r"|Gemini|GigaChat|Гигачат|YandexGPT|Алиса AI|DeepSeek|Qwen|Llama|Mistral",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Source:
    name: str             # как источник подписан в посте
    url: str              # адрес RSS-ленты
    ai_filter: bool = False  # True — оставлять только записи про ИИ/ML


SOURCES = [
    Source("Хабр", "https://habr.com/ru/rss/hubs/artificial_intelligence/articles/top/weekly/?fl=ru"),
    Source("Хабр", "https://habr.com/ru/rss/hubs/machine_learning/articles/top/weekly/?fl=ru"),
    Source("Neurohive", "https://neurohive.io/ru/feed/"),
    Source("CNews", "https://www.cnews.ru/inc/rss/news.xml", ai_filter=True),
]


@dataclass
class NewsItem:
    title: str
    link: str
    summary: str          # описание без HTML, обрезанное
    published: datetime   # всегда с часовым поясом (UTC)
    source: str
    rank: int = 0         # позиция в своей ленте (0 — первая); для фолбэка «топ Хабра»


# ---------- вспомогательные функции ----------

def clean_html(text: str, limit: int = 500) -> str:
    """Убрать HTML-теги и лишние пробелы, обрезать до limit символов."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
    return text


def normalize_link(url: str) -> str:
    """Убрать из ссылки utm-метки — иначе одна статья выглядит как разные."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def parse_date(value: str | None) -> datetime | None:
    """pubDate в формате RFC 822 → datetime в UTC. Если не разобрали — None."""
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def norm_title(title: str) -> str:
    """Заголовок для сравнения: нижний регистр, только буквы и цифры."""
    return re.sub(r"[^\w]+", " ", title.lower()).strip()


# ---------- основная логика ----------

def parse_feed(xml_text: str, source: Source) -> list[NewsItem]:
    """Разобрать RSS 2.0 и вернуть все записи ленты."""
    root = ET.fromstring(xml_text)
    items = []
    for el in root.iter("item"):
        title = clean_html(el.findtext("title", ""), limit=300)
        link = el.findtext("link", "") or el.findtext("guid", "")
        published = parse_date(el.findtext("pubDate"))
        if not title or not link or published is None:
            continue  # без заголовка, ссылки или даты запись нам не нужна
        items.append(NewsItem(
            title=title,
            link=normalize_link(link),
            summary=clean_html(el.findtext("description", "")),
            published=published,
            source=source.name,
            rank=len(items),
        ))
    return items


def fetch_source(client: httpx.Client, source: Source) -> list[NewsItem]:
    """Скачать одну ленту и разобрать её."""
    resp = client.get(source.url)
    resp.raise_for_status()
    return parse_feed(resp.text, source)


def deduplicate(items: list[NewsItem], threshold: float = 0.8) -> list[NewsItem]:
    """Убрать дубли: одинаковая ссылка или заголовки похожи больше чем на threshold.

    Из дублей оставляем первый — поэтому SOURCES упорядочены по приоритету.
    """
    result: list[NewsItem] = []
    seen_links: set[str] = set()
    seen_titles: list[str] = []
    for item in items:
        if item.link in seen_links:
            continue
        title = norm_title(item.title)
        if any(SequenceMatcher(None, title, t).ratio() > threshold for t in seen_titles):
            continue
        seen_links.add(item.link)
        seen_titles.append(title)
        result.append(item)
    return result


def collect_news(days: int = 7, sources: list[Source] = SOURCES,
                 now: datetime | None = None) -> tuple[list[NewsItem], dict[str, str]]:
    """Собрать новости за последние days дней из всех источников.

    Возвращает (список новостей от свежих к старым, отчёт по каждой ленте).
    Если одна лента не ответила — пропускаем её, а не роняем весь выпуск.
    """
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    report: dict[str, str] = {}
    collected: list[NewsItem] = []

    headers = {"User-Agent": "max-ai-news-bot/1.0 (+https://github.com/Ruslan-Gim/max-ai-news-bot)"}
    with httpx.Client(headers=headers, timeout=30, follow_redirects=True) as client:
        for src in sources:
            try:
                items = fetch_source(client, src)
            except (httpx.HTTPError, ET.ParseError) as exc:
                report[src.url] = f"ошибка: {exc.__class__.__name__}: {exc}"
                continue
            fresh = [it for it in items if it.published >= since]
            if src.ai_filter:
                # Ищем только в заголовке: в описаниях общих новостей «ИИ»
                # упоминается мимоходом, и фильтр пропускает лишнее.
                fresh = [it for it in fresh if AI_KEYWORDS.search(it.title)]
            report[src.url] = f"всего {len(items)}, за {days} дн. подходит {len(fresh)}"
            collected.extend(fresh)

    unique = deduplicate(collected)
    unique.sort(key=lambda it: it.published, reverse=True)
    return unique, report
