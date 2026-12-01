// «Поділитися» рецептом: кнопка видна й не перекрита; є системне меню — передаємо назву, текст і посилання;
// немає — копіюємо посилання й кажемо про це. Свої рецепти кнопки не мають.
const qa = require('./lib.js').make('share');
const OUT = process.argv[3];
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    await p.addInitScript(() => { window.__shared = null; navigator.share = d => { window.__shared = d; return Promise.resolve(); }; navigator.canShare = () => true; });
    await p.goto(qa.U + '/cook/borscht'); await p.waitForTimeout(900);
    await p.addStyleTag({content: '.consent-bar{display:none!important}'});
    qa.check(sch + ': кнопка «Поділитися» видна й не перекрита', (await qa.visible(p, '.rp-share')) === 'ok' && !(await qa.covered(p, '.rp-share')));
    const a = await (await p.$('.rp-share')).boundingBox(), b = await (await p.$('.rp-bm')).boundingBox();
    qa.check(sch + ': не налазить на закладку, зони дотику ≥ 44 px', a.x + a.width <= b.x + 1 && a.width >= 44 && a.height >= 44, JSON.stringify([a, b]));
    if (OUT) await p.screenshot({path: `${OUT}/share-${sch}.png`, clip: {x: 0, y: 0, width: 390, height: 360}});
    await p.click('.rp-share'); await p.waitForTimeout(400);
    const d = await p.evaluate(() => window.__shared);
    qa.check(sch + ': системне меню отримало назву й посилання на рецепт', d && d.title === 'Борщ зі свининою' && /\/cook\/borscht\?s=share$/.test(d.url) && /Кошика/.test(d.text), JSON.stringify(d));
    await p.context().close();
  }
  // без системного меню (комп'ютер) — копіюємо посилання
  const p = await qa.phone('iPhone 13', 'light');
  await p.context().grantPermissions(['clipboard-read', 'clipboard-write'], {origin: qa.U});
  await p.addInitScript(() => { try { delete Navigator.prototype.share; } catch (e) {} navigator.share = undefined; });
  await p.goto(qa.U + '/cook/borscht'); await p.waitForTimeout(800);
  await p.click('.rp-share'); await p.waitForTimeout(500);
  qa.check('без меню — посилання скопійовано й сказано про це', (await p.$eval('#uiToast', e => e.textContent)).includes('скопійовано'));
  const clip = await p.evaluate(() => navigator.clipboard.readText()).catch(() => '');
  qa.check('у буфері — посилання на рецепт', /\/cook\/borscht\?s=share$/.test(clip), clip);
  await qa.done();
})();
