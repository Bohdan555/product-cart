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
    // картки страв: ділимось, не відкриваючи рецепт і не гортаючи колоду
    await p.goto(qa.U + '/today/dishes?t=60&n=2&meal=dinner'); await p.waitForTimeout(900);
    await p.addStyleTag({content: '.consent-bar{display:none!important}'});
    const top = '.sw-card:not([hidden]):not(.gone):not(.next)', id0 = await p.$eval(top, e => e.dataset.dish);
    qa.check(sch + ': колода — кнопка на картці видна й не перекрита', (await qa.visible(p, top + ' .share-btn')) === 'ok' && !(await qa.covered(p, top + ' .share-btn')));
    const pos = await p.$eval(top + ' .share-btn', e => { const r = e.getBoundingClientRect(), c = e.closest('.sw-card').getBoundingClientRect(); return [c.right - r.right, r.top - c.top]; });
    qa.check(sch + ': колода — кнопка у правому верхньому куті фото', pos[0] < 30 && pos[1] < 30, JSON.stringify(pos));
    if (OUT) await p.screenshot({path: `${OUT}/share-deck-${sch}.png`, clip: {x: 0, y: 0, width: 390, height: 560}});
    await p.evaluate(() => { window.__shared = null; });
    await p.tap(top + ' .share-btn').catch(() => p.click(top + ' .share-btn')); await p.waitForTimeout(700);
    const dd = await p.evaluate(() => window.__shared);
    qa.check(sch + ': колода — поділились саме цією стравою', dd && dd.url.endsWith('/cook/' + id0 + '?s=share'), JSON.stringify(dd));
    qa.check(sch + ': колода — рецепт не відкрився, картка та сама', /\/today\/dishes/.test(p.url()) && (await p.$eval(top, e => e.dataset.dish)) === id0);
    await p.goto(qa.U + '/recipes'); await p.waitForTimeout(900);
    await p.addStyleTag({content: '.consent-bar{display:none!important}'});
    const card = '.rx-sec:not([data-fav]) .rx-c', rid = await p.$eval(card + ' .share-btn', e => e.dataset.id);
    if (OUT) await p.screenshot({path: `${OUT}/share-rx-${sch}.png`, clip: {x: 0, y: 380, width: 390, height: 360}});
    await p.evaluate(() => { window.__shared = null; });
    await p.click(card + ' .share-btn'); await p.waitForTimeout(500);
    const dr = await p.evaluate(() => window.__shared);
    qa.check(sch + ': «Рецепти» — поділились, не перейшовши на рецепт', dr && dr.url.endsWith('/cook/' + rid + '?s=share') && /\/recipes/.test(p.url()), JSON.stringify(dr) + ' ' + p.url());
    const box = await (await p.$(card + ' .share-btn')).boundingBox();
    qa.check(sch + ': «Рецепти» — зона дотику не менше 44 px', await p.$eval(card + ' .share-btn', e => { const r = e.getBoundingClientRect(); return r.width + 6 >= 44; }), JSON.stringify(box));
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
