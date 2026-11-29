"""Шаг 2.3. Отправить тестовое сообщение в беседу из MAX_CHAT_ID.

Запуск:  python -m scripts.send_test
"""

from newsbot.config import MAX_BOT_TOKEN, MAX_CHAT_ID
from newsbot.max_client import MaxClient

TEXT = (
    "**Тест связи** 🤖\n"
    "Бот дайджеста новостей ИИ и ML подключён. "
    "Первый выпуск — в ближайший понедельник."
)


def main() -> None:
    if not MAX_CHAT_ID:
        raise SystemExit("Сначала укажите MAX_CHAT_ID в .env (см. scripts/get_chat_id.py)")
    if int(MAX_CHAT_ID) > 0:
        # ID групповой беседы в MAX всегда отрицательный
        raise SystemExit("MAX_CHAT_ID положительный — похоже, потерялся знак «-» в начале.")
    with MaxClient(MAX_BOT_TOKEN) as bot:
        bot.send_message(int(MAX_CHAT_ID), TEXT)
    print("✅ Сообщение отправлено — проверьте беседу.")


if __name__ == "__main__":
    main()
