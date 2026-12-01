"""Сравнение «до/после бота» и прогноз прироста участников беседы.

Данные (собирает newsbot/metrics.py и workflow выпуска):
- data/joins.csv    — даты вступления текущих участников (human / bot / this_bot);
- data/releases.csv — даты выпусков дайджеста;
- data/metrics.csv  — ежедневные снимки числа участников.

Модель: вступления людей в беседу — редкие независимые события, поэтому их
число за период описывается распределением Пуассона с интенсивностью λ
(вступлений в день). Считаем три вещи:

1. «До/после» — сравниваем λ до появления бота и после. Проверка значимости —
   точный условный тест для двух пуассоновских интенсивностей: если разницы нет,
   то из всех k вступлений доля «после» распределена по биномиальному закону
   с вероятностью p = t_после / (t_до + t_после).
2. Эффект выпусков — λ в дни сразу после выпуска (день выпуска и ещё 2 дня)
   против остальных дней с момента появления бота. Тот же тест.
3. Прогноз на 4 недели — ожидаемое число вступлений с учётом еженедельных
   выпусков и интервал 80 % по квантилям Пуассона.

Ограничения (их надо называть в выводах): MAX отдаёт только текущих участников
(кто вышел — не учтён); на малой беседе и коротком периоде выводы неустойчивы.

Запуск из корня проекта:  python -m newsbot.audience
"""

from __future__ import annotations

import csv
import math
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REPORT_FILE = DATA_DIR / "audience_report.md"
BEFORE_DAYS = 28        # сколько дней до появления бота брать для сравнения
RELEASE_WINDOW = 3      # день выпуска + 2 следующих дня считаем «после выпуска»
FORECAST_WEEKS = 4
PSEUDO = 0.5            # сглаживание: +0,5 вступления, чтобы λ не была ровно 0
PRIOR_DAYS = 7          # вес общей интенсивности беседы при оценке λ по коротким периодам


# ---------- статистика на стандартной библиотеке ----------

def binom_two_sided_p(k: int, n: int, p: float) -> float:
    """Двусторонний p-value биномиального теста: сумма вероятностей исходов,
    которые не вероятнее наблюдаемого k (как в scipy.stats.binomtest)."""
    if n == 0:
        return 1.0
    probs = [math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(n + 1)]
    observed = probs[k]
    return min(1.0, sum(q for q in probs if q <= observed * (1 + 1e-9)))


def poisson_quantile(lam: float, q: float) -> int:
    """Наименьшее x, при котором P(X <= x) >= q для X ~ Пуассон(lam)."""
    x, term = 0, math.exp(-lam)
    cdf = term
    while cdf < q:
        x += 1
        term *= lam / x
        cdf += term
    return x


@dataclass
class RateCompare:
    """Сравнение двух интенсивностей: k событий за t дней в каждом периоде."""
    k1: int
    t1: int
    k2: int
    t2: int

    @property
    def rate1(self) -> float:
        return self.k1 / self.t1 if self.t1 else 0.0

    @property
    def rate2(self) -> float:
        return self.k2 / self.t2 if self.t2 else 0.0

    @property
    def ratio(self) -> float:
        """Во сколько раз λ2 больше λ1 (со сглаживанием, чтобы не делить на 0)."""
        return ((self.k2 + PSEUDO) / max(self.t2, 1)) / ((self.k1 + PSEUDO) / max(self.t1, 1))

    @property
    def p_value(self) -> float:
        if self.t1 <= 0 or self.t2 <= 0:
            return 1.0          # один из периодов пустой — сравнивать нечего
        n = self.k1 + self.k2
        return binom_two_sided_p(self.k2, n, self.t2 / (self.t1 + self.t2))


# ---------- загрузка данных ----------

def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def to_date(s: str) -> date:
    return date.fromisoformat(s[:10])


# ---------- анализ ----------

def analyze(joins: list[dict], releases: list[dict], metrics: list[dict], today: date) -> dict:
    """Все расчёты. Возвращает словарь с результатами для отчёта."""
    res: dict = {"today": today, "notes": []}
    bot_dates = [to_date(j["join_date_utc"]) for j in joins if j["kind"] == "this_bot"]
    if not bot_dates:   # старый формат joins.csv без this_bot — берём первого бота
        bot_dates = [to_date(j["join_date_utc"]) for j in joins if j["kind"] == "bot"]
    if not bot_dates:
        res["notes"].append("Нет даты появления бота — сравнение невозможно.")
        return res
    bot_day = min(bot_dates)
    humans = sorted(to_date(j["join_date_utc"]) for j in joins if j["kind"] == "human")
    res.update(bot_day=bot_day, humans_total=len(humans))

    # День создания беседы: все, кто вступил в первый день, — «основатели», не прирост
    created = humans[0] if humans else bot_day
    growth = [d for d in humans if d > created]
    res["founders"] = len(humans) - len(growth)

    # --- 1. До / после ---
    start = max(created + timedelta(days=1), bot_day - timedelta(days=BEFORE_DAYS))
    t_before = (bot_day - start).days
    t_after = (today - bot_day).days + 1
    k_before = sum(start <= d < bot_day for d in growth)
    k_after = sum(d >= bot_day for d in growth)
    res["before_after"] = RateCompare(k_before, max(t_before, 0), k_after, t_after)
    if t_before <= 0:
        res["notes"].append("Бот появился в день создания беседы — периода «до» нет.")

    # --- 2. Эффект выпусков ---
    rel_days = sorted({to_date(r["date_utc"]) for r in releases})
    near = {r + timedelta(days=i) for r in rel_days for i in range(RELEASE_WINDOW)}
    days = [bot_day + timedelta(days=i) for i in range(t_after)]
    t_rel = sum(d in near for d in days)
    k_rel = sum(d in near and d >= bot_day for d in growth)
    res["releases"] = len(rel_days)
    res["release_effect"] = RateCompare(k_after - k_rel, t_after - t_rel, k_rel, t_rel)

    # --- 3. Прогноз на FORECAST_WEEKS недель ---
    # Оценки λ по коротким периодам шумные, поэтому «сжимаем» их к общей
    # интенсивности беседы (эмпирический Байес): λ = (k + m·λ_общ) / (t + m),
    # где m = PRIOR_DAYS — вес общей оценки в «днях». Мало данных — ближе к λ_общ.
    t_all = max(t_before, 0) + t_after
    lam_pool = (k_before + k_after + PSEUDO) / max(t_all, 1)
    eff = res["release_effect"]
    lam_other = (eff.k1 + PRIOR_DAYS * lam_pool) / (eff.t1 + PRIOR_DAYS)
    lam_rel = (eff.k2 + PRIOR_DAYS * lam_pool) / (eff.t2 + PRIOR_DAYS)
    lam_total = FORECAST_WEEKS * (RELEASE_WINDOW * lam_rel + (7 - RELEASE_WINDOW) * lam_other)
    lam_no_bot = FORECAST_WEEKS * 7 * lam_other
    res["forecast"] = {
        "expected": lam_total,
        "low": poisson_quantile(lam_total, 0.10),
        "high": poisson_quantile(lam_total, 0.90),
        "without_releases": lam_no_bot,
    }

    # --- Тренд по ежедневным снимкам (если накопилось хотя бы 7) ---
    pts = [(to_date(m["date_utc"]), int(m["humans"])) for m in metrics if m.get("humans")]
    if len(pts) >= 7:
        xs = [(d - pts[0][0]).days for d, _ in pts]
        ys = [y for _, y in pts]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 for x in xs)
        res["trend_per_week"] = 7 * sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var if var else 0.0
    res["snapshots"] = len(pts)

    total_events = res["before_after"].k1 + res["before_after"].k2
    if total_events < 10:
        res["notes"].append(f"Вступлений для сравнения: {total_events} — выводы статистически "
                            "ненадёжны, это демонстрация метода. Нужно хотя бы 10–20.")
    return res


def verdict(p: float) -> str:
    return "различие статистически значимо (p < 0,05)" if p < 0.05 else "различие НЕ значимо (может быть случайным)"


def render(res: dict) -> str:
    """Отчёт в markdown (читается прямо на GitHub)."""
    L = [f"# Аудитория беседы: «до/после бота» и прогноз", "",
         f"Отчёт на {res['today']:%d.%m.%Y}. Данные: data/joins.csv, data/releases.csv, data/metrics.csv.", ""]
    if "bot_day" not in res:
        return "\n".join(L + res["notes"])
    ba, re_ = res["before_after"], res["release_effect"]
    fc = res["forecast"]
    L += [f"- Бот в беседе с **{res['bot_day']:%d.%m.%Y}**; людей сейчас: **{res['humans_total']}** "
          f"(из них в день создания беседы: {res['founders']}); выпусков: **{res['releases']}**; "
          f"ежедневных снимков: {res['snapshots']}.", "",
          "## 1. До и после появления бота", "",
          "| Период | Дней | Вступлений | В день |", "|---|---|---|---|",
          f"| До бота | {ba.t1} | {ba.k1} | {ba.rate1:.3f} |",
          f"| После бота | {ba.t2} | {ba.k2} | {ba.rate2:.3f} |", "",
          f"Отношение интенсивностей (после / до): **{ba.ratio:.2f}**, p = {ba.p_value:.3f} — {verdict(ba.p_value)}.", "",
          "## 2. Эффект выпусков", "",
          "| Дни | Дней | Вступлений | В день |", "|---|---|---|---|",
          f"| 3 дня после выпуска | {re_.t2} | {re_.k2} | {re_.rate2:.3f} |",
          f"| Остальные дни (после бота) | {re_.t1} | {re_.k1} | {re_.rate1:.3f} |", "",
          f"Отношение: **{re_.ratio:.2f}**, p = {re_.p_value:.3f} — {verdict(re_.p_value)}.", "",
          f"## 3. Прогноз на {FORECAST_WEEKS} недели", "",
          f"- С еженедельными выпусками: **≈ {fc['expected']:.1f}** новых участников "
          f"(80 % интервал: {fc['low']}–{fc['high']}).",
          f"- Если бы выпуски не влияли: ≈ {fc['without_releases']:.1f}."]
    if "trend_per_week" in res:
        L.append(f"- Тренд по ежедневным снимкам: {res['trend_per_week']:+.2f} человека в неделю.")
    L += ["", "## Ограничения", "",
          "- MAX отдаёт только текущих участников: кто вступил и вышел, не учтён.",
          "- Модель Пуассона предполагает независимые вступления с постоянной интенсивностью.",
          "- Сравнение «до/после» не исключает других причин роста (приглашения, сезон)."]
    L += [f"- {n}" for n in res["notes"]]
    return "\n".join(L) + "\n"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    res = analyze(read_csv(DATA_DIR / "joins.csv"), read_csv(DATA_DIR / "releases.csv"),
                  read_csv(DATA_DIR / "metrics.csv"), datetime.now(timezone.utc).date())
    text = render(res)
    DATA_DIR.mkdir(exist_ok=True)
    REPORT_FILE.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
