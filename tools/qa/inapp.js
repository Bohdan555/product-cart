// Сайт усередині застосунку iOS (оболонка Capacitor, mobile/): нативні плагіни підставлені в браузері.
// Перевіряємо: клас .in-app; зайве сховано (вхід Google, «встановити застосунок»); «Поділитися» → нативне меню;
// вібро → Taptic Engine; посилання на інші сайти → назовні (AppLauncher), свої — всередині. У звичайному браузері — нічого з цього.
const qa = require('./lib.js').make('inapp');
const MOCK = () => {
  window.__calls = [];
  const rec = (n) => new Proxy({}, {get: (_, m) => (a) => { window.__calls.push(n + '.' + String(m) + ':' + JSON.stringify(a || {})); return Promise.resolve({}); }});
  const P = {Share: rec('Share'), Haptics: rec('Haptics'), AppLauncher: rec('AppLauncher')};
  window.Capacitor = {isNativePlatform: () => true, Plugins: P};
  Object.defineProperty(navigator, 'userAgent', {get: () => 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KoshykApp/1.0'});
};
(async () => {
  const p = await qa.phone('iPhone 13', 'light', MOCK);
  await p.goto(qa.U + '/login'); await p.waitForTimeout(800);
  qa.check('застосунок: на сторінці є клас .in-app', await p.evaluate(() => document.documentElement.classList.contains('in-app')));
  qa.check('застосунок: вхід через Google схований (Google не пускає з вбудованого браузера)', await p.$$eval('.gbtn, a[href="/auth/google"]', l => l.every(e => !e.offsetParent)));
  qa.check('застосунок: вхід email і паролем — є', await p.$eval('#email', e => !!e.offsetParent).catch(() => false));
  await p.goto(qa.U + '/cook/borscht'); await p.waitForTimeout(900);
  await p.addStyleTag({content: '.consent-bar{display:none!important}'});
  await p.click('.rp-share'); await p.waitForTimeout(500);
  const c1 = await p.evaluate(() => window.__calls.filter(x => x.startsWith('Share.')));
  qa.check('застосунок: «Поділитися» → нативне меню iPhone з посиланням на рецепт', c1.length === 1 && /cook\/borscht\?s=share/.test(c1[0]), JSON.stringify(c1));
  await p.evaluate(() => window.haptic(12)); await p.waitForTimeout(100);
  qa.check('застосунок: вібро → нативний вібровідгук', await p.evaluate(() => window.__calls.some(x => x.startsWith('Haptics.impact'))));
  // посилання на інший сайт — назовні; своє — всередині
  await p.evaluate(() => { const a = document.createElement('a'); a.href = 'https://silpo.ua/cart'; a.id = 'xl'; a.textContent = 'x'; a.target = '_blank'; document.body.appendChild(a); });
  await p.click('#xl'); await p.waitForTimeout(300);
  qa.check('застосунок: посилання на «Сільпо» відкривається назовні (у застосунку «Сільпо»)', await p.evaluate(() => window.__calls.some(x => x.startsWith('AppLauncher.openUrl') && x.includes('silpo.ua/cart'))) && /\/cook\/borscht/.test(p.url()));
  await p.context().close();
  // звичайний браузер — без змін
  const b = await qa.phone('iPhone 13', 'light');
  await b.goto(qa.U + '/login'); await b.waitForTimeout(600);
  qa.check('браузер: класу .in-app немає', !(await b.evaluate(() => document.documentElement.classList.contains('in-app'))));
  await b.context().close();
  await qa.done();
})();
