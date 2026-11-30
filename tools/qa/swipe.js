// Жести пальцем (справжні дотики): швидкі свайпи поспіль, короткий змах, повільний короткий — не рахується,
// ↑ в анкеті, вертикальна прокрутка не перегортає, під час тягання на фото емодзі й сегмент капсули заливається.
// Запуск: node tools/qa/swipe.js [URL] [папка для знімків]
const qa = require('./lib').make('swipe');
const OUT = process.argv[3] || require('os').tmpdir();
(async () => {
  const p = await qa.phone('iPhone 13');
  await qa.login(p);
  const left = () => p.$$eval('.ts-card:not(.gone)', e => e.length);
  await p.goto(qa.U + '/tastes'); await p.waitForTimeout(700);
  const n0 = await left(), card = '.ts-card:not([hidden]):not(.gone)';
  await qa.swipe(p, card, -150, 0, 6, 12); await qa.swipe(p, card, 150, 0, 6, 12); await qa.swipe(p, card, 0, -150, 6, 12);
  qa.check('анкета: три свайпи поспіль (← → ↑)', (await left()) === n0 - 3, n0 + ' → ' + await left());
  await qa.swipe(p, card, -55, 0, 3, 10);
  qa.check('анкета: короткий швидкий змах рахується', (await left()) === n0 - 4);
  await qa.swipe(p, card, -50, 0, 10, 40);
  qa.check('анкета: повільний короткий рух — картка повертається', (await left()) === n0 - 4 && !(await p.$eval(card, e => e.style.transform)));
  // під час тягання: емодзі на фото і сегмент капсули
  const r = await p.$eval(card, e => { const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 3]; });
  await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x: r[0], y: r[1]}]});
  for (let i = 1; i <= 8; i++) { await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: r[0] + 12 * i, y: r[1]}]}); await p.waitForTimeout(25); }
  await p.waitForTimeout(150); await p.screenshot({path: OUT + '/qa-swipe-drag.png'});
  const sx = await p.$eval('#tsBtns', e => +getComputedStyle(e).getPropertyValue('--sx'));
  const emo = await p.$eval(card + ' .sw-e.r', e => +getComputedStyle(e).opacity).catch(() => 0);
  qa.check('тягання →: емодзі 😋 на фото проступає', emo > .5, 'opacity ' + emo);
  qa.check('тягання →: сегмент «Смакує» заливається', sx > .5, '--sx ' + sx);
  for (let i = 7; i >= 0; i--) { await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: r[0] + 12 * i, y: r[1]}]}); await p.waitForTimeout(10); }
  await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []}); await p.waitForTimeout(400);
  qa.check('відпустив біля місця — нічого не зараховано', (await left()) === n0 - 4);
  // тиждень: вертикальний рух — це прокрутка, не свайп
  await p.goto(qa.U + '/menu'); await p.waitForTimeout(900);
  const w = () => p.$eval('.eat-row:not([hidden]) .wk-card', e => e.textContent.trim().slice(0, 30));
  const w0 = await w();
  await qa.swipe(p, '.eat-row:not([hidden]) .wk-card', 0, 200);
  qa.check('тиждень: вертикальний рух не міняє страву', (await w()) === w0);
  await qa.swipe(p, '.eat-row:not([hidden]) .wk-card', -150); await p.waitForTimeout(1600);
  const w1 = await w();
  qa.check('тиждень: свайп ← — інша страва', w1 !== w0, w0 + ' → ' + w1);
  // колода страв: пружне повернення, наступна картка не «застрягає» збільшеною
  await p.goto(qa.U + '/today/dishes?t=60&n=2&meal=dinner'); await p.waitForTimeout(900);
  const top = '.sw-card:not([hidden]):not(.gone):not(.next)';
  const bb = await (await p.$(top)).boundingBox(), sx0 = bb.x + bb.width / 2, sy0 = bb.y + bb.height * .4;
  await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x: sx0, y: sy0}]});
  for (let i = 1; i <= 6; i++) { await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: sx0 + 10 * i, y: sy0 + 2 * i}]}); await p.waitForTimeout(30); }
  const swp = await p.$eval('#swDeck', e => +getComputedStyle(e).getPropertyValue('--swp') || 0).catch(() => -1);
  qa.check('колода: під час тягання наступна картка підростає', swp > 0, '--swp ' + swp);
  await p.waitForTimeout(150); await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []}); await p.waitForTimeout(800);
  qa.check('колода: відпустив біля місця — картка пружно повернулась', (await p.$eval(top, e => e.style.transform)) === '');
  await qa.swipe(p, top, -170); await p.waitForTimeout(700);
  qa.check('колода: після відльоту наступна картка — звичайного розміру', (await p.$eval(top, e => e.getBoundingClientRect().width)) >= bb.width - 2);
  // за навиком Apple: «підхопити» картку, поки вона повертається, — без стрибка; рішення за інерцією кидка
  const T = (type, x, y) => p.cdp.send('Input.dispatchTouchEvent', {type, touchPoints: type === 'touchEnd' ? [] : [{x, y}]});
  const tx = () => p.$eval(top, e => new DOMMatrixReadOnly(getComputedStyle(e).transform).m41);
  const b2 = await (await p.$(top)).boundingBox(), X = b2.x + b2.width / 2, Y = b2.y + b2.height * .4;
  const id0 = await p.$eval(top, e => e.dataset.dish);
  await T('touchStart', X, Y); for (let i = 1; i <= 8; i++) { await T('touchMove', X + 10 * i, Y); await p.waitForTimeout(40); }
  await p.waitForTimeout(150); await T('touchEnd'); await p.waitForTimeout(60);
  const mid = await tx(); await T('touchStart', X + 40, Y); await p.waitForTimeout(30); const caught = await tx();
  qa.check('колода: картку можна підхопити на льоту — без стрибка', mid > 5 && Math.abs(caught - mid) < 25, mid.toFixed(0) + ' → ' + caught.toFixed(0));
  await T('touchEnd'); await p.waitForTimeout(700);
  qa.check('колода: підхоплену й відпущену — повертається, а не відкривається', (await p.$eval(top, e => e.dataset.dish)) === id0 && /\/today\/dishes/.test(p.url()));
  await T('touchStart', X, Y); for (let i = 1; i <= 4; i++) { await T('touchMove', X - 14 * i, Y); await p.waitForTimeout(16); } await T('touchEnd'); await p.waitForTimeout(700);
  qa.check('колода: короткий швидкий змах (56 px) — відкидає за інерцією', (await p.$eval(top, e => e.dataset.dish)) !== id0);
  const id1 = await p.$eval(top, e => e.dataset.dish);
  await T('touchStart', X, Y); for (let i = 1; i <= 8; i++) { await T('touchMove', X - 10 * i, Y); await p.waitForTimeout(40); } await p.waitForTimeout(250); await T('touchEnd'); await p.waitForTimeout(700);
  qa.check('колода: повільно потягнув на 80 px і зупинився — картка повертається', (await p.$eval(top, e => e.dataset.dish)) === id1);
  await qa.done();
})();
