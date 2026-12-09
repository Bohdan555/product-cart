# Карта коду — де що живе

Щоб не шукати навмання. Посилання — на файл і функцію (не на рядки: вони зсуваються). Додав/переніс щось помітне — онови тут.

## Екрани → шаблон → обробник (`productcart/web/app.py`)
| Екран | Адреса | Шаблон | Що всередині |
|---|---|---|---|
| Головна «Що готуємо?» | `/` | `home.html` | дизайн «КОШИК»: заголовок і `meal` за часом доби (JS, `?h=` для перевірки), заставка доби `_hxscene.html` + світло `.hx-h::before`, 2 перемикачі + «Готувати» (куди веде — у коментарі шаблону); `home_pick()` / `/home/pick` — рекомендація (тести) |
| Рецепти | `/recipes` | `recipes.html` | `recipes_page()`: добірки рядками, пошук і фільтри сіткою, «капсульні» фото, закладка → `/menu/like` |
| «Що є вдома» (голос) | `/today` | `today.html`, `_say.html` | розпізнавання мови, звук → продукти |
| Колода страв | `/today/dishes` | `today_dishes.html` | свайп ← не моє (`/dish/snooze`) / → готую |
| Рецепт | `/today/dish/{id}`, `/cook/{id}` | `today_dish.html`, `cook_recipe.html`, макроси `_rp.html`, `_cookmode.html` | дизайн «КОШИК»: шапка `rp.head` (закладка, «+ порція» → `n+1`), `rp.tabs` «Продукти / Рецепт», `rp.steps` 01…, липка `.rp-act` «Готувати», `rp.rate` оцінка кошиками; `/today/cart` → «Сільпо» (`.rp-cart`) |
| Тиждень | `/menu` (`/week` → сюди) | `menu.html` (view=week) | дні, свайп по страві → `/menu/swap` |
| Кошик (наш список) | `/buy` | `menu.html` (view=buy) | галочки (увійшли — на сервері `/list/check`, опитування 4 с; гість — `skip:` у localStorage), «Очистити», «Замовити» → `/menu/silpo-cart` |
| Кошик «Сільпо» | `/silpo/cart` | `silpo_cart.html`, `cart.html` | перегляд/зміна/очищення; `cart.html` — підтвердження й результат замовлення |
| Акції | `/list` | `list.html` | «+» у кошик «Сільпо» → `/silpo/cart/add` |
| Профіль | `/me`, `/profile` (харчування: сім'я, час, смаки, кухня), `/profile/diets` (обмеження), `/notify`, `/dishes` | `me.html`, `profile.html`, `diets.html`, макроси `_pf.html` (`row`, `sw`, `gh`) | варіант А «Кошик 2026»: групи рядків як в iPhone; автозбереження POST `/profile` з `_f` (лише свої поля); `taste_counts()` — смаки картками анкети |
| Смаки | `/tastes`, `/tastes/voice` | `tastes.html`, `tastes_voice.html` | анкета свайпом; «своїми словами» голосом |
| Холодильник/запаси | `/fridge`, `/pantry` | `fridge.html`, `pantry.html` | фото холодильника → продукти (`web/fridge.py`) |
| Сім'я | `/family`, `/f/{код}` | `family.html`, `family_join.html` | `web/family.py` (таблиці `families`, `family_members`, `list_checks`; `kitchen()` — чиє меню); в `app.py`: `kitchen_user()`, `menu_form(kitchen=True)` для дій над меню, `/family/invite|join|leave`, `/api/v1/family`, `/api/v1/list` + `/list/check` (галочки) |
| Підключення «Сільпо» | `/silpo`, `/auth/silpo/callback` | `silpo.html` | OAuth (`web/silpo_oauth.py`), вибір магазину |

## Спільне для всіх сторінок
- `templates/base.html` — шапка («КОШИК» `.wmark` + персонаж-кошик `.masc`), нижнє меню (`.dock`), `markTab()`, історія «←» (`navstack`), значок кошика `setCartCount`, **свайп `window.swipe()`** (емодзі на фото + капсула «Не моє · Назад · Смачно» — `templates/_swcap.html`).
- `static/ui.js` — тости, вібрація `haptic`, «набігання» чисел, конфеті. `static/sw.js` — офлайн/PWA.
- `static/style.css` — шарами: зверху база, далі «Liquid Glass» і **екранні шари в кінці файлу** (hm-* головна, rc-* рецепт, wk-* тиждень, ct-* кошик, tv-* голос смаків, sw-*/ts-* картки). Нове — дописувати в кінець.
- `web/icons.py` — іконки інтерфейсу (`ic("cart")`).

## Ключові функції в `web/app.py`
- `render()` — рендер шаблону; `user_of()`, `need_user()` (вхід + csrf); `load_profile()`, `guest_profile()` (гість — у cookie, `GUEST_KEYS`).
- `current_offers()` — акції «Сільпо»/демо для людини; `menu_photos()` — фото страв.
- `put_in_silpo_cart()` — спільне «покласти в кошик «Сільпо»» (меню й рецепт): підтвердження, `top_up`, «Rate limit».
- `taste_log()` — журнал смаків; `remember_cart()` — цифра на значку; `today_need()` — що треба докупити.

## Ядро (без вебу)
- Моя норма: `menu.daily_norm()`, `meal_target()`, `kcal_fit()` (у `Taste.taste`), поле `Profile.body`; сторінка `body.html`, `/profile/body` і `body_info()` в `app.py`, `nutrition` у `/api/v1/me`, `norm_share` у `/api/v1/recipe`; застосунок — `Body.swift`.
- КБЖУ порції: `menu.nutrition()` (таблиці `KCAL`, `MACROS`, поправки `KCAL_YIELD`), показ — макрос `rp.kbju()` у `_rp.html`, `.rp-kb` у CSS, `Recipe.swift` `kbju()`.
- `models.py` — `Profile` (смаки, `dish_snooze`, `menu_hist`, кухня…), `Offer`, `DIETS`.
- `menu.py` — довідник `INGREDIENTS`, `PANTRY_WORDS`, `SEARCH_TERMS`; підбір: `today()` (Сьогодні), `plan()`/`swap()` (тиждень), `basket()` (що купити), `allowed()`/`snoozed()`/`similar()` (фільтри й «не моє»), `matches_ingredient()`/`_var_hit`/`OTHER_PRODUCT` (акція ↔ інгредієнт).
- `recipes_*.py` — рецепти (`_r(id, назва, хв, …)`); `RECIPE_BY_ID`.
- `tastes.py` — картки анкети смаків. `catalog.py` — `is_food`, назви. `matcher.py`, `planner.py`, `render.py` — старіше ядро (CLI).

## «Сільпо» (`productcart/sources/`)
- `silpo.py` — акції через офіційний MCP. `silpo_cart.py` — кошик: `current_cart`, `build` → пошук `_search` → `add_to_cart` (`_calm` — повтор на ліміт), `clear`, `wants_from_menu`.
- `substitute.py` — заміни, коли товару немає. `demo.py` — демо-товари (`chain = demo-*`). `silpo_mcp.py` — клієнт MCP.

## Інше в `web/`
- `tts.py` — озвучка кроків рецепта (ElevenLabs, кеш `tts_cache`, лише текст рецептів); голос пристрою — запасний, у `_cookmode.html`.
- `taste_text.py` — фраза про смаки → ключі (Claude у межах довідника, запасний розбір кодом).
- `unsplash.py` — фото страв (`QUERIES`, `FIX` застосовується останнім, `pick()`).
- `db.py` — таблиці (SQLite локально, Neon на Vercel). `analytics.py`, `posthog.py`, `logs.py` — події й логи (без особистих даних).
- `webpush.py` — push-сповіщення, `alerts.py` — що в них надсилати (акції, день меню). `recipe_import.py` — імпорт свого рецепта за посиланням. `security.py` — паролі, csrf.

## Тести й перевірки
- `tests/test_web.py` — сторінки й сценарії; `test_menu.py` — підбір; `test_silpo_cart.py`, `test_silpo_rate.py` — кошик «Сільпо»; решта — за назвою.
- `tools/qa/` — Playwright: `smoke.js`, `swipe.js`, `cart_clear.js`, `recipe.js`.

## Додано 30.11–1.12
| Що | Де |
|---|---|
| Нові рецепти від ШІ: генерація, перевірки кодом, черга, автоперевірка (код + ШІ-редактор, `auto_review`), сховати за оцінками (`retire_poor`), схвалені → menu.RECIPES | `web/ai_recipes.py`; маршрути `/cron/recipes`, `/cron/recipes-review`, `/admin/recipes`, `/admin/recipes/decide`, `/admin/recipes/generate`, `/admin/recipes/review` в `app.py`; шаблон `admin_recipes.html`; крони у `vercel.json` |
| Шторки знизу профілю | макрос `sheet()` у `_pf.html`, форми в `me.html`, логіка `window.sheet` у `base.html` (атрибут `data-pf-sheet`) |
| Рецепт «виростає» з картки | `window.morphFrom` у `base.html` (View Transitions, ім'я `dish`), `.rp-ph` у CSS |
| Розмір тексту iPhone | скрипт `--ts` у `<head>` `base.html`; усі шрифти `calc(Npx*var(--ts,1))` |
| Скелетон фото | IIFE «Скелетон фото» в `base.html` (`.img-wait`, `.img-fade`) |
| «Улюблені» живі | `favSync()` у `base.html`; `[data-fav]`, `[data-fav-empty]` у `recipes.html`; `toast(msg, {label, fn})` в `ui.js` |
| Фото під екран і кеш | фільтри `ph`/`phset` (`app.py`), кеш `img-v1` у `static/sw.js` |
| Колір страви | `window.dishTint` у `base.html` (`--dc`, `--dg`) |
| Підбір страв (смак) | `menu.Taste` — одна логіка для колоди/тижня (`_Ctx.taste`), головної (`home_pick`) і «Рецептів» (`recipes_page.top`); жорсткі правила — `menu.allowed`; сигнали в `Profile`: `dish_likes` (закладка), `dish_ratings` (зірки), `dish_up` (свайп «Готую»/«Смачно»), `food_likes`/`food_dislikes`, `dish_snooze`, `cooking`; тести — `tests/test_personalization.py` |
| «Поділитися» | кнопки `.rp-share` (екран рецепта) і `share_btn()` (картки) у `_rp.html`; обробник у `base.html`; Open Graph — `{% block og %}` у `base.html`, `rp.og()`; `/recipe/shared` в `app.py` |
| Аудит рецептів | логіка `web/recipe_audit.py` (і для рецептів від ШІ), звіт `tools/recipe_audit.py` (+ тест `test_all_recipes_pass_audit` у `tests/test_menu.py`) |
| Перевірки за рівнем | `docs/qa.md`, `QA_ONLY` у `tools/qa/run_all.sh` |
| Оцінка зірками | `/recipe/rate`, `rating_of`/`my_rating` (`app.py`), таблиця `recipe_ratings`; рядок `.rp-score` і шторка `rate_sheet()` у `_rp.html`; логіка зірок у `base.html`; кінець покрокового — `_cookmode.html` |
| Перевірки | `tools/qa/`: profile, morph, sheets, bigtext, img_skeleton, favorites, rating (лише локально) (+ swipe, journeys …) |

## Застосунок iOS
- `mobile/` — оболонка Capacitor (Xcode-проєкт `mobile/ios/App`, налаштування `mobile/capacitor.config.json`, екран без інтернету `mobile/www/offline.html`).
- `codemagic.yaml` — збірка й TestFlight; інструкція — `docs/ios.md`.
- Сайт у застосунку: скрипт `.in-app` на початку `base.html`, вібро — `static/ui.js` (`window.haptic`), стилі — кінець `style.css`.
