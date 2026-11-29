// Рецепт: нижня панель «Готувати покроково» + «в кошик» (без накладання), світла й темна тема.
// Запуск: node tools/qa/recipe.js <папка для знімків> [URL]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const S=process.argv[2];const U=process.argv[3]||'http://localhost:8765';
for (const sch of ['light','dark']){const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block',colorScheme:sch});const p=await c.newPage();
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';});
await p.goto(U+'/today/dish/crepes-cottage?have=milk,eggs&t=60&n=3&meal=breakfast');await p.waitForTimeout(800);
await p.evaluate(()=>window.scrollTo(0,500));await p.waitForTimeout(300);await p.screenshot({path:S+'/rc-'+sch+'.png'});
console.log(sch, await p.$eval('.rc-act',e=>{const r=e.getBoundingClientRect();return Math.round(r.top)+'-'+Math.round(r.bottom)}));await c.close();}
await b.close();})();
