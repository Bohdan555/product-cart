// Голосові команди в покроковому режимі (імітація розпізнавання мови): «далі», «назад», «стоп», нерозпізнане;
// мікрофон на паузі, поки асистент говорить, і знову слухає після. Запуск: node tools/qa/voice_cmds.js [URL]
const {chromium,devices}=require('playwright');(async()=>{const b=await chromium.launch();const U=process.argv[2]||'http://localhost:8765';
const c=await b.newContext({...devices['iPhone 13'],serviceWorkers:'block'});const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));
await p.addInitScript(()=>{document.cookie='pc_an=0; path=/';localStorage.setItem('cm-speak','1');
  window.__recs=[];window.__live=()=>window.__recs.filter(r=>r.on);
  class FakeSR{constructor(){this.on=false;window.__recs.push(this);} start(){this.on=true;} abort(){if(!this.on)return;this.on=false;setTimeout(()=>this.onend&&this.onend(),0);} stop(){this.abort();}
    say(t){const res=[{transcript:t}];res.isFinal=true;this.onresult&&this.onresult({resultIndex:0,results:[res]});}}
  window.webkitSpeechRecognition=FakeSR;window.SpeechRecognition=FakeSR;
  // озвучка «говорить» 600 мс
  const S=window.speechSynthesis;S.speak=u=>setTimeout(()=>u.onend&&u.onend(),600);S.cancel=()=>{};
  HTMLMediaElement.prototype.play=function(){const a=this;setTimeout(()=>a.onerror&&a.onerror(),50);return Promise.resolve();};});
await p.goto(U+'/today/dish/crepes-cottage?have=milk,eggs&t=60&n=3&meal=breakfast');await p.waitForTimeout(700);
await p.click('#cmOpen');await p.waitForTimeout(200);await p.click('#cmMic');
const st=()=>p.evaluate(()=>({n:document.getElementById('cmN').textContent,hint:document.getElementById('cmHint').textContent,live:window.__live().length}));
const sayCmd=t=>p.evaluate(t=>{const r=window.__live()[0];if(!r)return 'мікрофон не слухає';r.say(t);return 'ok';},t);
let bad=0;const expect=(name,ok,info)=>{console.log((ok?'✓ ':'✗ ')+name,info||'');if(!ok)bad++;};
await p.waitForTimeout(1200);let s=await st();expect('після озвучки першого екрана мікрофон слухає',s.live===1,JSON.stringify(s));
await sayCmd('Далі');await p.waitForTimeout(100);s=await st();expect('«Далі» → крок 1',/Крок 1/.test(s.n),s.n+' | '+s.hint);
expect('поки асистент говорить — мікрофон на паузі',s.live===0,'live='+s.live);
await p.waitForTimeout(1300);s=await st();expect('після озвучки — знову слухає',s.live===1,'live='+s.live);
await sayCmd('далі будь ласка');await p.waitForTimeout(1400);await sayCmd('назад');await p.waitForTimeout(150);s=await st();expect('«назад» → крок 1',/Крок 1/.test(s.n),s.n);
await p.waitForTimeout(1300);await sayCmd('купи хліба');await p.waitForTimeout(100);s=await st();expect('нерозпізнане → підказка',/Не розібрала/.test(s.hint),s.hint);
await sayCmd('стоп');await p.waitForTimeout(500);s=await st();expect('«стоп» → тиша, і знову слухає',s.live===1,s.hint+' live='+s.live);
console.log(bad?`ПРОБЛЕМ: ${bad}`:'усе гаразд');await b.close();process.exit(bad?1:0);})();
