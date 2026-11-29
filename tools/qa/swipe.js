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
  await qa.done();
})();
