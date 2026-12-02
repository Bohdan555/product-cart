// «Замовити в «Сільпо»» (варіант А): кошик «Сільпо» не порожній — шторка «прибрати чи додати» з назвами старих товарів,
// до вибору нічого не надсилаємо; «Прибрати» → mode=replace; порожній кошик — без шторки, одразу mode=add.
// «Сільпо» підставлене (локально його немає): відповідь /silpo/cart/peek і відправку форми перехоплює браузер. Лише локально.
const qa = require('./lib.js').make('silpo_go');
const OUT = process.argv[3];
const MARK = require('child_process').execFileSync('.venv/bin/python', ['-c',
  'from jinja2 import Environment, FileSystemLoader\nfrom productcart.web.icons import ic\nprint(Environment(loader=FileSystemLoader("productcart/web/templates")).get_template("_silpo_go.html").render(ic=ic))'], {encoding: 'utf8'});
const ok = qa.check;
(async () => {
  for (const [sch, n] of [['light', 5], ['dark', 5], ['light', 0]]) {
    const p = await qa.phone('iPhone 13', sch); const c = p.context(); let posted = null;
    await p.route('**/silpo/cart/peek', r => r.fulfill({json: {n, sample: ['Молоко 2,5%', 'Банани', 'Кава мелена']}}));
    await p.route('**/fake-order', r => { posted = r.request().postData(); r.fulfill({body: '<html><body>ok</body></html>', contentType: 'text/html'}); });
        await p.goto(qa.U + '/buy'); await p.waitForTimeout(1200);
    await p.addStyleTag({content: '.consent-bar{display:none!important}'});
    await p.evaluate((mark) => {
      const go = document.querySelector('.ct-go'); go.innerHTML = '<form method="post" action="/fake-order" class="scart" id="scartMenu"><input type="hidden" name="csrf" value="t"><button class="btn" type="submit">Замовити в «Сільпо»</button></form>';
      const d = document.createElement('div'); d.innerHTML = mark; go.appendChild(d);
      d.querySelectorAll('script').forEach(s => { const x = document.createElement('script'); x.textContent = s.textContent; document.body.appendChild(x); });
    }, MARK);
    await p.click('#scartMenu button'); await p.waitForTimeout(900);
    if (n) {
      ok(sch + ': кошик «Сільпо» не порожній — шторка відкрилась', await p.$eval('#shOrder', e => !e.hidden));
      ok(sch + ': заголовок — скільки товарів', (await p.textContent('#shOrderT')) === 'У «Сільпо» вже є 5 товарів', await p.textContent('#shOrderT'));
      ok(sch + ': назви старих товарів і «та ще 2»', (await p.$$eval('#shOrderChips span', l => l.map(x => x.textContent))).join('|') === 'Молоко 2,5%|Банани|Кава мелена|та ще 2');
      ok(sch + ': нічого не надіслано до вибору', posted === null);
      const bs = await p.$$eval('#shOrder [data-mode]', l => l.map(x => x.getBoundingClientRect().height));
      ok(sch + ': кнопки ≥ 44 px', bs.every(h => h >= 44), JSON.stringify(bs));
      if (OUT) await p.screenshot({path: `${OUT}/silpo-go-${sch}.png`});
      await p.click('#shOrder [data-mode=replace]'); await p.waitForTimeout(900);
      ok(sch + ': «Прибрати й покласти» → форма з mode=replace', /mode=replace/.test(posted || ''), posted);
    } else {
      ok('порожній кошик — без шторки, одразу кладемо (mode=add)', /mode=add/.test(posted || ''), posted);
    }
    await c.close();
  }
  await qa.done();
})();
