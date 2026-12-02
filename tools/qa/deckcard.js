// Картка страви 2026 (Figma 289:10157): «пігулка» з великим заокругленням, назва по центру, три круглі кнопки ✕ · ← · +
// на самій картці (≥ 44 px), сяйво під карткою — розмита копія фото; колода не «переливається» скелетоном без кінця.
const qa = require('./lib.js').make('deckcard');
const OUT = process.argv[3];
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    await p.goto(qa.U + '/today/dishes?have=pasta,tomato&t=60&n=2&meal=dinner'); await p.waitForTimeout(2500);
    await p.addStyleTag({content: '.consent-bar{display:none!important}'});
    const top = '.sw-card:not([hidden]):not(.gone):not(.next)';
    const r = await p.$eval(top, e => { const s = getComputedStyle(e), t = e.querySelector('.t'); return {rad: parseFloat(s.borderTopLeftRadius), align: getComputedStyle(t).textAlign, box: e.getBoundingClientRect().toJSON(), photo: !e.classList.contains('nophoto')}; });
    qa.check(sch + ': картка — велике заокруглення, як у макеті', r.rad >= 60, r.rad);
    qa.check(sch + ': назва по центру', r.align === 'center', r.align);
    qa.check(sch + ': під назвою — «докупити … / є все» і час', await p.$eval(top + ' .td-sub', e => /(докупити \d+ ~|є все).*\d+ хв/s.test(e.textContent)).catch(() => false));
    const bs = await p.$$eval('#dkBtns .sw-seg', l => l.map(b => { const x = b.getBoundingClientRect(); return {w: x.width, h: x.height, cx: x.x + x.width / 2, cy: x.y + x.height / 2, lab: b.getAttribute('aria-label') || b.textContent.trim()}; }));
    qa.check(sch + ': три круглі кнопки 48 px', bs.length === 3 && bs.every(b => Math.abs(b.w - 48) < 2 && Math.abs(b.h - 48) < 2), JSON.stringify(bs.map(b => [b.w, b.h])));
    qa.check(sch + ': кнопки — на картці, у ряд по центру', bs.every(b => b.cy < r.box.bottom && b.cy > r.box.top + r.box.height / 2 && Math.abs(b.cy - bs[0].cy) < 1) && Math.abs(bs[1].cx - (r.box.x + r.box.width / 2)) < 3, JSON.stringify(bs));
    qa.check(sch + ': у кнопок є підписи для читачів екрана', bs.every(b => b.lab && b.lab.length > 2));
    qa.check(sch + ': кнопки не перекриті', !(await qa.covered(p, '#dkBtns .sw-seg.r')) && !(await qa.covered(p, '#dkBtns .sw-seg.l')));
    qa.check(sch + ': колода не «переливається» скелетоном після завантаження', !(await p.$eval('#swDeck', e => e.classList.contains('img-wait'))));
    if (r.photo) {
      const g = await p.$eval('#swDeck .dk-glow', e => ({o: +getComputedStyle(e).opacity, h: e.hidden, src: e.currentSrc}));
      qa.check(sch + ': сяйво під карткою — розмита копія фото', !g.h && g.o > .3 && /unsplash|http/.test(g.src), JSON.stringify(g));
    } else qa.note && qa.note('без фото — сяйво не перевіряємо');
    if (OUT) await p.screenshot({path: `${OUT}/deckcard-${sch}.png`});
    await p.context().close();
  }
  await qa.done();
})();
