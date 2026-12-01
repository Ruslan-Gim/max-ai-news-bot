"""Фильтр негативной эмоциональной окраски в заголовках (на векторах).

Как работает:
1. Заголовок делится на слова.
2. Каждое слово и набор слов-образцов негатива (NEGATIVE_SEEDS) превращаются
   в векторы. Слово считается негативным, если косинусная близость его вектора
   к ближайшему образцу не меньше порога.
3. Если в заголовке нашлись такие слова, GigaChat переписывает его нейтрально.
   Если переписать не удалось — найденные слова просто удаляются из заголовка.

Два способа получить векторы (выбирается автоматически):
- «api» — эмбеддинги GigaChat (нейросетевые: ловят и формы слов, и синонимы).
  В тарифе Freemium они платные (ответ 402), поэтому используются, только если
  станут доступны;
- «ngram» — собственные векторы без сети и без библиотек: слово раскладывается
  на буквенные триграммы («^вы», «выб», «ыбе», …), вектор — сколько раз
  встретилась каждая триграмма. Близкими получаются формы одного слова
  («выбесили» ≈ «выбесило» ≈ «выбесит»), синонимы — хуже.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter

from gigachat import GigaChat

from newsbot.selector import Pick

# Образцы негативной ЭМОЦИОНАЛЬНОЙ окраски: раздражение, грубость, оскорбления,
# сленг. Нейтральные «плохие факты» (провал, сбой, уязвимость) сюда не входят —
# это не эмоция, а содержание новости.
# Двусмысленные слова («противно» ≈ «против», «достали» ≈ «стали», «жесть» ≈ «есть»)
# убраны: по буквам они похожи на обычные слова и давали ложные срабатывания.
NEGATIVE_SEEDS = [
    "выбесили", "бесит", "бесят", "взбесил", "раздражает", "задолбали",
    "ненавижу", "отвратительно", "мерзкий", "бред", "отстой", "фигня", "хрень",
    "тупой", "идиоты", "дебилы", "позорище", "кошмарно", "ужасно", "жуть",
    "треш", "психанул", "взбеленился", "раздражение",
    "злость", "ярость", "бешенство", "тошнит", "наглость", "кринж",
]

# Модели эмбеддингов GigaChat: пробуем по очереди, пока какая-то не ответит
EMBED_MODELS = ["Embeddings", "Embeddings-2", "EmbeddingsGigaR", "GigaEmbeddings-3B-2025-09"]
# Пороги косинусной близости для каждого способа; подбираются scripts/check_tone.py
THRESHOLDS = {"api": 0.80, "ngram": 0.50}
# Без подтверждения моделью удаляем только слова с такой близостью и выше
SURE_SCORE = 0.70
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё0-9\-]{2,}")  # слова от 3 знаков, «GPT-5» целиком


def words_of(title: str) -> list[str]:
    """Слова заголовка (без чисел, знаков и коротких слов вроде «и», «на»)."""
    return WORD_RE.findall(title)


# ---------- векторы и близость ----------

def ngram_vector(word: str, n: int = 3) -> Counter:
    """Вектор слова из буквенных n-грамм. ^ и $ отмечают начало и конец слова."""
    w = "^" + word.lower().replace("ё", "е") + "$"
    return Counter(w[i:i + n] for i in range(len(w) - n + 1))


def cosine(a, b) -> float:
    """Косинусная близость векторов: 1 — одинаковое направление, 0 — не связаны.

    Работает и для плотных векторов (списки чисел от API), и для разреженных
    (словари «триграмма → количество»).
    """
    if isinstance(a, dict):
        dot = sum(v * b.get(k, 0) for k, v in a.items())
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
    else:
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class Vectorizer:
    """Превращает слова в векторы выбранным способом («api» или «ngram»)."""

    def __init__(self, giga: GigaChat | None = None, log: list[str] | None = None):
        self.giga = giga
        self.model = None
        self.method = "ngram"
        if giga is not None:
            for model in EMBED_MODELS:
                try:
                    giga.embeddings(["проверка"], model=model)
                    self.model, self.method = model, "api"
                    break
                except Exception as exc:
                    if log is not None:
                        log.append(f"эмбеддинги {model} недоступны ({str(exc)[:40]})")
        self.threshold = THRESHOLDS[self.method]
        self.seeds = self.embed(NEGATIVE_SEEDS)

    def embed(self, texts: list[str]) -> list:
        if self.method == "api":
            resp = self.giga.embeddings(texts, model=self.model)
            return [item.embedding for item in sorted(resp.data, key=lambda e: e.index)]
        return [ngram_vector(t) for t in texts]

    def score(self, vec) -> float:
        """Близость к ближайшему образцу негатива."""
        return max(cosine(vec, s) for s in self.seeds)

    def negative_words(self, title: str) -> list[tuple[str, float]]:
        """Негативные слова заголовка: [(слово, близость)]."""
        words = list(dict.fromkeys(w.lower() for w in words_of(title)))  # без повторов
        if not words:
            return []
        scored = [(w, round(self.score(v), 3)) for w, v in zip(words, self.embed(words))]
        return [(w, s) for w, s in scored if s >= self.threshold]


# ---------- переписывание заголовка ----------

REWRITE_PROMPT = """\
Фильтр нашёл в заголовке новости слова-кандидаты с негативной эмоциональной
окраской: {words}. Фильтр работает по буквам и может ошибаться.

1. Определи, какие из этих слов действительно несут негативную ЭМОЦИЮ
   (раздражение, грубость, оскорбление, сленг). Слова, которые просто
   сообщают о плохом факте (провал, сбой, увольнения), негативом не считай.
2. Если такие слова есть — перепиши заголовок нейтрально и деловито, без них.
   Сохрани смысл, факты, названия и числа, ничего не добавляй.

Ответь ТОЛЬКО JSON: {{"negative": ["слово", ...], "title": "новый заголовок"}}.
Если негативных слов нет: {{"negative": [], "title": ""}}.

Заголовок: {title}"""


def remove_words(title: str, words: list[str]) -> str:
    """Удалить найденные слова из заголовка и привести пробелы и знаки в порядок."""
    for w in words:
        title = re.sub(rf"\b{re.escape(w)}\b", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s+([,.:;!?])", r"\1", title)   # пробел перед знаком
    title = re.sub(r"\s{2,}", " ", title).strip(" ,:;—-")
    return title[:1].upper() + title[1:] if title else title


def rewrite_title(giga: GigaChat, models: list[str], title: str,
                  words: list[str]) -> tuple[str, list[str]]:
    """Подтверждение негатива и нейтральный заголовок от GigaChat (модели по очереди).

    Возвращает (заголовок, подтверждённые слова). Если модель сказала, что негатива
    нет, — (исходный заголовок, []). Если ни одна модель не дала годный ответ —
    кандидаты от векторов просто удаляются из заголовка.
    """
    prompt = REWRITE_PROMPT.format(words=", ".join(words), title=title)
    for model in models:
        try:
            resp = giga.chat({"model": model, "temperature": 0.1,
                              "messages": [{"role": "user", "content": prompt}]})
            text = resp.choices[0].message.content
            data = json.loads(re.search(r"\{.*\}", text, re.DOTALL).group(0))
            confirmed = [w.lower() for w in data.get("negative", []) if isinstance(w, str)]
            if not confirmed:
                return title, []                      # модель: негатива нет
            new = str(data.get("title", "")).strip().strip("«»\"' ")
            # Проверяем ответ: не пустой, не слишком длинный, без подтверждённых слов
            if new and len(new) <= 200 and not any(w in new.lower() for w in confirmed):
                return new, confirmed
        except Exception:
            continue
    return remove_words(title, words), words


def neutralize_picks(picks: list[Pick], credentials: str, scope: str, models: list[str],
                     base_url: str | None = None, ssl_context=None) -> list[str]:
    """Проверить заголовки выбранных новостей и переписать негативные.

    Меняет pick.title у новостей с негативом. Возвращает журнал для печати.
    Никогда не падает: при любой проблеме заголовки остаются как есть.
    """
    log: list[str] = []
    giga = None
    if credentials:
        try:
            giga = GigaChat(credentials=credentials, scope=scope, base_url=base_url,
                            ssl_context=ssl_context, timeout=60)
        except Exception as exc:
            log.append(f"клиент GigaChat: {exc.__class__.__name__}")
    vec = Vectorizer(giga, log)
    log.append(f"векторы: {vec.method}{' / ' + vec.model if vec.model else ''}, порог {vec.threshold}")
    for pick in picks:
        title = pick.item.title
        try:
            found = vec.negative_words(title)
        except Exception as exc:
            log.append(f"ошибка проверки «{title[:40]}…»: {exc.__class__.__name__}")
            continue
        if not found:
            continue
        words = [w for w, _ in found]
        if giga:
            new, confirmed = rewrite_title(giga, models, title, words)
        else:
            # Без модели подтвердить некому: удаляем только очень похожие слова
            confirmed = [w for w, s in found if s >= SURE_SCORE]
            new = remove_words(title, confirmed)
        if not confirmed:
            log.append(f"кандидаты {found} в «{title}» — модель: не негатив, без изменений")
            continue
        pick.title = new
        log.append(f"негатив {confirmed} (векторы: {found}): «{title}» → «{new}»")
    if giga:
        giga.close()
    return log
