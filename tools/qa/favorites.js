// «Улюблені»: поставив закладку — страва одразу в «Улюблених»; зняв — картка одразу зникає, є «Повернути»; після оновлення — так само.
const qa = require('./lib.js').make('favorites');
(async () => {
  const p = await qa.phone('iPhone 13', 'light');
  await p.goto(qa.U + '/recipes'); await p.waitForTimeout(900);
  await p.addStyleTag({content: '.consent-bar{display:none!important}'});
  const fav = () => p.$$eval('[data-fav=row] .rx-c:not(.rx-out) .rx-bm', l => l.map(b => b.dataset.id));
  const id = await p.$eval('.rx-sec:not([data-fav]) .rx-bm:not(.on)', b => b.dataset.id);
  await p.click(`.rx-sec:not([data-fav]) .rx-bm[data-id="${id}"]`); await p.waitForTimeout(700);
  qa.check('поставив закладку — страва одразу в «Улюблених», без оновлення', (await fav()).includes(id), (await fav()).join(','));
  qa.check('«Поки що порожньо» сховано', await p.$eval('[data-fav=row] [data-fav-empty]', e => e.hidden));
  await p.click(`[data-fav=row] .rx-bm[data-id="${id}"]`); await p.waitForTimeout(800);
  qa.check('зняв закладку в «Улюблених» — картка одразу зникла', !(await fav()).includes(id), (await fav()).join(','));
  qa.check('у підказці є «Повернути»', (await p.$eval('#uiToast', e => e.textContent)).includes('Повернути'));
  await p.click('#uiToast button'); await p.waitForTimeout(900);
  qa.check('«Повернути» — страва знову в «Улюблених»', (await fav()).includes(id));
  await p.reload(); await p.waitForTimeout(900);
  qa.check('після оновлення — закладка збереглась', (await fav()).includes(id));
  // сітка «Улюблені»: прибрати все — показує «Поки що порожньо»
  await p.goto(qa.U + '/recipes?f=fav'); await p.waitForTimeout(900);
  await p.addStyleTag({content: '.consent-bar{display:none!important}'});
  for (const b of await p.$$('[data-fav=grid] .rx-bm.on')) { await b.click(); await p.waitForTimeout(450); }
  await p.waitForTimeout(500);
  qa.check('сітка «Улюблені»: прибрав усі — карток немає', (await p.$$('[data-fav=grid] .rx-c')).length === 0);
  qa.check('сітка «Улюблені»: показано «Поки що порожньо»', !(await p.$eval('[data-fav=grid] [data-fav-empty]', e => e.hidden)));
  await p.reload(); await p.waitForTimeout(800);
  qa.check('після оновлення сітка порожня', (await p.$$('[data-fav=grid] .rx-c')).length === 0);
  await qa.done();
})();
