// Повні шляхи людини по сайту (як живий користувач): гість і з акаунтом, перерви, «назад», оновлення, подвійні натискання.
// Запуск: node tools/qa/journeys.js [URL]   (локально — з реєстрацією; на продакшні — гість, якщо не QA_PROD_LOGIN=1)
const qa = require('./lib').make('journeys');
(async () => {
  const p = await qa.phone('iPhone 13');
  const ok = async (title, sel) => qa.check(title, (await qa.visible(p, sel)) === 'ok', await qa.visible(p, sel));

  // ---- 1. Гість: головна → «що є вдома» → страви → рецепт → покроковий режим → назад ----
  await p.goto(qa.U + '/'); await p.waitForTimeout(800);
  await ok('головна: «Що готуємо?» з кнопкою «Готувати»', '#hxGo');
  for (const [h, t, m] of [[8, 'Що на сніданок?', 'breakfast'], [13, 'Що на обід?', 'dinner'], [19, 'Що на вечерю?', 'dinner'], [2, 'Чим перекусити?', 'dinner']]) {
    await p.goto(qa.U + '/?h=' + h); await p.waitForTimeout(300);
    qa.check('головна о ' + h + ':00: «' + t + '»', (await p.$eval('#hxH', e => e.textContent)) === t, await p.$eval('#hxH', e => e.textContent));
    qa.check('головна о ' + h + ':00: видно одну заставку', (await p.$$eval('.hx-line', l => l.filter(e => getComputedStyle(e).display !== 'none').length)) === 1);
    await p.click('[data-k=what] [data-v=new]'); await p.waitForTimeout(100);
    qa.check('головна о ' + h + ':00: «Щось новеньке» → ' + m, (await p.$eval('#hxGo', e => e.getAttribute('href'))).includes('meal=' + m));
    await p.click('[data-k=what] [data-v=home]');
  }
  await p.goto(qa.U + '/'); await p.waitForTimeout(300);
  qa.check('головна: без горизонтального скролу', await qa.noHScroll(p));
  await p.goto(qa.U + '/today'); await p.waitForTimeout(600);
  await ok('«Що є вдома»: мікрофон', '#vfMic');
  await p.click('#vfAlt'); await p.waitForTimeout(300);
  await p.evaluate(() => { const h = document.getElementById('tdHave'); h.value = 'rice,eggs,chicken_fillet'; });
  await p.click('#vfGo'); await p.waitForURL(/\/today\/dishes/, {timeout: 10000}); await p.waitForTimeout(800);
  await ok('страви: картка колоди', '.sw-card:not([hidden]):not(.gone)');
  await ok('страви: капсула «Не моє · Назад · Готую»', '#dkBtns');
  qa.check('страви: капсулу нічого не перекриває', !(await qa.covered(p, '#dkBtns .sw-seg.r')), await qa.covered(p, '#dkBtns .sw-seg.r'));
  const d0 = await p.$eval('.sw-card:not([hidden]):not(.gone)', e => e.dataset.dish);
  await p.click('#dkBtns [data-sw=l]'); await p.waitForTimeout(500);
  const d1 = await p.$eval('.sw-card:not([hidden]):not(.gone)', e => e.dataset.dish);
  qa.check('страви: «Не моє» — наступна страва', d1 !== d0, d0 + ' → ' + d1);
  await p.click('#dkBtns [data-sw=back]'); await p.waitForTimeout(500);
  qa.check('страви: «Назад» повертає ту саму', (await p.$eval('.sw-card:not([hidden]):not(.gone)', e => e.dataset.dish)) === d0);
  await p.dblclick('#dkBtns [data-sw=l]').catch(() => {}); await p.waitForTimeout(700);
  qa.check('страви: подвійне «Не моє» не ламає колоду', (await qa.visible(p, '.sw-card:not([hidden]):not(.gone), #swEnd:not([hidden])')) === 'ok');
  await p.click('.sw-card:not([hidden]):not(.gone)'); await p.waitForURL(/\/today\/dish\//, {timeout: 10000}); await p.waitForTimeout(800);
  await ok('рецепт: фото', '.rp-ph');
  await ok('рецепт: «Готувати»', '#cmOpen');
  qa.check('рецепт: нижня панель не перекрита', !(await qa.covered(p, '#cmOpen')), await qa.covered(p, '#cmOpen'));
  await p.click('#cmOpen'); await p.waitForTimeout(300);
  qa.check('покроковий: відкрився', await p.$eval('#cm', e => e.open));
  qa.check('покроковий: на першому екрані «До рецепта»', (await p.$eval('#cmPrev', e => e.textContent)).includes('рецепт'));
  await p.click('#cmNext'); await p.waitForTimeout(200); await p.click('#cmPrev'); await p.waitForTimeout(200); await p.click('#cmPrev'); await p.waitForTimeout(300);
  qa.check('покроковий: «До рецепта» закриває', !(await p.$eval('#cm', e => e.open)));
  await qa.back(p);
  await ok('страви після «←»: картка на місці', '.sw-card:not([hidden]):not(.gone), #swEnd:not([hidden])');
  await p.reload(); await p.waitForTimeout(800);
  await ok('страви після оновлення сторінки', '.sw-card:not([hidden]):not(.gone), #swEnd:not([hidden])');

  // ---- 2. З акаунтом: анкета смаків → головна з рекомендацією → тиждень → кошик → профіль ----
  const user = await qa.login(p);
  qa.check('акаунт: ' + (user ? 'зареєстровано тимчасового користувача' : 'продакшн — далі як гість'), true);
  await p.goto(qa.U + '/tastes'); await p.waitForTimeout(700);
  const n0 = await p.$$eval('.ts-card:not(.gone)', e => e.length);
  await p.click('#tsBtns [data-sw=r]'); await p.waitForTimeout(350);
  await qa.swipe(p, '.ts-card:not([hidden]):not(.gone)', -150);
  await qa.swipe(p, '.ts-card:not([hidden]):not(.gone)', 0, -150);
  qa.check('анкета: 3 відповіді (кнопка, свайп ←, свайп ↑)', (await p.$$eval('.ts-card:not(.gone)', e => e.length)) === n0 - 3, n0 + ' → ' + await p.$$eval('.ts-card:not(.gone)', e => e.length));
  await p.click('#tsBtns [data-sw=back]'); await p.waitForTimeout(350);
  qa.check('анкета: «Назад» повертає картку', (await p.$$eval('.ts-card:not(.gone)', e => e.length)) === n0 - 2);
  await p.goto(qa.U + '/'); await p.waitForTimeout(800);
  await ok('головна: «Готувати»', '#hxGo');
  await p.click('.hx-seg [data-v=week]'); await p.click('.hx-seg [data-v=new]');
  qa.check('головна: тиждень + щось новеньке → меню тижня', (await p.$eval('#hxGo', e => e.getAttribute('href'))) === '/menu');
  await p.click('.hx-seg [data-v=today]'); await p.click('.hx-seg [data-v=home]');
  qa.check('головна: сьогодні + з того, що є вдома → «Що є вдома»', (await p.$eval('#hxGo', e => e.getAttribute('href'))) === '/today');
  // рецепти: добірки, закладка, пошук
  await qa.visit(p, '/recipes');
  await ok('рецепти: рядок страв з «капсульними» фото', '.rx-row .rx-c');
  const bid = await p.$eval('.rx-row .rx-bm', e => e.dataset.id);
  await p.click('.rx-row .rx-bm'); await p.waitForTimeout(700);
  await p.reload(); await p.waitForTimeout(800);
  qa.check('рецепти: закладка збереглась', await p.$eval('.rx-bm[data-id="' + bid + '"]', e => e.classList.contains('on')));
  await p.fill('.rx-search input[name=q]', 'суп'); await p.press('.rx-search input[name=q]', 'Enter'); await p.waitForTimeout(1200);
  qa.check('рецепти: пошук «суп» — сітка результатів', (await p.$$('.rx-grid .rx-c')).length >= 3, (await p.$$('.rx-grid .rx-c')).length);
  await p.click('#rxFlt'); await p.waitForTimeout(200);
  qa.check('рецепти: фільтри відкриваються', await p.$eval('#rxChips', e => !e.hidden));
  await qa.visit(p, '/menu');
  await ok('тиждень: картка дня', '.eat-row:not([hidden]) .wk-card');
  qa.check('тиждень: капсулу не перекриває «Що купити»', !(await qa.covered(p, '#wkBtns .sw-seg.r')), await qa.covered(p, '#wkBtns .sw-seg.r'));
  for (let d = 0; d < 7; d++) {          // страва без фото: емодзі не налазить на назву й ціну
    if (!(await p.$(`#wkDays [data-day="${d}"]`))) break;
    await p.click(`#wkDays [data-day="${d}"]`); await p.waitForTimeout(150);
    const r = await p.evaluate(() => { const c = document.querySelector('.eat-row:not([hidden]) .wk-card'), e = c && c.querySelector('.eat-em'); if (!e) return null;
      const rg = document.createRange(); rg.selectNodeContents(e); return {em: Math.round(rg.getBoundingClientRect().bottom), t: Math.round(c.querySelector('.eat-t').getBoundingClientRect().top)}; });
    if (r) qa.check(`тиждень, день ${d}: емодзі страви без фото не налазить на текст`, r.em <= r.t + 2, JSON.stringify(r));
  }
  await p.click('#wkDays [data-day="2"]'); await p.waitForTimeout(300);
  qa.check('тиждень: день перемикається', await p.$eval('#d2', e => !e.hidden));
  await p.click('.wk-gear'); await p.waitForTimeout(300);
  qa.check('тиждень: налаштування відкриваються', await p.$eval('#msAll', e => e.open));
  await p.keyboard.press('Escape'); await p.waitForTimeout(200);
  await p.click('.eat-row:not([hidden]) .wk-card'); await p.waitForTimeout(400);
  qa.check('тиждень: тап відкриває рецепт', await p.evaluate(() => !!document.querySelector('dialog.rsheet[open]')));
  await p.keyboard.press('Escape'); await p.waitForTimeout(200);
  await p.click('.wk-bar'); await p.waitForURL(/\/buy/, {timeout: 10000}); await p.waitForTimeout(800);
  const tot0 = await p.$eval('#ctTot', e => e.textContent);
  await p.click('.ct-r input[data-buy] + .ct-c').catch(async () => p.click('.ct-r'));
  await p.waitForTimeout(300);
  qa.check('кошик: зняв галочку — сума змінилась', (await p.$eval('#ctTot', e => e.textContent)) !== tot0);
  await p.reload(); await p.waitForTimeout(800);
  qa.check('кошик: після оновлення галочка пам\'ятається', (await p.$eval('#ctTot', e => e.textContent)) !== tot0);
  await qa.back(p);
  await ok('тиждень після «←» з кошика', '.eat-row:not([hidden]) .wk-card');
  for (const [path, sel] of [['/me', '.pf-row'], ['/profile', '#anketa'], ['/profile/diets', '#diets'], ['/notify', 'h1'], ['/dishes', 'h1'],
                             ['/tastes/voice', '#tvOrb'], ['/silpo/cart', 'h1'], ['/fridge', 'h1'], ['/cook', 'h1'], ['/privacy', 'h1']]) {
    await p.goto(qa.U + path); await p.waitForTimeout(500);
    if (!user && path.startsWith('/profile')) { qa.check('гість: ' + path + ' веде на вхід', /\/login/.test(p.url()), p.url()); continue; }
    await ok('сторінка ' + path + ' відкривається', sel);
    qa.check('сторінка ' + path + ': без горизонтального скролу', await qa.noHScroll(p));
  }
  await qa.done();
})();
