"""Настройки из переменных окружения (локально — из файла .env)."""

import os

from dotenv import load_dotenv

load_dotenv()

MAX_BOT_TOKEN = os.getenv("MAX_BOT_TOKEN", "")
MAX_CHAT_ID = os.getenv("MAX_CHAT_ID", "")

GIGACHAT_CREDENTIALS = os.getenv("GIGACHAT_CREDENTIALS", "")
GIGACHAT_SCOPE = os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
# Модели для отбора новостей, через запятую: первая — основная,
# следующие пробуем по очереди, если предыдущая вернула ошибку.
GIGACHAT_MODELS = [m.strip() for m in
                   os.getenv("GIGACHAT_MODELS",
                             "GigaChat-3-Ultra,GigaChat-3-Pro,GigaChat-2-Max").split(",")
                   if m.strip()]
# Адрес API. Пусто — адрес по умолчанию из SDK (api.giga.chat).
# Если локально api.giga.chat не отвечает — https://gigachat.devices.sberbank.ru/api/v1
GIGACHAT_BASE_URL = os.getenv("GIGACHAT_BASE_URL", "") or None
