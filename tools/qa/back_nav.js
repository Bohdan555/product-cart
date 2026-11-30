// «Пішов і повернувся»: після дії на картці (😋 / свайп / «Не хочу») відкрити іншу сторінку й натиснути «←» у шапці —
// картка має бути на місці й видима (Turbo повертає збережений знімок сторінки). Запуск: node tools/qa/back_nav.js [URL]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const U=process.argv[2]||'http://localhost:8765';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block'});const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';});
await p.goto(U+'/register');await p.fill('#email','bn'+Date.now()+'@x.ua');await p.fill('#password','password123');await p.check('input[name=agree]');await p.click('form[action="/register"] button[type=submit]');await p.waitForURL(u=>!u.pathname.startsWith('/register'));
await p.goto(U+'/tastes');await p.waitForTimeout(600);for(let k=0;k<4;k++){await p.click('#tsBtns [data-sw=r]');await p.waitForTimeout(300);}
const vis=sel=>p.evaluate(sel=>{const e=document.querySelector(sel);if(!e)return 'немає';const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
  return (r.width>50&&r.right>0&&r.left<innerWidth&&+cs.opacity>.5)?'видно':'НЕ ВИДНО ('+e.className+')'},sel);
const back=async()=>{await p.click('a.hback, a.td-back');await p.waitForTimeout(1200);};
const go=async(u)=>{await p.evaluate(u=>Turbo.visit(u),u);await p.waitForTimeout(1200);};
let bad=0;const check=async(name,sel)=>{const v=await vis(sel);console.log(name.padEnd(40),v);if(v!=='видно')bad++;};
// головна (дизайн «КОШИК»): вибір у перемикачах пам'ятається після «Готувати» → «←»
await go('/');await check('головна — на старті','#hxGo');
await p.click('.hx-seg [data-v=week]');await p.click('.hx-seg [data-v=new]');await p.waitForTimeout(200);
await p.click('#hxGo');await p.waitForTimeout(1500);await back();await check('головна — тиждень+новеньке, меню, ←','#hxGo');
{const w=await p.$eval('.hx-seg [data-v=week]',e=>e.getAttribute('aria-checked'));console.log('головна — вибір пам’ятається'.padEnd(40),w==='true'?'видно':'ЗАБУЛА');if(w!=='true')bad++;}
// рецепти: закладка → рецепт → назад — закладка на місці
await go('/recipes');await check('рецепти — на старті','.rx-row .rx-c');
const rid=await p.$eval('.rx-row .rx-bm',e=>e.dataset.id);await p.click('.rx-row .rx-bm');await p.waitForTimeout(700);
await p.click('.rx-row .rx-ph');await p.waitForTimeout(1500);await back();await check('рецепти — закладка, рецепт, ←','.rx-row .rx-c');
{const on=await p.$eval('.rx-bm[data-id="'+rid+'"]',e=>e.classList.contains('on'));console.log('рецепти — закладка збереглась'.padEnd(40),on?'видно':'ЗНИКЛА');if(!on)bad++;}
// колода: 😋 → рецепт → назад
await go('/today/dishes?have=rice,eggs&t=60&n=2&meal=dinner');await check('колода — на старті','.sw-card:not([hidden]):not(.gone)');
await p.click('#dkBtns [data-sw=r]');await p.waitForTimeout(1500);await back();await check('колода — 😋, рецепт, ←','.sw-card:not([hidden]):not(.gone)');
// тиждень: «Не хочу» → рецепт-діалог закрити → кошик → назад
await go('/menu');await p.click('#wkBtns [data-sw=l]');await p.waitForTimeout(2000);await go('/buy');await back();await check('тиждень — «Не хочу», кошик, ←','.eat-row:not([hidden]) .wk-card');
await p.click('#wkBtns [data-sw=r]');await p.waitForTimeout(400);await go('/');await p.evaluate(()=>history.back());await p.waitForTimeout(1200);await check('тиждень — 😋, головна, системне «назад»','.eat-row:not([hidden]) .wk-card');
console.log(bad?`ПРОБЛЕМ: ${bad}`:'усе гаразд');await b.close();process.exit(bad?1:0);})();
