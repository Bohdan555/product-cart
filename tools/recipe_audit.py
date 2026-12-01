"""Перевірка всіх рецептів каталогу (і схвалених ШІ, якщо передати базу): чи вони валідні й узгоджені.

Запуск: .venv/bin/python tools/recipe_audit.py            — звіт по каталогу
        .venv/bin/python tools/recipe_audit.py --strict   — код виходу 1, якщо є помилки (для тестів/CI)
Помилки (ERROR) — рецепт зламаний: продукт поза довідником, немає кроків, дубль, неможливі числа, хибна позначка.
Попередження (WARN) — варто глянути людині: продукт зі списку не згаданий у кроках, крок згадує продукт, якого немає в списку."""
from __future__ import annotations

import re
import sys
from collections import defaultdict

sys.path.insert(0, ".")
from productcart import menu  # noqa: E402
from productcart.web import unsplash  # noqa: E402

UNITS = {"g": (2, 3000), "ml": (2, 3000), "pcs": (0.2, 30)}   # на 4 порції
SPICES = ("сіль", "перець", "паприк", "кмин", "зір", "орегано", "базилік", "кріп", "петрушк", "кінз", "коріандр", "лавров",
          "куркум", "кориц", "ваніл", "мускат", "імбир", "чилі", "розмарин", "чебрец", "майоран", "гвоздик", "вод", "лимон",
          "цедр", "м'ят", "мʼят", "зелен", "сумах", "карі", "хмелі", "спеці", "приправ", "оцт", "гірчиц", "мед", "часник",
          "кунжут", "насінн", "горіх", "родзинк", "сухар", "дріжд", "розпушувач", "сода", "желатин", "какао", "кетчуп", "майонез",
          "соус", "лаваш", "тортиль", "хліб", "листя салат", "салат", "оливк", "каперс", "журавлин", "ягід")
VEG_BAN, VEGAN_BAN = {"meat", "fish"}, {"meat", "fish", "dairy", "eggs"}


GENERIC = {"охолоджене", "свіжий", "свіжа", "свіжі", "сушені", "консервований", "консервована", "заморожені", "пшеничне",
           "соняшникова", "рафінована", "столова", "вершкове", "томатна", "твердий", "кисломолочний", "солодкий",
           "білокачанна", "морожена", "зелений", "червона", "мінтай", "минтай"}


def stems(name: str) -> list[str]:
    """Основи слів назви продукту для пошуку в кроках: «Сир твердий» → «сир», «Філе куряче» → «філе», «кур»."""
    out = []
    for w in re.findall(r"[а-яіїєґʼ']+", name.lower()):
        if len(w) < 3 or w in GENERIC:
            continue
        out.append(w[:max(3, len(w) - 2)])
    return out


def mentioned(key: str, text: str) -> bool:
    """Продукт згадано в тексті: за назвою або за словами-варіантами з довідника (як шукаємо його в магазині)."""
    words = stems(menu.INGREDIENTS[key][0]) + [v[0][:max(3, len(v[0]) - 1)] for v in menu.INGREDIENTS[key][6] if v and len(v[0]) >= 3]
    syn = {"chicken_fillet": ["кур", "філе"], "chicken_thigh": ["кур", "стегн"], "chicken_wings": ["крил"], "fish": ["риб", "хек", "минта"],
           "eggs": ["яйц", "яєць", "яйце"], "cheese": ["сир"], "cottage": ["сир"], "pepper": ["перц", "перець"], "butter": ["масл"],
           "tomato": ["помідор", "томат"], "zucchini": ["кабач"], "cucumber": ["огір", "огур"], "greens": ["зелен", "кріп", "петруш"],
           "semolina": ["ман"], "tuna": ["тунц", "тунець"], "beef": ["яловичин", "м'ясо", "мʼясо"], "pork": ["свинин", "м'ясо", "мʼясо"],
           "mushrooms": ["гриб", "печериц"], "cabbage": ["капуст"], "sour_cream": ["сметан"], "milk": ["молок"], "onion": ["цибул"],
           "carrot": ["морк"], "potato": ["картопл", "картоп"]}.get(key, [])
    if any(w and w in text for w in words + syn):
        return True
    # збірні слова: «наріжте овочі», «пюре», «яєшня», «реберця» — продукт названо загально, це не помилка
    tags = menu.INGREDIENTS[key][5]
    return (("vegetables" in tags and "овоч" in text) or (key in ("potato", "milk", "butter") and "пюре" in text)
            or (key == "eggs" and re.search(r"яєшн|омлет|бовтанк", text)) or (key == "pork" and "ребер" in text))


def audit(recipes) -> tuple[list, list]:
    errors, warns = [], []
    seen_id, seen_title = set(), defaultdict(list)
    for r in recipes:
        E = lambda m: errors.append((r.id, r.title, m))
        W = lambda m: warns.append((r.id, r.title, m))
        if r.id in seen_id:
            E("повторюється id")
        seen_id.add(r.id)
        seen_title[re.sub(r"\W+", " ", r.title.lower()).strip()].append(r.id)
        if not r.title.strip() or len(r.title) > 80:
            E("назва порожня або задовга")
        if not (3 <= r.minutes <= 300):
            E(f"дивний час: {r.minutes} хв")
        if not r.meals or not set(r.meals) <= {"dinner", "breakfast", "salad"}:
            E(f"невідомий тип страви: {sorted(r.meals)}")
        if not r.emoji:
            E("немає емодзі")
        bad = [k for k in r.ingredients if k not in menu.INGREDIENTS]
        if bad:
            E(f"продукти поза довідником: {bad}")
            continue
        if len(r.ingredients) < 2:
            E("менше двох продуктів")
        for k, q in r.ingredients.items():
            lo, hi = UNITS.get(menu.INGREDIENTS[k][1], (1, 3000))
            if not (lo <= q <= hi):
                E(f"дивна кількість: {menu.INGREDIENTS[k][0]} {q} {menu.INGREDIENTS[k][1]} на 4 порції")
        if not r.steps:
            E("немає кроків")
        elif len(r.steps) > 14 or any(len(s.strip()) < 8 for s in r.steps):
            E("кроки порожні або їх забагато")
        kc = menu.kcal_per_portion(r)
        if not kc or not (60 <= kc <= 1800):
            E(f"дивна калорійність на порцію: {kc}")
        tags = menu.recipe_tags(r)
        if "вегетаріанське" in r.likes and tags & VEG_BAN:
            E(f"позначено «вегетаріанське», але є {sorted(tags & VEG_BAN)}")
        if "веганське" in r.likes and tags & VEGAN_BAN:
            E(f"позначено «веганське», але є {sorted(tags & VEGAN_BAN)}")
        if "риба" in r.likes and "fish" not in tags:
            W("позначено «риба», але риби в продуктах немає")
        if "швидко" in r.likes and r.minutes > 30:
            W(f"позначено «швидко», але {r.minutes} хв")
        if r.id not in unsplash.QUERIES and not r.id.startswith(("my-", "ai-")):
            W("немає запиту для фото")
        text = " ".join(r.steps).lower()
        # продукти зі списку, яких не видно в кроках (крім запасів — сіль, олія, борошно часто «за звичкою»)
        for k in r.ingredients:
            if k in menu.PANTRY:
                continue
            if not mentioned(k, text):
                W(f"«{menu.INGREDIENTS[k][0]}» є в продуктах, але не згадано в кроках")
        # кроки згадують продукт довідника, якого немає в списку
        for k, v in menu.INGREDIENTS.items():
            if k in r.ingredients or k in menu.PANTRY:
                continue
            if k == "pepper" and not re.search(r"солодк|болгарськ", text):
                continue                                   # «перець» у кроках — зазвичай чорний мелений, не солодкий
            if k in ("spinach", "varenyky"):
                continue                                   # «щавель чи шпинат» як різновид зелені; «варіть» ≠ «вареники»
            ws = [w for w in re.findall(r"[а-яіїєґʼ']+", v[0].lower()) if len(w) >= 4 and w not in GENERIC]
            if ws and re.search(r"(чи|або)\s+" + ws[0][:max(4, len(ws[0]) - 2)], text):
                continue                                   # «заправте майонезом чи сметаною» — варіант на вибір
            # уся назва продукту (усі значущі слова) має стояти в кроках — інакше «варіть» ≠ «вареники»
            if len(ws) >= 1 and all(re.search(r"\b" + w[:max(4, len(w) - 2)], text) for w in ws) and len("".join(ws)) >= 6 \
                    and not any(ws[0][:5] in x.lower() for x in r.extras) and not any(mentioned(o, text) and ws[0][:4] in menu.INGREDIENTS[o][0].lower() for o in r.ingredients):
                W(f"у кроках є «{v[0]}», але в продуктах немає")
        for x in r.extras:
            if not any(s in x.lower() for s in SPICES):
                W(f"«за смаком»: «{x}» — не спеція (не врахується в обмеженнях і ціні)")
    for t, ids in seen_title.items():
        if len(ids) > 1:
            errors.append((",".join(ids), t, "однакова назва"))
    return errors, warns


def main():
    errors, warns = audit(menu.RECIPES)
    print(f"Рецептів: {len(menu.RECIPES)} · помилок: {len(errors)} · попереджень: {len(warns)}")
    for rid, title, m in errors:
        print(f"ERROR {rid:28} {title[:40]:40} {m}")
    for rid, title, m in warns:
        print(f"WARN  {rid:28} {title[:40]:40} {m}")
    if "--strict" in sys.argv and errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
