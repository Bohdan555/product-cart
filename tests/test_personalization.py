"""Релевантна видача на основі поведінки людини: що показуємо, що ховаємо і в якому порядку.

Жорсткі правила (ніколи не порушуються): обмеження в харчуванні, «не їм» з анкети, «не моє» / 1–2★ (страва),
тимчасове «не моє» (snooze) з вікнами 21/10 днів, кухня, час. Вони сильніші за будь-які вподобання.
М'які (порядок): улюблені продукти з анкети, закладка, свої страви, схожий білок, нещодавно приготоване — в кінець,
меню минулого тижня — штраф, що є вдома й що скоро зіпсується — вище, різноманітність, стабільність у межах тижня."""
from datetime import date, timedelta

import pytest

from productcart import menu, planner
from productcart.models import DIETS, Profile
from productcart.sources import demo

OFFS = planner.merge_nearby(demo.load())


def P(**kw) -> Profile:
    return Profile(name="x", **kw)


def deck(p, have=("eggs",), meal="dinner", n=40, t=90, **kw):
    return menu.today(OFFS, p, list(have), t, n=n, meal=meal, **kw)


def ids(opts) -> list[str]:
    return [o.dish.recipe.id for o in opts]


def week(p, n=7, **kw):
    return menu.plan(OFFS, p, dinners=n, **kw)


def rank(order: list[str], rid: str) -> int:
    return order.index(rid) if rid in order else len(order)


# ---------------------------------------------------------------- жорсткі правила

@pytest.mark.parametrize("diet", sorted(DIETS))
def test_diet_never_leaks_into_deck_or_week(diet):
    p = P(diets=[diet])
    banned = DIETS[diet]
    for meal in ("dinner", "breakfast", "salad"):
        for o in deck(p, have=("eggs", "milk", "potato"), meal=meal):
            assert not (menu.recipe_tags(o.dish.recipe) & banned), (diet, meal, o.dish.recipe.id)
    for d in week(p).dishes:
        assert not (menu.recipe_tags(d.recipe) & banned), (diet, d.recipe.id)


@pytest.mark.parametrize("food", ["minced", "eggs", "chicken_fillet", "potato", "cheese", "mushrooms"])
def test_food_dislike_hides_every_dish_with_it_even_if_it_is_at_home(food):
    p = P(food_dislikes=[food])
    for meal in ("dinner", "breakfast", "salad"):
        got = deck(p, have=(food, "eggs", "onion"), meal=meal)
        assert all(food not in o.dish.recipe.ingredients for o in got), (food, meal)
    assert all(food not in d.recipe.ingredients for d in week(p).dishes)


def test_dish_dislike_hides_exactly_that_dish():
    base = ids(deck(P(), have=("eggs", "milk")))
    top = base[0]
    after = ids(deck(P(dish_dislikes=[top]), have=("eggs", "milk")))
    assert top not in after
    assert set(base[1:6]) <= set(after)                     # інші страви не постраждали — це не «не їм» продукт


def test_snooze_windows_dish_21_days_similar_10_days():
    r = next(r for r in menu.RECIPES if any(menu.similar(r, o) for o in menu.RECIPES if o.id != r.id))
    sim = next(o for o in menu.RECIPES if o.id != r.id and menu.similar(r, o))
    today = date(2026, 12, 1)
    ago = lambda days: {r.id: (today - timedelta(days=days)).isoformat()}
    assert menu.snoozed(r, P(dish_snooze=ago(20)), today) and not menu.snoozed(r, P(dish_snooze=ago(21)), today)
    assert menu.snoozed(sim, P(dish_snooze=ago(9)), today) and not menu.snoozed(sim, P(dish_snooze=ago(10)), today)
    assert not menu.snoozed(r, P(dish_snooze={r.id: "зіпсована дата"}), today)       # погана дата не ламає підбір


def test_time_limit_in_deck_and_week():
    assert all(o.dish.recipe.minutes <= 20 for o in deck(P(), t=20))
    assert all(d.minutes <= 30 for d in menu.plan(OFFS, P(), dinners=5, max_minutes=30).dishes)


def test_hard_rules_beat_preferences():
    """Закладка чи «смакує» не повертають те, що людина не їсть чи не може приготувати."""
    pork = next(r for r in menu.RECIPES if "pork" in r.ingredients and "dinner" in r.meals)
    oven = next(r for r in menu.RECIPES if "oven" in menu.recipe_needs(r) and "dinner" in r.meals)
    p = P(diets=["no_pork"], dish_likes=[pork.id], food_likes=["pork"])
    assert pork.id not in ids(deck(p, have=("pork",))) and pork.id not in [d.recipe.id for d in week(p).dishes]
    p = P(kitchen=["stove"], dish_likes=[oven.id])
    assert oven.id not in ids(deck(p, have=tuple(oven.ingredients)))
    p = P(food_dislikes=["minced"], dish_likes=[r.id for r in menu.RECIPES if "minced" in r.ingredients][:5])
    assert all("minced" not in d.recipe.ingredients for d in week(p).dishes)


def test_empty_kitchen_means_any_dish():
    assert len(deck(P(kitchen=[]), n=200, meal=None)) == len(deck(P(), n=200, meal=None))


# ---------------------------------------------------------------- м'які правила: порядок

def avg_rank(order, pred):
    pos = [i for i, rid in enumerate(order) if pred(menu.RECIPE_BY_ID[rid])]
    return sum(pos) / len(pos) if pos else 1e9


@pytest.mark.parametrize("food", ["chicken_fillet", "mushrooms", "cheese", "buckwheat"])
def test_liked_food_moves_its_dishes_up(food):
    have = ("eggs", "onion")
    before = ids(deck(P(), have=have, n=200))
    after = ids(deck(P(food_likes=[food]), have=have, n=200))
    with_food = lambda r: food in r.ingredients
    assert avg_rank(after, with_food) < avg_rank(before, with_food), food


def test_taste_boost_from_foods_is_capped():
    """Багато улюблених продуктів у страві не «перекричить» усе інше: внесок продуктів — не більше 2."""
    ctx = menu._Ctx(OFFS, P(food_likes=list(menu.INGREDIENTS)), 90)
    for r in menu.RECIPES[:60]:
        assert ctx.taste(r) == min(2.0, len(r.ingredients)), r.id     # без інших сигналів — рівно стеля 2


def test_bookmark_brings_dish_into_week_and_explains_why(monkeypatch):
    class Fixed(date):        # меню щотижня трохи перемішується (jitter) — тест не має залежати від поточного тижня
        @classmethod
        def today(cls):
            return date(2026, 12, 1)
    monkeypatch.setattr(menu, "date", Fixed)
    base = [d.recipe.id for d in week(P()).dishes]
    pick = next(r for r in menu.RECIPES if "dinner" in r.meals and r.id not in base and r.minutes <= 60
                and menu.allowed(r, P(), 60))
    m = week(P(dish_likes=[pick.id]))
    d = next((d for d in m.dishes if d.recipe.id == pick.id), None)
    assert d is not None and "Ви позначили: смачно" in d.why


def test_bookmark_moves_dish_up_in_deck():
    have = ("eggs", "milk")
    before = ids(deck(P(), have=have, n=200))
    rid = before[len(before) // 2]
    after = ids(deck(P(dish_likes=[rid]), have=have, n=200))
    assert rank(after, rid) < rank(before, rid)


def test_own_recipes_count_as_liked():
    mine = {"id": "my-1", "title": "Бабусині котлети", "minutes": 40, "ing": {"minced": 500, "onion": 100, "eggs": 1}}
    ctx = menu._Ctx(OFFS, P(my_dishes=[mine]), 90)
    assert "my-1" in ctx.dish_likes and any(r.id == "my-1" for r in ctx.pool)


def test_recently_cooked_goes_to_the_end_of_deck():
    have = ("eggs", "milk")
    base = ids(deck(P(), have=have, n=60))
    top = base[0]
    after = ids(deck(P(cooking=[{"id": top, "n": 2, "at": "2026-12-01T10:00:00+00:00"}]), have=have, n=60))
    assert top not in after[:3]
    assert top not in after or after.index(top) == len(after) - 1     # у кінці черги, після всього іншого


def test_week_changes_after_last_week():
    first = [d.recipe.id for d in week(P()).dishes]
    second = [d.recipe.id for d in week(P(menu_prev=first)).dishes]
    assert len(set(first) & set(second)) <= 2, (first, second)


def test_home_ingredients_and_expiring_first():
    got = deck(P(), have=("chicken_fillet", "rice"), n=3)
    assert all(o.have for o in got)                                   # кожна з трьох бере щось із того, що є вдома
    soon = deck(P(), have=("minced", "eggs", "milk", "pasta"), n=3, soon=["minced"])
    assert any("minced" in o.dish.recipe.ingredients for o in soon)


def test_top_three_are_varied_when_choice_is_wide():
    for have in (("eggs",), ("eggs", "milk", "potato"), ("onion", "carrot")):
        top = deck(P(), have=have, n=3)
        assert len({o.dish.recipe.protein for o in top}) == 3, (have, [o.dish.recipe.protein for o in top])


def test_week_is_varied():
    m = week(P(household=2))
    prot = [d.protein for d in m.dishes]
    assert max(prot.count(x) for x in prot) <= 3 and len(set(d.recipe.id for d in m.dishes)) == 7


def test_same_input_same_output():
    assert ids(deck(P(food_likes=["cheese"]), have=("eggs",))) == ids(deck(P(food_likes=["cheese"]), have=("eggs",)))
    assert [d.recipe.id for d in week(P()).dishes] == [d.recipe.id for d in week(P()).dishes]


def test_week_rotates_between_calendar_weeks(monkeypatch):
    class Day(date):
        current = date(2026, 12, 1)

        @classmethod
        def today(cls):
            return cls.current
    monkeypatch.setattr(menu, "date", Day)
    a = [d.recipe.id for d in week(P()).dishes]
    Day.current = date(2026, 12, 15)
    b = [d.recipe.id for d in week(P()).dishes]
    assert a != b                                   # ті самі акції — інше меню через тиждень-два


# ---------------------------------------------------------------- нові рецепти (ШІ) підкоряються тим самим правилам

def test_approved_ai_recipe_follows_the_same_rules():
    from productcart.web import ai_recipes
    d = {"id": "ai-test-pork-stew", "title": "Тестове рагу зі свининою", "meal": "dinner", "minutes": 40, "emoji": "🍲",
         "likes": [], "ing": {"pork": 600, "potato": 800, "onion": 150, "carrot": 150}, "extras": ["сіль"],
         "steps": ["Наріжте.", "Обсмажте.", "Тушкуйте 30 хвилин."], "photo_query": "pork stew"}
    r = ai_recipes.to_recipe(d)
    menu.RECIPES.append(r); menu.RECIPE_BY_ID[r.id] = r
    try:
        assert r.id in ids(deck(P(), have=("pork", "potato", "onion", "carrot"), n=200))
        assert r.id not in ids(deck(P(diets=["no_pork"]), have=("pork", "potato"), n=200))
        assert r.id not in ids(deck(P(food_dislikes=["potato"]), have=("pork",), n=200))
        assert r.id not in ids(deck(P(), have=("pork", "potato"), n=200, t=30))         # 40 хв > 30
    finally:
        menu.RECIPES.remove(r); menu.RECIPE_BY_ID.pop(r.id, None)


# ---------------------------------------------------------------- зірки, «Готую», одна логіка на всіх екранах

def test_stars_weigh_more_the_higher_they_are():
    r = menu.RECIPE_BY_ID["omelette"]
    t = lambda st: menu.Taste(P(dish_ratings={r.id: st} if st else {})).taste(r)
    assert t(5) > t(4) > t(3) == t(0)                       # 3★ — нейтрально, 4★ трохи, 5★ найбільше


def test_five_stars_raise_dish_and_similar_ones_in_deck():
    have = ("eggs", "onion", "potato")
    before = ids(deck(P(), have=have, n=200))
    rid = next(x for x in before[len(before) // 2:] if any(o.id != x and menu.similar(menu.RECIPE_BY_ID[x], o)
                                                          and o.id in before for o in menu.RECIPES))
    sim = next(o.id for o in menu.RECIPES if o.id != rid and menu.similar(menu.RECIPE_BY_ID[rid], o) and o.id in before)
    after = ids(deck(P(dish_ratings={rid: 5}), have=have, n=200))
    assert rank(after, rid) < rank(before, rid)
    assert rank(after, sim) <= rank(before, sim)             # схожа на улюблену — теж не нижче


def test_cook_swipe_is_a_lighter_signal_than_bookmark():
    r = menu.RECIPE_BY_ID["omelette"]
    base = menu.Taste(P()).taste(r)
    up = menu.Taste(P(dish_up=[r.id])).taste(r) - base
    bm = menu.Taste(P(dish_likes=[r.id])).taste(r) - base
    assert 0 < up < bm


def test_one_taste_logic_everywhere():
    """Колода й тиждень рахують смак тією самою функцією, що головна й «Рецепти»."""
    p = P(food_likes=["cheese", "mushrooms"], dish_likes=["omelette"], dish_ratings={"plov": 5, "borscht": 4},
          dish_up=["syrnyky"], likes=["fish"])
    ctx, t = menu._Ctx(OFFS, p, 90, meal=None), menu.Taste(p)
    for r in menu.RECIPES[:80]:
        assert ctx.taste(r) == t.taste(r), r.id
    cooked = P(cooking=[{"id": "plov"}])
    assert menu.Taste(cooked).personal(menu.RECIPE_BY_ID["plov"]) < menu.Taste(P()).personal(menu.RECIPE_BY_ID["plov"])


def test_why_mentions_stars():
    rid = next(r.id for r in menu.RECIPES if "dinner" in r.meals and r.minutes <= 60 and menu.allowed(r, P(), 60))
    m = week(P(dish_ratings={rid: 5}, dish_likes=[rid]))
    d = next((d for d in m.dishes if d.recipe.id == rid), None)
    assert d is not None and "Ви оцінили на 5★" in d.why


def test_low_stars_and_stars_never_beat_hard_rules():
    pork = next(r for r in menu.RECIPES if "pork" in r.ingredients and "dinner" in r.meals)
    p = P(diets=["no_pork"], dish_ratings={pork.id: 5}, dish_up=[pork.id])
    assert pork.id not in ids(deck(p, have=("pork",), n=200))


def test_similar_to_loved_dish_gets_exact_boost():
    """Схожа на страву з 4–5★: +0.6 (і +0.5, якщо той самий білок) — точно, щоб зміну ваг було видно в тестах."""
    for r in menu.RECIPES:
        sims = [o for o in menu.RECIPES if o.id != r.id and menu.similar(r, o)]
        if sims:
            break
    s = sims[0]
    diff = menu.Taste(P(dish_ratings={r.id: 5})).taste(s) - menu.Taste(P()).taste(s)
    assert diff == pytest.approx(0.6 + (0.5 if s.protein == r.protein else 0))
    assert menu.Taste(P(dish_ratings={r.id: 3})).taste(s) == menu.Taste(P()).taste(s)        # 3★ — без впливу
