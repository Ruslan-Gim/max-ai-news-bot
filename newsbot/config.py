"""Настройки из переменных окружения (локально — из файла .env)."""

import os

from dotenv import load_dotenv

load_dotenv()

MAX_BOT_TOKEN = os.getenv("MAX_BOT_TOKEN", "")
MAX_CHAT_ID = os.getenv("MAX_CHAT_ID", "")

GIGACHAT_CREDENTIALS = os.getenv("GIGACHAT_CREDENTIALS", "")
GIGACHAT_SCOPE = os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
# Модель для отбора новостей; выберем по итогам scripts/check_gigachat.py
GIGACHAT_MODEL = os.getenv("GIGACHAT_MODEL", "GigaChat-2")
