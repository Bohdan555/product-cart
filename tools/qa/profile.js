// Профіль (варіант А): смаки рахуються картками, кухня й сім'я зберігаються самі, обмеження — лише зі згодою,
// і все це видно в рядках профілю. Лише локально (створює тимчасового користувача).
const qa = require('./lib.js').make('profile');
// низ кнопок анкети вище за верх нижнього меню (не лише центр — край теж не має ховатись)
const clear = p => p.evaluate(() => { const b = document.querySelector('#tsBtns').getBoundingClientRect(), d = document.querySelector('.dock nav');
  return !d || d.offsetParent === null || b.bottom <= d.getBoundingClientRect().top + 1; });
(async () => {
  for (const sch of ['light', 'dark']) {
    const p = await qa.phone('iPhone 13', sch);
    if (!(await qa.login(p))) { qa.check('вхід', false); break; }
    const tab = () => p.$eval('.dock a.on', e => e.dataset.sect).catch(() => '');
    await p.goto(qa.U + '/me'); await p.waitForTimeout(700);
    await p.click('a.pf-row[href^="/tastes"]'); await p.waitForURL(/\/tastes/); await p.waitForTimeout(700);
    qa.check(sch + ': «Смаки» з профілю — у меню лишається «Профіль»', (await tab()) === 'me', await tab());
    qa.check(sch + ': до відповідей — «Пізніше»', (await p.textContent('#tsSkip')).trim() === 'Пізніше');
    for (const k of ['r', 'r', 'l', 'r', 'l', 'r']) { await p.click('#tsBtns [data-sw=' + k + ']').catch(() => {}); await p.waitForTimeout(450); }
    qa.check(sch + ': після відповідей — кнопка «Завершити»', (await p.textContent('#tsSkip')).trim() === 'Завершити');
    await p.waitForTimeout(300);
    qa.check(sch + ': кнопки анкети не під нижнім меню', (await clear(p)));
    await p.click('#tsSkip'); await p.waitForURL(/\/me/); await p.waitForTimeout(700);
    qa.check(sch + ': «Завершити» повертає в профіль зі збереженими смаками', /Смакує 4 · Не їм 2/.test(await p.$eval('.pf', e => e.innerText)));
    // «←» з анкети (не «Завершити») — профіль теж свіжий, а не збережена копія; лічильник анкети враховує вже відповідені
    await p.click('a.pf-row[href^="/tastes"]'); await p.waitForURL(/\/tastes/); await p.waitForTimeout(700);
    qa.check(sch + ': повторно — лічильник «7 з 26» (6 уже відповіли)', (await p.$eval('.ts-card:not(.gone) .ts-n', e => e.textContent)) === '7 з 26', await p.$eval('.ts-card:not(.gone) .ts-n', e => e.textContent));
    await p.click('#tsBtns [data-sw=r]'); await p.waitForTimeout(600);
    await qa.back(p); await p.waitForTimeout(1000);
    qa.check(sch + ': «←» з анкети — у профілі вже нова відповідь (Смакує 5)', /Смакує 5 · Не їм 2/.test(await p.$eval('.pf', e => e.innerText)), await p.$eval('.pf-row[data-icon=taste] .pf-rv', e => e.textContent));
    await p.click('a.pf-row[href="/dishes"]'); await p.waitForURL(/\/dishes/); await p.waitForTimeout(700);
    qa.check(sch + ': «Мої рецепти» з профілю — у меню лишається «Профіль»', (await tab()) === 'me', await tab());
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
    qa.check(sch + ': профіль: смаки картками (5 і 2), 2 людини, без лактози, духовка',
      /Смакує 5 · Не їм 2/.test(t) && /2 людини/.test(t) && /Без лактози/.test(t) && /Духовка/.test(t), t.replace(/\n/g, ' | ').slice(0, 240));
    qa.check(sch + ': без горизонтального скролу', await qa.noHScroll(p));
    await p.context().close();
  }
  for (const dev of ['iPhone SE', 'Pixel 7']) {          // малий і інший екран: «Завершити» не штовхає картку під меню
    const p = await qa.phone(dev, 'light');
    await p.goto(qa.U + '/tastes?next=/me'); await p.waitForTimeout(900);
    await p.click('#tsBtns [data-sw=r]'); await p.waitForTimeout(700);
    qa.check(dev + ': «Завершити» є, кнопки анкети не під меню', (await p.textContent('#tsSkip')).trim() === 'Завершити' && (await clear(p)));
    await p.context().close();
  }
  await qa.done();
})();
