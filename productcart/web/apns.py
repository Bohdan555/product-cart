"""Нативні push-сповіщення iPhone (APNs) для застосунку «Кошик».

Ключ — файл .p8 з Apple Developer (Keys → «+» → Apple Push Notifications service). Змінні середовища:
APNS_KEY (вміст .p8 цілком), APNS_KEY_ID, APNS_TEAM_ID, APNS_TOPIC (Bundle ID, типово ua.koshyk.app).
Без них APNs вимкнено — решта сайту працює як раніше.

APNs працює лише через HTTP/2 (httpx з пакетом h2). Токен постачальника (JWT ES256) живе до години — оновлюємо
раз на 50 хв.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

PROD = "https://api.push.apple.com"
SANDBOX = "https://api.sandbox.push.apple.com"
TOKEN_RE = re.compile(r"^[0-9a-f]{64,200}$")


class Gone(Exception):
    """Пристрій більше не приймає сповіщень (застосунок видалено чи токен застарів) — токен прибираємо."""


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def valid_token(t: str) -> bool:
    return bool(TOKEN_RE.match(t))


class APNs:
    def __init__(self, key_pem: str | None = None, key_id: str | None = None, team_id: str | None = None,
                 topic: str | None = None, poster=None):
        self.key_pem = (key_pem if key_pem is not None else os.environ.get("APNS_KEY", "")).replace("\\n", "\n").strip()
        self.key_id = key_id if key_id is not None else os.environ.get("APNS_KEY_ID", "")
        self.team_id = team_id if team_id is not None else os.environ.get("APNS_TEAM_ID", "")
        self.topic = topic or os.environ.get("APNS_TOPIC", "ua.koshyk.app")
        self._post = poster or self._http2_post       # у тестах — підробка
        self._jwt, self._jwt_at = "", 0.0
        self._client = None

    @property
    def enabled(self) -> bool:
        return bool(self.key_pem and self.key_id and self.team_id)

    def provider_token(self) -> str:
        if self._jwt and time.time() - self._jwt_at < 50 * 60:
            return self._jwt
        key = serialization.load_pem_private_key(self.key_pem.encode(), password=None)
        now = int(time.time())
        head = b64u(json.dumps({"alg": "ES256", "kid": self.key_id}).encode())
        body = b64u(json.dumps({"iss": self.team_id, "iat": now}).encode())
        der = key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        self._jwt = f"{head}.{body}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
        self._jwt_at = now
        return self._jwt

    def _http2_post(self, url: str, headers: dict, body: bytes) -> tuple[int, str]:
        import httpx
        if self._client is None:
            self._client = httpx.Client(http2=True, timeout=10)     # потрібен пакет h2 (requirements.txt)
        r = self._client.post(url, headers=headers, content=body)
        return r.status_code, r.text

    def send(self, device: str, sandbox: bool, title: str, body: str, url: str = "/", tag: str | None = None,
             badge: int | None = None) -> bool:
        """True — Apple прийняла; APNs вимкнено — False. Gone — токен більше не дійсний; інша відмова — RuntimeError."""
        if not self.enabled:
            return False
        aps: dict = {"alert": {"title": title, "body": body[:240]}, "sound": "default"}
        if badge is not None:
            aps["badge"] = badge
        if tag:
            aps["thread-id"] = tag
        headers = {"authorization": f"bearer {self.provider_token()}", "apns-topic": self.topic,
                   "apns-push-type": "alert", "apns-priority": "10"}
        if tag:
            headers["apns-collapse-id"] = tag[:64]
        status, text = self._post(f"{SANDBOX if sandbox else PROD}/3/device/{device}", headers,
                                  json.dumps({"aps": aps, "url": url}, ensure_ascii=False).encode())
        if status == 200:
            return True
        reason = ""
        try:
            reason = json.loads(text or "{}").get("reason", "")
        except Exception:
            pass
        if status == 410 or reason in ("BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"):
            raise Gone(reason or str(status))
        if status == 403 and reason in ("ExpiredProviderToken", "InvalidProviderToken"):
            self._jwt = ""                               # перепідпишемо наступного разу
        raise RuntimeError(f"APNs {status} {reason}")
