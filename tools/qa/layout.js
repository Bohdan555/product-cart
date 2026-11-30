// Розкладка на різних телефонах і в обох темах: головна дія видна й не перекрита нижнім меню / «Що купити» / плашками,
// немає горизонтального скролу, текст не вилазить за екран. Знімки — у папку (для очей).
// Запуск: node tools/qa/layout.js [URL] [папка]
const qa = require('./lib').make('layout');
const OUT = process.argv[3] || require('os').tmpdir() + '/qa-layout';
require('fs').mkdirSync(OUT, {recursive: true});
const DEVICES = ['iPhone SE', 'iPhone 13', 'iPhone 15 Pro Max', 'Pixel 7'];
// сторінка → що мусить бути видно й не перекрито (головна дія)
const PAGES = [
  ['/', ['#hxGo']],
  ['/recipes', ['.rx-row .rx-c', '.rx-add']],
  ['/today', ['#vfMic', '#vfGo']],
  ['/today/dishes?have=rice,eggs,chicken_fillet&t=60&n=2&meal=dinner', ['.sw-card:not([hidden]):not(.gone)', '#dkBtns .sw-seg.r']],
  ['/today/dish/crepes-cottage?have=milk,eggs&t=60&n=3&meal=breakfast', ['#cmOpen']],
  ['/tastes', ['.ts-card:not([hidden])', '#tsBtns .sw-seg.r']],
  ['/menu', ['.eat-row:not([hidden]) .wk-card', '#wkBtns .sw-seg.r', '.wk-bar']],
  ['/buy', ['.ct-r', '.ct-go .btn']],
  ['/me', ['.me-tile']],
];
(async () => {
  for (const dev of DEVICES) for (const scheme of ['light', 'dark']) {
    const p = await qa.phone(dev, scheme);
    if (!qa.prod) { await qa.login(p); await p.goto(qa.U + '/tastes'); await p.waitForTimeout(500);
      for (let k = 0; k < 4; k++) { await p.click('#tsBtns [data-sw=r]').catch(() => {}); await p.waitForTimeout(250); } }
    for (const [path, sels] of PAGES) {
      await p.goto(qa.U + path); await p.waitForTimeout(700);
      const tag = `[${dev}/${scheme}] ${path.split('?')[0]}`;
      qa.check(tag + ': без горизонтального скролу', await qa.noHScroll(p));
      for (const sel of sels) {
        if (!(await p.$(sel))) continue;                          // елемента тут немає для цього стану (напр. гість) — не помилка
        const v = await qa.visible(p, sel);
        const cov = await qa.covered(p, sel);
        qa.check(tag + ` ${sel}: видно й не перекрито`, v === 'ok' && !cov, v !== 'ok' ? v : cov ? 'перекриває: ' + cov : '');
      }
      if (dev === 'iPhone SE' || dev === 'iPhone 13') await p.screenshot({path: `${OUT}/${dev.replace(/ /g, '')}-${scheme}-${path.split('?')[0].replace(/\//g, '_') || 'home'}.png`});
    }
    await p.context().close();
  }
  console.log('знімки: ' + OUT);
  await qa.done();
})();
