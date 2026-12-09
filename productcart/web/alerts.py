"""Що надсилати push-сповіщенням: цікаві акції (обрані слова й великі знижки на те, що людина купує) і день меню.
Бот Telegram прибрано 9.12.2026 (обрав власник) — сповіщення лише push на телефон."""
from __future__ import annotations

from ..models import Offer, Profile

MAX_ITEMS = 6                 # акцій в одному сповіщенні
BIG_DISCOUNT = 25             # % — «велика знижка» на те, що людина купує регулярно


def is_menu_day() -> bool:
    """Щотижневе меню — у понеділок (крон о 7:00 UTC = 9–10 ранку за Києвом)."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).weekday() == 0


def _has(name: str, kw: str) -> bool:
    """Слово з початку будь-якого слова назви: «кава» знайде «Кава зернова», але не «какао»."""
    kw, low = kw.strip().lower(), " " + " ".join(name.lower().replace("«", " ").replace("»", " ").split())
    return len(kw) >= 2 and (" " + kw) in low


def offer_key(o: Offer) -> str:
    return f"o:{o.product_id or o.name}:{round(o.price)}"


def pick_deals(offers: list[Offer], p: Profile, sent: set[str]) -> list[tuple[Offer, str]]:
    """[(акція, чому)] — обрані товари зі знижкою від їхнього порогу, «купую щотижня» — лише велика. Без повторів."""
    out, seen = [], set()
    for o in sorted(offers, key=lambda o: -(o.discount_pct or 0)):
        k = offer_key(o)
        if k in sent or k in seen or not o.discount_pct:
            continue
        why = next((f"обране: {w}" + (f", від {p.watch_min[w]}%" if p.watch_min.get(w) else "")
                    for w in p.watch if _has(o.name, w) and (o.discount_pct or 0) >= p.watch_min.get(w, 0)), None)
        if not why and (o.discount_pct or 0) >= BIG_DISCOUNT:
            why = next((f"ви купуєте: {w}" for w in p.regulars if _has(o.name, w)), None)
        if why:
            out.append((o, why))
            seen.add(k)
    return out[:MAX_ITEMS]


def deals_short(items: list[tuple[Offer, str]]) -> str:
    """Для push: коротко, без розмітки. «Сир Гауда −30% · Кава −25% і ще 2»."""
    head = [f"{o.name[:40]} −{round(o.discount_pct or 0)}%" for o, _ in items[:2]]
    rest = len(items) - len(head)
    return " · ".join(head) + (f" і ще {rest}" if rest > 0 else "")
