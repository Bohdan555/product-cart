// Шторки профілю (навик Apple: аркуш): відкриваються з рядка, зберігають одразу й оновлюють значення в рядку,
// закриваються ✕, тапом по фону, Esc і стягуванням униз; повільно потягнув і відпустив — повертається. Лише локально.
const qa = require('./lib.js').make('sheets');
const OUT = process.argv[3];
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    if (!(await qa.login(p))) { qa.check('вхід', false); break; }
    await p.goto(qa.U + '/me'); await p.waitForTimeout(700);
    const rv = icon => p.$eval(`.pf-row[data-icon=${icon}] .pf-rv`, e => e.textContent.trim());
    const open = () => p.$eval('.sh-wrap:not([hidden])', e => e.id).catch(() => null);
    // кухня
    await p.click('.pf-row[data-pf-sheet=shKitchen]'); await p.waitForTimeout(650);
    qa.check(sch + ': «Кухня» відкривається шторкою, без переходу', (await open()) === 'shKitchen' && /\/me$/.test(p.url()));
    if (OUT) await p.screenshot({path: `${OUT}/sh-${sch}-kitchen.png`});
    await p.click('#shKitchen label.pf-row:has(input[value=oven])'); await p.waitForTimeout(900);
    await p.click('#shKitchen label.pf-row:has(input[value=airfryer])'); await p.waitForTimeout(900);
    await p.click('#shKitchen [data-sh-close].sh-x'); await p.waitForTimeout(500);
    qa.check(sch + ': ✕ закриває', (await open()) === null);
    qa.check(sch + ': рядок «Кухня» оновився одразу', (await rv('stove')) === 'Духовка, аерогриль', await rv('stove'));
    // час — стягнути вниз
    await p.click('.pf-row[data-pf-sheet=shTime]'); await p.waitForTimeout(650);
    await p.click('#shTime label:has(input[value="30"])'); await p.waitForTimeout(900);
    qa.check(sch + ': «Час» — рядок оновився', (await rv('clock')) === 'до 30 хв', await rv('clock'));
    const g = await (await p.$('#shTime .sh-h')).boundingBox();
    await p.mouse.move(g.x + 60, g.y + 10); await p.mouse.down();
    for (let i = 1; i <= 6; i++) { await p.mouse.move(g.x + 60, g.y + 10 + i * 12); await p.waitForTimeout(40); }
    await p.waitForTimeout(200); await p.mouse.up(); await p.waitForTimeout(600);
    qa.check(sch + ': повільно потягнув на 72 px і відпустив — шторка повертається', (await open()) === 'shTime');
    await p.mouse.move(g.x + 60, g.y + 10); await p.mouse.down();
    for (let i = 1; i <= 4; i++) { await p.mouse.move(g.x + 60, g.y + 10 + i * 30); await p.waitForTimeout(16); }
    await p.mouse.up(); await p.waitForTimeout(600);
    qa.check(sch + ': швидко стягнув униз — шторка закривається', (await open()) === null);
    // нас — тап по фону
    await p.click('.pf-row[data-pf-sheet=shPeople]'); await p.waitForTimeout(650);
    await p.click('#shPeople [data-pm="1"]'); await p.waitForTimeout(900);
    qa.check(sch + ': «Нас» — рядок оновився', /2 людини|3 людини/.test(await rv('family')), await rv('family'));
    await p.mouse.click(195, 80); await p.waitForTimeout(500);
    qa.check(sch + ': тап по затемненню закриває', (await open()) === null);
    // обмеження — без згоди не зберігає
    await p.click('.pf-row[data-pf-sheet=shDiets]'); await p.waitForTimeout(650);
    await p.click('#shDiets label.pf-row:has(input[value=no_pork])'); await p.waitForTimeout(900);
    qa.check(sch + ': обмеження без згоди — не збережено', (await rv('block')) === 'Немає');
    await p.click('#shDiets [data-consent] input'); await p.waitForTimeout(900);
    qa.check(sch + ': зі згодою — збережено', (await rv('block')) === 'Без свинини', await rv('block'));
    await p.keyboard.press('Escape'); await p.waitForTimeout(500);
    qa.check(sch + ': Esc закриває', (await open()) === null);
    await p.reload(); await p.waitForTimeout(700);
    qa.check(sch + ': після оновлення сторінки все збережено', (await rv('stove')) === 'Духовка, аерогриль' && (await rv('clock')) === 'до 30 хв' && (await rv('block')) === 'Без свинини');
    qa.check(sch + ': без горизонтального скролу', await qa.noHScroll(p));
    await p.context().close();
  }
  await qa.done();
})();
