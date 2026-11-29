// Свайп «як у Тіндері»: знімки під час тягання (емодзі, відтінок, кнопка росте) і кнопки ✕/♥/?/↺ на всіх 4 екранах.
// Запуск: node tools/qa/swipe_buttons.js <папка> [URL] [light|dark]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const S=process.argv[2];const U=process.argv[3]||'http://localhost:8765';const sch=process.argv[4]||'light';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block',colorScheme:sch});const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';});
await p.goto(U+'/register');await p.fill('#email','tb'+Date.now()+'@x.ua');await p.fill('#password','password123');await p.check('input[name=agree]');await p.click('form[action="/register"] button[type=submit]');await p.waitForURL(u=>!u.pathname.startsWith('/register'));
const cdp=await c.newCDPSession(p);
async function hold(sel,dx,name){const r=await p.$eval(sel,e=>{const b=e.getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/2]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:r[0],y:r[1]}]});
 for(let i=1;i<=8;i++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:r[0]+dx*i/8,y:r[1]}]});await p.waitForTimeout(30);}
 await p.waitForTimeout(150);await p.screenshot({path:S+'/tb-'+name+'.png'});
 for(let i=7;i>=0;i--){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:r[0]+dx*i/8,y:r[1]}]});await p.waitForTimeout(10);}
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await p.waitForTimeout(400);}
await p.goto(U+'/tastes');await p.waitForTimeout(800);await hold('.ts-card:not([hidden]):not(.gone)',-90,'tastes');
// кнопками відповісти на 4
for(const s of ['r','l','u','r']){await p.click('#tsBtns [data-sw='+s+']');await p.waitForTimeout(350);}
console.log('tastes left',await p.$$eval('.ts-card:not(.gone)',e=>e.length));
await p.goto(U+'/today/dishes?have=rice,eggs&t=60&n=2&meal=dinner');await p.waitForTimeout(800);await hold('.sw-card:not([hidden]):not(.gone)',90,'dishes');
const d0=await p.$eval('.sw-card:not([hidden]):not(.gone)',e=>e.dataset.dish);await p.click('#dkBtns [data-sw=l]');await p.waitForTimeout(500);console.log('dishes btn ✕',d0,'→',await p.$eval('.sw-card:not([hidden]):not(.gone)',e=>e.dataset.dish));
await p.goto(U+'/');await p.waitForTimeout(800);
const t=()=>p.$eval('.hm-hc-t b',e=>e.textContent);console.log('home r disabled',await p.$eval('#hmBtns [data-sw=r]',e=>e.disabled));
await hold('.hm-pick .hm-hero-card',-90,'home');const a=await t();await p.click('#hmBtns [data-sw=l]');await p.waitForTimeout(1500);const bb=await t();
console.log('home r disabled after',await p.$eval('#hmBtns [data-sw=r]',e=>e.disabled));await p.click('#hmBtns [data-sw=r]');await p.waitForTimeout(1500);console.log('home',a,'→',bb,'→',await t());
await p.goto(U+'/menu');await p.waitForTimeout(900);await hold('.eat-row:not([hidden]) .wk-card',-90,'week');
const w=()=>p.$eval('.eat-row:not([hidden]) .wk-card',e=>e.textContent.trim().slice(0,25));const w0=await w();await p.click('#wkBtns [data-sw=l]');await p.waitForTimeout(2000);const w1=await w();
await p.click('#wkBtns [data-sw=r]');await p.waitForTimeout(2000);console.log('week',[w0,w1,await w()]);
await p.click('#wkBtns [data-sw=l]');await p.waitForTimeout(2000);console.log('week again (after re-render)',await w());
await b.close();})();
