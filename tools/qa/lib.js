// Спільне для сценарних перевірок: браузер-телефон, вхід, жести, перевірки з вердиктом.
// Кожна перевірка друкує «✓ / ✗ назва — деталі»; помилки JS і відповіді 4xx/5xx нашого сайту — автоматично провали.
// Кінець скрипта — qa.done(): друкує підсумок і завершується кодом 1, якщо щось не так (run_all.sh це рахує).
const {chromium, devices} = require('playwright');

const IGNORE_ERR = [/Transition was aborted/, /view transition/i];       // шум Turbo/View Transitions у безголовому браузері

function make(name) {
  const qa = {name, bad: 0, ok: 0, notes: [], U: process.argv[2] && /^https?:/.test(process.argv[2]) ? process.argv[2].replace(/\/$/, '') : 'http://localhost:8765'};
  qa.prod = !/localhost|127\.0\.0\.1/.test(qa.U);
  qa.check = (title, ok, info) => {
    console.log((ok ? '✓ ' : '✗ ') + title + (info ? ' — ' + String(info).replace(/\s+/g, ' ').slice(0, 220) : ''));
    ok ? qa.ok++ : qa.bad++;
    return ok;
  };
  qa.browser = async () => (qa.b = qa.b || await chromium.launch());
  // Нова «людина» з телефоном: device — назва з Playwright (iPhone 13 / iPhone SE / Pixel 7 / iPhone 15 Pro Max)
  qa.phone = async (device = 'iPhone 13', scheme = 'light', init) => {
    const b = await qa.browser();
    const c = await b.newContext({...devices[device], serviceWorkers: 'block', colorScheme: scheme});
    const p = await c.newPage();
    p.on('pageerror', e => { if (!IGNORE_ERR.some(r => r.test(e.message))) qa.check(`[${device}/${scheme}] без помилок JS`, false, e.message); });
    p.on('response', r => {
      const u = r.url();
      if (u.startsWith(qa.U) && r.status() >= 400 && !/\/tts\?/.test(u) && !/favicon/.test(u))
        qa.check(`[${device}] відповідь сервера ${r.status()}`, false, u.replace(qa.U, ''));
    });
    await p.addInitScript(() => { document.cookie = 'pc_an=0; path=/'; try { localStorage.setItem('sw-nudge', '1'); } catch (e) {} });
    if (init) await p.addInitScript(init);
    p.cdp = await c.newCDPSession(p);
    return p;
  };
  // Реєстрація тимчасового користувача. На продакшні — лише якщо явно дозволено QA_PROD_LOGIN=1 (інакше гість).
  qa.login = async (p) => {
    if (qa.prod && process.env.QA_PROD_LOGIN !== '1') return false;
    await p.goto(qa.U + '/register');
    await p.fill('#email', 'qa' + Date.now() + Math.floor(Math.random() * 1e4) + '@example.test');
    await p.fill('#password', 'password123'); await p.check('input[name=agree]');
    await p.click('form[action="/register"] button[type=submit]');
    await p.waitForURL(u => !u.pathname.startsWith('/register'), {timeout: 15000});
    return true;
  };
  // Перехід без перезавантаження (як по посиланню) і «←» у шапці
  qa.visit = async (p, path) => { await p.evaluate(u => window.Turbo ? Turbo.visit(u) : (location.href = u), path); await p.waitForTimeout(1200); };
  qa.back = async (p) => { await p.click('a.hback, a.td-back'); await p.waitForTimeout(1200); };
  // Свайп справжніми дотиками (як палець): dx/dy у px
  qa.swipe = async (p, sel, dx, dy = 0, steps = 8, ms = 16) => {
    const r = await p.$eval(sel, e => { const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 3]; });
    await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x: r[0], y: r[1]}]});
    for (let i = 1; i <= steps; i++) { await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: r[0] + dx * i / steps, y: r[1] + dy * i / steps}]}); await p.waitForTimeout(ms); }
    await p.cdp.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    await p.waitForTimeout(500);
  };
  // Елемент видно повністю: на екрані, не прозорий і не перекритий нижнім меню / липкими панелями
  qa.visible = (p, sel) => p.evaluate(sel => {
    const e = document.querySelector(sel); if (!e) return 'немає на сторінці';
    const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    if (r.width < 20 || r.height < 10) return 'нульовий розмір';
    if (+cs.opacity < .5 || cs.visibility === 'hidden') return 'прозорий (' + e.className + ')';
    if (r.right < 0 || r.left > innerWidth) return 'за межами екрана (' + e.className + ')';
    return 'ok';
  }, sel);
  // Що перекриває центр елемента (нижнє меню, «Що купити», плашка згоди…)
  qa.covered = (p, sel) => p.evaluate(sel => {
    const e = document.querySelector(sel); if (!e) return null;
    const r = e.getBoundingClientRect(); const x = r.left + r.width / 2, y = Math.min(r.top + r.height / 2, innerHeight - 2);
    if (r.top > innerHeight) return 'нижче екрана';
    const top = document.elementFromPoint(x, y);
    return !top || e.contains(top) || top.contains(e) ? null : (top.closest('[class]') || top).className.toString().slice(0, 60);
  }, sel);
  qa.noHScroll = (p) => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);
  qa.done = async () => {
    if (qa.b) await qa.b.close();
    console.log(qa.bad ? `ПІДСУМОК ${qa.name}: ✗ ${qa.bad} з ${qa.ok + qa.bad}` : `ПІДСУМОК ${qa.name}: ✓ усі ${qa.ok}`);
    process.exit(qa.bad ? 1 : 0);
  };
  process.on('unhandledRejection', async e => { qa.check('скрипт не впав', false, e && e.message); await qa.done(); });
  return qa;
}
module.exports = {make};
