// Покроковий режим рецепта: «До рецепта» на першому екрані закриває режим; озвучення — що саме читаємо (одиниці словами).
// Запуск: node tools/qa/cookmode.js [URL]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const U=process.argv[2]||'http://localhost:8765';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block'});const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';localStorage.setItem('cm-speak','1');window.__said=[];
  const S=window.speechSynthesis;S.speak=u=>window.__said.push(u.text+' ['+u.rate+']');});
await p.goto(U+'/today/dish/cottage-casserole?have=eggs&t=60&n=2&meal=breakfast');await p.waitForTimeout(700);
if(!await p.$('#cmOpen')){await p.goto(U+'/today/dish/crepes-cottage?have=milk,eggs&t=60&n=3&meal=breakfast');await p.waitForTimeout(700);}
await p.click('#cmOpen');await p.waitForTimeout(300);
console.log('кнопка зліва:',await p.$eval('#cmPrev',e=>e.textContent),'| сказали:',await p.evaluate(()=>window.__said));
await p.click('#cmNext');await p.waitForTimeout(200);console.log('крок 1 — кнопка:',await p.$eval('#cmPrev',e=>e.textContent),'| сказали:',await p.evaluate(()=>window.__said.slice(-2)));
await p.click('#cmPrev');await p.waitForTimeout(200);await p.click('#cmPrev');await p.waitForTimeout(300);
console.log('після «До рецепта» режим відкритий?',await p.$eval('#cm',e=>e.open));
await b.close();})();
