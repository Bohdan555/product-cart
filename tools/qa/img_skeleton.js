// Скелетон фото: поки фото вантажиться (мережу пригальмовуємо), на його місці переливається заготовка; потім фото видно.
const qa = require('./lib.js').make('img_skeleton');
const OUT = process.argv[3];
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    // фото Unsplash (або локальні фото страв) віддаємо із затримкою 1.5 с
    await p.route(/images\.unsplash\.com|\/static\/dishes\//, async r => { await new Promise(x => setTimeout(x, 1500)); r.continue(); });
    for (const [u, sel] of [['/recipes', '.rx-ph'], ['/today/dishes?t=60&n=2&meal=dinner', '.sw-card:not([hidden]) .td-ph'], ['/cook/borscht', '.rp-ph']]) {
      await p.goto(qa.U + u, {waitUntil: 'domcontentloaded'}); await p.waitForTimeout(400);
      const has = await p.$$eval(sel, l => l.filter(e => e.querySelector('img')).length);
      if (!has) { qa.check(`${sch} ${u}: фото на сторінці немає (локально — без Unsplash) — пропускаємо`, true); continue; }
      const waiting = await p.$$eval(sel, l => l.filter(e => e.classList.contains('img-wait')).length);
      qa.check(`${sch} ${u}: поки фото вантажиться — скелетон`, waiting > 0, 'з скелетоном: ' + waiting);
      if (OUT) await p.screenshot({path: `${OUT}/sk-${sch}-${u.split('?')[0].replace(/\//g, '_')}.png`});
      await p.waitForTimeout(qa.prod ? 4500 : 2600);
      const vis = await p.$$eval(sel + ' img', l => l.filter(i => i.complete && i.naturalWidth && getComputedStyle(i).opacity === '1').length);
      const left = await p.$$eval(sel, l => l.filter(e => e.classList.contains('img-wait') && e.querySelector('img') && (b => b.top < innerHeight && b.bottom > 0 && b.left < innerWidth && b.right > 0)(e.getBoundingClientRect())).length);
      qa.check(`${sch} ${u}: завантажилось — фото видно, скелетон зник`, vis > 0 && left === 0, `видно ${vis}, зі скелетоном у кадрі ${left}`);
    }
    await p.context().close();
  }
  await qa.done();
})();
