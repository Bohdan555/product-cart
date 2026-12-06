"""Сім'я: одна «кухня» на кількох людей — спільне меню тижня й один список покупок з галочками.

Хто запросив — власник кухні: меню, запаси й налаштування тижня живуть у ЙОГО профілі.
Учасники бачать і змінюють те саме меню й список; їхні смаки, закладки й оцінки лишаються власними.
Людина — щонайбільше в одній сім'ї. Запрошення — посилання з кодом (/f/<код>), код можна оновити.
"""
from __future__ import annotations

import json
import secrets

from . import security

MAX_MEMBERS = 6          # разом із власником — до 7 людей

TABLES = """
CREATE TABLE IF NOT EXISTS families (
  owner_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  code TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS family_members (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  joined_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS list_checks (
  kitchen_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  list_key TEXT NOT NULL,
  data TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""


def setup(conn) -> None:
    conn.ensure_schema("family", TABLES)


def kitchen(conn, user_id: int) -> int:
    """Чиє меню й список бачить людина: власника сім'ї, якщо вона учасник, інакше — своє."""
    r = conn.execute("SELECT owner_id FROM family_members WHERE user_id=?", (user_id,)).fetchone()
    return int(r["owner_id"]) if r else user_id


def name_of(email: str) -> str:
    """Ім'я для сім'ї — частина пошти до «@» (повну пошту іншим не показуємо)."""
    return (email or "").split("@")[0][:40] or "Учасник"


def code_of(conn, owner_id: int, renew: bool = False) -> str:
    r = conn.execute("SELECT code FROM families WHERE owner_id=?", (owner_id,)).fetchone()
    if r and not renew:
        return r["code"]
    code = secrets.token_urlsafe(9)
    conn.execute("""INSERT INTO families (owner_id, code, created_at) VALUES (?, ?, ?)
                    ON CONFLICT(owner_id) DO UPDATE SET code=excluded.code""",
                 (owner_id, code, security.iso(security.now())))
    return code


def owner_by_code(conn, code: str):
    if not code:
        return None
    return conn.execute("SELECT f.owner_id, u.email FROM families f JOIN users u ON u.id=f.owner_id WHERE f.code=?",
                        (code,)).fetchone()


def members(conn, owner_id: int) -> list[dict]:
    rows = conn.execute("""SELECT m.user_id, u.email FROM family_members m JOIN users u ON u.id=m.user_id
                           WHERE m.owner_id=? ORDER BY m.joined_at""", (owner_id,)).fetchall()
    return [{"id": int(r["user_id"]), "name": name_of(r["email"])} for r in rows]


def state(conn, user_id: int) -> dict:
    """Усе для екрана «Сім'я»: роль, хто ще в сім'ї."""
    own = kitchen(conn, user_id)
    if own != user_id:
        o = conn.execute("SELECT email FROM users WHERE id=?", (own,)).fetchone()
        people = [{"id": own, "name": name_of(o["email"] if o else ""), "owner": True}] + \
                 [dict(x, me=x["id"] == user_id) for x in members(conn, own)]
        return {"role": "member", "people": people, "code": None}
    ms = members(conn, user_id)
    r = conn.execute("SELECT code FROM families WHERE owner_id=?", (user_id,)).fetchone()
    return {"role": "owner" if ms else "alone", "people": ms, "code": r["code"] if r else None}


def join(conn, user_id: int, code: str) -> str | None:
    """Приєднатися за кодом. Повертає текст помилки або None."""
    o = owner_by_code(conn, code)
    if not o:
        return "Запрошення застаріло. Попросіть нове посилання."
    owner = int(o["owner_id"])
    if owner == user_id:
        return "Це ваше власне запрошення — надішліть його рідним."
    if kitchen(conn, user_id) == owner:
        return None                                    # уже тут
    if members(conn, user_id):
        return "У вас уже є своя сім'я. Щоб приєднатися до іншої, спершу приберіть з неї учасників."
    if kitchen(conn, owner) != owner:
        return "Запрошення застаріло. Попросіть нове посилання."
    if len(members(conn, owner)) >= MAX_MEMBERS:
        return f"У цій сім'ї вже {MAX_MEMBERS + 1} людей — це максимум."
    conn.execute("""INSERT INTO family_members (user_id, owner_id, joined_at) VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET owner_id=excluded.owner_id, joined_at=excluded.joined_at""",
                 (user_id, owner, security.iso(security.now())))
    return None


def leave(conn, user_id: int) -> None:
    conn.execute("DELETE FROM family_members WHERE user_id=?", (user_id,))


def remove(conn, owner_id: int, member_id: int) -> None:
    conn.execute("DELETE FROM family_members WHERE user_id=? AND owner_id=?", (member_id, owner_id))


# ---------- галочки списку покупок: на сервері, щоб їх бачили всі в сім'ї й на всіх пристроях ----------
# skip — що зняли (вже є / вже купили); __cleared — «Очистити» весь кошик. Ключ — меню й кількість людей:
# нове меню — новий список, старі галочки не переносимо (як і в localStorage).

def checks(conn, kitchen_id: int, key: str) -> dict:
    r = conn.execute("SELECT list_key, data, updated_at FROM list_checks WHERE kitchen_id=?", (kitchen_id,)).fetchone()
    if not r or r["list_key"] != key:
        return {"key": key, "skip": [], "cleared": False, "v": ""}
    d = json.loads(r["data"] or "{}")
    return {"key": key, "skip": sorted(k for k in d if k != "__cleared"), "cleared": bool(d.get("__cleared")),
            "v": r["updated_at"]}


def set_checks(conn, kitchen_id: int, key: str, items: list[str], on: bool | None, clear: bool | None) -> dict:
    """on=True — купуємо (галочка стоїть), False — зняли. clear — «Очистити»/«Вибрати все» для всього списку."""
    cur = checks(conn, kitchen_id, key)
    d = {k: 1 for k in cur["skip"]}
    if cur["cleared"]:
        d["__cleared"] = 1
    for k in items[:300]:
        k = str(k)[:80]
        if not k or k == "__cleared":
            continue
        if on:
            d.pop(k, None)
        else:
            d[k] = 1
    if clear is True:
        d["__cleared"] = 1
    elif clear is False:
        d.pop("__cleared", None)
    conn.execute("""INSERT INTO list_checks (kitchen_id, list_key, data, updated_at) VALUES (?, ?, ?, ?)
                    ON CONFLICT(kitchen_id) DO UPDATE SET list_key=excluded.list_key, data=excluded.data,
                    updated_at=excluded.updated_at""",
                 (kitchen_id, key[:2000], json.dumps(d), security.iso(security.now())))
    return checks(conn, kitchen_id, key)
