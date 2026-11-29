"""«Розкажіть про смаки своїми словами» → позначки з нашого довідника.

Фразу («люблю гостре й гриби, не їм цибулю, без свинини») розбирає Claude, але лише в межах довідника:
відповідь — ключі інгредієнтів і обмежень, які код перевіряє. Ключа немає / Claude недоступний — розбираємо кодом.
Що з цього потрапить у профіль, людина бачить плашками й підтверджує сама; рахує й фільтрує страви — код.
"""
from __future__ import annotations

import json
import logging
import re

from .. import menu, tastes
from ..models import DIETS
from . import logs

log = logging.getLogger(__name__)

DIET_WORDS = {   # обмеження: назва в тексті → ключ (діти/алергії теж сюди — це дані про здоров'я, потрібна згода)
    "no_pork": ("без свинин", "не їм свинин", "не їмо свинин", "свинину не"),
    "vegetarian": ("вегетаріан", "не їм м'яс", "не їмо м'яс", "без м'яс"),
    "vegan": ("веган",),
    "no_lactose": ("без лактоз", "лактоз", "без молочн", "не їм молочн", "не їсть молочн", "не п'ю молок", "молочне не"),
    "no_gluten": ("без глютен", "глютен", "целіак"),
    "no_alcohol": ("без алкогол", "не п'ю", "алкоголь не"),
    "no_sugar": ("без цукр", "без солодк", "не їм солодк", "діабет"),
}
NEG = ("не ", "без ", "ні ", "алергі", "не люблю", "не їм", "не їмо", "терпіти не", "ненавиджу", "не можна", "не переношу")


def _words() -> dict[str, list[str]]:
    """ключ → назви й синоніми (з довідника «що є вдома»)."""
    out: dict[str, list[str]] = {}
    for k, v in menu.PANTRY_WORDS.items():
        if k in menu.INGREDIENTS:
            out[k] = [v[0].lower()] + [w.lower() for w in v[2]]
    for k, v in menu.INGREDIENTS.items():
        out.setdefault(k, [v[0].lower()])
    return out


def _stem(w: str) -> str:
    return w[:-2] if len(w) > 5 else (w[:-1] if len(w) > 3 else w)


def _same(tok: str, word: str) -> bool:
    """Те саме слово в іншому відмінку: «цибулю» = «цибуля», але «переношу» ≠ «перець»."""
    st = _stem(word)
    return tok.startswith(st) and len(tok) <= len(st) + 3


# Полярність по ходу фрази (мова без розділових знаків — голос): «люблю гриби курку не їм свинину а от яйця»
NEG_START = (("не", "їм"), ("не", "їмо"), ("не", "їсть"), ("не", "їдять"), ("не", "люблю"), ("не", "любить"), ("не", "переношу"),
             ("не", "можна"), ("не", "хочу"), ("без",), ("алергія",), ("алергії",), ("ненавиджу",), ("терпіти", "не"), ("крім",))
POS_START = (("люблю",), ("любимо",), ("любить",), ("обожнюю",), ("смакує",), ("подобається",), ("подобаються",), ("а", "от"),
             ("зате",), ("але",), ("хочу",), ("часто",), ("їм",), ("їмо",))


def parse_code(text: str) -> dict:
    """Без ШІ: іду словами фрази; «не їм / без / алергія» вмикає «не їм», «люблю / а от / але» — «смакує».
    Кома чи крапка повертає до «смакує». Обмеження — за ключовими словами."""
    low = " " + (text or "").lower().replace("’", "'").replace("ʼ", "'") + " "
    diets = [k for k, ws in DIET_WORDS.items() if any(w in low for w in ws)]
    likes, dislikes = [], []
    words = _words()
    names = sorted(((k, n.split()) for k, ns in words.items() for n in ns if n), key=lambda x: -len(x[1]))
    for part in re.split(r"[,.;!?\n]", low):
        toks = re.findall(r"[\w'-]+", part)
        neg, i = False, 0
        while i < len(toks):
            hit = next((m for m in NEG_START if tuple(toks[i:i + len(m)]) == m), None)
            if hit:
                neg, i = True, i + len(hit); continue
            hit = next((m for m in POS_START if tuple(toks[i:i + len(m)]) == m), None)
            if hit:
                neg, i = False, i + len(hit); continue
            found = next(((k, ws) for k, ws in names if len(toks) - i >= len(ws)
                          and all(_same(toks[i + j], w) for j, w in enumerate(ws))), None)
            if found:
                k, ws = found
                if k not in likes + dislikes:
                    (dislikes if neg else likes).append(k)
                i += len(ws); continue
            i += 1
    return {"likes": likes, "dislikes": dislikes, "diets": diets}


def _schema() -> dict:
    keys = sorted(menu.INGREDIENTS)
    arr = lambda enum: {"type": "array", "items": {"type": "string", "enum": enum}}
    return {"type": "object", "properties": {"likes": arr(keys), "dislikes": arr(keys), "diets": arr(sorted(DIETS))},
            "required": ["likes", "dislikes", "diets"], "additionalProperties": False}


def parse_llm(text: str, oidc_token: str | None = None) -> dict | None:
    from . import fridge
    client, models = fridge.make_client(oidc_token)
    catalog = "; ".join(f"{k} = {v[0]}" for k, v in sorted(menu.INGREDIENTS.items()))
    resp = client.messages.create(
        model=models[0], max_tokens=800,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": _schema()}},
        system=("Людина українською розповідає, що їй смакує і чого вона не їсть. Розклади це на ключі довідника продуктів. "
                "likes — продукти, які смакують або яких хочеться частіше; dislikes — яких не їсть, не любить, на які алергія "
                "(і для когось із родини теж). Загальні слова розкладай на продукти довідника: «м'ясо» — свинина, яловичина, "
                "курка тощо лише якщо сказано явно; «морепродукти» — креветки; «червона риба» — лосось. "
                "diets — лише явні обмеження: no_pork, vegetarian, vegan, no_lactose, no_gluten, no_alcohol, no_sugar. "
                "Не вигадуй: чого немає в тексті — не додавай.\nДовідник: " + catalog),
        messages=[{"role": "user", "content": text[:600]}],
    )
    if resp.stop_reason == "refusal":
        return None
    out = json.loads(next((b.text for b in resp.content if b.type == "text"), "{}") or "{}")
    logs.event(log, "taste.llm", likes=len(out.get("likes", [])), dislikes=len(out.get("dislikes", [])),
               diets=len(out.get("diets", [])), in_tokens=getattr(resp.usage, "input_tokens", None),
               out_tokens=getattr(resp.usage, "output_tokens", None))
    return out


FAMILY = {"chicken", "fish", "seafood", "sausages", "pasta", "cheese", "pork"}   # картки, де всі продукти — «те саме»
# (баклажани й кабачки, капуста й броколі — різне: «не їм баклажани» не забороняє кабачки)


def _group(keys) -> list[str]:
    """«курка» → і філе, і стегна, і крильця (як картка анкети), щоб смак діяв на всі страви з цим продуктом."""
    out: list[str] = []
    for k in keys:
        card = next((c for c in tastes.CARDS if k in c[3] and c[0] in FAMILY), None)
        for x in (card[3] if card else (k,)):
            if x in menu.INGREDIENTS and x not in out:
                out.append(x)
    return out


def clean(raw: dict) -> dict:
    """Лише відомі ключі, без дублів, цілими групами; «не їм» переважає «смакує»."""
    no = _group(k for k in dict.fromkeys(raw.get("dislikes") or []) if k in menu.INGREDIENTS)
    yes = [k for k in _group(k for k in dict.fromkeys(raw.get("likes") or []) if k in menu.INGREDIENTS) if k not in no]
    diets = [d for d in dict.fromkeys(raw.get("diets") or []) if d in DIETS]
    return {"likes": yes[:30], "dislikes": no[:30], "diets": diets}


def parse(text: str, oidc_token: str | None = None) -> tuple[dict, str]:
    """(позначки, джерело: llm | code)."""
    text = (text or "").strip()[:600]
    if not text:
        return {"likes": [], "dislikes": [], "diets": []}, "code"
    try:
        got = parse_llm(text, oidc_token)
        if got is not None:
            out = clean(got)
            # ШІ пропустив очевидне обмеження — код додасть (обмеження — найважливіше, краще перепитати)
            out["diets"] = list(dict.fromkeys(out["diets"] + parse_code(text)["diets"]))
            return out, "llm"
    except Exception as e:      # немає ключа, шлюз недоступний тощо — розбираємо кодом
        logs.event(log, "taste.llm_skipped", logging.INFO, err=type(e).__name__)
    return clean(parse_code(text)), "code"
