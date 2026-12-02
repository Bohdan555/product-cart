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
      const g = await p.$eval('#swDeck .dk-glow', e => ({o: +getComputedStyle(e).opacity, h: e.hidden, src: e.currentSrc, css: /blur/.test(getComputedStyle(e).filter)}));
      qa.check(sch + ': сяйво під карткою — розмита копія фото', !g.h && g.o > .3 && /[?&]blur=\d+/.test(g.src) && !g.css, JSON.stringify(g));
    } else qa.note && qa.note('без фото — сяйво не перевіряємо');
    if (OUT) await p.screenshot({path: `${OUT}/deckcard-${sch}.png`});
    await p.context().close();
  }
  // картка одразу потрібного розміру (не «велика, а потім менша»); сильне розмиття — лише під рядом кнопок
  for (const dev of ['iPhone 13', 'iPhone SE', 'iPhone 13 + відступ під смужкою']) {
    const p = await qa.phone(dev.split(' + ')[0], 'dark', () => { window.__h = []; const t0 = performance.now();
      if (location.search.includes('sa=1') || window.name === 'sa') new MutationObserver((m, o) => { if (document.head) { const st = document.createElement('style'); st.textContent = '.dock{padding-bottom:46px!important}'; document.head.appendChild(st); o.disconnect(); } }).observe(document, {childList: true, subtree: true});
      const tick = () => { const e = document.querySelector('.sw-card:not([hidden])'); if (e) { const h = Math.round(e.getBoundingClientRect().height); if (!__h.length || __h[__h.length - 1] !== h) __h.push(h); } if (performance.now() - t0 < 3000) requestAnimationFrame(tick); };
      requestAnimationFrame(tick); });
    await p.goto(qa.U + '/today/dishes?have=pasta,tomato&t=60&n=2&meal=dinner' + (dev.includes('відступ') ? '&sa=1' : '')); await p.waitForTimeout(3300);
    const hs = await p.evaluate(() => __h);
    qa.check(dev + ': картка не змінює розмір після появи', hs.length === 1, JSON.stringify(hs));
    const bl = await p.evaluate(() => { const c = document.querySelector('.sw-card:not([hidden]):not(.next)'), b = c.querySelector('.td-blur'); if (!b) return null;
      const f = getComputedStyle(b).filter, cr = c.getBoundingClientRect(), btn = document.querySelector('#dkBtns .sw-seg').getBoundingClientRect(), sub = c.querySelector('.td-sub').getBoundingClientRect();
      return {blur: +((b.currentSrc.match(/[?&]blur=(\d+)/) || [])[1] || 0), cssBlur: /blur/.test(f), btnTop: btn.top - cr.top, subBottom: sub.bottom - cr.top, h: cr.height}; });
    if (bl) {
      qa.check(dev + ': під кнопками — сильне розмиття фото, готове з сервера (телефон не розмиває під час свайпу)', bl.blur >= 50 && !bl.cssBlur, JSON.stringify(bl));
      qa.check(dev + ': розмиття починається під текстом, а не на ньому', bl.h - 96 >= bl.subBottom - 2 && bl.h - 68 <= bl.btnTop, JSON.stringify(bl));
    }
    await p.context().close();
  }
  // «Рецепти» й екран рецепта: фото тієї ж форми (великі круглі кути, не капсула); ряд не прилипає до краю екрана
  const p = await qa.phone('iPhone 13', 'light');
  await p.goto(qa.U + '/recipes'); await p.waitForTimeout(1200);
  const rx = await p.$eval('.rx-sec:not([data-fav]) .rx-ph', e => { const s = getComputedStyle(e), b = e.getBoundingClientRect(); const r = s.borderTopLeftRadius.split(' ')[0]; return {rad: r.endsWith('%') ? parseFloat(r) / 100 * b.width : parseFloat(r), w: b.width}; });
  qa.check('«Рецепти»: фото — форма картки 2026 (кути ≈ 26% ширини)', Math.abs(rx.rad - rx.w * .26) < 3, JSON.stringify(rx));
  const al = await p.evaluate(() => { const s = document.querySelector('.rx-sec:not([data-fav]) .rx-row'); return s ? [s.querySelector('.rx-c').getBoundingClientRect().x, s.closest('.rx-sec').querySelector('h2').getBoundingClientRect().x] : null; });
  qa.check('«Рецепти»: перша картка ряду — на одній лінії із заголовком', al && Math.abs(al[0] - al[1]) < 2, JSON.stringify(al));
  await p.goto(qa.U + '/cook/borscht'); await p.waitForTimeout(900);
  const rp = await p.$eval('.rp-ph', e => { const r = getComputedStyle(e).borderTopLeftRadius.split(' ')[0], w = e.getBoundingClientRect().width; return [r.endsWith('%') ? parseFloat(r) / 100 * w : parseFloat(r), w]; });
  qa.check('рецепт: фото — форма картки 2026', Math.abs(rp[0] - rp[1] * .26) < 3, JSON.stringify(rp));
  await qa.done();
})();
