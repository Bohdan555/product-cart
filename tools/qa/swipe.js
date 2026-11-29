// Свайпи справжніми дотиками (CDP): анкета смаків (← → ↑, швидкі поспіль, короткий змах), головна (← інша, → та сама попередня),
// колода страв, тиждень, тап відкриває рецепт. Запуск: node tools/qa/swipe.js <папка для знімків> [URL]  (за замовч. localhost:8765)
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const S=process.argv[2];const U=process.argv[3]||'http://localhost:8765';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block'});const p=await c.newPage();
p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';try{localStorage.setItem('sw-nudge','1')}catch(e){}});
await p.goto(U+'/register');await p.fill('#email','tc'+Date.now()+'@x.ua');await p.fill('#password','password123');await p.check('input[name=agree]');await p.click('form[action="/register"] button[type=submit]');await p.waitForURL(u=>!u.pathname.startsWith('/register'));
const cdp=await c.newCDPSession(p);
async function touch(sel,dx,dy,steps,ms,wait){const r=await p.$eval(sel,e=>{const b=e.getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/2]});
 const pt=(x,y)=>[{x,y,id:1}];await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:pt(r[0],r[1])});
 for(let i=1;i<=steps;i++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:pt(r[0]+dx*i/steps,r[1]+dy*i/steps)});await p.waitForTimeout(ms);}
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await p.waitForTimeout(wait);}
// анкета: три швидкі свайпи поспіль без паузи + короткий змах
await p.goto(U+'/tastes');await p.waitForTimeout(700);
const n0=await p.$$eval('.ts-card:not(.gone)',e=>e.length);
await touch('.ts-card:not([hidden]):not(.gone)',-150,0,6,12,60);await touch('.ts-card:not([hidden]):not(.gone)',150,0,6,12,60);await touch('.ts-card:not([hidden]):not(.gone)',0,-150,6,12,60);
await touch('.ts-card:not([hidden]):not(.gone)',-55,0,3,10,500);  // короткий швидкий змах
console.log('tastes',n0,'→',await p.$$eval('.ts-card:not(.gone)',e=>e.length),'(чекаємо -4)');
await touch('.ts-card:not([hidden]):not(.gone)',-50,0,10,40,500);  // повільно й коротко — не рахується
console.log('slow short',await p.$$eval('.ts-card:not(.gone)',e=>e.length),'transform',await p.$eval('.ts-card:not(.gone)',e=>e.style.transform));
// головна
await p.goto(U+'/');await p.waitForTimeout(800);await p.evaluate(()=>window.__m=1);
const t=()=>p.$eval('.hm-hc-t b',e=>e.textContent);const a=await t();
await touch('.hm-pick .hm-hero-card',-160,0,6,14,80);await touch('.hm-pick .hm-hero-card',-160,0,6,14,80); // друга — поки вантажиться, ігнор
await p.waitForTimeout(500);await p.screenshot({path:S+'/tc-mid.png'});await p.waitForTimeout(1200);const bb=await t();
await touch('.hm-pick .hm-hero-card',160,0,6,14,1600);const cc=await t();
console.log('home',[a,'←',bb,'→',cc],'url',new URL(p.url()).pathname,'reload',await p.evaluate(()=>!window.__m),'cls',await p.$eval('.hm-hero-card',e=>e.className+'|'+e.style.transform));
await touch('.hm-pick .hm-hero-card',3,2,1,10,1200);console.log('tap →',new URL(p.url()).pathname);
// колода страв
await p.goto(U+'/today/dishes?have=rice,eggs&t=60&n=2&meal=dinner');await p.waitForTimeout(800);
const ds=[await p.$eval('.sw-card:not([hidden]):not(.gone)',e=>e.dataset.dish)];
await touch('.sw-card:not([hidden]):not(.gone)',-150,0,6,12,60);ds.push(await p.$eval('.sw-card:not([hidden]):not(.gone)',e=>e.dataset.dish));
await touch('.sw-card:not([hidden]):not(.gone)',-150,0,6,12,400);ds.push(await p.$eval('.sw-card:not([hidden]):not(.gone)',e=>e.dataset.dish));
console.log('dishes',ds.join(' → '));
await touch('.sw-card:not([hidden]):not(.gone)',2,1,1,10,1200);console.log('tap →',new URL(p.url()).pathname);
// тиждень
await p.goto(U+'/menu');await p.waitForTimeout(1000);
const w=()=>p.$eval('.eat-row:not([hidden]) .wk-card',e=>e.textContent.trim().slice(0,30));const w0=await w();
await touch('.eat-row:not([hidden]) .wk-card',-150,0,6,12,2000);const w1=await w();await touch('.eat-row:not([hidden]) .wk-card',150,0,6,12,2000);const w2=await w();
console.log('week',[w0,w1,w2]);
await touch('.eat-row:not([hidden]) .wk-card',0,200,8,16,300);console.log('vertical: cls',await p.$eval('.eat-row:not([hidden]) .wk-card',e=>e.className+'|'+e.style.transform));
await b.close();})();
