// Оцінка зірками: рядок «★ … оцінок» під назвою відкриває шторку «Як вийшло?»; провести пальцем по зірках — значення
// йде за пальцем; відпустили — збережено, рядок оновився, шторка закрилась; кінець покрокового режиму — та сама шторка.
const qa = require('./lib.js').make('rating');
const OUT = process.argv[3];
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    await p.goto(qa.U + '/cook/crepes-cottage'); await p.waitForTimeout(900);
    await p.addStyleTag({content: '.consent-bar{display:none!important}'});
    const open = () => p.$eval('.sh-wrap:not([hidden])', e => e.id).catch(() => null);
    qa.check(sch + ': під назвою — рядок оцінки', (await qa.visible(p, '.rp-score')) === 'ok');
    await p.click('.rp-score'); await p.waitForTimeout(650);
    qa.check(sch + ': рядок відкриває шторку «Як вийшло?»', (await open()) === 'shRate');
    // провести пальцем від 1-ї до 4-ї зірки
    const s1 = await (await p.$('#shRate [data-s="1"]')).boundingBox(), s4 = await (await p.$('#shRate [data-s="4"]')).boundingBox();
    const y = s1.y + s1.height / 2;
    await p.mouse.move(s1.x + 10, y); await p.mouse.down();
    for (let i = 1; i <= 8; i++) { await p.mouse.move(s1.x + 10 + (s4.x + 20 - s1.x - 10) * i / 8, y); await p.waitForTimeout(25); }
    qa.check(sch + ': під пальцем — 4 зірки й «Смачно»', (await p.$$eval('#shRate [data-s].on', l => l.length)) === 4 && (await p.textContent('#shRate .rs-l')) === 'Смачно', await p.textContent('#shRate .rs-l'));
    if (OUT) await p.screenshot({path: `${OUT}/rate-${sch}.png`});
    await p.mouse.up(); await p.waitForTimeout(1200);
    qa.check(sch + ': відпустив — шторка закрилась', (await open()) === null);
    qa.check(sch + ': рядок оновився — «Ваша 4★»', (await p.textContent('.rp-score')).includes('Ваша 4★'), await p.textContent('.rp-score'));
    await p.reload(); await p.waitForTimeout(800);
    qa.check(sch + ': після оновлення оцінка збережена', (await p.textContent('.rp-score')).includes('Ваша 4★'));
    // кінець покрокового режиму → шторка «Як вийшло?»
    await p.click('#cmOpen'); await p.waitForTimeout(400);
    for (let i = 0; i < 12 && await p.$eval('#cm', e => e.open); i++) { await p.click('#cmNext'); await p.waitForTimeout(200); }
    await p.waitForTimeout(900);
    qa.check(sch + ': після останнього кроку — «Як вийшло?»', (await open()) === 'shRate');
    await p.keyboard.press('Escape'); await p.waitForTimeout(500);
    qa.check(sch + ': без горизонтального скролу', await qa.noHScroll(p));
    await p.context().close();
  }
  await qa.done();
})();
