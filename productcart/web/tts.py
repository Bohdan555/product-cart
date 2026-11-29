"""Озвучка кроків рецепта «живим» голосом (ElevenLabs). Без ключа — None, і сторінка читає голосом пристрою.

Кожен текст озвучуємо один раз і зберігаємо (рецепти не змінюються) — платимо лише за перше прослуховування.
Озвучуємо лише текст наших рецептів (кроки / «Підготуйте: …» з інгредієнтів), а не будь-що — щоб ключ не можна було
використати як безкоштовний синтезатор.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import re

import httpx

from . import logs, security

log = logging.getLogger(__name__)
API = "https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_22050_32"
MODEL = "eleven_multilingual_v2"
DEFAULT_VOICE = "21m00Tcm4TlvDq8ikWAM"      # змінюється змінною ELEVENLABS_VOICE
MAX_CHARS = 700
DAY_CAP = int(os.environ.get("ELEVENLABS_DAY_CHARS") or 40000)   # нових символів на добу — запобіжник від перевитрати


def key() -> str | None:
    return os.environ.get("ELEVENLABS_API_KEY") or None


# Голоси на вибір (бібліотека ElevenLabs, багатомовні). Обраний — у змінній ELEVENLABS_VOICE (id або ключ звідси).
VOICES = {"rachel": "21m00Tcm4TlvDq8ikWAM", "sarah": "EXAVITQu4vr4xnSDxMaL", "charlotte": "XB0fDUnXU5powFXDhCwa",
          "lily": "pFZP5JQG7iQjIQuC4Bku", "george": "JBFqnCBsd6RMkjVDRZzb", "daniel": "onwK4e9ZLuTAKqWW03F9"}


def voice(pick: str | None = None) -> str:
    """Голос для озвучки; pick — лише зі списку VOICES (зразки для вибору), інакше — обраний."""
    if pick in VOICES:
        return VOICES[pick]
    v = os.environ.get("ELEVENLABS_VOICE") or DEFAULT_VOICE
    return VOICES.get(v, v)


_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")
_UNITS = {"г": ("грам", "грами", "грамів", "грама"), "кг": ("кілограм", "кілограми", "кілограмів", "кілограма"),
          "мл": ("мілілітр", "мілілітри", "мілілітрів", "мілілітра"), "л": ("літр", "літри", "літрів", "літра"),
          "шт": ("штука", "штуки", "штук", "штуки"), "хв": ("хвилина", "хвилини", "хвилин", "хвилини"),
          "год": ("година", "години", "годин", "години")}


def _plural(n: float, forms) -> str:
    if n != int(n):
        return forms[3]
    n = abs(int(n)) % 100
    k = n % 10
    return forms[2] if 10 < n < 20 else forms[0] if k == 1 else forms[1] if 2 <= k <= 4 else forms[2]


def spoken(text: str) -> str:
    """«Сир — 400 г» → «Сир, 400 грамів»; емодзі геть. Так само, як читає голос пристрою (_cookmode.html)."""
    t = _EMOJI.sub("", text or "")
    t = re.sub(r"(\d+(?:[,.]\d+)?)\s*(кг|мл|шт|хв|год|г|л)(?![а-яіїєґА-ЯІЇЄҐ])",
               lambda m: f"{m.group(1)} {_plural(float(m.group(1).replace(',', '.')), _UNITS[m.group(2).lower()])}", t)
    t = re.sub(r"(\d+)\s*°\s*[CС]?", lambda m: f"{m.group(1)} {_plural(float(m.group(1)), ('градус', 'градуси', 'градусів', 'градуса'))}", t)
    t = re.sub(r"\s+[—–-]\s+", ", ", t)
    return re.sub(r"\s+", " ", t).strip()


def allowed(text: str, steps, ingredient_names, extras=()) -> bool:
    """Чи це справді текст рецепта: один із кроків або «Підготуйте. Назва — кількість. …» з його інгредієнтів."""
    text = (text or "").strip()
    if not text or len(text) > MAX_CHARS:
        return False
    if text in steps:
        return True
    if not text.startswith("Підготуйте."):
        return False
    names = [n.lower() for n in list(ingredient_names) + list(extras)]
    items = [x.strip() for x in text[len("Підготуйте."):].split(". ") if x.strip()]
    for it in items:
        it = _EMOJI.sub("", it).strip().rstrip(".").lower()
        name = it.split(" — ")[0].strip()
        if name not in names:
            return False
        rest = it[len(name):].strip()
        if rest and not re.fullmatch(r"—\s*[\d,.]+\s*[а-яіїєґ.]{0,4}", rest):
            return False
    return True


def audio(conn, text: str, pick: str | None = None) -> bytes | None:
    """mp3 для тексту: з кешу або щойно від ElevenLabs. None — немає ключа або сервіс не відповів."""
    k = key()
    if not k:
        return None
    say = spoken(text)
    vid = voice(pick)
    h = hashlib.sha256(f"{vid}|{MODEL}|{say}".encode()).hexdigest()
    r = conn.execute("SELECT audio FROM tts_cache WHERE h=?", (h,)).fetchone()
    if r:
        return base64.b64decode(r["audio"])
    since = security.iso(security.now()).split("T")[0]
    used = conn.execute("SELECT COALESCE(SUM(chars), 0) AS n FROM tts_cache WHERE ts >= ?", (since,)).fetchone()["n"]
    if used + len(say) > DAY_CAP:
        logs.event(log, "tts.day_cap", logging.WARNING, used=used)
        return None
    try:
        resp = httpx.post(API.format(voice=vid), headers={"xi-api-key": k, "accept": "audio/mpeg"},
                          json={"text": say, "model_id": MODEL,
                                "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "style": 0.0, "use_speaker_boost": True}},
                          timeout=40)
    except httpx.HTTPError as e:
        logs.event(log, "tts.error", logging.WARNING, err=type(e).__name__)
        return None
    if resp.status_code != 200 or not resp.content:
        logs.event(log, "tts.error", logging.WARNING, status=resp.status_code, body=resp.text[:200])
        return None
    conn.execute("INSERT INTO tts_cache (h, audio, chars, ts) VALUES (?, ?, ?, ?) ON CONFLICT(h) DO NOTHING",
                 (h, base64.b64encode(resp.content).decode(), len(say), security.iso(security.now())))
    logs.event(log, "tts.new", chars=len(say))
    return resp.content
