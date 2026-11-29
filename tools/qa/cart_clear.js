// Кошик: «Очистити» прибирає всі товари (0 рядків, значок 0, нижнє меню видно), стан після оновлення, «Повернути продукти».
// Запуск: node tools/qa/cart_clear.js [URL]
const qa = require('./lib').make('cart_clear');
(async () => {
  const p = await qa.phone('iPhone 13', 'dark');
  await qa.login(p);
  await p.goto(qa.U + '/buy'); await p.waitForTimeout(800);
  const st = () => p.evaluate(() => ({rows: [...document.querySelectorAll('.ct-r')].filter(r => r.offsetParent).length,
    empty: !document.querySelector('.ct-empty').hidden, badge: localStorage.getItem('list-n'),
    dock: getComputedStyle(document.querySelector('.dock')).display}));
  const a = await st();
  qa.check('кошик: є товари', a.rows > 0 && !a.empty, JSON.stringify(a));
  await p.click('#ctClear'); await p.waitForTimeout(400);
  let b = await st();
  qa.check('«Очистити»: 0 рядків, «Кошик порожній», значок 0, нижнє меню видно', b.rows === 0 && b.empty && b.badge === '0' && b.dock !== 'none', JSON.stringify(b));
  await p.reload(); await p.waitForTimeout(800); b = await st();
  qa.check('після оновлення — так само порожній', b.rows === 0 && b.empty, JSON.stringify(b));
  await p.click('#ctRestore'); await p.waitForTimeout(300); b = await st();
  qa.check('«Повернути продукти» — усе назад', b.rows === a.rows && !b.empty && b.badge === a.badge, JSON.stringify(b));
  await qa.done();
})();
