// Покроковий режим рецепта: «До рецепта» на першому екрані закриває режим; що читає голос (одиниці словами, по реченню).
// Запуск: node tools/qa/cookmode.js [URL]
const qa = require('./lib').make('cookmode');
(async () => {
  const p = await qa.phone('iPhone 13', 'light', () => {
    localStorage.setItem('cm-speak', '1'); window.__said = [];
    speechSynthesis.speak = u => { window.__said.push(u.text); setTimeout(() => u.onend && u.onend(), 30); };
    HTMLMediaElement.prototype.play = function () { const a = this; setTimeout(() => a.onerror && a.onerror(), 20); return Promise.resolve(); };
  });
  await p.goto(qa.U + '/today/dish/crepes-cottage?have=milk,eggs&t=60&n=3&meal=breakfast'); await p.waitForTimeout(700);
  await p.click('#cmOpen'); await p.waitForTimeout(400);
  qa.check('перший екран: «До рецепта»', (await p.$eval('#cmPrev', e => e.textContent)).includes('рецепт'));
  const said = await p.evaluate(() => window.__said.join(' | '));
  qa.check('голос пристрою: одиниці словами', /мілілітрів|грамів|штуки/.test(said) && !/\d\s*(мл|г|шт)\b/.test(said), said.slice(0, 160));
  await p.click('#cmNext'); await p.waitForTimeout(200);
  qa.check('крок 1: «Назад»', (await p.$eval('#cmPrev', e => e.textContent)) === 'Назад');
  await p.click('#cmPrev'); await p.waitForTimeout(200); await p.click('#cmPrev'); await p.waitForTimeout(300);
  qa.check('«До рецепта» закриває режим', !(await p.$eval('#cm', e => e.open)));
  await qa.done();
})();
