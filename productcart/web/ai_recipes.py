"""Нові рецепти від ШІ (обрав власник): раз на день Claude складає кілька ОРИГІНАЛЬНИХ рецептів лише з продуктів нашого
довідника (з ухилом у те, чого в базі мало, і в продукти, що зараз в акції). Чужі сайти не збираємо.

Код перевіряє все, що можна перевірити: продукти — лише з довідника, кількості й час — у розумних межах, кроки є,
назва не повторює наявну, «за смаком» — лише спеції й зелень (щоб не обійти обмеження в харчуванні), білок і калорії
рахує код. Рецепт потрапляє в чергу.

Автоматична перевірка (auto_review, обрав власник — щоб не схвалювати вручну), три шари:
1. Код: та сама перевірка, що й для каталогу (recipe_audit) — будь-яке зауваження = не публікуємо.
2. ШІ-редактор (інша роль, окремий запит): відповідає «так/ні» на шість питань — безпечно, кроки відповідають продуктам,
   реалістичні час і кількості, смачне поєднання, правдиві позначки, зрозуміла мова — і пише, що не так.
   Рішення приймає код: усі шість «так» → рецепт на сайті; хоч одне «ні» → відхилено з причинами (адмін може повернути).
3. Після публікації: ≥ 3 оцінки й середня < 3 ★ → рецепт ховаємо сам (retire_poor).
Вимкнути автоматику — AI_RECIPES_AUTO=0 (тоді лише ручне схвалення в /admin/recipes, як раніше).
Схвалені рецепти додаються до menu.RECIPES у кожному екземплярі сайту (load_approved), сховані — прибираються."""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import replace

from .. import menu
from . import logs

log = logging.getLogger("productcart.ai_recipes")

PREFIX = "ai-"
MEALS = ("dinner", "breakfast", "salad")
LIKES = ("класика", "швидко", "дітям", "вегетаріанське", "веганське")
EMOJI = ["🍲", "🥘", "🍝", "🍛", "🥗", "🍗", "🐟", "🥩", "🥞", "🍳", "🥔", "🫕", "🥣", "🌯", "🥙", "🍜", "🧆", "🥪", "🍤", "🫑"]
# «за смаком» — лише спеції, зелень, вода: продукти з тегами (м'ясо, молочне, глютен) мусять бути з довідника
SEASONING = ("сіль", "перець", "паприк", "кмин", "зір", "орегано", "базилік", "кріп", "петрушк", "кінз", "коріандр",
             "лавров", "куркум", "кориц", "ваніл", "мускат", "імбир", "чилі", "розмарин", "чебрец", "тимьян", "майоран",
             "гвоздик", "вод", "лимонн", "цедр", "м'ят", "мʼят", "зелен", "цибуля зелен", "сумах", "карі", "хмелі")
ALLOWED_UNITS = {"g": (5, 2500), "ml": (5, 3000), "pcs": (0.5, 24)}


def schema() -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["recipes"], "properties": {"recipes": {
        "type": "array", "items": {"type": "object", "additionalProperties": False,
            "required": ["title", "meal", "minutes", "emoji", "likes", "ingredients", "extras", "steps", "photo_query"],
            "properties": {
                "title": {"type": "string"}, "meal": {"type": "string", "enum": list(MEALS)},
                "minutes": {"type": "integer"}, "emoji": {"type": "string"},
                "likes": {"type": "array", "items": {"type": "string", "enum": list(LIKES)}},
                "ingredients": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                "required": ["key", "qty"], "properties": {"key": {"type": "string"}, "qty": {"type": "number"}}}},
                "extras": {"type": "array", "items": {"type": "string"}},
                "steps": {"type": "array", "items": {"type": "string"}},
                "photo_query": {"type": "string"}}}}}}


def _norm(t: str) -> str:
    return re.sub(r"[^\wа-яіїєґ]+", " ", (t or "").lower()).strip()


def gaps() -> dict:
    """Скільки страв кожного типу є — ШІ просимо більше того, чого мало."""
    c = {m: 0 for m in MEALS}
    for r in menu.RECIPES:
        for m in r.meals:
            if m in c:
                c[m] += 1
    return c


def prompt(n: int, deal_keys: list[str]) -> tuple[str, str]:
    have = gaps()
    want = sorted(MEALS, key=lambda m: have[m])
    catalog = "\n".join(f"{k}: {v[0]} ({ {'g': 'г', 'ml': 'мл', 'pcs': 'шт'}.get(v[1], v[1]) })"
                        for k, v in sorted(menu.INGREDIENTS.items()))
    titles = "; ".join(sorted(r.title for r in menu.RECIPES))
    system = (
        "Ти — шеф-кухар, який складає прості домашні рецепти для українських родин. Пиши українською, коротко й зрозуміло.\n"
        "Правила:\n"
        "• Лише ОРИГІНАЛЬНІ рецепти (не копіюй тексти з сайтів і книжок).\n"
        "• Інгредієнти — ТІЛЬКИ ключі з довідника нижче; кількість на 4 порції в одиницях довідника (г, мл, шт).\n"
        "• extras — лише спеції, сіль, перець, зелень, вода, лимонний сік (без м'яса, молочного, борошна, алкоголю).\n"
        "• 3–8 кроків, кожен — одна дія з часом і вогнем, без води в тексті.\n"
        "• Кожен продукт зі списку згадай у кроках його назвою з довідника; у кроках — жодних продуктів поза списком.\n"
        "• Реалістичний час (хвилини, разом із підготовкою).\n"
        "• Без небезпечних поєднань і сирого м'яса/яєць без термообробки.\n"
        "• Назва не має повторювати наявні страви.\n"
        "• photo_query — 3–5 англійських слів для пошуку апетитного фото саме цієї страви.\n\n"
        f"Довідник (ключ: назва (одиниця)):\n{catalog}\n\nУже є страви: {titles}")
    deals = (f"\nЗараз в акції — бажано використати: {', '.join(deal_keys[:15])}." if deal_keys else "")
    user = (f"Склади {n} нових рецептів. Типи за пріоритетом (чого в нас менше): {', '.join(want)} "
            f"(dinner — обід/вечеря, breakfast — сніданок, salad — салат).{deals}")
    return system, user


def validate(raw: dict, taken: set[str]) -> tuple[dict | None, str]:
    """Чернетка від ШІ → наш запис рецепта або (None, причина). Числа й межі — тут, у коді."""
    title = re.sub(r"\s+", " ", str(raw.get("title") or "")).strip()[:70]
    if len(title) < 4:
        return None, "немає назви"
    if _norm(title) in taken:
        return None, "така страва вже є"
    meal = raw.get("meal") if raw.get("meal") in MEALS else None
    if not meal:
        return None, "невідомий тип страви"
    ings = {}
    for it in raw.get("ingredients") or []:
        k, q = str(it.get("key") or ""), float(it.get("qty") or 0)
        if k not in menu.INGREDIENTS:
            return None, f"продукт поза довідником: {k}"
        lo, hi = ALLOWED_UNITS.get(menu.INGREDIENTS[k][1], (1, 3000))
        if not (lo <= q <= hi):
            return None, f"дивна кількість: {k} {q}"
        ings[k] = round(q, 1)
    if len(ings) < 2:
        return None, "замало продуктів"
    extras = [str(x).strip()[:40] for x in (raw.get("extras") or []) if str(x).strip()][:8]
    bad = [x for x in extras if not any(s in x.lower() for s in SEASONING)]
    if bad:
        return None, f"«за смаком» не спеція: {bad[0]}"
    steps = [re.sub(r"\s+", " ", str(s)).strip()[:300] for s in (raw.get("steps") or []) if str(s).strip()]
    if not (3 <= len(steps) <= 10):
        return None, "кроків має бути 3–10"
    minutes = int(raw.get("minutes") or 0)
    if not (5 <= minutes <= 240):
        return None, "дивний час"
    slug = re.sub(r"[^a-z0-9]+", "-", str(raw.get("photo_query") or "").lower()).strip("-")[:40] or "dish"
    rid = f"{PREFIX}{slug}-{int(time.time()) % 100000}"
    rec = {"id": rid, "title": title, "meal": meal, "minutes": minutes,
           "emoji": raw.get("emoji") if raw.get("emoji") in EMOJI else ("🥗" if meal == "salad" else "🍳" if meal == "breakfast" else "🍲"),
           "likes": [x for x in raw.get("likes") or [] if x in LIKES and not (x == "швидко" and minutes > 30)], "ing": ings, "extras": extras, "steps": steps,
           "photo_query": re.sub(r"[^a-zA-Z ]+", " ", str(raw.get("photo_query") or "")).strip()[:60]}
    r = to_recipe(rec)
    kc = menu.kcal_per_portion(r)
    if kc and not (120 <= kc <= 1600):
        return None, f"дивна калорійність: {kc}"
    return rec, ""


def to_recipe(d: dict) -> menu.Recipe:
    protein = next((p for k, p in menu._PROTEIN if k in d["ing"]), "овочі")
    return menu.Recipe(d["id"], d["title"], int(d["minutes"]), frozenset(d.get("likes") or ()), protein, d["emoji"],
                       dict(d["ing"]), tuple(d["steps"]), tuple(d.get("extras") or ()), False, frozenset({d["meal"]}))


def generate(n: int = 3, deal_keys: list[str] | None = None, oidc_token: str | None = None) -> tuple[list[dict], list[str]]:
    """Просить у ШІ n рецептів; повертає (пройшли перевірку, причини відсіву)."""
    from . import fridge
    import os
    client, models = fridge.make_client(oidc_token)
    # прямий ключ Anthropic: швидша модель, щоб устигнути за ліміт функції (60 с); через AI Gateway — перша доступна
    model = os.environ.get("RECIPE_MODEL", "claude-sonnet-5-5") if os.environ.get("ANTHROPIC_API_KEY") else models[0]
    system, user = prompt(n, deal_keys or [])
    out = {"format": {"type": "json_schema", "schema": schema()}}
    if not any(x in model for x in fridge.NO_EFFORT):
        out["effort"] = "low"
    resp = client.messages.create(model=model, max_tokens=5000, output_config=out, system=system,
                                  messages=[{"role": "user", "content": user}])
    if resp.stop_reason == "refusal":
        return [], ["ШІ відмовився"]
    data = json.loads(next((b.text for b in resp.content if b.type == "text"), "{}") or "{}")
    taken = {_norm(r.title) for r in menu.RECIPES}
    ok, why = [], []
    for raw in data.get("recipes") or []:
        rec, reason = validate(raw, taken)
        if rec:
            ok.append(rec)
            taken.add(_norm(rec["title"]))
        else:
            why.append(f"{str(raw.get('title') or '?')[:40]}: {reason}")
    logs.event(log, "ai_recipes.generated", asked=n, ok=len(ok), rejected=len(why), model=model,
               in_tokens=getattr(resp.usage, "input_tokens", None), out_tokens=getattr(resp.usage, "output_tokens", None))
    return ok, why


# ---------- автоматична перевірка ----------
CHECKS = {   # питання ШІ-редактору: ключ → що означає «так»
    "safe": "безпечно: м'ясо, птиця, риба, яйця проходять достатню термообробку (вогонь і час названо), немає небезпечних поєднань",
    "coherent": "кроки використовують усі продукти списку, не згадують продуктів поза списком, порядок дій логічний і повний",
    "realistic": "загальний час, час кожного кроку, вогонь і кількості на 4 порції реалістичні для домашньої кухні",
    "tasty": "поєднання продуктів і смаків звичне або доречне — таку страву захочеться приготувати ще раз",
    "labels": "тип страви, позначки (швидко, дітям, вегетаріанське тощо) і назва правдиві й відповідають рецепту",
    "language": "грамотна, коротка й зрозуміла українська без канцеляриту, кальок і вигаданих слів",
}
CHECK_NAMES = {"safe": "безпека", "coherent": "кроки ↔ продукти", "realistic": "час і кількості", "tasty": "смак",
               "labels": "позначки й назва", "language": "мова", "code": "перевірка кодом"}
POOR = (3, 3.0)   # після публікації: стільки оцінок і середня нижче — ховаємо


def auto_enabled() -> bool:
    import os
    return os.environ.get("AI_RECIPES_AUTO", "1") != "0"


def code_problems(d: dict) -> list[str]:
    """Ті самі правила, що й для каталогу (tools/recipe_audit.py): помилки й попередження — усе привід не публікувати."""
    from .recipe_audit import audit
    errors, warns = audit([to_recipe(d)])
    return [m for _, _, m in errors + warns]


def review_schema() -> dict:
    item = {"type": "object", "additionalProperties": False, "required": ["id", *CHECKS, "problems"],
            "properties": {"id": {"type": "string"}, **{k: {"type": "boolean"} for k in CHECKS},
                           "problems": {"type": "array", "items": {"type": "string"}}}}
    return {"type": "object", "additionalProperties": False, "required": ["reviews"],
            "properties": {"reviews": {"type": "array", "items": item}}}


def review_text(d: dict) -> str:
    ings = "; ".join(f"{menu.INGREDIENTS[k][0]} {menu.fmt_qty(q, menu.INGREDIENTS[k][1])}" for k, q in d["ing"].items())
    steps = "\n".join(f"{i}. {x}" for i, x in enumerate(d["steps"], 1))
    return (f"id: {d['id']}\nНазва: {d['title']}\nТип: {d['meal']} · {d['minutes']} хв · позначки: {', '.join(d.get('likes') or []) or '—'}\n"
            f"Продукти на 4 порції: {ings}\nЗа смаком: {', '.join(d.get('extras') or []) or '—'}\nКроки:\n{steps}")


def review(recs: list[dict], oidc_token: str | None = None) -> dict[str, dict]:
    """ШІ-редактор: на кожен рецепт — «так/ні» за CHECKS і список проблем. Рішення з цього приймає код (decide_review)."""
    from . import fridge
    import os
    client, models = fridge.make_client(oidc_token)
    model = (os.environ.get("RECIPE_REVIEW_MODEL") or os.environ.get("RECIPE_MODEL", "claude-sonnet-5-5")) \
        if os.environ.get("ANTHROPIC_API_KEY") else models[0]
    system = ("Ти — суворий редактор кулінарного видання і технолог харчування. Тобі дають рецепти, які склав інший автор. "
              "Не виправляй їх — лише оцінюй. На кожне питання відповідай true лише якщо впевнений; якщо сумніваєшся — false. "
              "У problems коротко українською назви кожну конкретну хибу (порожньо, якщо хиб немає).\nПитання:\n"
              + "\n".join(f"• {k}: {v}" for k, v in CHECKS.items()))
    user = "Оціни рецепти:\n\n" + "\n\n---\n\n".join(review_text(d) for d in recs)
    out = {"format": {"type": "json_schema", "schema": review_schema()}}
    if not any(x in model for x in fridge.NO_EFFORT):
        out["effort"] = "medium"
    resp = client.messages.create(model=model, max_tokens=4000, output_config=out, system=system,
                                  messages=[{"role": "user", "content": user}])
    if resp.stop_reason == "refusal":
        return {}
    data = json.loads(next((b.text for b in resp.content if b.type == "text"), "{}") or "{}")
    logs.event(log, "ai_recipes.reviewed", n=len(recs), model=model,
               in_tokens=getattr(resp.usage, "input_tokens", None), out_tokens=getattr(resp.usage, "output_tokens", None))
    return {str(r.get("id")): r for r in data.get("reviews") or []}


def decide_review(rv: dict | None) -> tuple[bool, list[str]]:
    """Код вирішує за відповіддю редактора: усі CHECKS — true. Немає відповіді — не публікуємо."""
    if not rv:
        return False, ["редактор не відповів"]
    failed = [CHECK_NAMES[k] for k in CHECKS if rv.get(k) is not True]
    probs = [str(x).strip()[:200] for x in rv.get("problems") or [] if str(x).strip()][:6]
    return (not failed), ([f"не пройдено: {', '.join(failed)}"] if failed else []) + probs


REVIEWS = """CREATE TABLE IF NOT EXISTS ai_reviews (
  id TEXT PRIMARY KEY, ok INTEGER NOT NULL, reasons TEXT NOT NULL, source TEXT NOT NULL, at TEXT NOT NULL)"""


def _note(conn, rid: str, ok: bool, reasons: list[str], source: str, now: str) -> None:
    conn.execute("DELETE FROM ai_reviews WHERE id=?", (rid,))
    conn.execute("INSERT INTO ai_reviews (id, ok, reasons, source, at) VALUES (?, ?, ?, ?, ?)",
                 (rid, 1 if ok else 0, json.dumps(reasons, ensure_ascii=False), source, now))


def auto_review(conn, review_fn, now: str, oidc_token: str | None = None) -> dict:
    """Черга → кожен рецепт або на сайт, або відхилено з причинами. Спершу код (безкоштовно), потім один запит до редактора."""
    todo = pending(conn)
    if not todo:
        return {"approved": 0, "rejected": 0}
    passed, res = [], {"approved": 0, "rejected": 0}
    for d in todo:
        probs = code_problems(d)
        if probs:
            conn.execute("UPDATE ai_recipes SET status='rejected', decided_at=? WHERE id=? AND status='pending'", (now, d["id"]))
            _note(conn, d["id"], False, ["перевірка кодом: " + p for p in probs][:6], "code", now)
            res["rejected"] += 1
        else:
            passed.append(d)
    if passed:
        verdicts = review_fn(passed, oidc_token)          # помилка мережі/ключа — виняток: рецепти лишаються в черзі
        for d in passed:
            ok, reasons = decide_review(verdicts.get(d["id"]))
            conn.execute("UPDATE ai_recipes SET status=?, decided_at=? WHERE id=? AND status='pending'",
                         ("approved" if ok else "rejected", now, d["id"]))
            _note(conn, d["id"], ok, reasons, "ai", now)
            res["approved" if ok else "rejected"] += 1
    logs.event(log, "ai_recipes.auto_review", **res)
    return res


def retire_poor(conn, now: str) -> list[str]:
    """Після публікації: люди оцінили погано (≥ 3 оцінки, середня < 3 ★) — ховаємо рецепт від ШІ."""
    n, avg = POOR
    rows = conn.execute("SELECT r.recipe_id AS id, AVG(r.stars) AS a, COUNT(*) AS n FROM recipe_ratings r "
                        "JOIN ai_recipes a ON a.id = r.recipe_id WHERE a.status='approved' GROUP BY r.recipe_id").fetchall()
    out = []
    for r in rows:
        if int(r["n"]) >= n and float(r["a"]) < avg:
            conn.execute("UPDATE ai_recipes SET status='hidden', decided_at=? WHERE id=?", (now, r["id"]))
            _note(conn, r["id"], False, [f"люди оцінили в середньому {float(r['a']):.1f} ★, оцінок: {int(r['n'])}"], "ratings", now)
            out.append(r["id"])
    if out:
        logs.event(log, "ai_recipes.retired", ids=out)
    return out


def recent(conn, status: str, limit: int = 20) -> list[dict]:
    """Нещодавні рішення (для адмінки): рецепт + причини."""
    out = []
    for r in conn.execute("SELECT a.data, a.decided_at, v.reasons, v.source FROM ai_recipes a LEFT JOIN ai_reviews v ON v.id = a.id "
                          "WHERE a.status=? ORDER BY a.decided_at DESC LIMIT ?", (status, limit)).fetchall():
        d = json.loads(r["data"])
        out.append(dict(d, decided_at=r["decided_at"], reasons=json.loads(r["reasons"] or "[]"), by=r["source"] or "owner"))
    return out


# ---------- черга й схвалені ----------
TABLE = """CREATE TABLE IF NOT EXISTS ai_recipes (
  id TEXT PRIMARY KEY, data TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL, decided_at TEXT)"""


def save_pending(conn, recs: list[dict], now: str) -> None:
    for r in recs:
        conn.execute("INSERT INTO ai_recipes (id, data, status, created_at) VALUES (?, ?, 'pending', ?) ON CONFLICT(id) DO NOTHING",
                     (r["id"], json.dumps(r, ensure_ascii=False), now))


def pending(conn) -> list[dict]:
    return [dict(json.loads(r["data"]), created_at=r["created_at"])
            for r in conn.execute("SELECT data, created_at FROM ai_recipes WHERE status='pending' ORDER BY created_at DESC").fetchall()]


def decide(conn, rid: str, approve: bool, now: str) -> bool:
    """Рішення власника — і для черги, і щоб перевизначити автоматику (повернути відхилене, сховати опубліковане)."""
    r = conn.execute("SELECT status FROM ai_recipes WHERE id=?", (rid,)).fetchone()
    want = "approved" if approve else "rejected"
    if not r or r["status"] == want:
        return False
    conn.execute("UPDATE ai_recipes SET status=?, decided_at=? WHERE id=?", (want, now, rid))
    _note(conn, rid, approve, [], "owner", now)
    return True


_loaded: dict = {"at": 0.0, "ids": set()}


def load_approved(conn, max_age: float = 300) -> int:
    """Схвалені рецепти → menu.RECIPES / RECIPE_BY_ID (і запит фото для Unsplash). Раз на max_age секунд на екземпляр."""
    if time.time() - _loaded["at"] < max_age:
        return 0
    _loaded["at"] = time.time()
    from . import unsplash
    added = 0
    rows = conn.execute("SELECT data FROM ai_recipes WHERE status='approved'").fetchall()
    keep = {json.loads(row["data"])["id"] for row in rows}
    gone = {r.id for r in menu.RECIPES if r.id.startswith(PREFIX) and r.id not in keep}
    if gone:                                   # сховані чи відхилені після публікації — прибираємо з сайту
        menu.RECIPES[:] = [r for r in menu.RECIPES if r.id not in gone]
        for i in gone:
            menu.RECIPE_BY_ID.pop(i, None)
    for row in rows:
        d = json.loads(row["data"])
        if d["id"] in menu.RECIPE_BY_ID:
            continue
        try:
            r = to_recipe(d)
        except (KeyError, ValueError, TypeError):
            continue
        menu.RECIPES.append(r)
        menu.RECIPE_BY_ID[r.id] = r
        if d.get("photo_query"):
            unsplash.QUERIES.setdefault(r.id, d["photo_query"])
        added += 1
    _loaded["ids"] |= {r.id for r in menu.RECIPES if r.id.startswith(PREFIX)}
    return added
