// Сім'я: двоє на різних телефонах. Організатор запрошує → гість за посиланням створює акаунт і приєднується →
// у кошику одні й ті самі продукти; галочку зняв один — за кілька секунд знята й в іншого. Лише локально (пише в базу).
const qa = require('./lib.js').make('family');
(async () => {
  const a = await qa.phone('iPhone 13', 'light'), b = await qa.phone('iPhone 13', 'dark');
  await qa.login(a);
  await a.goto(qa.U + '/family'); await a.waitForTimeout(500);
  qa.check('порожня сім\'я — кнопка «Запросити»', (await a.textContent('#fmInvite')).trim() === 'Запросити');
  const d = await a.evaluate(async () => { const fd = new FormData(); fd.append('csrf', document.getElementById('fam').dataset.csrf);
    return (await fetch('/family/invite?json=1', {method: 'POST', body: fd})).json(); });
  const link = qa.U + new URL(d.link).pathname;
  await b.goto(link);
  qa.check('запрошення для гостя — «Створити акаунт»', (await b.textContent('.fm-go')).includes('Створити акаунт'));
  await qa.login(b);
  qa.check('після реєстрації — назад до запрошення', new URL(b.url()).pathname.startsWith('/f/'), b.url());
  await Promise.all([b.waitForURL(u => u.pathname === '/buy'), b.click('.fm-go button')]);
  await a.goto(qa.U + '/buy'); await a.waitForTimeout(800);
  const keys = p => p.$$eval('.ct-list input[data-buy]', xs => xs.map(x => x.dataset.buy).join(','));
  qa.check('у обох той самий список', (await keys(a)) === (await keys(b)) && (await keys(a)).length > 0);
  qa.check('підказка «Спільний кошик»', (await b.textContent('.ct-hint')).includes('Спільний кошик'));
  const k = await b.$eval('.ct-list input[data-buy]', x => x.dataset.buy);
  await b.click('.ct-list label.ct-r >> nth=0'); await a.waitForTimeout(5500);
  qa.check('зняв один — знято в іншого', await a.$eval(`.ct-list input[data-buy="${k}"]`, x => !x.checked));
  await a.click('.ct-list label.ct-r >> nth=0'); await b.waitForTimeout(5500);
  qa.check('повернув інший — повернулось у першого', await b.$eval(`.ct-list input[data-buy="${k}"]`, x => x.checked));
  await b.reload(); await b.waitForTimeout(600);
  qa.check('після оновлення сторінки — те саме', await b.$eval(`.ct-list input[data-buy="${k}"]`, x => x.checked));
  qa.done();
})();
