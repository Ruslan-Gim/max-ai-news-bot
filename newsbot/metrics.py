"""Сбор метрик беседы для сравнения «до/после бота» и прогноза аудитории.

Что сохраняем (только обезличенные числа и даты, без имён и id людей):
- data/metrics.csv — ежедневный снимок: число участников, людей, ботов,
  сообщений и новых участников за последние 7 дней;
- data/joins.csv — дата вступления каждого текущего участника и тип
  (human / bot / this_bot — наш бот). По нему восстанавливается рост беседы,
  в том числе до появления нашего бота.

Ограничение: MAX отдаёт только тех, кто СЕЙЧАС в беседе. Кто вступил и вышел,
в joins.csv не попадёт — поэтому снимки metrics.csv копим каждый день.

Запуск из корня проекта:  python -m newsbot.metrics
"""

from __future__ import annotations

import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from newsbot import config
from newsbot.max_client import MaxClient

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
METRICS_FILE = DATA_DIR / "metrics.csv"
JOINS_FILE = DATA_DIR / "joins.csv"
METRICS_FIELDS = ["date_utc", "participants", "humans", "bots", "messages", "new_humans_7d"]


def ms_to_dt(ms: int) -> datetime:
    """Время MAX (миллисекунды с 1970 года) → дата и время в UTC."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def fetch_members(bot: MaxClient, chat_id: int) -> list[dict]:
    """Все участники беседы: API отдаёт их порциями, следующая — по marker."""
    members: list[dict] = []
    marker = None
    while True:
        data = bot.get_members(chat_id, marker=marker, count=100)
        members.extend(data.get("members", []))
        marker = data.get("marker")
        if not marker:
            return members


def member_kind(member: dict, bot_id: int | None) -> str:
    """Тип участника: this_bot — наш бот, bot — другой бот, human — человек."""
    if bot_id is not None and member.get("user_id") == bot_id:
        return "this_bot"
    return "bot" if member.get("is_bot") else "human"


def take_snapshot(chat: dict, members: list[dict], now: datetime,
                  bot_id: int | None = None) -> tuple[dict, list[tuple[str, str]]]:
    """Посчитать метрики дня и список вступлений (дата, тип) без личных данных.

    Дата вступления нашего бота (this_bot) — граница «до/после» для анализа.
    """
    humans = [m for m in members if not m.get("is_bot")]
    week_ago = now - timedelta(days=7)
    new_7d = sum(1 for m in humans if m.get("join_time") and ms_to_dt(m["join_time"]) >= week_ago)
    row = {
        "date_utc": now.strftime("%Y-%m-%d"),
        "participants": chat.get("participants_count", len(members)),
        "humans": len(humans),
        "bots": len(members) - len(humans),
        "messages": chat.get("messages_count", ""),
        "new_humans_7d": new_7d,
    }
    joins = sorted(
        (ms_to_dt(m["join_time"]).strftime("%Y-%m-%d"), member_kind(m, bot_id))
        for m in members if m.get("join_time")
    )
    return row, joins


def save(row: dict, joins: list[tuple[str, str]]) -> None:
    """Дописать снимок дня в metrics.csv (одна строка на дату) и перезаписать joins.csv."""
    DATA_DIR.mkdir(exist_ok=True)
    rows = []
    if METRICS_FILE.exists():
        with METRICS_FILE.open(encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["date_utc"] != row["date_utc"]]
    rows.append({k: str(v) for k, v in row.items()})
    rows.sort(key=lambda r: r["date_utc"])
    with METRICS_FILE.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=METRICS_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with JOINS_FILE.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["join_date_utc", "kind"])
        writer.writerows(joins)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    chat_id = int(config.MAX_CHAT_ID)
    with MaxClient(config.MAX_BOT_TOKEN) as bot:
        bot_id = bot.get_me().get("user_id")      # чтобы узнать «своего» бота среди участников
        chat = bot.get_chat(chat_id)
        members = fetch_members(bot, chat_id)
    row, joins = take_snapshot(chat, members, datetime.now(timezone.utc), bot_id)
    save(row, joins)
    print("Снимок дня:", row)
    print(f"Вступлений в joins.csv: {len(joins)}")


if __name__ == "__main__":
    main()
