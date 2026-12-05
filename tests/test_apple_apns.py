"""Застосунок iOS: «Увійти з Apple» (перевірка identity token) і нативні push (APNs) — без мережі, з підробленими ключами."""
import base64
import hashlib
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi.testclient import TestClient

from productcart.web import apns as ap
from productcart.web.app import create_app
from productcart.web.apple_auth import AppleAuth, AppleError
from test_web import FakeGateway, register

SECRET = "x" * 32
AUD = "ua.koshyk.app"
TOK = "ab" * 32


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_pn = RSA.public_key().public_numbers()
JWK = {"kid": "k1", "kty": "RSA", "alg": "RS256", "n": b64u(_pn.n.to_bytes(256, "big")), "e": b64u(_pn.e.to_bytes(3, "big"))}


def apple_token(sub="001.abc", email="cook@example.com", nonce="raw-nonce", aud=AUD, exp=None, key=RSA, kid="k1"):
    h = b64u(json.dumps({"alg": "RS256", "kid": kid}).encode())
    c = {"iss": "https://appleid.apple.com", "aud": aud, "sub": sub, "exp": exp or time.time() + 600,
         "nonce": hashlib.sha256(nonce.encode()).hexdigest(), "email_verified": "true"}
    if email:
        c["email"] = email
    p = b64u(json.dumps(c).encode())
    s = key.sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{h}.{p}.{b64u(s)}"


def test_apple_verify_rules():
    a = AppleAuth(audience=AUD, keys_fetcher=lambda: [JWK])
    assert a.verify(apple_token(), "raw-nonce") == {"sub": "001.abc", "email": "cook@example.com", "email_verified": True}
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    for bad, nonce in [(apple_token(key=other), "raw-nonce"),             # чужий підпис
                       (apple_token(aud="com.other"), "raw-nonce"),       # не наш застосунок
                       (apple_token(exp=time.time() - 5), "raw-nonce"),   # прострочено
                       (apple_token(), "інший"),                          # nonce не збігся
                       (apple_token(kid="nope"), "raw-nonce"),            # невідомий ключ
                       ("сміття", "raw-nonce")]:
        with pytest.raises(AppleError):
            a.verify(bad, nonce)


def test_apple_login_creates_links_and_signs_in(tmp_path):
    app = create_app(db_path=str(tmp_path / "a.db"), app_secret=SECRET, base_url="http://test", gateway=FakeGateway(),
                     apple=AppleAuth(audience=AUD, keys_fetcher=lambda: [JWK]))
    with TestClient(app, follow_redirects=False) as c:
        assert c.post("/api/v1/auth/apple", data={"identity_token": apple_token(), "nonce": "bad"}).status_code == 400
        r = c.post("/api/v1/auth/apple", data={"identity_token": apple_token(), "nonce": "raw-nonce"})
        assert r.json() == {"ok": True, "new": True}
        me = c.get("/api/v1/me").json()
        assert me["guest"] is False and me["email"] == "cook@example.com"
        c.cookies.clear()               # наступні входи Apple вже без email — впізнаємо за sub
        assert c.post("/api/v1/auth/apple", data={"identity_token": apple_token(email=None), "nonce": "raw-nonce"}).json()["new"] is False
        assert c.get("/api/v1/me").json()["email"] == "cook@example.com"
        c.cookies.clear()               # вже є акаунт з паролем на ту саму підтверджену адресу — той самий акаунт
        register(c, "pw@example.com")
        c.cookies.clear()
        r = c.post("/api/v1/auth/apple", data={"identity_token": apple_token(sub="002.x", email="pw@example.com"), "nonce": "raw-nonce"})
        assert r.json()["new"] is False and c.get("/api/v1/me").json()["email"] == "pw@example.com"


class FakeAPNs(ap.APNs):
    def __init__(self):
        k = ec.generate_private_key(ec.SECP256R1())
        pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        self.pub = k.public_key()
        self.sent, self.gone = [], set()
        super().__init__(key_pem=pem, key_id="KEY1", team_id="TEAM1", topic=AUD, poster=self.post)

    def post(self, url, headers, body):
        self.sent.append((url, headers, json.loads(body)))
        return (410, '{"reason":"Unregistered"}') if url.rsplit("/", 1)[-1] in self.gone else (200, "")


def test_apns_provider_token_is_valid_es256():
    f = FakeAPNs()
    jwt = f.provider_token()
    h, p, s = jwt.split(".")
    raw = base64.urlsafe_b64decode(s + "==")
    sig = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    f.pub.verify(sig, f"{h}.{p}".encode(), ec.ECDSA(hashes.SHA256()))
    assert json.loads(base64.urlsafe_b64decode(h + "==")) == {"alg": "ES256", "kid": "KEY1"}
    assert json.loads(base64.urlsafe_b64decode(p + "=="))["iss"] == "TEAM1" and f.provider_token() == jwt   # кеш


def test_apns_register_send_and_cleanup(tmp_path):
    fake = FakeAPNs()
    app = create_app(db_path=str(tmp_path / "p.db"), app_secret=SECRET, base_url="http://test", gateway=FakeGateway(),
                     apns_client=fake)
    with TestClient(app, follow_redirects=False) as c:
        assert c.post("/api/v1/push/apns", data={"csrf": "x", "token": TOK}).status_code == 401      # гість
        token = register(c)
        assert c.post("/api/v1/push/apns", data={"csrf": token, "token": "zz"}).status_code == 400
        r = c.post("/api/v1/push/apns", data={"csrf": token, "token": TOK, "sandbox": "1"}).json()
        assert r["ok"] and r["sent"] == 1
        url, headers, body = fake.sent[-1]
        assert url == f"{ap.SANDBOX}/3/device/{TOK}" and headers["apns-topic"] == AUD and headers["apns-push-type"] == "alert"
        assert body["aps"]["alert"]["title"].startswith("Сповіщення ввімкнено") and body["url"] == "/notify"
        assert c.post("/api/v1/push/apns", data={"csrf": token, "token": TOK, "sandbox": "1"}).json()["sent"] == 0   # повтор — без «привіт»
        n = c.get("/api/v1/notify").json()
        assert n["phone_ready"] is True and n["phone_on"] is True and "На телефон" in c.get("/api/v1/me").json()["notify"]
        tok2 = "cd" * 32                # другий телефон, з якого застосунок уже видалили: Apple каже «Unregistered»
        fake.gone.add(tok2)
        assert c.post("/api/v1/push/apns", data={"csrf": token, "token": tok2}).json()["sent"] == 1
        conn = c.app.state.conn
        assert [r["token"] for r in conn.execute("SELECT token FROM apns_tokens").fetchall()] == [TOK]
        c.post("/api/v1/push/apns", data={"csrf": token, "token": TOK, "remove": "1"})
        assert conn.execute("SELECT COUNT(*) AS n FROM apns_tokens").fetchone()["n"] == 0


def test_account_delete_removes_everything(tmp_path):
    """Видалити акаунт (вимога App Store): лише з підтвердженням; профіль, сесія, Apple, push — зникають."""
    fake = FakeAPNs()
    app = create_app(db_path=str(tmp_path / "d.db"), app_secret=SECRET, base_url="http://test", gateway=FakeGateway(),
                     apple=AppleAuth(audience=AUD, keys_fetcher=lambda: [JWK]), apns_client=fake)
    with TestClient(app, follow_redirects=False) as c:
        c.post("/api/v1/auth/apple", data={"identity_token": apple_token(), "nonce": "raw-nonce"})
        csrf = c.get("/api/v1/me").json()["csrf"]
        c.post("/api/v1/push/apns", data={"csrf": csrf, "token": TOK})
        assert c.post("/account/delete", data={"csrf": csrf}).status_code == 400          # без підтвердження
        assert c.post("/account/delete", data={"csrf": "bad", "confirm": "1"}).status_code == 400
        assert c.post("/account/delete", data={"csrf": csrf, "confirm": "1"}).json() == {"ok": True}
        assert c.get("/api/v1/me").json()["guest"] is True
        conn = c.app.state.conn
        for t in ("users", "apple_ids", "apns_tokens", "profiles", "sessions"):
            assert conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] == 0, t
        assert c.post("/api/v1/auth/apple", data={"identity_token": apple_token(), "nonce": "raw-nonce"}).json()["new"] is True
