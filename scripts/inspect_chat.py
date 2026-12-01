"""Разведка API: какие поля MAX отдаёт о беседе и об участниках.

Запуск из корня проекта:  python -m scripts.inspect_chat

Печатает ТОЛЬКО названия полей и типы значений (и числа), без имён,
телефонов и других данных участников. Нужен, чтобы понять, можно ли
считать участников и узнать даты их вступления (для сравнения «до/после»).
"""

import sys

from newsbot.config import MAX_BOT_TOKEN, MAX_CHAT_ID
from newsbot.max_client import MaxClient, MaxError


def describe(obj: dict, indent: str = "  ") -> None:
    """Напечатать структуру словаря: поле -> тип (для чисел и флагов — значение)."""
    for key, value in obj.items():
        if key.endswith("id"):
            shown = type(value).__name__   # идентификаторы людей тоже не печатаем
        elif isinstance(value, (bool, int, float)):
            shown = f"{type(value).__name__} = {value}"
        elif isinstance(value, dict):
            keys = list(value.keys())
            if keys and all(str(k).isdigit() for k in keys):
                shown = f"dict, записей: {len(keys)}"   # ключи — id людей, не печатаем
            else:
                shown = f"dict, поля: {', '.join(keys)}"
        elif isinstance(value, list):
            shown = f"list, элементов: {len(value)}"
        else:
            shown = type(value).__name__   # строки не печатаем — там могут быть личные данные
        print(f"{indent}{key}: {shown}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    chat_id = int(MAX_CHAT_ID)
    with MaxClient(MAX_BOT_TOKEN) as bot:
        print("GET /chats/{chat_id} — поля беседы:")
        describe(bot.get_chat(chat_id))

        print("\nGET /chats/{chat_id}/members — ответ:")
        try:
            data = bot.get_members(chat_id, count=100)
        except MaxError as exc:
            print(f"  ❌ {exc}")
            return
        describe(data)
        members = data.get("members", [])
        if members:
            print("\nПоля одного участника (значения не печатаются, кроме чисел):")
            describe(members[0], indent="  ")


if __name__ == "__main__":
    main()
