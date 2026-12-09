"""Перевірка всіх рецептів каталогу (і схвалених ШІ, якщо передати базу): чи вони валідні й узгоджені.

Запуск: .venv/bin/python tools/recipe_audit.py            — звіт по каталогу
        .venv/bin/python tools/recipe_audit.py --strict   — код виходу 1, якщо є помилки (для тестів/CI)
Помилки (ERROR) — рецепт зламаний: продукт поза довідником, немає кроків, дубль, неможливі числа, хибна позначка.
Попередження (WARN) — варто глянути людині: продукт зі списку не згаданий у кроках, крок згадує продукт, якого немає в списку."""
from __future__ import annotations

import sys

sys.path.insert(0, ".")
from productcart import menu  # noqa: E402
from productcart.web.recipe_audit import audit  # noqa: E402,F401  (логіка — у пакеті, щоб нею користувався й сайт)


def main():
    errors, warns = audit(menu.RECIPES)
    print(f"Рецептів: {len(menu.RECIPES)} · помилок: {len(errors)} · попереджень: {len(warns)}")
    for rid, title, m in errors:
        print(f"ERROR {rid:28} {title[:40]:40} {m}")
    for rid, title, m in warns:
        print(f"WARN  {rid:28} {title[:40]:40} {m}")
    if "--strict" in sys.argv and errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
