"""Шаг 4.1. Проверка доступа к GigaChat по этапам.

Запуск из корня проекта:  python -m scripts.check_gigachat
Работает и локально, и в GitHub Actions (workflow check_gigachat.yml).

Этапы:
  1. TLS-соединение с сервером авторизации и с API — видно, пускает ли сеть;
  2. получение токена по ключу — видно, верны ли ключ и scope;
  3. список моделей и короткий тестовый запрос (~20 токенов).
Каждый этап печатает ✅ или ❌ с причиной. При ошибке — код выхода 1.
"""

import sys

import httpx
from gigachat import GigaChat
from gigachat.settings import AUTH_URL, BASE_URL

from newsbot.config import GIGACHAT_CREDENTIALS, GIGACHAT_SCOPE
from newsbot.max_client import build_ssl_context  # те же сертификаты Минцифры

OLD_BASE_URL = "https://gigachat.devices.sberbank.ru/api/v1"


def check_tls(url: str, ctx) -> bool:
    """Просто достучаться до сервера. Любой HTTP-ответ (даже 401/404) = сеть работает."""
    try:
        resp = httpx.get(url, verify=ctx, timeout=15)
        print(f"  ✅ {url} → HTTP {resp.status_code}")
        return True
    except httpx.HTTPError as exc:
        print(f"  ❌ {url} → {exc.__class__.__name__}: {exc}")
        return False


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not GIGACHAT_CREDENTIALS:
        raise SystemExit("❌ Не задан GIGACHAT_CREDENTIALS (в .env или в Secrets)")

    ctx = build_ssl_context()

    print("1. Сетевой доступ:")
    ok_auth = check_tls(AUTH_URL, ctx)
    ok_api = check_tls(BASE_URL + "/models", ctx)
    # Старый адрес API: новые версии SDK ходят на api.giga.chat,
    # но если он недоступен, пробуем прежний домен Сбера.
    base_url = BASE_URL
    if not ok_api:
        print("  …пробую старый адрес API")
        ok_api = check_tls(OLD_BASE_URL + "/models", ctx)
        base_url = OLD_BASE_URL
    if not (ok_auth and ok_api):
        sys.exit(1)

    with GigaChat(credentials=GIGACHAT_CREDENTIALS, scope=GIGACHAT_SCOPE,
                  base_url=base_url, ssl_context=ctx, timeout=60) as giga:
        print("2. Авторизация:")
        try:
            giga.get_token()
            print(f"  ✅ токен получен, scope {GIGACHAT_SCOPE}")
        except Exception as exc:  # SDK бросает разные исключения — нам важен текст
            print(f"  ❌ {exc.__class__.__name__}: {exc}")
            sys.exit(1)

        print("3. Запросы к модели:")
        try:
            models = giga.get_models()
            print("  ✅ доступные модели:", ", ".join(m.id_ for m in models.data))
            resp = giga.chat("Ответь одним словом: столица России?")
            print(f"  ✅ ответ: {resp.choices[0].message.content!r}")
            print(f"     модель {resp.model}, токенов: {resp.usage.total_tokens}")
            print(f"     адрес API: {base_url}")
        except Exception as exc:
            print(f"  ❌ {exc.__class__.__name__}: {exc}")
            sys.exit(1)

    print("\n🎉 GigaChat доступен.")


if __name__ == "__main__":
    main()
