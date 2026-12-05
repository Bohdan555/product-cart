"""«Увійти з Apple» для застосунку iOS.

Застосунок отримує від Apple підписаний токен (identity token, JWT) і надсилає його нам разом із «сирим» nonce.
Ми перевіряємо підпис ключем Apple (https://appleid.apple.com/auth/keys), видавця, адресата (наш Bundle ID),
термін дії і nonce (у токені — його SHA-256). Беремо лише sub (постійний ідентифікатор людини в нашій команді
Apple) і email, якщо Apple його дала (вона дає його лише при першому вході; може бути «прихована» адреса).

Налаштування: APPLE_AUDIENCE — Bundle ID застосунку (типово ua.koshyk.app; кілька — через кому).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

ISSUER = "https://appleid.apple.com"
KEYS_URL = "https://appleid.apple.com/auth/keys"


class AppleError(Exception):
    """Токен не пройшов перевірку. Текст — для журналу, людині показуємо загальне повідомлення."""


def b64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def fetch_keys() -> list[dict]:
    with httpx.Client(timeout=10) as c:
        r = c.get(KEYS_URL)
        r.raise_for_status()
        return r.json()["keys"]


class AppleAuth:
    """Перевірка identity token. У тестах ключі підміняються (keys_fetcher) — без мережі."""

    def __init__(self, audience: str | None = None, keys_fetcher=None):
        aud = audience if audience is not None else os.environ.get("APPLE_AUDIENCE", "ua.koshyk.app")
        self.audiences = {a.strip() for a in aud.split(",") if a.strip()}
        self._fetch = keys_fetcher or fetch_keys
        self._keys: dict[str, dict] = {}
        self._keys_at = 0.0

    def _key(self, kid: str) -> dict:
        # ключі Apple кешуємо на годину; невідомий kid — Apple могла змінити ключі, перечитуємо одразу
        if kid not in self._keys or time.time() - self._keys_at > 3600:
            self._keys = {k["kid"]: k for k in self._fetch()}
            self._keys_at = time.time()
        if kid not in self._keys:
            raise AppleError("невідомий ключ Apple")
        return self._keys[kid]

    def verify(self, token: str, raw_nonce: str) -> dict:
        """Повертає {"sub", "email", "email_verified"} або кидає AppleError."""
        try:
            h64, p64, s64 = token.split(".")
            header, claims = json.loads(b64u(h64)), json.loads(b64u(p64))
            sig = b64u(s64)
        except Exception:
            raise AppleError("зіпсований токен")
        if header.get("alg") != "RS256":
            raise AppleError("непідтримуваний алгоритм")
        jwk = self._key(str(header.get("kid", "")))
        pub = rsa.RSAPublicNumbers(int.from_bytes(b64u(jwk["e"]), "big"), int.from_bytes(b64u(jwk["n"]), "big")).public_key()
        try:
            pub.verify(sig, f"{h64}.{p64}".encode(), padding.PKCS1v15(), hashes.SHA256())
        except Exception:
            raise AppleError("підпис не збігся")
        if claims.get("iss") != ISSUER:
            raise AppleError("чужий видавець")
        aud = claims.get("aud")
        if not (set(aud) if isinstance(aud, list) else {aud}) & self.audiences:
            raise AppleError("токен не для нашого застосунку")
        if float(claims.get("exp", 0)) < time.time():
            raise AppleError("токен прострочено")
        want = hashlib.sha256(raw_nonce.encode()).hexdigest()
        if not raw_nonce or claims.get("nonce") != want:
            raise AppleError("nonce не збігся")
        sub = str(claims.get("sub") or "")
        if not sub:
            raise AppleError("немає sub")
        return {"sub": sub, "email": str(claims.get("email") or "").strip().lower(),
                "email_verified": claims.get("email_verified") in (True, "true")}
