# MAX AI News Bot

Бот для мессенджера [MAX](https://max.ru), который раз в неделю публикует
в групповую беседу **3 самые важные новости из мира ИИ и машинного обучения**
с кратким резюме и ссылками на источники.

Работает бесплатно: запуск — GitHub Actions по расписанию, отбор и резюме —
GigaChat (тариф Freemium), источники — открытые RSS-ленты.

## Как выглядит выпуск

```
Главное в ИИ за 23–29 ноября

1. GigaChat 4: новые агентные навыки и первый миллион
Сбер выпустил четвёртую версию GigaChat с моделями на 37 и 708 млрд параметров.
Модели поддерживают инструменты и контекст до миллиона токенов.
Источник: Хабр

2. ...
```

## Как это работает

```
 понедельник 10:17 МСК (cron GitHub Actions)
        │
        ▼
 1. Сбор RSS ─────────── newsbot/rss.py
    Хабр (топ недели хабов ИИ и ML), Neurohive, CNews (только про ИИ)
    → записи за 7 дней, без HTML и utm-меток, без дублей
        │                (~100 новостей)
        ▼
 2. Отбор ────────────── newsbot/selector.py
    GigaChat выбирает 3 значимые новости и пишет резюме (ответ в JSON)
    → проверка ответа; модели по очереди: GigaChat-3-Ultra → 3-Pro → 2-Max
    → если не ответила ни одна: топ-3 Хабра без резюме (выпуск выйдет всегда)
        │
        ▼
 3. Пост ─────────────── newsbot/formatter.py
    markdown, заголовок с датами недели, не длиннее 4000 символов
        │
        ▼
 4. Отправка в MAX ───── newsbot/max_client.py
```

Точка входа — `newsbot/main.py`. В ней только порядок шагов, вся логика —
в модулях, поэтому запуск легко перенести на другую платформу
(например, Yandex Cloud Functions).

## Структура

```
newsbot/
  config.py       настройки из переменных окружения / .env
  rss.py          сбор и нормализация новостей, список источников SOURCES
  selector.py     отбор через GigaChat + фолбэк
  formatter.py    текст поста
  max_client.py   клиент MAX Bot API и SSL-контекст с сертификатами Минцифры
  main.py         точка входа (--dry-run, --days)
scripts/          проверочные скрипты: связь с MAX и GigaChat, сбор, отбор
certs/            публичные сертификаты НУЦ Минцифры
.github/workflows/
  digest.yml      еженедельный выпуск + ручной запуск
  check_bot.yml   ручная проверка связи с MAX
```

## Что понадобится

1. **Бот в MAX.** Зарегистрируйтесь в «MAX для партнёров» (business.max.ru),
   создайте бота, дождитесь модерации и получите токен. Включите добавление
   бота в чаты, добавьте бота в беседу и **сделайте его администратором** —
   иначе он не сможет писать.
2. **Ключ GigaChat API.** developers.sber.ru → проект GigaChat API →
   «Настройки API» → «Получить ключ». Тариф Freemium для физлиц
   (scope `GIGACHAT_API_PERS`) — только для личного некоммерческого использования.
   Один выпуск расходует около 12 тыс. токенов.
3. **Сертификаты Минцифры.** API MAX и GigaChat используют сертификаты НУЦ Минцифры.
   Они уже лежат в `certs/` (см. [certs/README.md](certs/README.md)).
   Проверка TLS нигде не отключается.

## Локальный запуск

Нужен Python 3.11+. Команды для Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env      # и заполните .env
```

Linux/macOS: `source .venv/bin/activate`, `pip install -r requirements.txt`,
`cp .env.example .env`.

Переменные в `.env` (описаны в [.env.example](.env.example)):

| Переменная | Что это |
|---|---|
| `MAX_BOT_TOKEN` | токен бота MAX |
| `MAX_CHAT_ID` | ID беседы — отрицательное число |
| `GIGACHAT_CREDENTIALS` | ключ авторизации GigaChat |
| `GIGACHAT_SCOPE` | `GIGACHAT_API_PERS` для физлиц |
| `GIGACHAT_MODELS` | модели по порядку, через запятую (необязательно) |
| `GIGACHAT_BASE_URL` | адрес API, если `api.giga.chat` недоступен (необязательно) |

Проверка по шагам:

```powershell
.\.venv\Scripts\python.exe -m scripts.check_bot       # токен MAX
.\.venv\Scripts\python.exe -m scripts.get_chat_id     # ID беседы (добавьте бота в беседу, пока скрипт ждёт)
.\.venv\Scripts\python.exe -m scripts.send_test       # тестовое сообщение
.\.venv\Scripts\python.exe -m scripts.check_gigachat  # доступ к GigaChat и список моделей
.\.venv\Scripts\python.exe -m scripts.fetch_news      # что собрано из RSS
.\.venv\Scripts\python.exe -m scripts.select_news     # что выбрал GigaChat
```

Выпуск:

```powershell
.\.venv\Scripts\python.exe -m newsbot.main --dry-run  # только напечатать пост
.\.venv\Scripts\python.exe -m newsbot.main            # отправить в беседу
```

### Если включён VPN

MAX и GigaChat обрывают соединения через VPN (ошибки
`UNEXPECTED_EOF_WHILE_READING` или таймаут). Выключите VPN на время запуска
или добавьте в его исключения домены `max.ru`, `sberbank.ru`, `giga.chat`.
Если VPN работает как системный прокси, хватит строки `NO_PROXY` в `.env`.

## Запуск на GitHub Actions

1. Сделайте форк или загрузите код в свой репозиторий.
2. **Settings → Secrets and variables → Actions → New repository secret** —
   добавьте три секрета:

   | Секрет | Значение |
   |---|---|
   | `MAX_BOT_TOKEN` | токен бота MAX |
   | `MAX_CHAT_ID` | ID беседы, например `-12345678` |
   | `GIGACHAT_CREDENTIALS` | ключ авторизации GigaChat |

3. **Проверка вручную:** Actions → «Дайджест новостей ИИ» → Run workflow.
   Галочка «dry-run» (включена по умолчанию) — пост только печатается в логе.
   Снимите её, чтобы отправить выпуск в беседу.
4. Дальше бот работает сам: **каждый понедельник в 10:17 по Москве**
   (`17 7 * * 1` в UTC). GitHub не гарантирует запуск по расписанию: возможна
   задержка, а при высокой нагрузке запуск может быть пропущен. Поэтому есть
   две резервные попытки — в 12:47 и 15:17 МСК. Шаг «Проверка дублей» смотрит,
   был ли сегодня успешный выпуск (запуски с названием «Выпуск …»), и если был —
   ничего не отправляет. Пробные прогоны называются «Пробный прогон (dry-run)»
   и в проверке не учитываются.

> **Важно:** GitHub отключает расписание в публичных репозиториях, если в них
> 60 дней не было коммитов, и заранее присылает письмо. Чтобы включить снова —
> Actions → «Дайджест новостей ИИ» → Enable workflow.

Если запуск упал (например, MAX недоступен), он отмечается красным, и GitHub
присылает письмо на почту.

## Как настроить под себя

- **Источники** — список `SOURCES` в [newsbot/rss.py](newsbot/rss.py).
  Для общих лент ставьте `ai_filter=True`: останутся только записи,
  в заголовке которых есть слова про ИИ.
- **Критерии отбора и стиль резюме** — `SYSTEM_PROMPT` в
  [newsbot/selector.py](newsbot/selector.py).
- **Вид поста** — [newsbot/formatter.py](newsbot/formatter.py).
- **Расписание** — `cron` в [.github/workflows/digest.yml](.github/workflows/digest.yml)
  (время в UTC).

## Авторы

- Рустам Гиматдинов
- Руслан Гиматдинов ([@Ruslan-Gim](https://github.com/Ruslan-Gim))

Проект выполнен в рамках дисциплины «Проектирование интеллектуальных систем»
(РОСБИОТЕХ, кафедра АСУБП, 2026).

## Лицензия

[MIT](LICENSE)
