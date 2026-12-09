"""Що надсилати push-сповіщенням: обрані слова з порогом знижки, великі знижки на звичні покупки, без повторів."""
from productcart.models import Offer, Profile
from productcart.web import alerts


def test_watch_threshold():
    p = Profile(watch=["кава", "чай"], watch_min={"кава": 20})
    offers = [Offer(chain="silpo", name="Кава мелена", price=90, old_price=100, product_id="a"),   # −10%
              Offer(chain="silpo", name="Чай чорний", price=90, old_price=100, product_id="b"),
              Offer(chain="silpo", name="Кава зернова", price=70, old_price=100, product_id="c")]   # −30%
    got = {o.product_id: why for o, why in alerts.pick_deals(offers, p, set())}
    assert set(got) == {"b", "c"} and got["c"] == "обране: кава, від 20%"


def test_matching_and_no_repeats():
    p = Profile(watch=["кава"], regulars=["сир"])
    offers = [Offer(chain="silpo", name="Какао Nesquik", price=50, old_price=100, product_id="a"),
              Offer(chain="silpo", name="Кава мелена", price=90, old_price=100, product_id="b"),
              Offer(chain="silpo", name="Сир твердий", price=90, old_price=100, product_id="c"),
              Offer(chain="silpo", name="Сирок глазурований", price=50, old_price=100, product_id="d")]
    got = [o.product_id for o, _ in alerts.pick_deals(offers, p, set())]
    assert got == ["d", "b"]           # какао ≠ кава; сир лише з великою знижкою
    assert [o.product_id for o, _ in alerts.pick_deals(offers, p, {alerts.offer_key(offers[1])})] == ["d"]
    assert alerts.deals_short(alerts.pick_deals(offers, p, set())).startswith("Сирок глазурований −50%")
