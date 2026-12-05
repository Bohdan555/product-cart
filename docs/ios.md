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
   - Можливості не обирати → Register.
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

## Нативний застосунок (SwiftUI, `ios/`): вхід з Apple, сповіщення, видалення акаунта
Код уже є; щоб запрацювало на справжньому iPhone, власнику треба один раз:
1. **App ID** `ua.koshyk.app` (developer.apple.com → Identifiers) → увімкнути **Sign In with Apple** і **Push Notifications** → Save. Без цього збірка TestFlight не підпишеться.
2. **Ключ для сповіщень:** Certificates, IDs & Profiles → Keys → «+» → назва `Koshyk APNs` → позначити **Apple Push Notifications service (APNs)** → Continue → Register → завантажити `.p8` (дають **один раз**). Запишіть Key ID і Team ID (вгорі праворуч на сторінці акаунта).
3. **Vercel** → проєкт → Settings → Environment Variables (Production), **не в чат**:
   - `APNS_KEY` — увесь вміст файла `.p8` (разом з рядками BEGIN/END);
   - `APNS_KEY_ID` — Key ID;
   - `APNS_TEAM_ID` — Team ID.
   Після цього — новий деплой. Поки змінних немає, перемикач «На телефон» у застосунку просто не показується.
4. **Збірка:** Codemagic → workflow **«iOS SwiftUI → TestFlight»** (`ios-native-testflight`). `APP_STORE_APPLE_ID` у `codemagic.yaml` — те саме число, що й для оболонки.

«Увійти з Apple» окремих ключів на сервері не потребує: сервер перевіряє підпис Apple її публічними ключами (`web/apple_auth.py`, адресат — `APPLE_AUDIENCE`, типово `ua.koshyk.app`).
«Видалити акаунт» — у «Профілі» застосунку (вимога App Store 5.1.1(v)).

## Перед публікацією в App Store (наступний етап)
- **«Увійти з Apple»** — зроблено в нативному застосунку (кроки вище).
- **Більше нативного**, щоб Apple не відхилила застосунок як «просто сайт» (правило 4.2):
  - нативні push-сповіщення (APNs) — зроблено, потрібен ключ (кроки вище);
  - нативне нижнє меню — зроблено (SwiftUI);
  - віджет або Live Activity таймера готування.
- **Знімки екрана, опис, анкета приватності** (App Privacy). Політика приватності — https://my-product-cart-ua.vercel.app/privacy.

## Для розробки
- Після змін у `mobile/` (плагіни, налаштування) локально: `cd mobile && npm install && npx cap sync ios`.
- Codemagic робить це сам.
- Сайт змінюється без нової збірки: застосунок завжди показує живий сайт. Нова збірка потрібна лише після змін у `mobile/`.
- Версії плагінів закріплені точно, у `mobile/package.json`.
