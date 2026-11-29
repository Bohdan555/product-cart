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

from . import logs, security, stress

log = logging.getLogger(__name__)
BASE = "https://api.elevenlabs.io/v1"
API = BASE + "/text-to-speech/{voice}?output_format=mp3_44100_64"
MODELS = {"v2": "eleven_multilingual_v2", "v3": "eleven_v3"}     # обрана — ELEVENLABS_MODEL (ключ звідси)
SPEECH = "4"          # версія підготовки тексту (числа словами, розмовні фрази) — входить у ключ кешу
DEFAULT_VOICE = "s:0ZQZuw8Sn4cU0rN1Tm2K"    # Ярослава (українська, з бібліотеки) — обрала власниця; змінюється ELEVENLABS_VOICE
FALLBACK_VOICE = "21m00Tcm4TlvDq8ikWAM"     # Rachel — якщо бібліотечний голос недоступний
MAX_CHARS = 700
DAY_CAP = int(os.environ.get("ELEVENLABS_DAY_CHARS") or 40000)   # нових символів на добу — запобіжник від перевитрати


def key() -> str | None:
    return os.environ.get("ELEVENLABS_API_KEY") or None


# Голоси на вибір (бібліотека ElevenLabs, багатомовні). Обраний — у змінній ELEVENLABS_VOICE (id або ключ звідси).
VOICES = {"rachel": "21m00Tcm4TlvDq8ikWAM", "sarah": "EXAVITQu4vr4xnSDxMaL", "charlotte": "XB0fDUnXU5powFXDhCwa",
          "lily": "pFZP5JQG7iQjIQuC4Bku", "george": "JBFqnCBsd6RMkjVDRZzb", "daniel": "onwK4e9ZLuTAKqWW03F9"}


def model(pick: str | None = None) -> str:
    return pick if pick in MODELS else (os.environ.get("ELEVENLABS_MODEL") or "v2")


def _get(path: str, **params):
    r = httpx.get(BASE + path, params=params, headers={"xi-api-key": key() or ""}, timeout=20)
    r.raise_for_status()
    return r.json()


def shared_uk(conn, fresh: bool = False) -> list[dict]:
    """Українські голоси з бібліотеки ElevenLabs (найпопулярніші), кеш на добу. Без ключа — []."""
    import json
    if not key():
        return []
    raw = conn.execute("SELECT value FROM settings WHERE key='tts_shared_uk'").fetchone()
    day = security.iso(security.now()).split("T")[0]
    if raw and not fresh:
        data = json.loads(raw["value"])
        if data.get("day") == day and data["items"]:
            return data["items"]
    try:
        res = _get("/shared-voices", page_size=30, language="uk", sort="usage_character_count_1y")
    except httpx.HTTPError as e:
        resp = getattr(e, "response", None)
        logs.event(log, "tts.shared_error", logging.WARNING, err=type(e).__name__,
                   status=getattr(resp, "status_code", None), body=(resp.text[:300] if resp is not None else None))
        return []
    logs.event(log, "tts.shared", n=len(res.get("voices", [])), keys=",".join(sorted((res.get("voices") or [{}])[0].keys()))[:300])
    items = [{"id": v.get("voice_id"), "owner": v.get("public_owner_id"), "name": v.get("name"), "gender": v.get("gender"),
              "age": v.get("age"), "accent": v.get("accent"), "use": v.get("use_case"), "desc": (v.get("description") or "")[:160],
              "preview": v.get("preview_url")} for v in res.get("voices", []) if v.get("voice_id") and v.get("public_owner_id")]
    conn.execute("INSERT INTO settings (key, value) VALUES ('tts_shared_uk', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (json.dumps({"day": day, "items": items}, ensure_ascii=False),))
    return items


def _ensure(conn, sv: dict) -> str | None:
    """Голос із бібліотеки треба один раз додати до «Моїх голосів», щоб ним озвучувати."""
    k = f"tts_added:{sv['id']}"
    r = conn.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
    if r:
        return r["value"]
    try:
        resp = httpx.post(f"{BASE}/voices/add/{sv['owner']}/{sv['id']}", headers={"xi-api-key": key() or ""},
                          json={"new_name": f"{sv['name']} (Кошик)"[:60]}, timeout=20)
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        logs.event(log, "tts.add_voice_error", logging.WARNING, status=resp.status_code, body=resp.text[:200])
        return None
    vid = resp.json().get("voice_id") or sv["id"]
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, vid))
    return vid


def voice(pick: str | None = None, conn=None) -> str | None:
    """Голос: pick — ключ із VOICES або «s:<id>» українського з бібліотеки (лише з першої десятки), інакше — обраний."""
    if pick in VOICES:
        return VOICES[pick]
    if pick and pick.startswith("s:") and conn is not None:
        sv = next((x for x in shared_uk(conn)[:10] if x["id"] == pick[2:]), None)
        return _ensure(conn, sv) if sv else None
    v = os.environ.get("ELEVENLABS_VOICE") or DEFAULT_VOICE
    if v.startswith("s:"):
        if conn is None:
            return FALLBACK_VOICE
        r = conn.execute("SELECT value FROM settings WHERE key=?", (f"tts_added:{v[2:]}",)).fetchone()
        if r:                                       # уже доданий до «Моїх голосів» — бібліотеку не питаємо
            return r["value"]
        sv = next((x for x in shared_uk(conn) if x["id"] == v[2:]), None)
        return (_ensure(conn, sv) if sv else None) or FALLBACK_VOICE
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


# ---- числа словами (українська, називний відмінок, рід — за наступним словом) ----
_ONES = ["нуль", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"]
_TEENS = ["десять", "одинадцять", "дванадцять", "тринадцять", "чотирнадцять", "п'ятнадцять", "шістнадцять", "сімнадцять",
          "вісімнадцять", "дев'ятнадцять"]
_TENS = ["", "", "двадцять", "тридцять", "сорок", "п'ятдесят", "шістдесят", "сімдесят", "вісімдесят", "дев'яносто"]
_HUND = ["", "сто", "двісті", "триста", "чотириста", "п'ятсот", "шістсот", "сімсот", "вісімсот", "дев'ятсот"]
_FEM = ("хвилин", "годин", "шту", "ложк", "склянк", "дрібк", "пачк", "банк", "головк", "частин", "секунд", "жмен", "скибк", "чашк")


def _under_1000(n: int, fem: bool) -> list[str]:
    out = []
    if n >= 100:
        out.append(_HUND[n // 100]); n %= 100
    if 10 <= n < 20:
        out.append(_TEENS[n - 10]); return out
    if n >= 20:
        out.append(_TENS[n // 10]); n %= 10
    if n or not out:
        out.append(("одна" if n == 1 else "дві" if n == 2 else _ONES[n]) if fem else _ONES[n])
    return out


def words(n: int, fem: bool = False) -> str:
    """1 → «один» / «одна», 382 → «триста вісімдесят два», 1500 → «тисяча п'ятсот»."""
    if n >= 1_000_000 or n < 0:
        return str(n)
    th, rest = divmod(n, 1000)
    out = []
    if th:
        out += ([] if th == 1 else _under_1000(th, True)) + [_plural(th, ("тисяча", "тисячі", "тисяч", "тисячі"))]
    if rest or not out:
        out += _under_1000(rest, fem) if rest or not th else []
    return " ".join(out)


def _number(m: re.Match) -> str:
    raw, after = m.group(0), m.string[m.end():m.end() + 14].lower().lstrip()
    before = m.string[max(0, m.start() - 20):m.start()].lower().split()
    fem = after.startswith(_FEM)
    if "," not in raw and "." not in raw:
        w = words(int(raw), fem)
        if not fem and int(raw) == 1 and after.startswith(("кілограм", "літр")) and not before[-1:] == ["і"]:
            return "один"
        if fem and before and before[-1].endswith("те"):      # «додайте одну ложку» (знахідний після дієслова)
            w = re.sub(r"одна$", "одну", w)
        return w
    whole, frac = re.split(r"[,.]", raw)
    if frac == "5":       # 0,5 → «пів», 1,5 → «півтори/півтора», 2,5 → «два з половиною»
        w = int(whole)
        return "пів" if w == 0 else ("півтори" if fem else "півтора") if w == 1 else f"{words(w, fem)} з половиною"
    return f"{words(int(whole), True)} цілих {words(int(frac), True)} {'десятих' if len(frac) == 1 else 'сотих'}"


def spoken(text: str) -> str:
    """Текст для голосу, як говорить людина: «Сир — 400 г» → «сир, чотириста грамів», «1,5 год» → «півтори години»,
    «Підготуйте. А — 1 шт. Б — 2 шт.» → «Для цього рецепта знадобиться: А, одна штука; Б, дві штуки.»"""
    t = _EMOJI.sub("", text or "")
    if t.strip().startswith("Підготуйте."):
        items = [x.strip().rstrip(".") for x in t.strip()[len("Підготуйте."):].split(". ") if x.strip()]
        items = [it[:1].lower() + it[1:] for it in items]
        t = "Для цього рецепта знадобиться: " + ("; ".join(items[:-1]) + "; і " + items[-1] if len(items) > 1 else "".join(items)) + "."
    # «1,2 кг» → «1 кг 200 г» (так кажуть люди); «1,5 кг» лишаємо — це «півтора кілограма»
    t = re.sub(r"(\d+)[,.](\d{1,3})\s*(кг|л)(?![а-яіїєґА-ЯІЇЄҐ])",
               lambda m: m.group(0) if m.group(2) == "5" else
               (f"{m.group(1)} {m.group(3)} " if m.group(1) != "0" else "") + f"{int(m.group(2).ljust(3, '0'))} {'г' if m.group(3) == 'кг' else 'мл'}", t)
    t = re.sub(r"(\d+(?:[,.]\d+)?)\s*(кг|мл|шт|хв|год|г|л)(?![а-яіїєґА-ЯІЇЄҐ])",
               lambda m: f"{m.group(1)} {_plural(float(m.group(1).replace(',', '.')), _UNITS[m.group(2).lower()])}", t)
    t = re.sub(r"(\d+)\s*°\s*[CС]?", lambda m: f"{m.group(1)} {_plural(float(m.group(1)), ('градус', 'градуси', 'градусів', 'градуса'))}", t)
    t = re.sub(r"(\d)\s*[–-]\s*(\d)", r"\1-\2", t)                     # «4–5 хвилин» → «чотири-п'ять хвилин»
    t = re.sub(r"при (\d+ градус)", r"при температурі \1", t)
    t = re.sub(r"\d+(?:[,.]\d+)?", _number, t)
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


def stressed(apick: str | None = None) -> bool:
    """Ставити наголоси зі словника (stress.py): параметр зразка «a» або ELEVENLABS_STRESS (за замовч. так)."""
    v = apick if apick in ("0", "1") else (os.environ.get("ELEVENLABS_STRESS") or "1")
    return v == "1"


def audio(conn, text: str, pick: str | None = None, mpick: str | None = None, apick: str | None = None) -> bytes | None:
    """mp3 для тексту: з кешу або щойно від ElevenLabs. None — немає ключа або сервіс не відповів."""
    k = key()
    if not k:
        return None
    say = spoken(text)
    if stressed(apick):
        say = stress.add(say)
    vid, m = voice(pick, conn), model(mpick)
    if not vid:
        return None
    h = hashlib.sha256(f"{vid}|{m}|{SPEECH}|{say}".encode()).hexdigest()
    r = conn.execute("SELECT audio FROM tts_cache WHERE h=?", (h,)).fetchone()
    if r:
        return base64.b64decode(r["audio"])
    since = security.iso(security.now()).split("T")[0]
    used = conn.execute("SELECT COALESCE(SUM(chars), 0) AS n FROM tts_cache WHERE ts >= ?", (since,)).fetchone()["n"]
    if used + len(say) > DAY_CAP:
        logs.event(log, "tts.day_cap", logging.WARNING, used=used)
        return None
    try:
        body = {"text": say, "model_id": MODELS[m]}
        if m == "v3":     # нова модель: виразніша; мову задаємо явно, стабільність — «природна»
            body |= {"language_code": "uk", "voice_settings": {"stability": 0.5, "similarity_boost": 0.8}}
        else:
            body |= {"voice_settings": {"stability": 0.4, "similarity_boost": 0.8, "style": 0.15, "use_speaker_boost": True, "speed": 0.95}}
        resp = httpx.post(API.format(voice=vid), headers={"xi-api-key": k, "accept": "audio/mpeg"}, json=body, timeout=60)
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
