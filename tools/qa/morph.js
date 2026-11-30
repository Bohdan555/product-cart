// Рецепт «виростає» з картки (View Transitions, ім'я dish): колода → рецепт → «назад», «Рецепти» → рецепт. Лише Chromium-подібні браузери й Safari 18+.
const qa = require('./lib.js').make('morph');
const OUT = process.argv[3];
(async () => {
  const p = await qa.phone('iPhone 13', 'light');
  const seen = async () => p.evaluate(() => new Promise(res => { const out = new Set(); const t0 = performance.now();
    (function loop() { document.getAnimations().forEach(a => a.effect && a.effect.pseudoElement && out.add(a.effect.pseudoElement)); performance.now() - t0 < 900 ? requestAnimationFrame(loop) : res([...out]); })(); }));
  await p.goto(qa.U + '/today/dishes?t=60&n=2&meal=dinner'); await p.waitForTimeout(1200);
  const card = '.sw-card:not([hidden]):not(.gone):not(.next)';
  const id = await p.$eval(card, e => e.dataset.dish);
  const s1 = seen(); await p.click(card + ' .t'); const a1 = await s1;
  qa.check('колода → рецепт: фото «виростає» (група dish)', ['old', 'new'].every(k => a1.includes('::view-transition-' + k + '(dish)')), a1.filter(x => x.includes('dish')).join(' '));
  await p.waitForURL(/\/today\/dish\//); await p.waitForTimeout(600);
  const s2 = seen(); await qa.back(p); const a2 = await s2;
  qa.check('рецепт → «назад»: згортається в картку', ['old', 'new'].every(k => a2.includes('::view-transition-' + k + '(dish)')), a2.filter(x => x.includes('dish')).join(' '));
  await p.waitForTimeout(600);
  qa.check('після «назад» — та сама картка зверху', (await p.$eval(card, e => e.dataset.dish)) === id);
  await p.goto(qa.U + '/recipes'); await p.waitForTimeout(1000);
  const s3 = seen(); await p.click('.rx-row .rx-ph'); const a3 = await s3;
  qa.check('«Рецепти» → рецепт: фото «виростає»', ['old', 'new'].every(k => a3.includes('::view-transition-' + k + '(dish)')), a3.filter(x => x.includes('dish')).join(' '));
  await p.waitForTimeout(800);
  qa.check('на сторінці рецепта лише одне «dish»', (await p.evaluate(() => [...document.querySelectorAll('*')].filter(e => getComputedStyle(e).viewTransitionName === 'dish').length)) === 1);
  await qa.done();
})();
