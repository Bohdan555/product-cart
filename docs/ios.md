# Застосунок iOS — оболонка (Capacitor) і збірка в Codemagic

## Що це
`mobile/` — нативний застосунок iPhone «Кошик». Усередині показує сайт https://my-product-cart-ua.vercel.app, а нативне додає сам:
- «Поділитися» — системне меню iPhone;
- вібровідгук — Taptic Engine;
- посилання на оплату «Сільпо» — відкриваються в застосунку «Сільпо»;
- без інтернету — власний екран «Немає зв'язку» (`mobile/www/offline.html`);
- заставка й іконка, лише iPhone, лише вертикально.

Сайт розпізнає застосунок за класом `.in-app` (скрипт на початку `base.html`). У застосунку сховано:
- вхід Google — Google не пускає з вбудованого браузера;
- «встановити застосунок»;
- веб-сповіщення — у застосунку потрібні нативні, це наступний етап.

Вхід у «Сільпо» (mcp.silpo.ua) відкривається всередині застосунку. Перевірка — `tools/qa/inapp.js`.

Ідентифікатор застосунку: `ua.koshyk.app`. Змінюється в `mobile/capacitor.config.json`, `codemagic.yaml` і проєкті Xcode. Змінювати — до першої відправки в TestFlight.

## Спробувати без акаунта Apple (симулятор)
1. https://codemagic.io → вхід через GitHub. Акаунт **особистий**.
2. Add application → `Bohdan555/product-cart` → тип «codemagic.yaml».
3. Start new build → гілка `main` → workflow **«iOS → симулятор (без акаунта Apple)»**.
4. Через ~10–15 хв — вкладка **Artifacts**:
   - `1-light.png`, `2-dark.png` — знімки застосунку на симуляторі iPhone;
   - `run.mp4` — відео запуску;
   - `App-simulator.zip` — застосунок для симулятора на Mac (у Xcode).

На свій iPhone таку збірку поставити не можна: для цього потрібен підпис, тобто Apple Developer Program чи команда, де ви адмін (кроки нижче).

## Кроки власника (один раз)
1. **Apple Developer Program.** https://developer.apple.com/programs/enroll → як фізична особа. Коштує 99 $ на рік. Схвалення — від кількох годин до кількох днів.
2. **Ідентифікатор застосунку.** https://developer.apple.com/account/resources/identifiers → «+» → App IDs → App.
   - Description: `Koshyk`.
   - Bundle ID: Explicit, `ua.koshyk.app`.
   - Capabilities: позначте **Associated Domains** (для посилань, що відкривають застосунок) → Register.
   - Запишіть **Team ID** (10 символів, угорі справа або Membership details).
3. **Застосунок в App Store Connect.** https://appstoreconnect.apple.com → Apps → «+» → New App.
   - Платформа: iOS.
   - Назва: «Кошик з акцій». Назва має бути унікальною в App Store.
   - Мова: українська.
   - Bundle ID: `ua.koshyk.app`.
   - SKU: `koshyk-ios`.

   Потім відкрийте App Information і **надішліть Claude число з поля Apple ID**. Його треба вписати в `codemagic.yaml` → `APP_STORE_APPLE_ID`.
4. **Ключ API для збірки.** App Store Connect → Users and Access → Integrations → App Store Connect API → «+».
   - Назва: `Codemagic`.
   - Роль: App Manager.
   - Завантажте файл `.p8`. Його дають **лише один раз**.
   - Запишіть Issuer ID і Key ID.
   - **Не надсилайте файл і ключі в чат.**
5. **Codemagic.** https://codemagic.io → вхід через GitHub. Акаунт **особистий, не Team**: лише так діють 500 безкоштовних хвилин.
   - Add application → репозиторій `Bohdan555/product-cart` → тип «codemagic.yaml».
   - Settings (аватар) → Integrations → Developer Portal → Manage keys → Add key.
   - Назва ключа **точно** `Koshyk ASC`. Вкажіть Issuer ID і Key ID, завантажте `.p8`.
6. **Збірка.** У застосунку в Codemagic → Start new build → гілка `main` → workflow «iOS → TestFlight».
   - Триває приблизно 10–15 хв.
   - Готова збірка з'явиться в App Store Connect → TestFlight приблизно через 10–30 хв: Apple її обробляє.
7. **На iPhone.**
   - App Store Connect → TestFlight → Internal Testing → «+» → додайте себе.
   - На iPhone встановіть застосунок TestFlight і прийміть запрошення.

## Посилання відкривають застосунок (Universal Links)
Запрошення в сім'ю (`/f/…`), рецепт (`/cook/…`, `/today/dish/…`), меню (`/menu`), список (`/buy`), «Сьогодні» (`/today`) і «Сім'я» (`/family`):
- є застосунок — посилання з Telegram, Viber чи iMessage відкривається одразу в ньому, на потрібній сторінці;
- немає застосунку — відкривається сайт у Safari, як раніше. Список і приєднання до сім'ї працюють без встановлення.

Що потрібно від власника (один раз, після Apple Developer Program):
1. App ID `ua.koshyk.app` → увімкнена можливість **Associated Domains** (крок 2 вище; якщо App ID уже створено — Edit → позначити → Save).
2. Vercel → проєкт → Settings → Environment Variables → `APPLE_TEAM_ID` = ваш Team ID (Production) → Redeploy.
3. Перевірка: https://my-product-cart-ua.vercel.app/.well-known/apple-app-site-association показує JSON з вашим Team ID.
4. Нова збірка в Codemagic → TestFlight. iPhone підтягує дозвіл під час встановлення застосунку (кеш Apple — до доби).

Як влаштовано: сервер віддає файл `apple-app-site-association` (`web/app.py`, лише з `APPLE_TEAM_ID`, інакше 404), обидва застосунки мають `applinks:my-product-cart-ua.vercel.app` (`mobile/ios/App/App/App.entitlements`, `ios/Koshyk.entitlements`). Оболонка Capacitor ловить посилання в `base.html` (`appUrlOpen`, `getLaunchUrl`) і переходить на сторінку; застосунок SwiftUI — `DeepLinks` у `KoshykApp.swift` (нативний екран, якщо є, інакше сайт на вкладці «Готуємо»).
Вхід, «Сільпо» і `/api` у список не входять: вони мають лишатися в браузері.

## Перед публікацією в App Store (наступний етап)
- **«Увійти з Apple»** — обов'язково, бо є вхід через Google (правило 4.8).
- **Більше нативного**, щоб Apple не відхилила застосунок як «просто сайт» (правило 4.2):
  - нативні push-сповіщення (APNs);
  - нативне нижнє меню;
  - віджет або Live Activity таймера готування.
- **Знімки екрана, опис, анкета приватності** (App Privacy). Політика приватності — https://my-product-cart-ua.vercel.app/privacy.

## Для розробки
- Після змін у `mobile/` (плагіни, налаштування) локально: `cd mobile && npm install && npx cap sync ios`.
- Codemagic робить це сам.
- Сайт змінюється без нової збірки: застосунок завжди показує живий сайт. Нова збірка потрібна лише після змін у `mobile/`.
- Версії плагінів закріплені точно, у `mobile/package.json`.
