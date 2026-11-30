// Профіль (варіант А): смаки рахуються картками, кухня й сім'я зберігаються самі, обмеження — лише зі згодою,
// і все це видно в рядках профілю. Лише локально (створює тимчасового користувача).
const qa = require('./lib.js').make('profile');
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    if (!(await qa.login(p))) { qa.check('вхід', false); break; }
    await p.goto(qa.U + '/tastes'); await p.waitForTimeout(900);
    for (const k of ['r', 'r', 'l', 'r', 'l', 'r']) { await p.click('#tsBtns [data-sw=' + k + ']').catch(() => {}); await p.waitForTimeout(450); }
    await p.goto(qa.U + '/profile'); await p.waitForTimeout(800);
    await p.click('label.pf-row:has(input[value=oven])'); await p.waitForTimeout(900);
    qa.check(sch + ': кухня зберігається сама', (await p.textContent('#prSaved')).includes('Збережено'));
    await p.click('#prPeople [data-pm="1"]'); await p.waitForTimeout(900);
    await p.goto(qa.U + '/profile/diets'); await p.waitForTimeout(800);
    await p.click('label.pf-row:has(input[value=no_lactose])'); await p.waitForTimeout(900);
    qa.check(sch + ': обмеження без згоди не зберігаються', (await p.textContent('#prSaved')).includes('згоду'));
    await p.click('#consentBox input'); await p.waitForTimeout(900);
    qa.check(sch + ': зі згодою — зберігаються', (await p.textContent('#prSaved')).includes('Збережено'));
    await p.goto(qa.U + '/me'); await p.waitForTimeout(800);
    const t = await p.$eval('.pf', e => e.innerText);
    qa.check(sch + ': профіль: смаки картками (4 і 2), 2 людини, без лактози, духовка',
      /Смакує 4 · Не їм 2/.test(t) && /2 людини/.test(t) && /Без лактози/.test(t) && /Духовка/.test(t), t.replace(/\n/g, ' | ').slice(0, 240));
    qa.check(sch + ': без горизонтального скролу', await qa.noHScroll(p));
    await p.context().close();
  }
  await qa.done();
})();
