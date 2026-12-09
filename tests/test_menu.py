from productcart import catalog, menu, planner
from productcart.models import Offer, Profile
from productcart.sources import demo


def offer(name, price, old, **kw):
    return catalog.enrich(Offer(chain="silpo", product_id=name, name=name, price=price, old_price=old, **kw))


def test_ingredient_matching():
    assert menu.matches_ingredient("Філе куряче охолоджене 1 кг", "chicken_fillet")
    assert not menu.matches_ingredient("Філе куряче копчене 300 г", "chicken_fillet")
    assert menu.matches_ingredient("Гречка ядриця 1 кг", "buckwheat")
    assert menu.matches_ingredient("Молоко 2,5% 900 г", "milk")
    assert not menu.matches_ingredient("Молоко безлактозне 1,5% 900 г", "milk")
    assert not menu.matches_ingredient("Шоколад молочний 90 г", "milk")
    assert menu.matches_ingredient("Яйця курячі С1 10 шт", "eggs")
    assert not menu.matches_ingredient("Рисові хлібці 100 г", "rice")
    assert menu.matches_ingredient("Олія соняшникова рафінована 850 мл", "oil")
    assert not menu.matches_ingredient("Олія оливкова 500 мл", "oil")


def test_promo_source_and_whole_packs():
    offers = [offer("Гречка ядриця 1 кг", 40, 60), offer("Гречка ядриця 800 г", 40, 50)]
    src = menu.source_map(offers)
    assert src["buckwheat"].offer.name == "Гречка ядриця 1 кг"      # дешевше за кг
    assert src["rice"].offer is None and src["rice"].unit_price == 72  # орієнтовна ціна
    packs, pack, cost, regular, left = menu._cost("buckwheat", 1500, src["buckwheat"])
    assert (packs, cost, regular, left) == (2, 80, 120, 500)


def test_plan_prefers_promo_and_respects_diets():
    offers = [offer("Філе куряче охолоджене 1 кг", 150, 230), offer("Гречка ядриця 1 кг", 40, 60),
              offer("Яйця курячі С1 10 шт", 45, 60)]
    m = menu.plan(offers, Profile(household=2, likes=["meat"]), dinners=3)
    assert len(m.dishes) == 3 and "Курячі котлети з гречкою" in [d.title for d in m.dishes]
    assert any("м'ясо" in w for d in m.dishes for w in d.why)
    assert m.saving > 0 and m.promo_lines and m.other_lines and m.total == round(sum(l.cost for l in m.cart), 2)
    veg = menu.plan(offers, Profile(diets=["vegetarian"]), dinners=5)
    assert veg.dishes and not any(menu.recipe_tags(d.recipe) & {"meat", "fish"} for d in veg.dishes)
    vegan = menu.plan(offers, Profile(diets=["vegan"]), dinners=7)
    assert all(d.protein in {"бобові", "гриби", "овочі", "крупи"} for d in vegan.dishes)
    assert not any(menu.recipe_tags(d.recipe) & {"meat", "fish", "dairy", "eggs"} for d in vegan.dishes)


def test_time_budget_and_diversity():
    offers = demo.load()
    fast = menu.plan(offers, Profile(), dinners=5, max_minutes=30)
    assert fast.dishes and all(d.minutes <= 30 for d in fast.dishes)
    full = menu.plan(offers, Profile(household=4), dinners=7)
    assert len({d.title for d in full.dishes}) == 7
    assert max(sum(d.protein == x for d in full.dishes) for x in {d.protein for d in full.dishes}) <= 3
    cheap = menu.plan(offers, Profile(household=4), dinners=7, budget=full.total * 0.8)
    assert cheap.total < full.total


def test_fmt_qty():
    assert menu.fmt_qty(1500, "g") == "1,5 кг" and menu.fmt_qty(262.5, "g") == "260 г" and menu.fmt_qty(8.25, "pcs") == "9 шт"


def test_honest_totals_pantry_and_swap():
    offers = demo.load()
    p = Profile(household=1)
    m = menu.plan(offers, p, dinners=3)
    pantry = [l for l in m.lines if l.pantry]
    assert pantry and all(not l.buy for l in pantry)                     # запаси не рахуємо в «до каси»
    assert m.total == round(sum(l.cost for l in m.lines if not l.pantry), 2)
    assert m.per_portion < m.total / 3                                   # ціна порції — за з'їденим, не за упаковками
    assert all(d.recipe.steps for d in m.dishes)
    k = pantry[0].key
    m2 = menu.plan(offers, p, dinners=3, keep=m.ids, pantry_buy=[k])
    assert m2.ids == m.ids and m2.total > m.total                        # «закінчилось» → у кошик
    new = menu.swap(offers, p, m.ids, 1)
    assert new and new[0] == m.ids[0] and new[2] == m.ids[2] and new[1] not in m.ids
    again = menu.swap(offers, p, new, 1, skip=[m.ids[1]])
    assert again[1] not in (m.ids[1], new[1])
    assert menu.plan(offers, p, dinners=3, keep=new).ids == new          # збережене меню лишається
    assert menu.plan(offers, p, dinners=3, max_minutes=20, keep=new).ids != new  # але не якщо вже не підходить


def test_weekly_menu_changes_and_more_recipes():
    import datetime
    from unittest import mock
    from productcart import menu, planner
    from productcart.models import Profile
    from productcart.sources import demo
    assert len(menu.RECIPES) >= 35
    offers = planner.merge_nearby(demo.load())
    p = Profile(household=3)
    weeks = []
    for wk in range(4):
        with mock.patch("productcart.menu.date") as md:
            md.today.return_value = datetime.date(2026, 11, 16) + datetime.timedelta(weeks=wk)
            m = menu.plan(offers, p, dinners=5, max_minutes=60)
        weeks.append(set(m.ids))
        p.menu_prev = m.ids
    for a, b in zip(weeks, weeks[1:]):
        assert len(a & b) <= 2                     # тиждень у тиждень — щонайменше 3 нові страви
    assert len(set().union(*weeks)) >= 14


def test_source_map_cache_is_safe():
    from productcart import menu, planner
    from productcart.sources import demo
    offers = planner.merge_nearby(demo.load())
    a, b = menu.source_map(offers), menu.source_map(offers)
    assert a is not b and {k: v.offer for k, v in a.items()} == {k: v.offer for k, v in b.items()}
    a["eggs"].offer = None                         # зміна однієї копії не псує кеш
    assert menu.source_map(offers)["eggs"].offer is not None or b["eggs"].offer is None


def test_pantry_words_cover_dictionary_and_synonyms():
    from productcart import menu
    assert set(menu.PANTRY_WORDS) == set(menu.INGREDIENTS)
    assert menu.word_to_key("Курятина") == "chicken_fillet" and menu.word_to_key("картошка") == "potato"
    assert menu.word_to_key("помідори") == "tomato" and menu.word_to_key("томати в соку") == "tomatoes_can" and menu.word_to_key("творог") == "cottage"
    assert menu.word_to_key("сир") == "cheese" and menu.word_to_key("авокадо") == "avocado" and menu.word_to_key("кумкват") is None
    assert menu.word_to_key("крильця") == "chicken_wings" and menu.word_to_key("шпинат") == "spinach" and menu.word_to_key("кускус") == "couscous"


def test_other_products_with_ingredient_word_do_not_match():
    from productcart.menu import matches_ingredient as m
    assert not m("Паштет «Онисс» «Одеський» печінковий з вершковим маслом 240г", "butter")
    assert not m("Оливки «Повна Чаша»® зелені фаршировані лососем 290г", "minced")
    assert m("Масло вершкове Селянське 82% 200г", "butter") and m("Фарш свино-яловичий 500г", "minced")
    assert m("Філе лосося охолоджене 300г", "salmon") and not m("Форель слабосолена 150г", "salmon")
    assert not m("Локшина швидкого приготування", "noodles") and not m("Чай з лимоном", "lemon")
    assert m("Шпинат заморожений 400г", "spinach") and not m("Шпинат заморожений 400г", "lettuce")


def test_recipe_catalog_is_consistent():
    from productcart.menu import recipe_tags
    from productcart.web import unsplash
    ids = [r.id for r in menu.RECIPES]
    assert len(ids) >= 200 and len(set(ids)) == len(ids)
    for r in menu.RECIPES:
        assert set(r.ingredients) <= set(menu.INGREDIENTS), r.id
        assert r.steps and r.id in unsplash.QUERIES, r.id
        if "вегетаріанське" in r.likes:
            assert not recipe_tags(r) & {"meat", "fish"}, r.id
        if "веганське" in r.likes:
            assert not recipe_tags(r) & {"meat", "fish", "dairy", "eggs"}, r.id


def test_swap_goes_through_whole_pool_before_repeating():
    offs = planner.merge_nearby(demo.load())
    p = Profile(name="x")
    cur = menu.plan(offs, p, dinners=5, max_minutes=p.max_minutes).ids
    skip, seen = [], []
    for _ in range(60):
        new = menu.swap(offs, p, cur, 0, max_minutes=p.max_minutes, skip=skip)
        skip = [cur[0], new[0]] + [x for x in skip if x not in (cur[0], new[0])]
        cur = new
        seen.append(cur[0])
    assert len(set(seen)) == 60                                       # 60 замін — жодного повтору
    prots = [next(r for r in menu.RECIPES if r.id == x).protein for x in seen[:10]]
    assert all(a != b for a, b in zip(prots, prots[1:]))              # щоразу інший основний продукт


def test_today_more_options():
    offs = planner.merge_nearby(demo.load())
    a = menu.today(offs, Profile(name="x"), ["eggs"], 40, n=3)
    b = menu.today(offs, Profile(name="x"), ["eggs"], 40, n=9)
    assert len(b) == 9 and [o.dish.recipe.id for o in b[:3]] == [o.dish.recipe.id for o in a]
    assert len({o.dish.recipe.id for o in b}) == 9


def test_breakfasts_and_salads_kept_out_of_dinner_week():
    offs = planner.merge_nearby(demo.load())
    p = Profile(name="x")
    assert sum("breakfast" in r.meals for r in menu.RECIPES) >= 30 and sum("salad" in r.meals for r in menu.RECIPES) >= 20
    m = menu.plan(offs, p, dinners=7)
    assert all("dinner" in d.recipe.meals for d in m.dishes)
    b = menu.today(offs, p, ["eggs", "milk"], 30, n=6, meal="breakfast")
    s = menu.today(offs, p, ["cucumber", "tomato"], 30, n=6, meal="salad")
    assert len(b) == 6 and all("breakfast" in o.dish.recipe.meals for o in b)
    assert len(s) == 6 and all("salad" in o.dish.recipe.meals for o in s)
    assert any(o.dish.recipe.id.startswith("s-") for o in s)


def test_kitchen_appliances_filter_dishes():
    by = {r.id: r for r in menu.RECIPES}
    assert menu.recipe_needs(by["lasagna"]) >= {"oven"} and "blender" in menu.recipe_needs(by["pumpkin-soup"])
    assert not menu.recipe_needs(by["s-caprese"])                                   # салат — без приладів
    assert menu.can_cook(by["s-caprese"], ["microwave"]) and not menu.can_cook(by["lasagna"], ["stove"])
    assert menu.can_cook(by["b-semolina"], ["microwave"]) and not menu.can_cook(by["syrnyky"], ["microwave"])
    assert menu.can_cook(by["thighs"], ["airfryer"]) and menu.cook_hint(by["thighs"], ["airfryer"]) == "в аерогрилі"
    assert menu.cook_hint(by["plov"], ["multicooker"]) == "у мультиварці" and menu.cook_hint(by["plov"], []) is None
    offs = planner.merge_nearby(demo.load())
    p = Profile(name="x", kitchen=["microwave"])
    opts = menu.today(offs, p, ["eggs"], 60, n=30, meal=None)
    assert opts and all(menu.can_cook(o.dish.recipe, ["microwave"]) for o in opts)
    m = menu.plan(offs, Profile(name="x", kitchen=["multicooker"]), dinners=5)
    assert all("oven" not in menu.recipe_needs(d.recipe) for d in m.dishes)


def test_kcal_per_portion():
    by = menu.RECIPE_BY_ID
    assert set(menu.KCAL) >= set(menu.INGREDIENTS)                         # для кожного продукту є калорійність
    assert all(menu.kcal_per_portion(r) for r in menu.RECIPES)
    assert 200 <= menu.kcal_per_portion(by["omelette"]) <= 350            # 2 яйця, перець, сир на порцію
    assert menu.kcal_per_portion(by["s-vitamin"]) < menu.kcal_per_portion(by["plov"])


def test_today_top3_ordered_by_what_to_buy():
    """Медаль 1 — страва, для якої докуповувати найменше (яйця + макарони: оладки вище за пасту)."""
    from productcart.sources import demo
    offers = planner.merge_nearby(demo.load())
    for have in (["eggs", "pasta"], ["eggs", "rice"], ["chicken_fillet", "cheese"]):
        top = menu.today(offers, Profile(), have, n=30, meal="dinner")[:3]
        buys = [len(o.lines) for o in top]
        assert buys == sorted(buys), (have, buys)


def test_expiring_and_today_prefers_it():
    """Термін: фарш (1 день) зі вчорашньої покупки — сьогодні; сир (14) — ще ні. Страва з фаршем підіймається."""
    from datetime import date, timedelta
    today = date(2026, 11, 23)
    y = (today - timedelta(days=1)).isoformat()
    since = {"minced": y, "cheese": y, "potato": y, "kefir": (today - timedelta(days=4)).isoformat()}
    assert menu.expiring(since, ["minced", "cheese", "potato", "kefir"], today) == [("minced", 0), ("kefir", 1)]
    assert menu.when_label(0) == "сьогодні" and menu.when_label(1) == "завтра"
    offers = planner.merge_nearby(demo.load())
    have = ["minced", "eggs", "milk", "pasta", "kefir"]
    with_soon = menu.today(offers, Profile(), have, n=3, meal="dinner", soon=["minced"])
    assert any("minced" in o.dish.recipe.ingredients for o in with_soon)


def test_source_map_skips_pet_food_and_ready_meals():
    from productcart.models import Offer
    offers = [Offer(product_id="1", store_id="s", name="Корм для котів Tropi з куркою 150г", price=20, chain="demo-x", category="", pack_qty=150, pack_unit="g"),
              Offer(product_id="2", store_id="s", name="Вареники Laska з картоплею та кропом 900г", price=9, chain="demo-x", category="", pack_qty=900, pack_unit="g"),
              Offer(product_id="3", store_id="s", name="Картопля молода 1кг", price=30, chain="demo-x", category="", pack_qty=1000, pack_unit="g")]
    src = menu.source_map(offers)
    assert src["potato"].offer and src["potato"].offer.product_id == "3"
    assert not src["chicken_fillet"].offer and not src["chicken_thigh"].offer


def test_source_map_skips_household_and_tiny_spice_packs():
    from productcart.models import Offer
    mk = lambda i, n, pr, q: Offer(product_id=i, store_id="s", name=n, price=pr, chain="demo-x", category="", pack_qty=q, pack_unit="g")
    src = menu.source_map([mk("1", "Засіб для миття посуду Wash&Free лимон-м'ята 500г", 5, 500),
                           mk("2", "Перець червоний солодкий 20г", 3, 20), mk("3", "Печінка тріски 121г", 5, 121)])
    assert not src["lemon"].offer and not src["pepper"].offer and not src["liver"].offer


def test_cod_liver_and_sauerkraut_are_not_fish_or_carrot():
    assert not menu.matches_ingredient("Печінка тріски «Премія» 121г", "fish")
    assert not menu.matches_ingredient("Капуста квашена з морквою 500г", "carrot")
    assert menu.matches_ingredient("Філе тріски заморожене 500г", "fish") and menu.matches_ingredient("Морква мита 1кг", "carrot")


def test_ready_meals_with_ingredient_in_composition_dont_match():
    assert not menu.matches_ingredient("Боул Рис зі смаженим курячим філе та овочами 330г", "chicken_fillet")
    assert not menu.matches_ingredient("Заправка Торчин овочева з морквою, цибулею 180г", "carrot")
    assert not menu.matches_ingredient("Баклажани «Ніжин» в аджиці 450г", "eggplant")
    assert menu.matches_ingredient("Філе куряче охолоджене 1 кг", "chicken_fillet") and menu.matches_ingredient("Ніжне філе курчати", "chicken_fillet")


def test_canned_salmon_is_not_fresh_salmon():
    assert not menu.matches_ingredient("Лосось Riga Extra атлантич в олії з лимоном 120г", "salmon")
    assert not menu.matches_ingredient("Лосось Riga Extra атлантич в олії з лимоном 120г", "lemon")


def test_all_recipes_pass_audit():
    """Кожен рецепт каталогу валідний (tools/recipe_audit.py): продукти з довідника, розумні кількості, час і калорії,
    кроки є, без дублів назв, позначки правдиві, продукти зі списку згадано в кроках і навпаки."""
    import sys
    sys.path.insert(0, "tools")
    import recipe_audit
    errors, warns = recipe_audit.audit(menu.RECIPES)
    assert not errors, errors[:10]
    assert not warns, warns[:10]
    assert all("швидко" not in r.likes or r.minutes <= 30 for r in menu.RECIPES)


def test_nutrition_per_portion():
    """КБЖУ порції: таблиця Б/Ж/В узгоджена з ккал (4·Б + 9·Ж + 4·В), є в кожного рецепта, числа правдоподібні."""
    for k, (p, f, c) in menu.MACROS.items():
        assert abs(4 * p + 9 * f + 4 * c - menu.KCAL[k]) <= max(5, 0.15 * menu.KCAL[k]), k
    assert set(menu.MACROS) >= set(menu.KCAL)
    by = menu.RECIPE_BY_ID
    for r in menu.RECIPES:
        n = menu.nutrition(r)
        assert n and n["kcal"] == menu.kcal_per_portion(r), r.id
        assert abs(4 * n["p"] + 9 * n["f"] + 4 * n["c"] - n["kcal"]) <= max(40, 0.2 * n["kcal"]), r.id
        assert 40 <= n["kcal"] <= 1100, r.id                         # порція, а не каструля
    om = menu.nutrition(by["omelette"])
    assert om["p"] >= 12 and om["c"] < 10                              # омлет — білки, майже без вуглеводів
    assert menu.nutrition(by["borscht"])["kcal"] <= 600                # борщ — 4 порції, не 8


def test_daily_norm_and_kcal_fit():
    """Денна норма (Міффлін — Сан-Жеор × активність × мета) і підбір страв під неї."""
    f = dict(sex="f", age=32, height=165, weight=68, activity="light", goal="lose")
    n = menu.daily_norm(f)
    assert 1500 <= n["kcal"] <= 1750 and n["p"] == round(1.8 * 68)
    assert abs(4 * n["p"] + 9 * n["f"] + 4 * n["c"] - n["kcal"]) < 15
    m = menu.daily_norm(dict(f, sex="m", goal="keep", activity="mid", weight=80, height=180))
    assert m["kcal"] > n["kcal"] + 800
    assert menu.daily_norm(dict(f, age=8)) is None and menu.daily_norm({}) is None and menu.daily_norm(dict(f, sex="x")) is None
    assert menu.daily_norm(dict(f, weight=40, height=150, age=80, activity="low"))["kcal"] == 1200   # безпечний мінімум
    assert menu.meal_target(n, meal="breakfast") < menu.meal_target(n, meal="dinner")
    by = menu.RECIPE_BY_ID
    light, heavy = by["s-vitamin"], by["kyiv-cutlets"]
    assert menu.kcal_fit(heavy, n, "lose") < menu.kcal_fit(heavy, n, "keep") < 0
    assert menu.kcal_fit(by["omelette"], None) == 0.0


def test_norm_shifts_week_menu():
    """«Схуднути» — у меню тижня немає надто ситних страв; «набрати» — середні калорії вищі."""
    import statistics
    from productcart import planner
    from productcart.sources import demo
    from productcart.models import Profile
    offs = planner.merge_nearby(demo.load())
    lose = dict(sex="f", age=32, height=165, weight=68, activity="light", goal="lose")
    gain = dict(sex="m", age=25, height=185, weight=75, activity="high", goal="gain")
    kc = lambda b: [menu.kcal_per_portion(d.recipe) for d in menu.plan(offs, Profile(household=2, body=b), dinners=7).dishes]
    target = menu.meal_target(menu.daily_norm(lose))
    assert max(kc(lose)) <= target * 1.3
    assert statistics.mean(kc(gain)) > statistics.mean(kc({})) + 100


def test_cookmode_step_chips():
    """Покроковий режим (аудит UX 3A): до кроку — продукти, названі в ньому, з кількістю на порції; «вдвічі більше води» → «Вода»;
    «посоліть» ≠ олія, «томатну пасту» ≠ макарони."""
    from productcart.web.app import step_chips
    r = menu.RECIPE_BY_ID["chicken-zucchini"]
    chips = step_chips(r.steps, {k: q / 2 for k, q in r.ingredients.items()})
    assert [(c["n"], c["q"]) for c in chips[0]] == [("Рис", "150 г"), ("Вода", "300 мл")]
    assert [c["n"] for c in chips[2]] == ["Кабачок"]                       # «посоліть» — не олія
    assert [c["n"] for c in step_chips(["Додайте томатну пасту."], {"pasta": 300, "tomato_paste": 70})[0]] == ["Томатна паста"]
    assert [c["n"] for c in step_chips(["Відваріть пасту 8–10 хвилин."], {"pasta": 300})[0]] == ["Макарони"]
