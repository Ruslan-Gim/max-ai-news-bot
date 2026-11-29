# MAX AI News Bot

Бот для мессенджера MAX, который раз в неделю публикует в выбранную беседу
3 самые важные новости из мира ИИ и машинного обучения (источники — Хабр и др.).

> 🚧 В разработке. Полное описание появится после завершения проекта.

## Быстрая проверка связи с MAX

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # и впишите MAX_BOT_TOKEN
# положите сертификаты Минцифры в certs/ (см. certs/README.md)

python -m scripts.check_bot     # проверка токена
python -m scripts.get_chat_id   # узнать ID беседы
python -m scripts.send_test     # тестовое сообщение
```
