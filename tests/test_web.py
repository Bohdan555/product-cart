"""Повний шлях на сайті з підробленим «Сільпо»: реєстрація → профіль → підключення → магазин → список."""
import contextlib
import re
import json
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from fastapi.testclient import TestClient

from productcart.web.app import create_app
from test_silpo import FakeMCP


class FakeGateway:
    def __init__(self):
        self.refreshed = 0

    def authorize_url(self, state, challenge):
        return f"https://mcp.silpo.test/authorize?state={state}&code_challenge={challenge}"

    def exchange(self, code, verifier):
        assert code == "good-code" and len(verifier) >= 43
        return {"access_token": "AT-secret-123", "refresh_token": "RT", "expires_in": 3600, "obtained_at": 10**10}

    def refresh(self, tokens):
        self.refreshed += 1
        return dict(tokens, access_token="AT-new")

    @contextlib.asynccontextmanager
    async def session(self, access_token):
        assert access_token.startswith("AT-")
        yield FakeMCP()


import os

PG_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG_URL else []))
def client(tmp_path, request):
    if request.param == "postgres":
        import psycopg
        with psycopg.connect(PG_URL, autocommit=True) as c:
            c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        target = PG_URL
    else:
        target = str(tmp_path / "web.db")
    app = create_app(db_path=target, app_secret="x" * 32, base_url="http://test", gateway=FakeGateway())
    with TestClient(app, follow_redirects=False) as c:
        yield c


def link_silpo(c, token, offers=None):
    """Підключає «Сільпо» (фейковий шлюз), обирає магазин b1 і кладе в його кеш акції (за замовчуванням — демо-набір)."""
    from productcart.sources import demo as _demo
    from productcart.web import security as _sec
    r = c.post("/silpo/connect", data={"csrf": token})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
    c.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Франка"})
    c.app.state.conn.execute("""INSERT INTO offers_cache (chain, store_id, fetched_at, data) VALUES ('silpo', 'b1', ?, ?)
                                ON CONFLICT(chain, store_id) DO UPDATE SET fetched_at=excluded.fetched_at, data=excluded.data""",
                             (_sec.iso(_sec.now()), json.dumps([o.to_dict() for o in (offers or _demo.load())], ensure_ascii=False)))


def csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def register(c, email="a@b.ua"):
    r = c.post("/register", data={"email": email, "password": "password123", "agree": "1"})
    assert r.status_code == 303 and r.headers["location"] == "/start"
    return csrf(c.get("/profile").text)


def test_register_validation_and_login(client):
    r = client.post("/register", data={"email": "bad", "password": "password123", "agree": "1"})
    assert r.status_code == 400 and "email" in r.text
    register(client)
    r = client.post("/register", data={"email": "a@b.ua", "password": "password123", "agree": "1"})
    assert "уже зареєстровано" in r.text
    client.cookies.clear()
    assert client.post("/login", data={"email": "a@b.ua", "password": "wrong-pass"}).status_code == 400
    assert client.post("/login", data={"email": "A@B.ua", "password": "password123"}).headers["location"] == "/list"


def test_pages_require_login(client):
    for path in ("/profile", "/silpo"):
        assert client.get(path).headers["location"] == "/login"


def test_health_consent_and_csrf(client):
    token = register(client)
    data = {"csrf": token, "name": "Я", "household": "2", "diets": "no_lactose", "regulars": "молоко, кава зернова"}
    r = client.post("/profile", data=data)
    assert r.status_code == 400 and "згоду" in r.text
    assert client.post("/profile", data=dict(data, csrf="forged")).status_code == 400
    r = client.post("/profile", data=dict(data, health_consent="1"))
    assert r.status_code == 303 and r.headers["location"] == "/me?saved=1"
    assert "Акції видно після підключення" in client.get("/list").text
    link_silpo(client, token)
    page, rejected = client.get("/list").text.split('<details style="margin-top:20px">')
    assert "Молоко 2,5% 900 г" not in page and "безлактозне" in page
    assert "Молоко 2,5% 900 г — без лактози" in rejected


def test_silpo_connect_store_list_disconnect(client):
    token = register(client)
    client.post("/profile", data={"csrf": token, "regulars": "кава зернова", "min_discount": "10"})
    r = client.get("/auth/silpo/callback", params={"code": "good-code", "state": "unknown"})
    assert "застаріла" in unquote(r.headers["location"])
    r = client.post("/silpo/connect", data={"csrf": token})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
    assert r.headers["location"] == "/silpo"

    # токени зберігаються лише зашифрованими
    row = client.app.state.conn.execute("SELECT tokens_enc FROM silpo_links").fetchone()
    assert "AT-secret-123" not in row["tokens_enc"]

    assert "Визначити моє місце" in client.get("/list").text
    near = client.get("/silpo", params={"lat": "50.45", "lon": "30.52"}).text
    assert "Найближчі до вас" in near and "км" in near
    ip = client.get("/silpo", headers={"x-vercel-ip-latitude": "50.45", "x-vercel-ip-longitude": "30.52",
                                       "x-vercel-ip-city": "Kyiv"}).text
    assert "приблизно за вашою мережею (Kyiv)" in ip
    page = client.get("/silpo", params={"city": "Київ"}).text
    assert "Київ, вул. Івана Франка, 1" in page
    r = client.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Київ, вул. Івана Франка, 1"})
    page = client.get(r.headers["location"]).text
    assert "Кава зернова Арабіка 1кг" in page and "демо" not in page and "ви купуєте «кава зернова»" in page

    client.post("/silpo/disconnect", data={"csrf": token})
    assert "Підключити «Сільпо»" in client.get("/silpo").text


@pytest.mark.parametrize("backend", ["sqlite"] + (["postgres"] if PG_URL else []))
def test_analytics_clicks_and_admin_stats(tmp_path, monkeypatch, backend):
    monkeypatch.setenv("ADMIN_EMAILS", "owner@test.ua")
    target = str(tmp_path / "web.db")
    if backend == "postgres":
        import psycopg
        with psycopg.connect(PG_URL, autocommit=True) as pc:
            pc.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        target = PG_URL
    app = create_app(db_path=target, app_secret="y" * 32, base_url="http://test", gateway=FakeGateway())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c, "user@test.ua")
        c.post("/profile", data={"csrf": token, "regulars": "кава зернова", "min_discount": "10"})
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        c.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Київ, Франка"})
        page = c.get("/list").text
        go = re.search(r'href="(/go\?[^"]+)"', page).group(1).replace("&amp;", "&")
        r = c.get(go)
        assert r.status_code == 302 and r.headers["location"].startswith("https://silpo.ua/product/")
        # підробка адреси переходу не працює (немає відкритого редіректу)
        assert c.get(go.replace("silpo.ua", "evil.example")).status_code == 400
        # звичайний користувач статистику не бачить
        assert c.get("/admin/stats").status_code == 403
        c.cookies.clear()
        r = c.get("/admin/stats")                                   # без входу — на вхід, а після входу назад
        assert r.status_code == 303 and r.headers["location"] == "/login?admin=1" and c.cookies.get("after_login")
        assert "Вхід в адмінку" in c.get("/login?admin=1").text
        c.cookies.clear()
        token = register(c, "owner@test.ua")
        c.post("/logout", data={"csrf": token})
        c.get("/admin/stats")
        r = c.post("/login", data={"email": "owner@test.ua", "password": "password123"})
        assert r.headers["location"] == "/admin/stats"
        token = csrf(c.get("/profile").text)
        c.post("/recipe/vote", data={"csrf": token, "id": "flotski", "vote": "down"})
        page = c.get("/admin/stats").text
        assert "Рецепти: оцінки" in page and "Макарони по-флотськи" in page and "<td>-1</td>" in page
        assert "Статистика" in page and "Перейшли на товар" in page and "Користувачі" in page and "Використання функцій" in page and "Шлях «Сьогодні»" in page
        assert "u•••r@test.ua" in page and "Завантажити CSV" in page                   # пошта прихована, поки не торкнешся
        csvt = c.get("/admin/users.csv").text
        assert "user@test.ua" in csvt and "owner@test.ua" in csvt and "diets" not in csvt
        st = __import__("productcart.web.analytics", fromlist=["stats"]).stats(app.state.conn)
        assert st["users_total"] == 2 and st["clicks_30"] == 1 and st["silpo_linked"] == 1
        assert [f["users"] for f in st["funnel"]] == [2, 1, 1, 1, 1, 1]
        c.get("/today/dishes", params={"have": "eggs", "t": "30", "n": "2"})
        c.cookies.clear(); c.get("/today/dishes", params={"have": "eggs", "t": "30", "n": "2"})     # гість
        ft = __import__("productcart.web.analytics", fromlist=["features"]).features(app.state.conn)
        today = next(f for f in ft["items"] if f["key"] == "today")
        assert today["n30"] == 2 and today["n7"] == 2 and today["users"] == 1 and today["guest_pct"] == 50
        assert ft["flows"][0]["steps"][0]["events"] == 2



def test_nearby_stores_within_radius(client):
    token = register(client)
    client.post("/profile", data={"csrf": token, "regulars": "кава зернова", "min_discount": "10", "radius_km": "1"})
    r = client.post("/silpo/connect", data={"csrf": token})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    client.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
    # без згоди місце не зберігаємо
    client.post("/location", data={"csrf": token, "lat": "50.4421", "lon": "30.5123"})
    assert "Визначити моє місце" in client.get("/list").text
    client.post("/location", data={"csrf": token, "lat": "50.4421", "lon": "30.5123", "consent": "1"})
    page = client.get("/list").text
    # у радіусі 1 км — b1 (Франка) і b4 (Хрещатик), b5 (Перемоги) далеко
    assert "вул. Івана Франка, 1" in page and "вул. Хрещатик, 2" in page and "Перемоги" not in page.split("<details")[0]
    assert "ще в 1 поруч" in page
    # профіль зберігає округлене місце, повторне збереження анкети його не стирає
    client.post("/profile", data={"csrf": token, "regulars": "кава зернова", "radius_km": "0.3"})
    assert "Визначити моє місце" not in client.get("/list").text  # анкета не стерла збережене місце
    client.post("/location", data={"csrf": token, "lat": "50.452", "lon": "30.530", "consent": "1"})  # ~1 км від найближчого
    page = client.get("/list").text
    assert "найближчий" in page  # у 300 м магазинів немає → беремо найближчий
    client.post("/location/clear", data={"csrf": token})
    assert "Визначити моє місце" in client.get("/list").text


def test_buy_prices_read_right_with_voiceover(client):
    """Аудит UX (P0): стара й нова ціна не злипаються для VoiceOver («9652 ₴») — перед старою «було», перед новою «зараз»."""
    register(client)
    client.get("/menu")
    buy = client.get("/buy").text
    assert '<s><span class="sr-only">, було </span>' in buy and '<span class="sr-only">, зараз </span>' in buy
    assert not re.search(r"<s>\d", buy)                       # жодної «голої» старої ціни


def test_menu_page_and_settings(client):
    token = register(client)
    r = client.get("/menu")
    assert r.status_code == 200 and "Тиждень" in r.text and " · демо" in r.text and 'href="/buy"' in r.text
    assert r.text.count('<li class="eat-row') == 5 and "Як готувати" in r.text and 'id="list"' not in r.text
    assert 'id="list"' in client.get("/buy").text and "Кошик" in client.get("/buy").text
    assert client.post("/menu/settings", data={"csrf": "bad", "dinners": "3"}).status_code == 400
    assert client.post("/menu/settings", data={"csrf": token, "dinners": "3"}).status_code == 303
    assert client.post("/menu/settings", data={"csrf": token, "max_minutes": "30"}).status_code == 303
    assert client.post("/menu/settings", data={"csrf": token, "people": "2"}).status_code == 303
    html = client.get("/menu").text
    assert html.count('<li class="eat-row') == 3 and 'id="wkDays"' in html
    titles = re.findall(r'<span class="eat-t"><b>([^<]+)</b>', html)
    r = client.post("/menu/swap", data={"csrf": token, "i": "1"})
    assert r.status_code == 303 and r.headers["location"] == "/menu?swapped=1#d1"
    after = re.findall(r'<span class="eat-t"><b>([^<]+)</b>', client.get("/menu").text)
    assert after[0] == titles[0] and after[1] != titles[1] and after[2] == titles[2]
    # «закінчилось» додає запас у кошик і повертається назад
    key = re.search(r'name="key" value="([a-z_]+)"', client.get("/buy").text).group(1)
    client.post("/menu/pantry", data={"csrf": token, "key": key})
    buy = client.get("/buy").text
    assert f'data-buy="{key}"' in buy and f'data-pantry="{key}"' not in buy       # тепер — у кошику з галочкою
    assert client.post("/menu/pantry", data={"csrf": token, "key": "evil"}).status_code == 400
    # збереження профілю не скидає меню
    client.post("/profile", data={"csrf": token, "household": "2", "min_discount": "10"})
    assert re.findall(r'<span class="eat-t"><b>([^<]+)</b>', client.get("/menu").text) == after
    assert client.get("/photos").status_code == 200


def test_landing_and_guest_menu(client):
    r = client.get("/")
    assert r.status_code == 200 and 'href="/today"' in r.text and "'/menu'" in r.text and "Що готуємо?" in r.text   # головна за дизайном: перемикачі + «Готувати»
    assert "прототип" not in r.text and 'href="/me"' in r.text
    assert client.get("/week").headers["location"] == "/menu"
    assert client.get("/today").status_code == 200
    # гість відкриває меню без реєстрації, на демо-цінах
    r = client.get("/menu")
    assert r.status_code == 200 and " · демо" in r.text and "pc_guest" in client.cookies
    assert client.post("/menu/settings", data={"people": "4"}).headers["location"] == "/menu"
    assert client.post("/menu/settings", data={"dinners": "3"}).status_code == 303
    assert client.get("/menu").text.count('<li class="eat-row') == 3
    first = re.search(r'id="rec0".*?<h3[^>]*>([^<]+)<', client.get("/menu").text, re.S)
    assert client.post("/menu/swap", data={"i": "0"}).headers["location"].startswith("/menu?swapped=0")
    after = re.search(r'id="rec0".*?<h3[^>]*>([^<]+)<', client.get("/menu").text, re.S)
    if first and after:
        assert first.group(1) != after.group(1)
    # підроблена cookie гостя не ламає сторінку
    client.cookies.set("pc_guest", "garbage")
    assert client.get("/menu").status_code == 200
    # після реєстрації налаштування гостя переходять у профіль
    client.cookies.clear()
    client.post("/menu/settings", data={"people": "5"})
    register(client)
    assert "pc_guest" not in client.cookies
    assert 'href="/register">Увійти' not in client.get("/menu").text
    assert '<output>5</output>' in client.get("/menu").text


def test_static_is_cacheable(client):
    r = client.get("/static/style.css")
    assert r.status_code == 200 and "s-maxage" in r.headers["cache-control"]
    assert "/static/style.css?v=" in client.get("/").text


class FakeGoogle:
    enabled = True

    def __init__(self, email="g@gmail.com", verified=True):
        self.email, self.verified = email, verified

    def authorize_url(self, state, challenge):
        return f"https://accounts.google.test/auth?state={state}&code_challenge={challenge}"

    def exchange(self, code, verifier):
        assert code == "g-code" and len(verifier) >= 43
        return {"email": self.email, "email_verified": self.verified, "sub": "123"}


def google_client(tmp_path, **kw):
    app = create_app(db_path=str(tmp_path / "g.db"), app_secret="x" * 32, base_url="http://test",
                     gateway=FakeGateway(), google=FakeGoogle(**kw))
    return TestClient(app, follow_redirects=False)


def google_login(c, code="g-code"):
    r = c.get("/auth/google")
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    return c.get(f"/auth/google/callback?code={code}&state={state}")


def test_google_signup_login_and_guards(tmp_path):
    with google_client(tmp_path) as c:
        assert "Увійти через Google" in c.get("/login").text
        c.post("/menu/settings", data={"people": "4"})           # гість налаштував меню
        r = google_login(c)
        assert r.status_code == 303 and r.headers["location"] == "/start"
        assert 'value="4"' in c.get("/menu").text                  # налаштування гостя збереглись
        c.cookies.clear()
        assert google_login(c).headers["location"] == "/list"      # повторний вхід — той самий профіль
        c.cookies.clear()
        r = c.post("/login", data={"email": "g@gmail.com", "password": "whatever1"})
        assert r.status_code == 400 and "через Google" in r.text   # паролем у Google-профіль не зайти
        # підроблений state
        c.get("/auth/google")
        assert c.get("/auth/google/callback?code=g-code&state=evil").status_code == 400
        assert c.get("/auth/google/callback?error=access_denied").status_code == 400


def test_google_links_existing_and_rejects_unverified(tmp_path):
    with google_client(tmp_path, email="a@b.ua") as c:
        register(c)
        c.cookies.clear()
        assert google_login(c).headers["location"] == "/list"
    with google_client(tmp_path / "x", email="n@b.ua", verified=False) as c:
        (tmp_path / "x").mkdir(exist_ok=True)
        assert google_login(c).status_code == 400


def test_google_hidden_without_keys(client):
    assert "Google" not in client.get("/login").text
    assert client.get("/auth/google").headers["location"] == "/login"


def test_menu_to_silpo_cart(tmp_path):
    from test_silpo_cart import EditMCP
    shared = EditMCP(existing={"other": 1})

    class Combined(FakeMCP):
        async def __call__(self, name, args):
            if "cart" in name or name == "silpo_find_products_batch":
                return await shared(name, args)
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Combined()

    app = create_app(db_path=str(tmp_path / "c.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c)
        assert 'href="/silpo">Замовити в «Сільпо»' in c.get("/buy").text               # без «Сільпо» — пропозиція підключити
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        c.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Франка"})
        assert 'action="/menu/silpo-cart"' in c.get("/buy").text
        api = c.get("/api/v1/silpo").json()                                     # застосунок: стан «Сільпо»
        assert api["linked"] is True and api["store_id"] == "b1" and api["store_title"] == "Франка" and api["stores"] == []
        r = c.get("/silpo/connect/app", params={"csrf": token})                 # вхід із застосунку — те саме, що POST
        assert r.status_code in (302, 303) and "state=" in r.headers["location"]
        assert c.get("/silpo/connect/app", params={"csrf": "bad"}).status_code == 400
        r = c.post("/menu/silpo-cart", data={"csrf": token, "bought": ""})
        assert "вже 1 товар" in r.text and 'name="confirm"' in r.text   # попередження про наявний кошик
        assert shared.items == {"other": 1}                            # до підтвердження нічого не змінено
        pk = c.get("/silpo/cart/peek").json()
        assert pk["n"] == 1 and len(pk["sample"]) <= 3                  # шторка «прибрати чи додати» знає, що лежить
        assert 'id="shOrder"' in c.get("/buy").text and 'class="scart"' in c.get("/buy").text
        r = c.post("/menu/silpo-cart", data={"csrf": token, "bought": "", "confirm": "1"})
        # одразу «Готово» з оплатою, без проміжної сторінки кошика
        assert r.status_code == 200 and "Оплатити в «Сільпо»" in r.text and "https://silpo.ua/pay/c1" in r.text and "pc_cart_n" in c.cookies
        cart_page = c.get("/silpo/cart").text
        assert "Оплатити в «Сільпо»" in cart_page and "https://silpo.ua/pay/c1" in cart_page and "hcart" in cart_page
        assert shared.items["other"] == 1 and len(shared.items) > 1
        cook = c.get("/cook").text
        assert cook.count('class="eat-row"') == 5 and "з меню тижня" in cook        # рецепти тижня збережено
        assert c.post("/menu/silpo-cart", data={"csrf": "bad"}).status_code == 400
        # «Прибрати й покласти лише список»: старе з кошика «Сільпо» зникає, список — у кошику
        n_list = len(shared.items) - 1
        r = c.post("/menu/silpo-cart", data={"csrf": token, "bought": "", "mode": "replace"})
        assert r.status_code == 200 and "Оплатити в «Сільпо»" in r.text
        assert "other" not in shared.items and len(shared.items) == n_list
        assert any(n == "silpo_clear_shopping_cart" for n, _ in shared.calls)
        # «Залишити й додати»: нічого не видаляє й не дублює
        shared.items["other"] = 1
        before = dict(shared.items)
        r = c.post("/menu/silpo-cart", data={"csrf": token, "bought": "", "mode": "add"})
        assert r.status_code == 200 and shared.items == before
        # застосунок: json=1 — відповідь даними (кількість, оплата), а не сторінкою
        r = c.post("/menu/silpo-cart", data={"csrf": token, "bought": "", "mode": "add", "json": "1"})
        j = r.json()
        assert r.status_code == 200 and j["ok"] and j["count"] == len(shared.items) and j["checkout"] == "https://silpo.ua/pay/c1"
        assert c.post("/menu/silpo-cart", data={"csrf": "bad", "json": "1"}).status_code == 400


def test_silpo_cart_view(tmp_path):
    from test_silpo_cart import CartMCP
    shared = CartMCP(existing={"other": 1, "huge": 56.3})

    class Combined(FakeMCP):
        async def __call__(self, name, args):
            if "cart" in name:
                return await shared(name, args)
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Combined()

    app = create_app(db_path=str(tmp_path / "v.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c)
        assert "Підключити «Сільпо»" in c.get("/silpo/cart").text          # без «Сільпо» — пропозиція підключити
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        page = c.get("/silpo/cart").text
        assert "товар other" in page and "У кошику 2 товари" in page and "https://silpo.ua/pay/c1" in page
        assert "Підозріло багато" in page                                 # 56,3 шт штучного — підсвічуємо
        assert "Мій кошик у «Сільпо»" in c.get("/silpo").text


def test_silpo_cart_edit(tmp_path):
    from test_silpo_cart import EditMCP
    shared = EditMCP(existing={"meat": 56.3, "eggs": 2})

    class Combined(FakeMCP):
        async def __call__(self, name, args):
            if "cart" in name:
                return await shared(name, args)
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Combined()

    app = create_app(db_path=str(tmp_path / "e.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c)
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        assert "Прибрати" in c.get("/silpo/cart").text
        r = c.post("/silpo/cart/change", data={"csrf": token, "line": "line-meat", "action": "set", "quantity": "0,5"})
        assert r.status_code == 303 and shared.items["meat"] == 0.5
        c.post("/silpo/cart/change", data={"csrf": token, "line": "line-eggs", "action": "remove", "quantity": "0"})
        assert "eggs" not in shared.items
        assert c.post("/silpo/cart/change", data={"csrf": token, "line": "x", "action": "set", "quantity": "999"}).status_code == 400
        assert c.post("/silpo/cart/change", data={"csrf": "bad", "line": "x", "action": "remove"}).status_code == 400


def test_silpo_cart_clear_and_count(tmp_path):
    from test_silpo_cart import EditMCP
    shared = EditMCP(existing={"meat": 0.5, "eggs": 2, "milk": 1})

    class Combined(FakeMCP):
        async def __call__(self, name, args):
            if "cart" in name:
                return await shared(name, args)
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Combined()

    app = create_app(db_path=str(tmp_path / "k.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        assert c.get("/silpo/cart/count").json() == {"n": None}           # гість
        token = register(c)
        assert c.get("/silpo/cart/count").json() == {"n": None}           # без «Сільпо»
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        assert c.get("/silpo/cart/count").json() == {"n": 3}
        assert 'id="hcartN"' in c.get("/menu").text and ">3</b>" in c.get("/menu").text   # цифра з cookie
        assert "Очистити кошик" in c.get("/silpo/cart").text
        r = c.post("/silpo/cart/clear", data={"csrf": token})
        assert r.headers["location"] == "/silpo/cart?cleared=1" and shared.items == {}
        assert c.get("/silpo/cart/count").json() == {"n": 0}
        assert "Кошик очищено" in c.get("/silpo/cart?cleared=1").text
        assert c.post("/silpo/cart/clear", data={"csrf": "bad"}).status_code == 400


def test_profile_wizard_extras(tmp_path):
    from productcart.sources import silpo as S

    class Hist(FakeMCP):
        async def __call__(self, name, args):
            if name == "silpo_get_my_online_orders":
                return {"orders": [{"items": [{"name": "Молоко Яготинське 2,6% 900г", "quantity": 1, "brand": "Яготинське"},
                                              {"name": "Яйця курячі С1 10шт", "quantity": 1}]} for _ in range(3)]}
            if name == "silpo_get_my_offline_orders":
                return {"receipts": [{"products": [{"name": "Банани", "price": 50}, {"name": "Пакет-майка", "price": 2}]}]}
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Hist()

    app = create_app(db_path=str(tmp_path / "w.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c)
        page = c.get("/profile").text
        assert "Обмеження в харчуванні" in page and "Сім&#39;я й час" in page and 'id="fillBtn"' not in c.get("/profile/diets").text
        assert c.get("/profile/silpo-hints").status_code == 409
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        assert 'id="fillBtn"' in c.get("/profile/diets").text
        h = c.get("/profile/silpo-hints").json()
        assert h["household"] == 3 and h["diets"] == ["no_gluten", "vegetarian"]
        assert h["regulars"][:2] == ["молоко", "яйця курячі"] and "пакет-майка" not in h["regulars"]
        assert h["brands"] == ["Яготинське"] and h["orders"] == 4
        # живий підсумок: без згоди, нічого не зберігає
        d = c.post("/profile/preview", data={"csrf": token, "household": "2", "dislikes": "meat", "dish_dislikes": "plov"}).json()
        assert d["matched"] >= 1 and d["per_portion"] and d["dishes"] >= 1
        assert c.post("/profile/preview", data={"csrf": "bad"}).status_code == 400
        # «не моє» прибирає страву з меню
        c.post("/profile", data={"csrf": token, "household": "2", "dish_dislikes": "syrnyky,omelette", "dish_likes": "plov"})
        menu_page = c.get("/menu").text
        assert "Сирники" not in menu_page and "Омлет" not in menu_page
        # коротка анкета не скидає решту: сім'я лишається 2, обмеження й регулярні — з форми
        c.post("/profile", data={"csrf": token, "_f": ["diets", "regulars", "min_discount"], "regulars": "кава",
                                 "min_discount": "20"})
        me = c.get("/me").text
        assert "2 людини" in me and "немає" in me
    assert S.generic_name("Сир твердий Гауда 45%") == "сир твердий"


def test_stale_offers_shown_then_refreshed(client):
    token = register(client)
    r = client.post("/silpo/connect", data={"csrf": token})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    client.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
    client.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Франка"})
    assert "Кава зернова" in client.get("/list").text                     # перший раз — свіжо з «Сільпо»
    conn = client.app.state.conn
    conn.execute("UPDATE offers_cache SET fetched_at='2000-01-01T00:00:00+00:00'")
    page = client.get("/list").text
    assert 'id="staleNote"' not in page                                    # старше тижня — не показуємо, тягнемо заново
    conn.execute("UPDATE offers_cache SET fetched_at=?", ((__import__("datetime").datetime.now(__import__("datetime").timezone.utc)
                  - __import__("datetime").timedelta(hours=10)).isoformat(),))
    page = client.get("/list").text
    assert 'id="staleNote"' in page and "Кава зернова" in page              # 10 год — показуємо одразу й оновлюємо фоном
    assert client.post("/offers/refresh", data={"csrf": token}).json()["ok"] is True
    assert 'id="staleNote"' not in client.get("/list").text
    assert client.post("/offers/refresh", data={"csrf": "bad"}).status_code == 400


def test_turbo_and_fonts_cached(client):
    html = client.get("/").text
    assert "/static/vendor/turbo-8.0.12.js" in html and "fonts.googleapis" not in html
    assert "immutable" in client.get("/static/fonts/onest-cyrillic-wght-normal.woff2").headers["cache-control"]
    assert "app;dur=" in client.get("/login").headers["server-timing"]


def test_deals_need_own_silpo(client):
    """Акції — лише з власним підключеним «Сільпо»: гостю й непідключеному — запрошення, без товарів і демо."""
    r = client.get("/list")
    assert r.status_code == 200 and "Акції видно після підключення" in r.text and 'href="/register">Увійти' in r.text
    assert 'class="pcard"' not in r.text and client.get("/list?page=2&partial=1").text == ""
    assert "Гарячі акції" not in client.get("/").text
    token = register(client)
    page = client.get("/list").text
    assert 'action="/silpo/connect"' in page and 'class="pcard"' not in page


def test_onboarding_start_and_auto_store(client):
    token = register(client)
    page = client.get("/start").text
    assert "Підключити «Сільпо»" in page and "Пропустити" in page
    r = client.post("/silpo/connect", data={"csrf": token})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    # «Сільпо» повертає людину з Києва — магазин і склад сім'ї підтягуються самі
    r = client.get("/auth/silpo/callback", params={"code": "good-code", "state": state},
                   headers={"x-vercel-ip-latitude": "50.44", "x-vercel-ip-longitude": "30.51"})
    assert r.headers["location"] == "/menu?ready=1"
    link = client.app.state.conn.execute("SELECT store_id FROM silpo_links").fetchone()
    assert link["store_id"] == "b1"
    assert "✓ Готово" in client.get("/menu?ready=1").text
    assert "3 людини" in client.get("/me").text                        # сім'я з «Сільпо»
    assert client.get("/start").headers["location"] == "/menu"         # уже підключено — одразу в меню


def test_cart_tab_for_guest(client):
    page = client.get("/silpo/cart").text
    assert 'href="/register">Увійти' in page and 'href="/buy"' in client.get("/").text   # вкладка «Кошик» — список покупок


def test_add_deal_to_silpo_cart(tmp_path):
    from test_silpo_cart import CartMCP
    shared = CartMCP(existing={"other": 1})

    class Combined(FakeMCP):
        async def __call__(self, name, args):
            if name == "silpo_find_products_batch":        # перевірка наявності шукає з вікном магазину
                return await shared(name, dict(args, deliveryType="SelfPickup"))
            if "cart" in name:
                return await shared(name, args)
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Combined()

    app = create_app(db_path=str(tmp_path / "a.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        assert c.post("/silpo/cart/add", data={"pid": "p1"}).json()["go"] == "/register"
        token = register(c)
        assert c.post("/silpo/cart/add", data={"csrf": token, "pid": "p1"}).json()["go"] == "/silpo"
        assert "Акції видно після підключення" in c.get("/list").text           # без «Сільпо» акцій немає
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        c.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Франка"})
        assert 'data-pid="p2"' in c.get("/list").text                              # справжні акції — кнопка в кошик
        d = c.post("/silpo/cart/add", data={"csrf": token, "pid": "p2", "name": "Кава", "weighted": "0"}).json()
        assert d == {"ok": True, "count": 2, "replaced": None} and shared.items["p2"] == 1
        c.post("/silpo/cart/add", data={"csrf": token, "pid": "p2", "name": "Кава"})
        assert shared.items["p2"] == 2 and shared.items["other"] == 1               # ще раз — +1, чуже не чіпаємо
        assert c.post("/silpo/cart/add", data={"csrf": "bad", "pid": "p2"}).status_code == 400

        # наявність у магазині кошика: p2 є; товар, якого пошук не знаходить серед знайденого, — немає; невідоме — не чіпаємо
        import re as _re
        pids = _re.findall(r'class="padd" data-pid="([^"]+)"', c.get("/list").text)
        victim = next(x for x in pids if x != "p2")
        items = [{"pid": "p2", "name": "Кава"}, {"pid": victim, "name": "Кава"}, {"pid": "q", "name": "Щось невідоме"}]
        assert c.post("/offers/stock", json={"items": items}, headers={"x-csrf": "bad"}).status_code == 400
        assert c.post("/offers/stock", json={"items": items}, headers={"x-csrf": token}).json()["out"] == [victim]
        page = c.get("/list").text
        assert f'data-pid="{victim}"' not in page and 'data-pid="p2"' in page and 'id="stockNote"' in page


def test_deals_infinite_feed(client):
    import re as _re
    link_silpo(client, register(client))
    page = client.get("/list").text
    assert page.count('class="pcard"') == 20 and "feed-more" in page
    nxt = _re.search(r'data-next="([^"]+)"', page).group(1).replace("&amp;", "&")
    more = client.get(nxt).text
    assert "<html" not in more and 1 <= more.count('class="pcard"') <= 20
    # сортування «найдешевші» — з сервера, по всіх акціях
    cheap = client.get("/list?sort=price&page=1&partial=1").text
    prices = [float(x.replace(" ", "").replace(",", ".")) for x in _re.findall(r'<div class="pprice"><b>([\d\s,]+)', cheap)]
    assert prices == sorted(prices)
    # категорія
    coffee = client.get("/list?cat=Кава&partial=1").text
    assert coffee.count('class="pcard"') >= 1 and "Кава" in coffee and "Молоко" not in coffee


def test_dish_likes(client):
    r = client.post("/menu/like", data={"id": "plov"})                  # гість — у cookie
    assert r.json() == {"liked": True, "count": 1}
    assert 'data-like="' in client.get("/menu").text
    assert client.post("/menu/like", data={"id": "plov"}).json()["liked"] is False
    assert client.post("/menu/like", data={"id": "nope"}).status_code == 400
    token = register(client)
    assert client.post("/menu/like", data={"id": "borscht", "csrf": "bad"}).status_code == 400
    assert client.post("/menu/like", data={"id": "borscht", "csrf": token}).json()["liked"] is True
    prof = client.app.state.conn.execute("SELECT data FROM profiles").fetchone()["data"]
    assert '"borscht"' in prof


def test_my_dishes_in_menu_and_cart(client):
    assert "Увійти, щоб зберегти" in client.get("/dishes").text
    token = register(client)
    r = client.post("/dishes", data={"csrf": token, "title": "", "ing": ["potato"], "qty": ["500"]})
    assert r.status_code == 400 and "Додайте назву" in r.text
    r = client.post("/dishes", data={"csrf": token, "title": "Мамині деруни", "emoji": "🥔", "minutes": "40",
                                     "servings": "2", "ing": ["potato", "eggs", "bogus"], "qty": ["600", "1", "5"],
                                     "extra": "кріп, часник", "steps": "Натерти картоплю\nСмажити", "to_menu": "1"})
    assert r.status_code == 303
    did = parse_qs(urlparse(r.headers["location"]).query)["saved"][0]
    assert did.startswith("my-")
    page = client.get("/dishes").text
    assert "Мамині деруни" in page and "у меню" in page
    m = client.get("/menu").text
    assert "Мамині деруни" in m and " · моя" in m and "Натерти картоплю" in m
    buy = client.get("/buy").text
    assert "кріп" in buy
    # зберігається на 4 порції: 600 г на 2 порції → 1200 г
    p = client.app.state.conn.execute("SELECT data FROM profiles").fetchone()["data"]
    assert '"potato": 1200.0' in p and "bogus" not in p
    edit = client.get(f"/dishes?edit={did}").text
    assert 'value="600"' in edit and "Змінити страву" in edit
    client.post("/dishes/delete", data={"csrf": token, "id": did})
    assert "Мамині деруни" not in client.get("/menu").text


def test_menu_chips_settings_guest_and_user(client):
    """Меню одразу; налаштування — чипи зверху з вибором знизу (/menu/settings). Старий конструктор веде на меню."""
    assert client.get("/menu/setup").headers["location"] == "/menu"
    page = client.get("/menu").text
    assert 'class="ms-chips"' in page and 'id="msDays"' in page and "Пн–Пт" in page and "без ліміту" in page
    r = client.post("/menu/settings", data={"people": "3", "days": "0,2,4", "max_minutes": "30", "budget": "0"})
    assert r.headers["location"] == "/menu"
    m = client.get("/menu").text
    assert '<b class="eat-dn">Середа</b>' in m and "Пн, Ср, Пт" in m and "30 хв" in m        # гість — у cookie
    token = register(client)
    client.post("/menu/settings", data={"csrf": token, "people": "4", "days": "5,6", "max_minutes": "90", "budget": "1500"})
    p = client.app.state.conn.execute("SELECT data FROM profiles").fetchone()["data"]
    assert '"menu_days": [5, 6]' in p and '"dinners": 2' in p and '"menu_budget": 1500.0' in p and '"household": 4' in p
    assert "1500 ₴" in client.get("/menu").text
    client.post("/menu/settings", data={"csrf": token, "budget": "0"})
    assert "без ліміту" in client.get("/menu").text
    assert client.post("/menu/settings", data={"csrf": "bad", "people": "2"}).status_code == 400


def test_today_flow_guest_and_user(client):
    page = client.get("/today").text
    assert "Що є" in page and 'id="hvIn"' in page and 'id="hvMic"' in page and "Часто є вдома" not in page
    r = client.get("/today/dishes", params={"have": "eggs,cheese,pepper,onion", "t": "30", "n": "2", "meal": "dinner"})
    assert r.status_code == 200 and "Омлет з перцем і сиром" in r.text and "є все потрібне" in r.text and "Демо-ціни" in r.text
    assert r.text.count('class="td-dish sw-card') >= 6 and 'data-sw="l"' in r.text and 'data-sw="r"' in r.text   # одна картка зі свайпом
    assert "Сніданок" in r.text and "Салат" in r.text and "meal=breakfast" in r.text
    assert "Скажіть, що є вдома" in client.get("/today").text
    mw = client.get("/today/dishes", params={"have": "eggs", "t": "60", "n": "2", "meal": "breakfast", "k": "microwave"}).text
    assert "k=microwave" in mw and "Сирники" not in mw and "Скрембл" not in mw
    ac = client.get("/today/dishes", params={"have": "chicken_thigh", "t": "60", "n": "2", "meal": "dinner", "k": "airfryer,multicooker"}).text
    assert "в аерогрилі" in ac or "у мультиварці" in ac
    sal = client.get("/today/dishes", params={"have": "cucumber,tomato", "t": "30", "n": "2", "meal": "salad"}).text
    assert re.search(r'class="on" aria-current="true">[^<]*<svg[^>]*>.*?</svg> Салат', sal) and "/today/dish/s-" in sal
    bf = client.get("/today/dishes", params={"have": "eggs,milk", "t": "30", "n": "2", "meal": "breakfast"}).text
    assert re.search(r'aria-current="true">[^<]*<svg[^>]*>.*?</svg> Сніданок', bf) and bf.count('class="td-dish sw-card') > 3
    d = client.get("/today/dish/omelette", params={"have": "eggs,cheese,pepper,onion", "t": "15", "n": "2"}).text
    assert "Омлет з перцем і сиром" in d and 'class="rp-home">є вдома<' in d and 'class="rp-ings"' in d
    assert 'id="cmOpen"' in d and 'id="cmData"' in d and ">Готувати<" in d      # режим «Готую»
    data = json.loads(d.split('id="cmData">')[1].split("</script>")[0])
    assert data["steps"] and any("Яйця" in x for x in data["ings"])
    d2 = client.get("/today/dish/flotski", params={"have": "", "t": "60", "n": "2"}).text
    assert "Реальні ціни в «Сільпо»" in d2 and 'href="/register"' in d2
    assert "Смачного" in client.post("/today/cooked", data={"id": "omelette"}).text
    token = register(client)
    assert 'value="multicooker"' in client.get("/profile").text          # прилади — у профілі
    assert "Смачного" in client.post("/today/cooked", data={"csrf": token, "id": "omelette"}).text
    assert client.post("/today/cooked", data={"csrf": "bad", "id": "omelette"}).status_code == 400
    assert client.get("/today/dish/nope").headers["location"].startswith("/today/dishes")


def test_today_missing_to_silpo_cart(tmp_path):
    from test_silpo_cart import CartMCP
    shared = CartMCP()

    class Combined(FakeMCP):
        async def __call__(self, name, args):
            if "cart" in name or name == "silpo_find_products_batch":
                return await shared(name, args)
            return await super().__call__(name, args)

    class Gw(FakeGateway):
        @contextlib.asynccontextmanager
        async def session(self, access_token):
            yield Combined()

    app = create_app(db_path=str(tmp_path / "t.db"), app_secret="x" * 32, base_url="http://test", gateway=Gw())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c)
        r = c.post("/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        c.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Франка"})
        page = c.get("/today/dish/flotski", params={"have": "onion", "t": "60", "n": "2"}).text
        assert 'action="/today/cart"' in page and "в кошик «Сільпо»" in page
        r = c.post("/today/cart", data={"csrf": token, "id": "flotski", "have": "onion", "n": "2"})
        assert r.status_code == 200 and "У кошику «Сільпо» —" in r.text and "Оплатити в «Сільпо»" in r.text and "Немає в наявності: Макарони, Фарш" in r.text
        ev = c.app.state.conn.execute("SELECT meta FROM events WHERE event='today_cart'").fetchone()
        assert ev and '"dish": "flotski"' in ev["meta"]


def test_me_profile_page(client):
    g = client.get("/me").text
    assert "ціни будуть з вашого «Сільпо»" in g and 'href="/register"' in g
    token = register(client)
    client.post("/today/cooked", data={"csrf": token, "id": "omelette"})
    client.post("/cook/done", data={"csrf": token, "id": "omelette"})
    me = client.get("/me").text
    assert "Профіль" in me and "Приготовано" not in me and "Підключити" in me
    assert 'href="/dishes"' in me and 'href="/notify"' in me and 'action="/logout"' in me


def test_tastes_go_to_profile(client):
    """Смаки — на сторінці «Смаки й харчування»; старе посилання /taste веде туди."""
    token = register(client, "taste@b.ua")
    assert client.post("/fridge/save", data={"csrf": token, "have": ["potato"]}).headers["location"] == "/menu?fresh=1"
    assert 'href="/profile/diets"' in client.get("/me").text and 'href="/tastes?next=/me"' in client.get("/me").text
    assert client.get("/taste").headers["location"] == "/profile"


def test_dock_marks_section(client):
    def on(path):
        import re as _re
        return _re.search(r'data-sect="(\w+)" class="on"', client.get(path).text).group(1)
    assert on("/menu") == "cook" and on("/") == "cook" and on("/today") == "cook"
    assert on("/me") == "me" and 'data-sect="deals"' not in client.get("/").text      # вкладку «Акції» прибрано


def test_client_log_accepts_mic_reports(client):
    r = client.post("/client-log", data={"event": "mic", "error": "service-not-allowed", "extra": "mic=ok"},
                    headers={"user-agent": "Mozilla/5.0 (Linux; Android 14) SamsungBrowser/25.0 Chrome/121"})
    assert r.status_code == 204


def test_today_maybe_have_can_be_bought(client):
    q = {"have": "potato,onion,carrot,chicken_thigh", "t": "60", "n": "2"}
    page = client.get("/today/dish/thighs", params=q).text
    assert "мабуть, є" in page and ">немає</a>" in page
    url = re.search(r'href="(/today/dish/thighs\?[^"]*need=oil[^"]*)"', page).group(1).replace("&amp;", "&")
    page2 = client.get(url).text
    assert "Олія соняшникова" in page2 and ">є вдома</a>" in page2 and "мабуть, є" not in page2   # тепер у «докупити» з ціною
    assert "Реальні ціни в «Сільпо»" in page2       # є що докупити — пропонуємо ціни й кошик


def test_checkout_link_shape_and_in_app_browser():
    from productcart.web.app import link_shape, in_app_browser
    assert link_shape("https://silpo.ua/cart/8f3a9c12-77ab?token=abc&utm_source=x") == "https://silpo.ua/cart/#?token,utm_source"
    assert link_shape(None) is None

    class R:
        headers = {"user-agent": "Mozilla/5.0 (iPhone) AppleWebKit Telegram-iOS/10.0"}
    assert in_app_browser(R()) == "Telegram"



def test_cook_list_saves_recipes_for_guest_and_user(client):
    assert "Тут будуть ваші рецепти" in client.get("/cook").text
    r = client.post("/today/cooked", data={"id": "omelette", "n": "3"})
    assert 'href="/cook/omelette"' in r.text
    home = client.get("/").text
    assert "Омлет з перцем і сиром" in client.get("/cook").text                  # «Готую» — тепер у розділі «Рецепти» (історія)
    page = client.get("/cook/omelette").text
    assert "3 порції" in page and 'class="rp-steps"' in page and "✓ Приготовано" in page
    assert client.post("/cook/done", data={"id": "omelette"}).headers["location"] == "/cook?done=1"
    assert "Тут будуть ваші рецепти" in client.get("/cook").text
    token = register(client)
    client.post("/today/cooked", data={"csrf": token, "id": "plov", "n": "2"})
    assert "Плов з куркою" in client.get("/cook").text
    assert 'class="rp-steps"' in client.get("/cook/borscht").text      # не з мого списку — теж відкривається


def test_demo_deals_get_stock_photos(client):
    """Демо-товари без фото беруть стокове фото того самого продукту з кешу Unsplash."""
    from productcart.web import unsplash, db as wdb
    conn = client.app.state.conn
    unsplash._mem.clear()
    wdb.set_setting(conn, unsplash.KEY, json.dumps({"p:c6": {"raw": "https://images.unsplash.com/photo-cucumber", "pid": "x1", "q": "cucumbers",
                                                             "by": "Автор", "by_url": "https://unsplash.com/@a", "page": "https://unsplash.com/photos/x1"}}))
    link_silpo(client, register(client))
    page = client.get("/list").text
    assert "images.unsplash.com/photo-cucumber" in page
    assert "Огірки 1 кг" in client.get("/photos").text
    unsplash._mem.clear()


def test_near_stores_gps_and_ip(client):
    """Найближчі «Сільпо»: з кешу магазинів, за координатами з телефона або за мережею; координати не зберігаємо."""
    from productcart.web import db as wdb
    conn = client.app.state.conn
    branches = [{"id": "b1", "city": "Київ", "address": "вул. Хрещатик, 1", "title": "Київ, вул. Хрещатик, 1", "lat": 50.447, "lon": 30.522},
                {"id": "b2", "city": "Київ", "address": "просп. Перемоги, 20", "title": "Київ, просп. Перемоги, 20", "lat": 50.455, "lon": 30.46},
                {"id": "b3", "city": "Львів", "address": "пл. Ринок, 1", "title": "Львів, пл. Ринок, 1", "lat": 49.842, "lon": 24.031}]
    wdb.set_setting(conn, "silpo_branches", json.dumps({"at": "2000-01-01T00:00:00+00:00", "items": branches}))
    d = client.get("/near", params={"lat": 50.4501, "lon": 30.5234}).json()
    assert d["src"] == "gps" and [s["id"] for s in d["stores"]] == ["b1", "b2"] and d["stores"][0]["km"] < 1 and d["lat"] == 50.45
    ip = {"x-vercel-ip-latitude": "49.84", "x-vercel-ip-longitude": "24.03", "x-vercel-ip-city": "Lviv"}
    d = client.get("/near", headers=ip).json()
    assert d["src"] == "ip" and d["stores"][0]["id"] == "b3"
    assert client.get("/near").json() == {"stores": []}
    far = client.get("/near", params={"lat": 41.26, "lon": -95.86}).json()      # закордон / VPN — не «поруч»
    assert far["stores"] == []
    assert client.get("/near", params={"lat": 999, "lon": 0}).status_code == 400
    home = client.get("/", headers=ip).text
    assert 'id="hmLoc"' not in home and 'id="hxGo"' in home       # головна — «Що готуємо?» з однією кнопкою; магазин обирають у меню



def test_recipe_votes_and_admin(client):
    """👍/👎 рецепту: лайки видно, дизлайк лише змінює підбір; адмінка показує обидва."""
    d = client.post("/recipe/vote", data={"id": "omelette", "vote": "up"}).json()
    assert d == {"vote": "up", "likes": 1} and client.cookies.get("vid")
    d = client.post("/recipe/vote", data={"id": "omelette", "vote": "down"}).json()
    assert d == {"vote": "down", "likes": 0}                          # дизлайк не показуємо як число
    assert client.post("/recipe/vote", data={"id": "nope", "vote": "up"}).status_code == 400
    token = register(client, "admin@example.com")
    client.post("/recipe/vote", data={"csrf": token, "id": "flotski", "vote": "up"})
    assert client.post("/recipe/vote", data={"csrf": "bad", "id": "flotski", "vote": "up"}).status_code == 400
    p = client.app.state.conn.execute("SELECT data FROM profiles").fetchone()["data"]
    assert '"flotski"' in p


def test_static_js_syntax():
    """Синтаксис наших скриптів (одна помилка вимикає весь ui.js). Без node — пропускаємо."""
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("немає node")
    for f in (Path(__file__).parents[1] / "productcart" / "web" / "static").glob("*.js"):
        src = f.read_text(encoding="utf-8")
        for k in ("__VERSION__", "__CSS_V__", "__JS_V__", "__ICON_V__"):
            src = src.replace(k, "1")
        r = subprocess.run([node, "--check", "-"], input=src, capture_output=True, text=True)
        assert r.returncode == 0, f"{f.name}: {r.stderr[:300]}"


def test_guest_gets_shared_silpo_prices(client):
    """Без підключеного «Сільпо» — ціни з кешу найближчого магазину, інакше найсвіжішого; демо — лише коли кешу немає."""
    from productcart.web import db as wdb
    from productcart.sources import demo as d
    conn = client.app.state.conn
    branches = [{"id": "b1", "city": "Київ", "address": "вул. Хрещатик, 1", "title": "Київ, вул. Хрещатик, 1", "lat": 50.447, "lon": 30.522},
                {"id": "b3", "city": "Львів", "address": "пл. Ринок, 1", "title": "Львів, пл. Ринок, 1", "lat": 49.842, "lon": 24.031}]
    wdb.set_setting(conn, "silpo_branches", json.dumps({"at": "2000-01-01T00:00:00+00:00", "items": branches}))
    q = {"have": "eggs,pasta", "t": "60", "n": "2", "meal": "dinner"}
    assert "Демо-ціни" in client.get("/today/dishes", params=q).text          # кешу ще немає
    offers = [o for o in d.load()]
    for o in offers:
        o.source, o.chain = "silpo", "silpo"
    from productcart.web.app import security
    conn.execute("INSERT INTO offers_cache (chain, store_id, fetched_at, data) VALUES ('silpo', 'b3', ?, ?)",
                 (security.iso(security.now()), json.dumps([o.to_dict() for o in offers], ensure_ascii=False)))
    lviv = {"x-vercel-ip-latitude": "49.84", "x-vercel-ip-longitude": "24.03"}
    page = client.get("/today/dishes", params=q, headers=lviv).text
    assert "Демо-ціни" not in page and "Ціни «Сільпо» · пл. Ринок, 1" in page and "докупити" in page
    kyiv = {"x-vercel-ip-latitude": "50.45", "x-vercel-ip-longitude": "30.52"}
    page = client.get("/today/dishes", params=q, headers=kyiv).text        # поруч кешу немає — беремо найсвіжіший
    assert "Демо-ціни" not in page and "пл. Ринок, 1" in page
    assert "b1" in json.loads(wdb.get_setting(conn, "warm_demand"))          # Київ — у черзі на оновлення
    assert "Акції видно після підключення" in client.get("/list").text     # службові ціни — лише для рецептів
    assert "Гарячі акції" not in client.get("/", headers=lviv).text
    assert client.get("/cron/warm").status_code == 403


def test_admin_service_silpo_connection(tmp_path, monkeypatch):
    """Службове «Сільпо» підключається з адмінки, окремо від особистого, і лише воно оновлює кеш для рецептів."""
    monkeypatch.setenv("ADMIN_EMAILS", "owner@test.ua")
    app = create_app(db_path=str(tmp_path / "d.db"), app_secret="x" * 32, base_url="http://test", gateway=FakeGateway())
    with TestClient(app, follow_redirects=False) as c:
        token = register(c, "owner@test.ua")
        page = c.get("/admin/stats").text
        assert 'id="silpo"' in page and "Не підключено" in page
        assert c.post("/admin/silpo/connect", data={"csrf": "bad"}).status_code == 400
        r = c.post("/admin/silpo/connect", data={"csrf": token})
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        assert state.startswith("d.")
        r = c.get("/auth/silpo/callback", params={"code": "good-code", "state": state})
        assert r.headers["location"] == "/admin/stats#silpo"
        conn = app.state.conn
        assert conn.execute("SELECT COUNT(*) AS n FROM silpo_links").fetchone()["n"] == 0   # особисте не чіпаємо
        assert "✓ Підключено" in c.get("/admin/stats").text
        assert "AT-secret" not in (conn.execute("SELECT value FROM settings WHERE key='silpo_donor'").fetchone() or {"value": ""})["value"]
        c.post("/admin/silpo/disconnect", data={"csrf": token})
        assert "Не підключено" in c.get("/admin/stats").text
        other = TestClient(app, follow_redirects=False)
        register(other, "x@y.ua")
        assert other.post("/admin/silpo/connect", data={"csrf": "x"}).status_code == 403


def test_return_to_page_after_silpo_connect(client):
    """Після підключення «Сільпо» (і вибору магазину) — назад на сторінку, з якої людина пішла."""
    dish = "http://testserver/today/dish/omelette?have=eggs&t=30&n=2"
    client.get("/register", headers={"referer": dish})                      # гість: «Увійти» з рецепта
    token = register(client)                                                # → /start (онбординг)
    r = client.post("/silpo/connect", data={"csrf": token}, headers={"referer": "http://testserver/start"})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get("/auth/silpo/callback", params={"code": "good-code", "state": state},
                   headers={"x-vercel-ip-latitude": "50.44", "x-vercel-ip-longitude": "30.51"})
    assert r.headers["location"] == "/today/dish/omelette?have=eggs&t=30&n=2"
    assert not client.cookies.get("after_login")
    # без автоматичного магазину: спершу вибір магазину, потім — назад
    client.post("/silpo/disconnect", data={"csrf": token})
    r = client.post("/silpo/connect", data={"csrf": token}, headers={"referer": "http://testserver/list"})
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    assert client.get("/auth/silpo/callback", params={"code": "good-code", "state": state}).headers["location"] == "/silpo"
    assert client.post("/silpo/store", data={"csrf": token, "store_id": "b1", "store_title": "Франка"}).headers["location"] == "/list"
    # чужий сайт і сторінки входу не запам'ятовуємо
    client.get("/login", headers={"referer": "https://evil.example/x"})
    client.get("/login", headers={"referer": "http://testserver/register"})
    assert not client.cookies.get("after_login")


def test_tastes_diets_one_page(client):
    """Смаки, дієти, щотижневі покупки й знижки — одна сторінка «Смаки й харчування»."""
    token = register(client)
    page = client.get("/profile").text
    assert "Харчування" in page and 'name="kitchen"' in page and 'name="max_minutes"' in page and 'id="regulars"' not in page
    assert 'name="diets"' in client.get("/profile/diets").text and 'name="diets"' not in page      # обмеження — окремий екран
    me = client.get("/me").text
    assert "Смаки" in me and "Дієти й анкета" not in me
    r = client.post("/profile", data={"csrf": token, "_f": ["likes", "dislikes", "diets", "regulars", "min_discount"],
                                      "likes": ["fish", "eggs"], "dislikes": ["pork"], "regulars": "кава", "min_discount": "15"})
    assert r.status_code == 303
    page = client.get("/profile").text


def test_posthog_server_events_and_consent(tmp_path, monkeypatch):
    """PostHog: без ключа — нічого; з ключем — події пакетом після відповіді, без email; скрипт лише після згоди."""
    from productcart.web import posthog
    sent = []

    async def fake_send(events):
        sent.append(events)
    monkeypatch.setattr(posthog, "send", fake_send)
    app = create_app(db_path=str(tmp_path / "p.db"), app_secret="x" * 32, base_url="http://test", gateway=FakeGateway())
    with TestClient(app, follow_redirects=False) as c:
        c.get("/today/dishes", params={"have": "eggs", "t": "30", "n": "2"})
        assert sent == [] and "phConsent" not in c.get("/").text
        monkeypatch.setenv("POSTHOG_KEY", "phc_test")
        page = c.get("/").text
        assert 'id="phConsent"' in page and "eu-assets.i.posthog.com" in page and "phc_test" in page
        sent.clear()
        c.get("/today/dishes", params={"have": "eggs", "t": "30", "n": "2"})
        ev = [e for b in sent for e in b if e["event"] == "today_dishes"]
        assert ev and ev[0]["properties"]["$process_person_profile"] is False and ev[0]["properties"]["$pathname"] == "/today/dishes"
        register(c, "who@test.ua")
        sent.clear()
        c.get("/today/dishes", params={"have": "eggs", "t": "30", "n": "2"})
        ev = [e for b in sent for e in b if e["event"] == "today_dishes"][0]
        assert ev["distinct_id"].startswith("u_") and "who@test.ua" not in json.dumps(sent)
        assert ev["distinct_id"] in c.get("/").text                 # той самий псевдонім для браузера (identify)


def test_expiry_home_block_and_cooked(client):
    """Фарш з холодильника позавчора → «Варто використати» на головній; перемикач у сповіщеннях;
    «Приготовано» страви з фаршем прибирає його з холодильника (крупи лишаються)."""
    from datetime import date, timedelta
    token = register(client)
    conn = client.app.state.conn
    client.post("/fridge/save", data={"csrf": token, "have": ["minced", "cheese", "pasta"]})
    row = conn.execute("SELECT user_id, data FROM profiles").fetchone()
    data = json.loads(row["data"])
    assert set(data["fridge_since"]) == {"minced", "cheese", "pasta"}
    data["fridge_since"]["minced"] = (date.today() - timedelta(days=2)).isoformat()
    conn.execute("UPDATE profiles SET data=? WHERE user_id=?", (json.dumps(data), row["user_id"]))
    home = client.get("/").text
    assert "Варто використати" not in home and 'href="/pantry"' not in home     # «Холодильник» поки вимкнений
    client.post("/cook/done", data={"csrf": token, "id": "flotski"})
    data = json.loads(conn.execute("SELECT data FROM profiles").fetchone()["data"])
    assert "minced" not in data["fridge"] and "minced" not in data["fridge_since"] and "pasta" in data["fridge"]
    assert "Варто використати" not in client.get("/").text


def test_fridge_manual_expiry(client):
    """Дата з упаковки важливіша за оцінку: кефір «до сьогодні» → «Варто використати»; «Авто» — знову орієнтовно."""
    from datetime import date, timedelta
    token = register(client)
    client.post("/fridge/save", data={"csrf": token, "have": ["kefir", "pasta"]})
    page = client.get("/pantry").text
    assert "Холодильник" in page and "Довго" in page and 'data-key="pasta"' in page and 'data-key="kefir"' in page
    assert 'href="/pantry"' in client.get("/fridge").text
    assert "Варто використати" not in client.get("/").text
    today = date.today().isoformat()
    d = client.post("/fridge/expiry", data={"csrf": token, "key": "kefir", "date": today}).json()
    assert d["manual"] and d["label"] == "сьогодні" and d["left"] == 0
    d = client.post("/fridge/expiry", data={"csrf": token, "key": "pasta", "date": (date.today() + timedelta(days=1)).isoformat()}).json()
    assert d["label"] == "завтра"            # і для того, що не псується «за таблицею»
    assert client.post("/fridge/expiry", data={"csrf": token, "key": "kefir", "date": "2099-01-01"}).status_code == 400
    assert client.post("/fridge/expiry", data={"csrf": token, "key": "beef", "date": today}).status_code == 400
    assert client.post("/fridge/expiry", data={"csrf": "bad", "key": "kefir", "date": today}).status_code == 400
    d = client.post("/fridge/expiry", data={"csrf": token, "key": "kefir", "date": ""}).json()
    assert not d["manual"] and d["label"]                                                       # знову за оцінкою
    client.post("/fridge/save", data={"csrf": token, "have": ["kefir"]})                       # макарони прибрали — дата зникла
    data = json.loads(client.app.state.conn.execute("SELECT data FROM profiles").fetchone()["data"])
    assert "pasta" not in data["fridge_until"]


def test_privacy_title_clean(client):
    page = client.get("/privacy").text
    title = page[page.index("<title>"):page.index("</title>")]
    assert "<script" not in title and "phReset" in page


def test_pantry_page_add_remove_groups(client):
    """«Холодильник»: окрема сторінка з профілю й головної; додати (ключі й «інше»), групи за терміном, прибрати."""
    from datetime import date
    assert client.get("/pantry").status_code in (302, 303)                    # гість — на вхід
    token = register(client)
    assert 'href="/pantry"' not in client.get("/me").text and 'href="/pantry"' not in client.get("/").text   # поки прибрано з навігації
    assert "Поки порожньо" in client.get("/pantry").text
    assert client.post("/pantry/add", data={"csrf": "bad", "key": "minced"}).status_code == 400
    d = client.post("/pantry/add", data={"csrf": token, "key": ["minced", "eggs", "nope"], "other": ["Кетчуп", "кетчуп"]}).json()
    assert d == {"ok": True, "n": 3}
    page = client.get("/pantry").text
    assert "Використати скоро" in page and "Довго" in page and "Інше" in page and "Кетчуп" in page
    assert page.index('data-key="minced"') < page.index('data-key="eggs"')    # терміновіше — вище
    client.post("/fridge/expiry", data={"csrf": token, "key": "eggs", "date": date.today().isoformat()})
    page = client.get("/pantry").text
    assert "сьогодні" in page and "≈ сьогодні" not in page                        # дата з упаковки — без «≈»
    assert "≈ завтра" in page and "приблизний термін" in page                       # фарш — оцінка за видом продукту
    client.post("/pantry/remove", data={"csrf": token, "key": "minced"})
    client.post("/pantry/remove", data={"csrf": token, "other": "Кетчуп"})
    page = client.get("/pantry").text
    assert 'data-key="minced"' not in page and "Кетчуп" not in page and 'data-key="eggs"' in page


def test_nearest_store_auto_switch(client):
    """Відкрили застосунок з геолокацією — «мій магазин» стає найближчим (лише з підключеним «Сільпо», ≤ 50 км)."""
    from productcart.web import db as wdb
    conn = client.app.state.conn
    branches = [{"id": "b1", "city": "Київ", "address": "вул. Хрещатик, 1", "title": "Київ, вул. Хрещатик, 1", "lat": 50.447, "lon": 30.522},
                {"id": "b3", "city": "Львів", "address": "пл. Ринок, 1", "title": "Львів, пл. Ринок, 1", "lat": 49.842, "lon": 24.031}]
    token = register(client)
    assert client.post("/silpo/nearest", data={"csrf": token, "lat": "49.84", "lon": "24.03"}).json() == {"changed": False}   # без «Сільпо»
    link_silpo(client, token)                                          # магазин b1 (Київ)
    wdb.set_setting(conn, "silpo_branches", json.dumps({"at": "2000-01-01T00:00:00+00:00", "items": branches}))
    d = client.post("/silpo/nearest", data={"csrf": token, "lat": "49.84", "lon": "24.03"}).json()
    assert d["changed"] and d["store"]["id"] == "b3"
    assert conn.execute("SELECT store_id FROM silpo_links").fetchone()["store_id"] == "b3"
    assert client.post("/silpo/nearest", data={"csrf": token, "lat": "49.84", "lon": "24.03"}).json()["changed"] is False
    assert client.post("/silpo/nearest", data={"csrf": token, "lat": "41.26", "lon": "-95.86"}).json() == {"changed": False}  # далеко
    assert client.post("/silpo/nearest", data={"csrf": "bad", "lat": "49.84", "lon": "24.03"}).status_code == 400
    # збережене місце (для «Акцій») теж оновлюється, якщо людина його колись дозволила зберігати
    client.post("/location", data={"csrf": token, "lat": "50.45", "lon": "30.52", "consent": "1"})
    assert client.post("/silpo/nearest", data={"csrf": token, "lat": "49.84", "lon": "24.03"}).json()["changed"] is True
    p = json.loads(conn.execute("SELECT data FROM profiles").fetchone()["data"])
    assert abs(p["lat"] - 49.84) < 0.01 and abs(p["lon"] - 24.03) < 0.01
    assert "geo-sync" in client.get("/list").text                                    # перевірка місця на будь-якій сторінці


def test_swipe_dislike_and_no_repeats(client):
    token = register(client)
    q = {"have": "eggs,cheese,pepper,onion", "t": "30", "n": "2", "meal": "dinner"}
    first = re.findall(r'class="td-dish sw-card[^"]*" data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    assert len(first) > 3
    # свайп вліво = «не моє» → більше не показуємо; «Повернути» = голос знімаємо
    assert client.post("/recipe/vote", data={"csrf": token, "id": first[0], "vote": "down"}).json()["vote"] == "down"
    after = re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    assert first[0] not in after
    client.post("/recipe/vote", data={"csrf": token, "id": first[0], "vote": ""})
    assert first[0] in re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    # приготовану нещодавно страву не повторюємо першою
    client.post("/today/cooked", data={"csrf": token, "id": first[0], "n": "2"})
    again = re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    assert again[0] != first[0] and (first[0] not in again or again.index(first[0]) > len(again) // 2)


def test_tastes_swipe_saves_and_filters(client):
    """Свайп-анкета: 😋 — страви з продуктом вище, 🥲 — страв з ним не пропонуємо; гість теж може."""
    from productcart import menu, tastes
    page = client.get("/tastes").text
    assert page.count('class="td-dish sw-card ts-card') == len(tastes.CARDS) and 'data-sw="back"' in page
    token = register(client)
    r = client.post("/tastes", data={"csrf": token, "like": ["chicken", "potato"], "no": ["liver", "fish"], "skip": ["tofu"]})
    assert r.json()["ok"]
    assert "Смакує 2 · Не їм 2" in client.get("/me").text           # рахуємо картки, а не продукти в них (курка = 3 продукти)
    q = {"have": "eggs,onion", "t": "60", "n": "2", "meal": "dinner"}
    ids = re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    assert ids and not any({"liver", "fish", "mackerel", "herring"} & set(menu.RECIPE_BY_ID[i].ingredients) for i in ids if i in menu.RECIPE_BY_ID)
    # передумав: печінку тепер «смакує»
    client.post("/tastes", data={"csrf": token, "like": ["liver"]})
    assert "Смакує 3 · Не їм 1" in client.get("/me").text
    assert client.post("/tastes", data={"csrf": "bad", "like": ["liver"]}).status_code == 400
    # «↺ Назад»: відповідь на картку забуваємо — печінка ні «смакує», ні «не їм»
    n_like = lambda: int(re.search(r"Смакує (\d+)", client.get("/me").text).group(1))
    before = n_like()
    client.post("/tastes", data={"csrf": token, "undo": ["liver"]})
    assert n_like() == before - 1 and "Смакує 2 · Не їм 1" in client.get("/me").text


def test_me_tiles_with_diets_and_kitchen(client):
    token = register(client)
    client.post("/profile", data={"csrf": token, "_f": ["diets", "kitchen"], "diets": "no_pork", "health_consent": "1",
                                  "kitchen": ["oven", "airfryer"]})
    me = client.get("/me")
    assert me.status_code == 200 and "без свинини" in me.text.lower() and "аерогриль" in me.text.lower()


def test_snooze_hides_dish_and_similar_for_a_while(client):
    from datetime import date, timedelta
    from productcart import menu
    from productcart.models import Profile
    token = register(client)
    plov = menu.RECIPE_BY_ID["plov"]
    sim = [r.id for r in menu.RECIPES if r.id != "plov" and menu.similar(plov, r)]
    assert sim and "kotlety" not in sim
    assert client.post("/dish/snooze", data={"csrf": token, "id": "plov"}).json()["ok"]
    q = {"have": "chicken_thigh,rice,carrot,onion", "t": "180", "n": "2", "meal": "dinner"}
    ids = re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    assert "plov" not in ids and not set(sim) & set(ids)
    client.post("/dish/snooze", data={"csrf": token, "id": "plov", "undo": "1"})
    assert "plov" in re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=q).text)
    # через 3 тижні страва повертається, схожі — ще раніше
    old = Profile(dish_snooze={"plov": (date.today() - timedelta(days=menu.SNOOZE_DAYS)).isoformat()})
    assert not menu.snoozed(plov, old)
    mid = Profile(dish_snooze={"plov": (date.today() - timedelta(days=menu.SNOOZE_SIMILAR_DAYS)).isoformat()})
    assert menu.snoozed(plov, mid) and not menu.snoozed(menu.RECIPE_BY_ID[sim[0]], mid)
    assert client.post("/dish/snooze", data={"csrf": token, "id": "evil"}).status_code == 400


def test_menu_swap_back_restores_previous(client):
    token = register(client)
    first = re.findall(r'<span class="eat-t"><b>([^<]+)</b>', client.get("/menu").text)
    assert "Попередня" not in client.get("/menu").text
    client.post("/menu/swap", data={"csrf": token, "i": "1"})
    client.post("/menu/swap", data={"csrf": token, "i": "1"})
    page = client.get("/menu").text
    assert re.findall(r'<span class="eat-t"><b>([^<]+)</b>', page)[1] != first[1] and "Попередня" in page
    client.post("/menu/swap", data={"csrf": token, "i": "1", "back": "1"})
    client.post("/menu/swap", data={"csrf": token, "i": "1", "back": "1"})
    page = client.get("/menu").text
    assert re.findall(r'<span class="eat-t"><b>([^<]+)</b>', page) == first and "Попередня" not in page


def test_home_recommends_dish_once_tastes_known(client):
    from productcart import menu
    token = register(client)
    first = client.get("/home/pick").json()["id"]                       # рекомендація (тепер — для колоди «Щось новеньке»)
    assert first
    client.post("/tastes", data={"csrf": token, "like": ["chicken", "potato"], "no": ["fish"]})
    rid = client.get("/home/pick").json()["id"]
    assert rid and client.get("/home/pick").json()["id"] == rid                       # протягом дня — та сама страва
    assert "fish" not in menu.RECIPE_BY_ID[rid].ingredients


def test_taste_text_parse_save_and_journal(client, monkeypatch):
    from productcart.web import taste_text
    def boom(*a, **k):
        raise RuntimeError("немає ключа")
    monkeypatch.setattr(taste_text, "parse_llm", boom)               # без ШІ — розбирає код
    token = register(client)
    d = client.post("/tastes/text", data={"csrf": token, "text": "люблю гриби й курку, не їм цибулю, без свинини"}).json()
    keys = {k for x in d["likes"] for k in x["key"].split(",")}
    assert d["src"] == "code" and {"mushrooms", "chicken_fillet", "chicken_wings"} <= keys and "Курка" in [x["name"] for x in d["likes"]]
    assert "onion" in {x["key"] for x in d["dislikes"]} and [x["key"] for x in d["diets"]] == ["no_pork"]
    data = {"csrf": token, "text": "люблю гриби", "like": ["mushrooms", "chicken_fillet"], "no": ["onion"], "diet": ["no_pork"]}
    assert client.post("/tastes/text/save", data=data).json()["error"] == "consent"     # обмеження — лише зі згодою
    assert client.post("/tastes/text/save", data=dict(data, health_consent="1")).json()["ok"]
    me = client.get("/me").text.lower()
    assert "без свинини" in me and "смакує" in me
    rows = [dict(r) for r in client.app.state.conn.execute("SELECT kind, item, note FROM taste_log ORDER BY id").fetchall()] \
        if hasattr(client.app.state, "conn") else None
    if rows is not None:
        assert ("text_like", "mushrooms") in {(r["kind"], r["item"]) for r in rows} and rows[0]["note"] == "люблю гриби"


def test_taste_text_llm_keys_are_checked(client, monkeypatch):
    from productcart.web import taste_text
    monkeypatch.setattr(taste_text, "parse_llm", lambda text, oidc=None: {"likes": ["salmon", "evil_key"], "dislikes": ["liver"], "diets": ["vegan", "keto"]})
    token = register(client)
    d = client.post("/tastes/text", data={"csrf": token, "text": "люблю червону рибу, печінку не їм"}).json()
    assert d["src"] == "llm" and [x["key"] for x in d["likes"]] == ["salmon"] and [x["key"] for x in d["dislikes"]] == ["liver"]
    assert [x["key"] for x in d["diets"]] == ["vegan"]


def test_taste_voice_page_and_order_free_speech(client):
    from productcart.web import taste_text
    page = client.get("/tastes/voice").text
    assert 'id="tvOrb"' in page and '"chicken_fillet"' in page and "Що вам смакує?" in page
    got = taste_text.clean(taste_text.parse_code("люблю гриби й курку червону рибу не їм свинину а от яйця щоранку"))
    assert {"mushrooms", "chicken_fillet", "salmon", "eggs"} <= set(got["likes"]) and "pork" in got["dislikes"]


def test_home_skip_shows_another_recommendation(client):
    token = register(client)
    client.post("/tastes", data={"csrf": token, "like": ["chicken", "potato"]})
    first = client.get("/home/pick").json()["id"]
    client.post("/dish/snooze", data={"csrf": token, "id": first})
    second = client.get("/home/pick").json()["id"]
    assert second != first
    client.post("/dish/snooze", data={"csrf": token, "id": first, "undo": "1"})
    assert client.get("/home/pick").json()["id"] == first


def test_home_pick_json(client):
    token = register(client)
    client.post("/tastes", data={"csrf": token, "like": ["chicken"]})
    d = client.get("/home/pick").json()
    assert d["id"] and d["href"].startswith("/today/dish/" + d["id"]) and d["title"]
    client.post("/dish/snooze", data={"csrf": token, "id": d["id"]})
    assert client.get("/home/pick").json()["id"] != d["id"]


def test_tts_recipe_voice_cached_and_only_recipe_text(client, monkeypatch):
    """Озвучка рецепта: лише текст рецепта, один раз до ElevenLabs (далі кеш); без ключа — 404 (сторінка читає голосом пристрою)."""
    from productcart import menu
    from productcart.web import tts
    rec = next(r for r in menu.RECIPES if r.steps and len(r.ingredients) > 1)
    step = rec.steps[0]
    assert client.get("/tts", params={"rid": rec.id, "t": step}).status_code == 404        # ключа немає
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE", "rachel")                     # без походу в бібліотеку голосів
    calls = []

    class R:
        status_code, content, text = 200, b"ID3mp3", ""
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: calls.append(kw["json"]["text"]) or R())
    r = client.get("/tts", params={"rid": rec.id, "t": step})
    assert r.status_code == 200 and r.content == b"ID3mp3" and r.headers["content-type"] == "audio/mpeg"
    assert client.get("/tts", params={"rid": rec.id, "t": step}).content == b"ID3mp3" and len(calls) == 1   # кеш
    k = next(iter(rec.ingredients)); name = menu.INGREDIENTS[k][0]
    assert client.get("/tts", params={"rid": rec.id, "t": f"Підготуйте. 🥚 {name} — 400 г"}).status_code == 200
    said = calls[-1].replace("\u0301", "")                               # без знаків наголосу
    assert "чотириста грамів" in said and said.startswith("Для цього рецепта знадобиться:") and "гра́мів" in calls[-1]
    assert client.get("/tts", params={"rid": rec.id, "t": "Будь-який чужий текст для озвучки"}).status_code == 403
    assert client.get("/tts", params={"rid": rec.id, "t": "Підготуйте. Біткоїн — 1 шт"}).status_code == 403
    assert tts.spoken("Яйця — 3 шт. Олія — 20 мл, 1,5 год") == "Яйця, три штуки. Олія, двадцять мілілітрів, півтори години"
    assert tts.spoken("запікайте 35 хв при 200 °C") == "запікайте тридцять п'ять хвилин при температурі двісті градусів"
    assert tts.spoken("Додайте 1 ложку, варіть 4–5 хв") == "Додайте одну ложку, варіть чотири-п'ять хвилин"
    assert tts.words(1250) == "тисяча двісті п'ятдесят" and tts.words(2, fem=True) == "дві"


def test_recipes_page_rows_search_and_bookmark(client):
    """Рецепти (дизайн «КОШИК», варіант B): добірки рядками, пошук сіткою, закладка = «смачно», «на черзі» з меню тижня."""
    token = register(client)
    page = client.get("/recipes").text
    assert "Рецепти" in page and "Поки що порожньо" in page and 'class="rx-row"' in page and 'href="/recipes"' in page
    ids = re.findall(r'data-id="([\w-]+)"', page)
    assert ids
    assert client.post("/menu/like", data={"csrf": token, "id": ids[0]}).json()["liked"]
    page = client.get("/recipes").text
    assert 'data-fav-empty hidden' in page and f'class="rx-bm on" data-id="{ids[0]}"' in page          # з'явилось в «Улюблених», «порожньо» сховано
    found = client.get("/recipes", params={"q": "суп"}).text
    assert 'class="rx-grid"' in found and found.count('class="rx-c"') >= 3
    assert 'class="rx-grid"' in client.get("/recipes", params={"f": "fast"}).text
    assert "Нічого не знайшли" in client.get("/recipes", params={"q": "zzzzz"}).text
    client.get("/menu")                                                     # сайт сам склав меню тижня — це ще не вибір людини
    assert "На черзі" not in client.get("/recipes").text
    client.post("/today/cooked", data={"csrf": token, "id": "borscht", "n": "2"})   # «Готую» — тепер на черзі
    page = client.get("/recipes").text
    assert "На черзі" in page and "Сьогодні" in page and 'data-id="borscht"' in page


def test_photo_size_filter_makes_tall_unsplash_photo():
    """Висока картка колоди — вертикальне фото потрібного розміру (не розтягнуте горизонтальне)."""
    from productcart.web.app import ph_size
    u = "https://images.unsplash.com/photo-1?ixid=x&w=720&h=540&fit=crop&crop=entropy&auto=format&q=70"
    assert "w=900&h=1200" in ph_size(u, 900, 1200) and "q=72" in ph_size(u, 900, 1200)
    from productcart.web.app import ph_set
    assert ph_set(u, [(360, 480), (540, 720)]).count("w=") == 2 and " 540w" in ph_set(u, [(360, 480), (540, 720)])
    assert ph_set("/static/x.png", [(360, 480)]) == ""
    assert ph_size("/static/x.png", 900, 1200) == "/static/x.png"


def test_ai_recipes_queue_validate_approve(tmp_path, monkeypatch):
    """Рецепти від ШІ: код відсіює погане, у чергу — лише валідне; на сайт — після схвалення адміном; крон — лише з секретом."""
    from fastapi.testclient import TestClient
    from productcart import menu
    from productcart.web import ai_recipes
    from productcart.web.app import create_app
    good = {"title": "Курячі тефтелі в томаті з гречкою", "meal": "dinner", "minutes": 45, "emoji": "🍲", "likes": ["дітям"],
            "ingredients": [{"key": "minced", "qty": 600}, {"key": "buckwheat", "qty": 300}, {"key": "tomato_paste", "qty": 70}, {"key": "onion", "qty": 150}],
            "extras": ["сіль", "перець"], "steps": ["Зваріть гречку.", "Зліпіть тефтелі.", "Тушкуйте в томаті 20 хвилин."], "photo_query": "meatballs tomato buckwheat"}
    taken = {ai_recipes._norm(r.title) for r in menu.RECIPES}
    assert ai_recipes.validate(good, taken)[0]
    assert "поза довідником" in ai_recipes.validate(dict(good, ingredients=good["ingredients"] + [{"key": "unicorn", "qty": 1}]), taken)[1]
    assert "не спеція" in ai_recipes.validate(dict(good, extras=["бекон"]), taken)[1]             # обмеження не обійти через «за смаком»
    assert "кількість" in ai_recipes.validate(dict(good, ingredients=[{"key": "minced", "qty": 90000}, {"key": "onion", "qty": 100}]), taken)[1]
    assert "вже є" in ai_recipes.validate(dict(good, title=menu.RECIPES[0].title), taken)[1]

    calls = []
    def fake(n, deals, oidc):
        calls.append(n)
        rec, _ = ai_recipes.validate(good, {ai_recipes._norm(r.title) for r in menu.RECIPES})
        return [rec], ["Погана: продукт поза довідником"]
    monkeypatch.setenv("CRON_SECRET", "cron-secret")
    monkeypatch.setenv("ADMIN_EMAILS", "boss@b.ua")
    monkeypatch.setenv("AI_RECIPES_AUTO", "0")                     # тут — ручне схвалення; автоматика — окремий тест
    app = create_app(str(tmp_path / "w.db"), "test-secret-0123456789", recipe_ai=fake)
    c = TestClient(app, follow_redirects=False)
    assert c.get("/cron/recipes").status_code == 403
    r = c.get("/cron/recipes", headers={"authorization": "Bearer cron-secret"}).json()
    assert r["added"] == 1 and calls == [3]
    token = register(c, "boss@b.ua")
    page = c.get("/admin/recipes").text
    assert "Курячі тефтелі в томаті з гречкою" in page and "Додати на сайт" in page
    rid = re.search(r'name="id" value="(ai-[^"]+)"', page).group(1)
    assert rid not in menu.RECIPE_BY_ID                                   # ще не на сайті
    c.post("/admin/recipes/decide", data={"csrf": token, "id": rid, "v": "yes"})
    assert rid in menu.RECIPE_BY_ID and "Черга порожня" in c.get("/admin/recipes").text
    assert "Курячі тефтелі в томаті з гречкою" in c.get("/recipes", params={"q": "тефтелі"}).text
    menu.RECIPES[:] = [x for x in menu.RECIPES if x.id != rid]; menu.RECIPE_BY_ID.pop(rid, None)   # не впливати на інші тести


AUTO_GOOD = {"title": "Гречка з куркою й цибулею", "meal": "dinner", "minutes": 40, "emoji": "🍲", "likes": [],
             "ingredients": [{"key": "chicken_fillet", "qty": 600}, {"key": "buckwheat", "qty": 300}, {"key": "onion", "qty": 150}],
             "extras": ["сіль", "перець"], "photo_query": "buckwheat chicken onion",
             "steps": ["Наріжте курку й цибулю.", "Обсмажте курку з цибулею 10 хвилин на середньому вогні.",
                       "Додайте гречку, залийте водою й тушкуйте під кришкою 20 хвилин."]}


def test_ai_recipes_auto_review(tmp_path, monkeypatch):
    """Автоматика: код відсіює зауваження каталогу, ШІ-редактор — решту; рішення — код (усі «так» → на сайті);
    власник може перевизначити; погано оцінене після публікації ховається саме."""
    from fastapi.testclient import TestClient
    from productcart import menu
    from productcart.web import ai_recipes
    from productcart.web.app import create_app
    taken = {ai_recipes._norm(r.title) for r in menu.RECIPES}
    good, _ = ai_recipes.validate(AUTO_GOOD, taken)
    assert good and not ai_recipes.code_problems(good), ai_recipes.code_problems(good)
    sloppy = dict(good, id="ai-sloppy-1", title="Гречка без цибулі в кроках", steps=good["steps"][1:] + ["Подавайте гарячою."])
    sloppy["steps"] = ["Обсмажте курку 10 хвилин.", "Додайте гречку й тушкуйте 20 хвилин.", "Подавайте гарячою."]
    assert ai_recipes.code_problems(sloppy)                          # цибуля в продуктах, але не в кроках
    bad_taste = dict(good, id="ai-badtaste-1", title="Гречка з куркою по-новому")
    asked = []

    def fake_ai(n, deals, oidc):
        return [good, sloppy, bad_taste], []

    def fake_review(recs, oidc):
        asked.extend(d["id"] for d in recs)
        yes = {k: True for k in ai_recipes.CHECKS}
        return {good["id"]: dict(yes, id=good["id"], problems=[]),
                bad_taste["id"]: dict(yes, id=bad_taste["id"], tasty=False, problems=["кисле з солодким"])}

    monkeypatch.setenv("CRON_SECRET", "cron-secret")
    monkeypatch.setenv("ADMIN_EMAILS", "boss@b.ua")
    monkeypatch.delenv("AI_RECIPES_AUTO", raising=False)
    app = create_app(str(tmp_path / "a.db"), "test-secret-0123456789", recipe_ai=fake_ai, recipe_review=fake_review)
    c = TestClient(app, follow_redirects=False)
    try:
        assert c.get("/cron/recipes-review").status_code == 403
        r = c.get("/cron/recipes", headers={"authorization": "Bearer cron-secret"}).json()
        assert r["review"]["approved"] == 1 and r["review"]["rejected"] == 2
        assert sloppy["id"] not in asked                               # код відсіяв — редактора не питали (дешевше)
        assert good["id"] in menu.RECIPE_BY_ID and bad_taste["id"] not in menu.RECIPE_BY_ID
        token = register(c, "boss@b.ua")
        page = c.get("/admin/recipes").text
        assert "На сайті" in page and "Відхилено" in page and "кисле з солодким" in page and "перевірка кодом" in page
        c.post("/admin/recipes/decide", data={"csrf": token, "id": bad_taste["id"], "v": "yes"})   # власник повернув
        assert bad_taste["id"] in menu.RECIPE_BY_ID
        c.post("/admin/recipes/decide", data={"csrf": token, "id": bad_taste["id"], "v": "no"})    # і передумав
        assert bad_taste["id"] not in menu.RECIPE_BY_ID
        conn = app.state.conn
        for i, st in enumerate((1, 2, 2)):                              # люди оцінили погано
            conn.execute("INSERT INTO recipe_ratings (voter, recipe_id, stars, at) VALUES (?, ?, ?, ?)", (f"v{i}", good["id"], st, "2026-12-09"))
        r = c.get("/cron/recipes-review", headers={"authorization": "Bearer cron-secret"}).json()
        assert r["retired"] == [good["id"]] and good["id"] not in menu.RECIPE_BY_ID
        assert "Сховано за оцінками" in c.get("/admin/recipes").text

        def broken_review(recs, oidc):
            raise RuntimeError("немає ключа")
        ai_recipes.save_pending(conn, [dict(good, id="ai-wait-1", title="Ще одна гречка з куркою")], "2026-12-09")
        app2 = create_app(str(tmp_path / "a.db"), "test-secret-0123456789", recipe_ai=fake_ai, recipe_review=broken_review)
        r = TestClient(app2).get("/cron/recipes-review", headers={"authorization": "Bearer cron-secret"}).json()
        assert "review_error" in r and [d["id"] for d in ai_recipes.pending(app2.state.conn)] == ["ai-wait-1"]   # чекає
    finally:
        ids = {good["id"], sloppy["id"], bad_taste["id"], "ai-wait-1"}
        menu.RECIPES[:] = [x for x in menu.RECIPES if x.id not in ids]
        for i in ids:
            menu.RECIPE_BY_ID.pop(i, None)


def test_recipe_stars_rating(client):
    """Зірки після готування: шторка «Як вийшло?» на рецепті, середня й кількість; 1–2★ — страву не пропонуємо, 3+ — знову так."""
    q = {"have": "eggs,cheese,pepper,onion", "t": "30", "n": "2"}
    page = client.get("/today/dish/omelette", params=q).text
    assert 'id="shRate"' in page and 'class="rs"' in page and "<b>Оцінити</b>" in page and "Ще без оцінок" not in page and 'rvote' not in page
    assert 'aria-label="Менше порцій"' in page and 'aria-label="Більше порцій"' in page and "n=1" in page and "n=3" in page   # «− 2 порції +»
    d = client.post("/recipe/rate", data={"id": "omelette", "stars": "5"}).json()
    assert d["stars"] == 5 and d["avg"] == 5.0 and d["n"] == 1 and not d["hidden"]
    page = client.get("/today/dish/omelette", params=q).text
    assert "<b>5,0</b>" in page and "1 оцінка" in page and "Ваша 5★" in page
    d = client.post("/recipe/rate", data={"id": "omelette", "stars": "2"}).json()      # передумав: так собі
    assert d["n"] == 1 and d["avg"] == 2.0 and d["hidden"]
    ids = re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=dict(q, meal="breakfast")).text)
    assert "omelette" not in ids                                                  # 1–2★ — більше не пропонуємо
    client.post("/recipe/rate", data={"id": "omelette", "stars": "4"})
    assert "omelette" in re.findall(r'data-dish="([^"]+)"', client.get("/today/dishes", params=dict(q, meal="breakfast")).text)
    assert client.post("/recipe/rate", data={"id": "nope", "stars": "5"}).status_code == 400
    page = client.get("/cook/omelette").text
    assert 'id="shRate"' in page and "<b>4,0</b>" in page


# ---------------------------------------------------------------- релевантна видача: шлях людини через сайт
FISH = {"fish", "mackerel", "herring"}          # картка анкети «Риба» (лосось і тунець — окремі)


def _deck(client, meal="dinner", have="eggs,onion,potato", t="90"):
    page = client.get("/today/dishes", params={"have": have, "t": t, "n": "2", "meal": meal}).text
    return re.findall(r'data-dish="([\w-]+)"', page)


def _rows(client, **params):
    return re.findall(r'class="rx-bm[^"]*" data-id="([^"]+)"', client.get("/recipes", params=params).text)


def test_feed_follows_behavior_end_to_end(client):
    """Анкета → оцінка → «Готую» → закладка → обмеження: кожен крок одразу змінює видачу на всіх екранах."""
    from productcart import menu
    by = menu.RECIPE_BY_ID
    token = register(client)
    # 1) анкета: риба — «не їм», курка — «смакує»
    client.post("/tastes", data={"csrf": token, "like": ["chicken"], "no": ["fish"]})
    d = _deck(client)
    assert d and not any(FISH & set(by[i].ingredients) for i in d if i in by)
    assert not any(FISH & set(by[i].ingredients) for i in _rows(client) if i in by)                 # «Рецепти» — так само
    assert not any(FISH & set(by[i].ingredients) for i in _rows(client, q="салат") if i in by)        # і пошук
    chicken = {"chicken_fillet", "chicken_thigh", "chicken_wings"}
    assert any(chicken & set(by[i].ingredients) for i in d[:5] if i in by)                           # улюблене — вгорі
    # 2) 1★ — страви більше немає ніде; 4★ — повертається
    top = d[0]
    client.post("/recipe/rate", data={"csrf": token, "id": top, "stars": "1"})
    assert top not in _deck(client) and top not in _rows(client)
    client.post("/recipe/rate", data={"csrf": token, "id": top, "stars": "4"})
    assert top in _deck(client)
    # 3) «Готую» — приготоване не пропонуємо першим наступного разу
    first = _deck(client)[0]
    client.post("/today/cooked", data={"csrf": token, "id": first, "n": "2"})
    assert first not in _deck(client)[:3]
    # 4) закладка — одразу в «Улюблених» на «Рецептах»
    fav = _deck(client)[1]
    client.post("/menu/like", data={"csrf": token, "id": fav})
    assert fav in _rows(client, f="fav") and fav in _rows(client)[:12]
    # 5) обмеження зі згодою: свинини немає ніде, навіть у закладках колоди
    client.post("/profile", data={"csrf": token, "_f": "diets", "diets": "no_pork", "health_consent": "1"})
    assert not any("pork" in by[i].ingredients for i in _deck(client, have="pork,potato,onion") if i in by)
    assert not any("pork" in by[i].ingredients for i in _rows(client) if i in by)


def test_guest_feed_follows_behavior_too(client):
    """Гість (без входу) — ті самі правила: «не їм» з анкети й 1★ працюють через cookie."""
    from productcart import menu
    by = menu.RECIPE_BY_ID
    client.post("/tastes", data={"no": ["minced"]})
    d = _deck(client, have="minced,pasta,onion")
    assert d and not any("minced" in by[i].ingredients for i in d if i in by)
    top = d[0]
    client.post("/recipe/rate", data={"id": top, "stars": "2"})
    assert top not in _deck(client, have="minced,pasta,onion")


def test_home_pick_respects_hard_rules(client):
    """Рекомендація на головній ніколи не порушує «не їм» і обмеження, хоч би яким був вибір дня."""
    from productcart import menu
    token = register(client)
    client.post("/tastes", data={"csrf": token, "no": ["chicken", "eggs", "cheese"]})
    client.post("/profile", data={"csrf": token, "_f": "diets", "diets": "vegetarian", "health_consent": "1"})
    for _ in range(3):
        rid = client.get("/home/pick").json().get("id")
        if rid:
            r = menu.RECIPE_BY_ID[rid]
            assert not ({"chicken_fillet", "chicken_thigh", "chicken_wings", "eggs", "cheese", "brynza"} & set(r.ingredients))
            assert not (menu.recipe_tags(r) & {"meat", "fish"})


def test_cook_swipe_does_not_bookmark(client):
    client.post("/recipe/vote", data={"id": "omelette", "vote": "up"})          # свайп «Готую» в колоді
    assert 'data-id="omelette"' not in client.get("/recipes", params={"f": "fav"}).text


def test_recipes_rows_use_the_same_taste_logic(client):
    """«Рецепти» сортують так само, як колода: 5★ — вище в добірці, щойно приготоване — нижче; «Смачно» зі свайпу — не закладка."""
    token = register(client)
    grid = lambda: _rows(client, f="dinner")
    before = grid()
    rid = before[len(before) // 2]
    client.post("/recipe/rate", data={"csrf": token, "id": rid, "stars": "5"})
    up = grid()
    assert up.index(rid) < before.index(rid)
    client.post("/today/cooked", data={"csrf": token, "id": rid, "n": "2"})
    assert grid().index(rid) > up.index(rid)
    client.post("/recipe/vote", data={"csrf": token, "id": before[0], "vote": "up", "src": "week"})   # «Смачно» на тижні
    assert before[0] not in _rows(client, f="fav")


def test_share_recipe_button_and_link_preview(client):
    """«Поділитися»: кнопка з посиланням на рецепт; у месенджері — прев'ю з назвою, описом і фото; відкриття й поширення — в аналітиці."""
    page = client.get("/cook/borscht").text
    assert 'class="rp-share"' in page and 'data-url="http://test/cook/borscht?s=share"' in page
    assert '<meta property="og:title" content="Борщ зі свининою">' in page and 'property="og:image"' in page
    assert 'property="og:url" content="http://test/cook/borscht"' in page
    td = client.get("/today/dish/omelette", params={"have": "eggs,cheese", "t": "30", "n": "2"}).text
    assert 'class="rp-share"' in td and 'og:title' in td
    assert client.post("/recipe/shared", data={"id": "borscht", "how": "sheet"}).status_code == 204
    assert client.get("/cook/borscht", params={"s": "share"}).status_code == 200
    rows = client.app.state.conn.execute("SELECT event FROM events WHERE event LIKE 'recipe_share%'").fetchall()
    assert {r["event"] for r in rows} == {"recipe_share", "recipe_share_open"}
    assert 'og:site_name' in client.get("/").text                          # загальне прев'ю — на всіх сторінках


def test_api_deck_for_ios_app(client):
    """Колода для застосунку iOS: той самий підбір, що й /today/dishes, але JSON; дії — наявні POST з csrf із відповіді."""
    q = {"have": "eggs,cheese,pepper,onion", "t": "30", "n": "2", "meal": "dinner"}
    page = client.get("/today/dishes", params=q).text
    d = client.get("/api/v1/deck", params=q).json()
    assert d["meal"] == "dinner" and [m["id"] for m in d["meals"]] == ["dinner", "breakfast", "salad"]
    assert d["guest"] is True and d["badge"] == "Демо-ціни" and d["cards"]
    c0 = d["cards"][0]
    assert {"id", "title", "emoji", "minutes", "photo", "buy_count", "buy_text", "href", "share_url", "similar"} <= set(c0)
    assert c0["title"] in page and f'data-dish="{c0["id"]}"' in page              # ті самі страви, що й на сайті
    assert c0["href"].startswith(f"/today/dish/{c0['id']}?") and c0["share_url"].endswith(f"/cook/{c0['id']}?s=share")
    assert all(c["photo"] is None or c["photo"].startswith("http") for c in d["cards"])
    token = register(client)
    d2 = client.get("/api/v1/deck", params=q).json()
    assert d2["guest"] is False and d2["csrf"] == token
    r = client.post("/dish/snooze", data={"csrf": d2["csrf"], "id": c0["id"]})   # «не моє» з застосунку
    assert r.status_code == 200 and r.json()["ok"]
    assert c0["id"] not in [c["id"] for c in client.get("/api/v1/deck", params=q).json()["cards"]]


def test_api_recipe_for_ios_app(client):
    """Рецепт для застосунку: продукти на n порцій, кроки, оцінки, закладка — дії ті самі, що й на сайті."""
    d = client.get("/api/v1/recipe/borscht").json()
    assert d["title"] == "Борщ зі свининою" and d["steps"] and d["ingredients"] and d["minutes"] > 0
    assert d["share_url"].endswith("/cook/borscht?s=share") and d["rating"]["count"] == 0 and d["liked"] is False
    assert d["photo"] is None or d["photo"].startswith("http")                 # застосунку — лише повні адреси фото
    q2 = {i["key"]: i["qty"] for i in client.get("/api/v1/recipe/borscht", params={"n": 2}).json()["ingredients"]}
    q4 = {i["key"]: i["qty"] for i in client.get("/api/v1/recipe/borscht", params={"n": 4}).json()["ingredients"]}
    assert q2 != q4                                                          # кількості — на скільки людей
    assert client.get("/api/v1/recipe/nope").status_code == 404
    token = register(client)
    d = client.get("/api/v1/recipe/borscht").json()
    assert d["csrf"] == token and d["guest"] is False
    client.post("/menu/like", data={"csrf": token, "id": "borscht"})
    assert client.get("/api/v1/recipe/borscht").json()["liked"] is True
    client.post("/recipe/rate", data={"csrf": token, "id": "borscht", "stars": "5"})
    assert client.get("/api/v1/recipe/borscht").json()["rating"] == {"avg": 5.0, "count": 1, "mine": 5}


def test_api_recipes_for_ios_app(client):
    """«Рецепти» для застосунку: ті самі добірки, пошук і улюблені, що й на сайті."""
    d = client.get("/api/v1/recipes").json()
    assert [r["f"] for r in d["rows"]] == ["fast", "breakfast", "dinner", "salad"] and all(r["items"] for r in d["rows"])
    assert d["results"] is None and d["liked"] == []
    page = client.get("/recipes").text
    assert d["rows"][0]["items"][0]["title"] in page
    s = client.get("/api/v1/recipes", params={"q": "борщ"}).json()
    assert s["results"] and any("Борщ" in r["title"] for r in s["results"])
    token = register(client)
    client.post("/menu/like", data={"csrf": token, "id": "borscht"})
    d = client.get("/api/v1/recipes").json()
    assert [r["id"] for r in d["liked"]] == ["borscht"] and d["liked"][0]["liked"] is True
    assert [r["id"] for r in client.get("/api/v1/recipes", params={"f": "fav"}).json()["results"]] == ["borscht"]


def test_api_home_today_parse_for_ios_app(client):
    """Головна й «Що є вдома» для застосунку; розбір фрази — той самий, що й у браузері."""
    h = client.get("/api/v1/home").json()
    assert h["guest"] is True and h["people"] >= 1 and h["go"]["today-home"] == "/today" and h["meal"] in ("breakfast", "dinner")
    t = client.get("/api/v1/today").json()
    keys = {w["key"] for w in t["words"]}
    assert {"chicken_fillet", "eggs", "rice"} <= keys and t["t"] == 60 and t["have"] == []
    assert {k["key"] for k in t["kitchen"]} >= {"stove", "oven"}
    assert client.get("/api/v1/today", params={"have": "eggs,rice", "t": "30"}).json()["have"] == ["eggs", "rice"]
    r = client.get("/api/v1/today/parse", params={"text": "в мене є курка, рис і трохи твердого сиру"}).json()
    assert r == {"keys": ["chicken_fillet", "rice", "cheese"], "others": []}
    r = client.get("/api/v1/today/parse", params={"text": "кіноа 2 пачки, морожена риба"}).json()
    assert "quinoa" in r["keys"] and "fish" in r["keys"]


def test_parse_phrase_matches_browser():
    """Розбір фрази на сервері = розбір у браузері (_say.html): відмінки, 2–3 слова, прикметники після продукту."""
    from productcart import menu
    assert menu.parse_phrase("картопля цибуля морква та сметана")[0] == ["potato", "onion", "carrot", "sour_cream"]
    assert menu.parse_phrase("квасоля консервована і помідори") == (["beans", "tomato"], [])
    assert menu.parse_phrase("ще трохи бекону та сиру твердого")[0] == ["ham", "cheese"]
    assert menu.parse_phrase("") == ([], [])
    assert menu.parse_phrase("курячі стегна та часник")[0] == ["chicken_thigh", "garlic"]     # не «філе + стегна»


def test_api_week_for_ios_app(client):
    """Тиждень і список покупок для застосунку: ті самі страви й ціни, що й на сайті; «інша страва» — той самий POST."""
    d = client.get("/api/v1/week").json()
    assert d["days"] and d["aisles"] and d["total"] > 0 and d["demo"] is True and d["can_order"] is False
    menu_page = client.get("/menu").text
    assert d["days"][0]["title"] in menu_page
    lines = [l for a in d["aisles"] for l in a["lines"]]
    assert all({"key", "name", "cost_text", "emoji"} <= set(l) for l in lines)
    assert abs(sum(l["cost"] for l in lines) - d["total"]) < 1.0                   # сума — як у кошику
    first = d["days"][0]["id"]
    client.post("/menu/swap", data={"i": "0"})                                        # «Не хочу» з застосунку (гість — без csrf)
    assert client.get("/api/v1/week").json()["days"][0]["id"] != first


def test_api_me_for_ios_app(client):
    """Профіль для застосунку; зміни — тим самим POST /profile, що й шторки сайту."""
    g = client.get("/api/v1/me").json()
    assert g["guest"] is True and g["email"] is None and {d["key"] for d in g["diet_options"]} >= {"vegan", "no_pork"}
    token = register(client)
    me = client.get("/api/v1/me").json()
    assert me["guest"] is False and me["csrf"] == token and "@" in me["email"] and me["silpo"]["linked"] is False
    client.post("/profile", data={"csrf": token, "household": "4"})
    client.post("/profile", data={"csrf": token, "_f": "kitchen", "kitchen": ["oven", "stove"]})
    me = client.get("/api/v1/me").json()
    assert me["household"] == 4 and set(me["kitchen"]) == {"oven", "stove"}


def test_api_tastes_for_ios_app(client):
    """Анкета смаків для застосунку: ті самі картки; відповідь — той самий POST /tastes, що й свайп на сайті."""
    d = client.get("/api/v1/tastes").json()
    assert len(d["cards"]) >= 10 and all(c["state"] == "" for c in d["cards"])
    c0, c1 = d["cards"][0]["id"], d["cards"][1]["id"]
    client.post("/tastes", data={"like": c0})
    client.post("/tastes", data={"no": c1})
    d = client.get("/api/v1/tastes").json()
    st = {c["id"]: c["state"] for c in d["cards"]}
    assert st[c0] == "like" and st[c1] == "no" and d["likes"] == 1 and d["dislikes"] == 1
    client.post("/tastes", data={"undo": c1})
    assert {c["id"]: c["state"] for c in client.get("/api/v1/tastes").json()["cards"]}[c1] == ""


def test_api_dishes_for_ios_app(client):
    """«Мої рецепти» для застосунку: збереження — той самий POST /dishes; кількості — на вказані порції."""
    assert client.get("/api/v1/dishes").json()["guest"] is True
    token = register(client)
    d = client.get("/api/v1/dishes").json()
    assert d["mine"] == [] and any(c["key"] == "eggs" for c in d["choices"]) and d["emojis"]
    r = client.post("/dishes", data={"csrf": token, "title": "Мій омлет", "emoji": d["emojis"][0], "minutes": "15",
                                     "servings": "2", "ing": ["eggs", "milk"], "qty": ["4", "100"], "steps": "Збити\\nСмажити"})
    assert r.status_code in (200, 303)
    mine = client.get("/api/v1/dishes").json()["mine"]
    assert len(mine) == 1 and mine[0]["title"] == "Мій омлет" and mine[0]["servings"] == 2
    assert {i["key"]: i["qty"] for i in mine[0]["ing"]} == {"eggs": 4.0, "milk": 100.0}     # як ввели — на 2 порції
    assert client.post("/api/v1/dishes/import", data={"csrf": "bad", "url": "https://x.ua"}).status_code == 401
    client.post("/dishes/delete", data={"csrf": token, "id": mine[0]["id"]})
    assert client.get("/api/v1/dishes").json()["mine"] == []


def test_api_pantry_for_ios_app(client):
    """«Що є вдома» для застосунку: додати / прибрати / термін — ті самі JSON POST, що й на сайті."""
    assert client.get("/api/v1/pantry").json()["guest"] is True
    token = register(client)
    assert client.get("/api/v1/pantry").json()["groups"] == []
    client.post("/pantry/add", data={"csrf": token, "key": ["eggs", "rice"], "other": ["каперси"]})
    d = client.get("/api/v1/pantry").json()
    keys = {i["key"] for g in d["groups"] for i in g["items"]}
    assert keys == {"eggs", "rice"} and d["other"] == ["каперси"] and d["cook"].startswith("/today/dishes?")
    client.post("/pantry/remove", data={"csrf": token, "key": "rice"})
    assert {i["key"] for g in client.get("/api/v1/pantry").json()["groups"] for i in g["items"]} == {"eggs"}


def test_api_notify_for_ios_app(client):
    """Сповіщення для застосунку: збереження — той самий POST /notify."""
    assert client.get("/api/v1/notify").json()["guest"] is True
    token = register(client)
    d = client.get("/api/v1/notify").json()
    assert d["guest"] is False and d["watch"] == []
    client.post("/notify", data={"csrf": token, "tg_deals": "1", "watch_default": "20", "w": ["кава", "сир"], "wmin": ["30", ""]})
    d = client.get("/api/v1/notify").json()
    assert d["tg_deals"] is True and [w["word"] for w in d["watch"]] == ["кава", "сир"]


def test_family_shared_menu_and_list(client):
    """Сім'я: запрошення посиланням → учасник бачить те саме меню й ті самі галочки; вийти — знову своє меню."""
    from fastapi.testclient import TestClient
    owner = register(client, "mama@b.ua")
    assert client.get("/api/v1/family").json()["role"] == "alone"
    assert "Запросити" in client.get("/me").text
    d = client.post("/family/invite?json=1", data={"csrf": owner}).json()
    code = d["link"].rsplit("/", 1)[1]
    assert d["link"].startswith("http://test/f/") and d["role"] == "alone"
    week_o = client.get("/api/v1/week").json()

    other = TestClient(client.app, follow_redirects=False)
    page = other.get(f"/f/{code}")                                   # гість: спершу акаунт, потім назад до запрошення
    assert "mama кличе вас у сім'ю" in page.text and "Створити акаунт" in page.text
    r = other.post("/register", data={"email": "tato@b.ua", "password": "password123", "agree": "1"})
    assert r.headers["location"] == f"/f/{code}"
    tok = csrf(other.get(f"/f/{code}").text)
    assert other.post("/family/join", data={"csrf": tok, "code": code}).headers["location"] == "/buy"

    st = other.get("/api/v1/family").json()
    assert st["role"] == "member" and [p["name"] for p in st["people"]] == ["mama", "tato"]
    assert client.get("/api/v1/family").json()["role"] == "owner"
    week_m = other.get("/api/v1/week").json()
    assert [x["id"] for x in week_m["days"]] == [x["id"] for x in week_o["days"]] and week_m["family"] is True
    key = week_m["key"]
    assert key == week_o["key"]

    item = week_m["aisles"][0]["lines"][0]["key"]                    # учасник зняв галочку — власник бачить
    assert other.post("/list/check", data={"csrf": tok, "key": key, "items": item, "on": "0"}).json()["skip"] == [item]
    assert client.get("/api/v1/list", params={"key": key}).json()["skip"] == [item]
    assert client.get("/api/v1/week").json()["checks"]["skip"] == [item]
    assert "data-sync" in client.get("/buy").text and "Спільний кошик" in client.get("/buy").text
    client.post("/list/check", data={"csrf": owner, "key": key, "items": item, "on": "1"})
    assert other.get("/api/v1/list", params={"key": key}).json()["skip"] == []
    other.post("/list/check", data={"csrf": tok, "key": key, "items": item, "on": "0", "all": "0"})
    assert client.get("/api/v1/list", params={"key": key}).json()["cleared"] is True
    assert client.get("/api/v1/list", params={"key": "skip:інше:2"}).json()["skip"] == []     # нове меню — чистий список

    other.post("/menu/swap", data={"csrf": tok, "i": "0"})            # заміна страви учасником — у спільному меню
    assert client.get("/api/v1/week").json()["days"][0]["id"] != week_o["days"][0]["id"]

    tato = st["people"][1]["id"]                                       # власник прибирає учасника
    client.post("/family/leave", data={"csrf": owner, "id": str(tato)})
    assert other.get("/api/v1/family").json()["role"] == "alone"
    assert other.get("/api/v1/week").json()["family"] is False


def test_family_rules(client):
    """Чуже запрошення, своє запрошення, оновлене посилання, вихід учасника, без входу."""
    from fastapi.testclient import TestClient
    assert client.get("/family").headers["location"] == "/login"
    assert client.post("/list/check", data={"csrf": "x", "key": "skip:a:2"}).status_code == 400
    owner = register(client, "a1@b.ua")
    code = client.post("/family/invite?json=1", data={"csrf": owner}).json()["link"].rsplit("/", 1)[1]
    assert "Це ваше запрошення" in client.get(f"/f/{code}").text
    assert client.post("/family/join?json=1", data={"csrf": owner, "code": code}).status_code == 400
    new = client.post("/family/invite?json=1", data={"csrf": owner, "renew": "1"}).json()["link"].rsplit("/", 1)[1]
    assert new != code
    o2 = TestClient(client.app, follow_redirects=False)
    t2 = register(o2, "a2@b.ua")
    assert "застаріло" in o2.get(f"/f/{code}").text
    r = o2.post("/family/join?json=1", data={"csrf": t2, "code": code})
    assert r.status_code == 400 and "застаріло" in r.json()["error"]
    assert o2.post("/family/join?json=1", data={"csrf": t2, "code": new}).json()["role"] == "member"
    assert "Ви вже в сім'ї" in o2.get(f"/f/{new}").text
    assert o2.post("/family/invite?json=1", data={"csrf": t2}).status_code == 400       # запрошує лише організатор
    o2.post("/family/leave", data={"csrf": t2})
    assert o2.get("/api/v1/family").json()["role"] == "alone"
    assert "Сім'я" in client.get("/family").text


def test_recipe_shows_kbju(client):
    """КБЖУ на 1 порцію: на сторінці рецепта й у відповіді для застосунку — ті самі числа, що рахує menu.nutrition."""
    from productcart import menu
    n = menu.nutrition(menu.RECIPE_BY_ID["omelette"])
    html = client.get("/cook/omelette").text
    assert "rp-kb" in html and f"білки {n['p']} г" in html and f"вуглеводи {n['c']} г" in html
    assert client.get("/api/v1/recipe/omelette").json()["nutrition"] == n


def test_body_norm_page_and_api(client):
    """Моя норма: без згоди не зберігаємо; зберегли — норма в профілі, % норми в рецепті; видалити — стерто."""
    assert client.get("/profile/body").headers["location"] == "/login"
    tok = register(client)
    assert "Вказати" in client.get("/me").text
    form = {"csrf": tok, "sex": "f", "age": "32", "height": "165", "weight": "68,5", "activity": "light", "goal": "lose"}
    r = client.post("/profile/body", data=form)
    assert r.status_code == 400 and "згоду" in r.text
    assert client.post("/profile/body", data=dict(form, age="7", health_consent="1")).status_code == 400
    assert client.post("/profile/body", data=dict(form, health_consent="1")).headers["location"] == "/profile/body?saved=1"
    page = client.get("/profile/body?saved=1").text
    from productcart import menu
    n = menu.daily_norm(dict(form, weight="68.5"))
    assert "ккал на день" in page and str(n["p"]) in page
    assert "{:,}".format(n["kcal"]).replace(",", " ") + " ккал на день" in client.get("/me").text
    me = client.get("/api/v1/me").json()
    assert me["nutrition"]["norm"] == n and me["nutrition"]["body"]["weight"] == 68.5
    share = client.get("/api/v1/recipe/omelette").json()["norm_share"]
    assert share == round(menu.kcal_per_portion(menu.RECIPE_BY_ID["omelette"]) / n["kcal"] * 100)
    assert f"{share}% вашої денної норми" in client.get("/cook/omelette").text
    j = client.post("/profile/body", data={"csrf": tok, "op": "delete"}, headers={"Accept": "application/json"}).json()
    assert j["body"] is None and j["norm"] is None
    assert client.get("/api/v1/recipe/omelette").json()["norm_share"] is None
