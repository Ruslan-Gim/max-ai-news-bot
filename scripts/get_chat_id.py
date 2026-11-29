"""Шаг 2.2. Узнать chat_id беседы.

1. Запустите скрипт:  python -m scripts.get_chat_id
2. Пока он работает, добавьте бота в нужную беседу (или напишите в ней
   сообщение, если бот уже там и имеет права администратора).
3. Скрипт напечатает chat_id — запишите его в .env как MAX_CHAT_ID.
"""

import time

from newsbot.config import MAX_BOT_TOKEN
from newsbot.max_client import MaxClient

WAIT_SECONDS = 180


def main() -> None:
    print(f"Жду событий {WAIT_SECONDS // 60} мин. Добавьте бота в беседу...")
    deadline = time.monotonic() + WAIT_SECONDS
    marker = None
    with MaxClient(MAX_BOT_TOKEN) as bot:
        while time.monotonic() < deadline:
            data = bot.get_updates(marker=marker, timeout=30)
            marker = data.get("marker", marker)
            for upd in data.get("updates", []):
                kind = upd.get("update_type")
                chat_id = upd.get("chat_id")
                if chat_id is None:  # у message_created chat_id лежит внутри сообщения
                    chat_id = upd.get("message", {}).get("recipient", {}).get("chat_id")
                if chat_id is not None:
                    print(f"✅ Событие {kind}: chat_id = {chat_id}")
                    return
    print("⏳ Событий не пришло. Проверьте, что в настройках бота разрешено "
          "добавление в групповые чаты, и попробуйте ещё раз.")


if __name__ == "__main__":
    main()
