// Великий текст (як «Розмір тексту» в iPhone): --ts = 1.2 і 1.4 — без горизонтального скролу, головні кнопки видно й не перекрито.
const qa = require('./lib.js').make('bigtext');
const OUT = process.argv[3];
const PAGES = [['/', '#hxGo'], ['/recipes', '.rx-search'], ['/today/dishes?t=60&n=2&meal=dinner', '#dkBtns [data-sw=r]'],
  ['/cook/crepes-cottage', '#cmOpen'], ['/me', '.pf-row'], ['/tastes?next=/me', '#tsBtns [data-sw=r]']];
(async () => {
  for (const ts of ['1.2', '1.4']) for (const dev of ['iPhone SE', 'iPhone 13']) {
    const p = await qa.phone(dev, 'light');
    await p.context().addInitScript(v => { try { localStorage.setItem('ts-test', v); } catch (e) {} }, ts);
    for (const [u, sel] of PAGES) {
      await p.goto(qa.U + u); await p.waitForTimeout(700);
      const tag = `${dev} ×${ts} ${u}`;
      qa.check(tag + ': текст збільшено', (await p.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--ts').trim())) === (+ts).toFixed(3));
      qa.check(tag + ': без горизонтального скролу', await qa.noHScroll(p));
      qa.check(tag + ': ' + sel + ' видно й не перекрито', (await qa.visible(p, sel)) === 'ok' && !(await qa.covered(p, sel)), (await qa.visible(p, sel)) + ' ' + (await qa.covered(p, sel)));
      if (OUT && dev === 'iPhone 13') await p.screenshot({path: `${OUT}/bt-${ts}-${u.split('?')[0].replace(/\//g, '_') || 'home'}.png`});
    }
    await p.context().close();
  }
  await qa.done();
})();
