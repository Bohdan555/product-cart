// Свайп + капсула «🥲 Не моє · ↺ Назад · 😋 Смачно» (варіант B) на 4 екранах: знімки під час тягання й перевірка кнопок.
// Запуск: node tools/qa/swipe_buttons.js <папка> [URL] [light|dark]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const S=process.argv[2];const U=process.argv[3]||'http://localhost:8765';const sch=process.argv[4]||'light';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block',colorScheme:sch});const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';});
await p.goto(U+'/register');await p.fill('#email','tb'+Date.now()+'@x.ua');await p.fill('#password','password123');await p.check('input[name=agree]');await p.click('form[action="/register"] button[type=submit]');await p.waitForURL(u=>!u.pathname.startsWith('/register'));
const cdp=await c.newCDPSession(p);
async function hold(sel,dx,name){const r=await p.$eval(sel,e=>{const b=e.getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/3]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:r[0],y:r[1]}]});
 for(let i=1;i<=8;i++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:r[0]+dx*i/8,y:r[1]}]});await p.waitForTimeout(30);}
 await p.waitForTimeout(150);await p.screenshot({path:S+'/tb-'+name+'.png'});
 for(let i=7;i>=0;i--){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:r[0]+dx*i/8,y:r[1]}]});await p.waitForTimeout(10);}
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await p.waitForTimeout(400);}
const dis=sel=>p.$eval(sel,e=>e.disabled);
// анкета
await p.goto(U+'/tastes');await p.waitForTimeout(800);await hold('.ts-card:not([hidden]):not(.gone)',90,'tastes');
const tid=()=>p.$eval('.ts-card:not(.gone)',e=>e.dataset.id);const t0=await tid();console.log('tastes back disabled',await dis('#tsBtns [data-sw=back]'));
await p.click('#tsBtns [data-sw=r]');await p.waitForTimeout(400);await p.click('#tsBtns [data-sw=l]');await p.waitForTimeout(400);
await p.click('#tsBtns [data-sw=back]');await p.waitForTimeout(400);const t2=await tid();await p.click('#tsBtns [data-sw=back]');await p.waitForTimeout(400);
console.log('tastes back×2 → перша картка знову:',await tid()===t0,'(після 1-го назад друга:',t2!==t0,')','left',await p.$$eval('.ts-card:not(.gone)',e=>e.length));
// колода
await p.goto(U+'/today/dishes?have=rice,eggs&t=60&n=2&meal=dinner');await p.waitForTimeout(800);await hold('.sw-card:not([hidden]):not(.gone)',-90,'dishes');
const did=()=>p.$eval('.sw-card:not([hidden]):not(.gone)',e=>e.dataset.dish);const d0=await did();await p.click('#dkBtns [data-sw=l]');await p.waitForTimeout(500);const d1=await did();
await p.click('#dkBtns [data-sw=back]');await p.waitForTimeout(500);console.log('dishes',d0,'→',d1,'→ назад',await did());
await p.click('#dkBtns [data-sw=r]');await p.waitForTimeout(1500);console.log('dishes 😋 →',new URL(p.url()).pathname);
// головна
await p.goto(U+'/');await p.waitForTimeout(800);const t=()=>p.$eval('.hm-hc-t b',e=>e.textContent);
console.log('home back disabled',await dis('#hmBtns [data-sw=back]'));await hold('.hm-pick .hm-hero-card',90,'home');
const a=await t();await p.click('#hmBtns [data-sw=l]');await p.waitForTimeout(1500);const bb=await t();await p.click('#hmBtns [data-sw=back]');await p.waitForTimeout(1500);
console.log('home',a,'→',bb,'→ назад',await t());await p.click('#hmBtns [data-sw=r]');await p.waitForTimeout(1500);console.log('home 😋 →',new URL(p.url()).pathname);
// тиждень
await p.goto(U+'/menu');await p.waitForTimeout(900);await hold('.eat-row:not([hidden]) .wk-card',90,'week');
const w=()=>p.$eval('.eat-row:not([hidden]) .wk-card',e=>e.textContent.trim().slice(0,25));const w0=await w();console.log('week back disabled',await dis('#wkBtns [data-sw=back]'));
await p.click('#wkBtns [data-sw=l]');await p.waitForTimeout(2000);const w1=await w();await p.click('#wkBtns [data-sw=back]');await p.waitForTimeout(2000);
console.log('week',[w0,w1,await w()]);await p.click('#wkBtns [data-sw=r]');await p.waitForTimeout(300);console.log('week 😋 toast:',await p.evaluate(()=>{const t=document.getElementById('uiToast');return t&&t.textContent}),'card same',await w());
await p.click('#wkBtns [data-sw=l]');await p.waitForTimeout(2000);console.log('week ще раз (після оновлення):',await w());
await b.close();})();
