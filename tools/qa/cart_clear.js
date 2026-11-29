// Кошик: «Очистити» прибирає всі товари (0 рядків, значок 0, нижнє меню видно), стан після перезавантаження, «Повернути продукти».
// Запуск: node tools/qa/cart_clear.js <папка для знімків> [URL]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const S=process.argv[2];const U=process.argv[3]||'http://localhost:8765';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block',colorScheme:'dark'});const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';});
await p.goto(U+'/register');await p.fill('#email','cl'+Date.now()+'@x.ua');await p.fill('#password','password123');await p.check('input[name=agree]');await p.click('form[action="/register"] button[type=submit]');await p.waitForURL(u=>!u.pathname.startsWith('/register'));
await p.goto(U+'/buy');await p.waitForTimeout(800);
const st=()=>p.evaluate(()=>({rows:[...document.querySelectorAll('.ct-r')].filter(r=>r.offsetParent).length,empty:!document.querySelector('.ct-empty').hidden,badge:localStorage.getItem('list-n'),dock:getComputedStyle(document.querySelector('.dock')).display}));
console.log('до',await st());await p.click('#ctClear');await p.waitForTimeout(400);console.log('після',await st());await p.screenshot({path:S+'/clr.png'});
await p.reload();await p.waitForTimeout(800);console.log('після перезавантаження',await st());
await p.click('#ctRestore');await p.waitForTimeout(300);console.log('повернули',await st());
await b.close();})();
