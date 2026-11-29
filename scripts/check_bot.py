"""Шаг 2.1. Проверка токена и доступа к MAX API.

Запуск из корня проекта:  python -m scripts.check_bot
"""

from newsbot.config import MAX_BOT_TOKEN
from newsbot.max_client import MaxClient


def main() -> None:
    with MaxClient(MAX_BOT_TOKEN) as bot:
        me = bot.get_me()
    print("✅ Связь с MAX есть. Бот:")
    for key in ("user_id", "name", "username", "is_bot"):
        print(f"   {key}: {me.get(key)}")


if __name__ == "__main__":
    main()
