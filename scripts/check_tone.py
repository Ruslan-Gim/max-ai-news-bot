"""Шаг: калибровка фильтра негатива (newsbot/tone.py).

Запуск из корня проекта:  python -m scripts.check_tone

1. Проверяет, доступны ли эмбеддинги GigaChat (в Freemium обычно нет — 402).
2. Для каждого доступного способа векторов («api», «ngram») печатает близость
   к образцам негатива у проверочных негативных и нейтральных слов. Хороший
   порог — между самым слабым негативным и самым сильным нейтральным словом.
3. Настоящие заголовки за неделю: топ «негативных» слов — видно ложные срабатывания.
"""

import sys

from gigachat import GigaChat

from newsbot.config import GIGACHAT_BASE_URL, GIGACHAT_CREDENTIALS, GIGACHAT_MODELS, GIGACHAT_SCOPE
from newsbot.max_client import build_ssl_context
from newsbot.rss import collect_news
from newsbot.selector import Pick
from newsbot.tone import Vectorizer, neutralize_picks, words_of

# Слов-образцов здесь нет специально: проверяем, ловит ли фильтр НОВЫЕ слова
NEGATIVE_TEST = ["выбесило", "бесячий", "взбесило", "задолбало", "отстойный", "кринжовый",
                 "мерзость", "ненависть", "раздражающий", "идиотский", "бредовый", "тупость"]
NEUTRAL_TEST = ["модель", "нейросеть", "обучение", "выпустил", "агенты", "провалили",
                "уязвимость", "сбой", "данные", "архитектура", "параметров", "обходит",
                "правительство", "регулирование", "увольнений", "беспилотник", "бесплатно",
                "достигла", "тестирование"]


def calibrate(vec: Vectorizer, title_words: list[str]) -> None:
    print(f"=== способ «{vec.method}»{' / ' + vec.model if vec.model else ''}, текущий порог {vec.threshold}")
    for label, words in (("негативные (должны быть ВЫШЕ порога)", NEGATIVE_TEST),
                         ("нейтральные (должны быть НИЖЕ порога)", NEUTRAL_TEST)):
        print(" ", label)
        scores = sorted(((w, vec.score(v)) for w, v in zip(words, vec.embed(words))),
                        key=lambda x: -x[1])
        print("   ", ", ".join(f"{w} {s:.2f}" for w, s in scores))
    scored = []
    for i in range(0, len(title_words), 100):      # порциями по 100 слов
        chunk = title_words[i:i + 100]
        scored += [(w, vec.score(v)) for w, v in zip(chunk, vec.embed(chunk))]
    scored.sort(key=lambda x: -x[1])
    print(f"  настоящие заголовки: топ-15 из {len(title_words)} слов")
    print("   ", ", ".join(f"{w} {s:.2f}{'*' if s >= vec.threshold else ''}" for w, s in scored[:15]))
    print("    (* — сейчас считается негативом)\n")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    items, _ = collect_news(days=7)
    title_words = sorted({w.lower() for it in items for w in words_of(it.title)})

    if GIGACHAT_CREDENTIALS:
        with GigaChat(credentials=GIGACHAT_CREDENTIALS, scope=GIGACHAT_SCOPE,
                      base_url=GIGACHAT_BASE_URL, ssl_context=build_ssl_context(), timeout=60) as giga:
            log: list[str] = []
            vec = Vectorizer(giga, log)
            for line in log:
                print("•", line)
            print()
            if vec.method == "api":
                calibrate(vec, title_words)
    calibrate(Vectorizer(None), title_words)   # векторы из триграмм — всегда

    # Полный фильтр на настоящих заголовках с кандидатами: векторы + подтверждение GigaChat
    vec = Vectorizer(None)
    flagged = [it for it in items if vec.negative_words(it.title)][:5]
    if GIGACHAT_CREDENTIALS and flagged:
        print("=== фильтр целиком (векторы → подтверждение моделью → новый заголовок)")
        picks = [Pick(it, "") for it in flagged]
        for line in neutralize_picks(picks, GIGACHAT_CREDENTIALS, GIGACHAT_SCOPE, GIGACHAT_MODELS,
                                     base_url=GIGACHAT_BASE_URL, ssl_context=build_ssl_context()):
            print("•", line)


if __name__ == "__main__":
    main()
