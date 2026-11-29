"""Кошик «Сільпо»: повторне замовлення не дублює товари, а «Rate limit exceeded» — пауза й повтор."""
import asyncio

from productcart.sources import silpo_cart as sc


def _cart():
    return sc.CartState(cart_id="c1", branch_id="b", company_id="co", delivery_type=None, slot_start=None, slot_end=None,
                        products={"p1": 2.0, "p2": 1.0}, line_ids={"p1": "L1", "p2": "L2"})


def _found():
    w = sc.Want("k", "x", 1, "шт")
    return [(w, "p1", 2.0, "Фарш", False), (w, "p2", 3.0, "Рис", False), (w, "p3", 1.0, "Морква", False)]


def test_already_enough_untouched_and_retry(monkeypatch):
    monkeypatch.setattr(sc, "RATE_WAITS", (0, 0, 0))
    calls, fails = [], {"silpo_update_cart_products": 2}

    async def tool_schema(call, name):
        return {"properties": {"products": {"items": {"properties": {"id": {}, "quantity": {}}}}}}
    monkeypatch.setattr(sc, "tool_schema", tool_schema)

    async def call(name, args):
        calls.append((name, args))
        if fails.get(name):
            fails[name] -= 1
            raise RuntimeError("Error in update-cart-products: Rate limit exceeded. Please wait and try again.")
        return {}

    asyncio.run(sc.add_to_cart(call, _cart(), _found(), top_up=True))
    adds = [a for n, a in calls if n == "silpo_add_cart_products"]
    ups = [a for n, a in calls if n == "silpo_update_cart_products"]
    assert [p["productId"] for p in adds[0]["products"]] == ["p3"]          # нове — додали
    assert len(ups) == 3                                                    # двічі ліміт, утретє вдалося
    assert ups[-1]["products"] == [{"id": "L2", "quantity": 3.0}]           # p1 (уже 2) не чіпали; p2: до 3, а не 1+3


def test_rate_limit_gives_up(monkeypatch):
    monkeypatch.setattr(sc, "RATE_WAITS", (0, 0, 0))

    async def call(name, args):
        raise RuntimeError("Rate limit exceeded")
    try:
        asyncio.run(sc._calm(call, "silpo_add_cart_products", {}))
    except RuntimeError as e:
        assert sc.is_rate_limit(e)
    else:
        raise AssertionError("мало впасти")
