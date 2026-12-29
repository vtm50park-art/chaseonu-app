// 화면 시험. node house/tests/ui/ui.test.js [찍은 화면을 둘 곳]
// 가짜 서버(mock.py)를 스스로 켜고, 네 가지 폭에서 실제로 눌러 본 뒤 끈다.
const { chromium } = require('playwright'), { spawn } = require('child_process'), path = require('path'), fs = require('fs'), assert = require('assert');
const OUT = process.argv[2] || path.join(require('os').tmpdir(), 'house_shots'); fs.mkdirSync(OUT, { recursive: true });
const ALL = [[1440, 900], [900, 1100], [393, 852], [360, 800]], only = process.argv[3], sizes = only ? ALL.filter(s => String(s[0]) === only) : ALL;
let bad = 0; const free = () => new Promise(ok => { const s = require('net').createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ok(p)); }); });
const boot = async (...a) => { const p = await free(); return new Promise(ok => { const s = spawn('python3', [path.join(__dirname, 'mock.py'), String(p), ...a]); s.stdout.once('data', () => ok({ base: 'http://127.0.0.1:' + p, stop: () => s.kill() })); }); };

async function run(browser, w, h) {
  const m = await boot('--long'), touch = w < 820, tag = w + '_';
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, hasTouch: touch, isMobile: touch, deviceScaleFactor: touch ? 2 : 1, permissions: ['clipboard-read', 'clipboard-write'] });
  const p = await ctx.newPage(), errs = [], out = [];
  p.on('console', x => x.type() === 'error' && !/status of 401/.test(x.text()) && errs.push(x.text())); p.on('pageerror', e => errs.push(e.stack));
  p.on('request', r => { if (!r.url().startsWith(m.base) && !/^(data|blob):/.test(r.url())) out.push(r.url()); });
  let n = 0;
  const flat = async name => { const o = await p.evaluate(() => { const W = document.documentElement.clientWidth, b = []; if (document.documentElement.scrollWidth > W + 1) b.push('page'); document.querySelectorAll('#stage *:not(svg *),#side.x *,dialog[open] *,#gate *').forEach(e => { const r = e.getBoundingClientRect(); if (!r.width || !e.checkVisibility() || r.right <= W + 1) return; for (let q = e.parentElement; q; q = q.parentElement) { const s = getComputedStyle(q); if (/auto|scroll/.test(s.overflowX) && q.id !== 'scroll' && !q.matches('.page')) return; } b.push(e.tagName + '.' + e.className); }); return b.slice(0, 5); }); assert.deepEqual(o, [], `${w} ${name} 가로 넘침`); };
  const shot = async name => { await p.waitForTimeout(450); await flat(name); await p.screenshot({ path: path.join(OUT, `${tag}${String(++n).padStart(2, '0')}_${name}.png`) }); };
  const nav = async to => { if (touch) { await p.click('#sideShow'); await p.waitForTimeout(320); } await p.click(to); await p.waitForTimeout(350); };
  const send = async t => { await p.fill('#text', t); touch ? await p.tap('#go') : await p.press('#text', 'Enter'); };
  const idle = () => p.waitForSelector('#stop', { state: 'hidden', timeout: 60000 });
  const step = async (name, f) => { try { await f(); console.log(`  ✓ ${w} ${name}`); } catch (e) { bad++; console.log(`  ✗ ${w} ${name}\n    ${String(e.stack).split('\n').slice(0, 6).join('\n    ') + (e.actual ? '\n    ' + JSON.stringify(e.actual) : '')}`); await p.screenshot({ path: path.join(OUT, `${tag}FAIL_${name}.png`) }).catch(() => {}); } };
  p.setDefaultTimeout(9000);

  await step('비밀번호 정하기', async () => { await p.goto(m.base); await p.waitForSelector('#gate:not([hidden])'); assert.equal(await p.textContent('#pwLabel'), '새 비밀번호'); await shot('비밀번호'); await p.fill('#pw', 'abcd1234'); await p.click('#gateGo'); });
  await step('첫 만남 네 장면', async () => {
    await p.waitForSelector('.scene'); assert.equal(await p.textContent('#hello h1'), '처음 뵙겠습니다'); await p.waitForTimeout(900); await shot('첫만남1');
    await p.fill('.write', '여울'); assert.equal(await p.textContent('#hello h1'), '여울'); await p.press('.write', 'Enter');
    await p.waitForSelector('.field'); await p.fill('.write', '선장님'); assert.match(await p.textContent('.line'), /선장님/); await p.waitForTimeout(1300); await shot('첫만남2'); await p.click('.scene .solid');
    await p.click('[data-t="재치 있게"]'); await p.click('[data-k="꼼꼼한"]'); await p.waitForFunction(() => /선장님, 기다리고.*두 번 확인/.test(document.querySelector('.talk').textContent)); await shot('첫만남3'); await p.click('.scene .solid');
    await p.click('[data-p=p-theatre]'); assert.equal(await p.evaluate(() => document.documentElement.dataset.palette), 'theatre'); await p.waitForTimeout(700); await shot('첫만남4');
    await p.click('[data-p=p-lobby]'); await p.click('.scene .solid'); await p.waitForSelector('#meet', { state: 'hidden' });
    const h = await p.evaluate(() => fetch('/api/hello').then(r => r.json())); assert.deepEqual([h.done, h.name, h.call_me, h.tone, h.traits], [true, '여울', '선장님', '재치 있게', '꼼꼼한']);
  });
  await step('로그아웃과 로그인', async () => {
    await p.waitForTimeout(700); await shot('첫화면'); await nav('#setBtn'); await p.click('#logout'); await p.waitForSelector('#gate:not([hidden])'); assert.equal(await p.textContent('#pwLabel'), '비밀번호');
    await p.fill('#pw', 'wrong'); await p.click('#gateGo'); await p.waitForFunction(() => /다릅니다/.test(document.querySelector('#gateErr').textContent)); await shot('로그인'); await p.fill('#pw', 'abcd1234'); await p.press('#pw', 'Enter'); await p.waitForSelector('#app:not([hidden])'); assert.equal(await p.isVisible('.scene'), false);
  });
  await step('보내기 · 흐르는 답 · 도구 줄', async () => {
    await p.fill('#text', '조합'); await p.evaluate(() => document.querySelector('#text').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true }))); assert.equal(await p.locator('.msg.u').count(), 0, '조합 중 Enter');
    if (!touch) { await p.fill('#text', '첫 줄'); await p.press('#text', 'Shift+Enter'); await p.keyboard.type('둘째 줄'); assert.equal(await p.inputValue('#text'), '첫 줄\n둘째 줄'); }
    await send('새벽 항구를 두 장 그려 줘. 실패도 보여 줘'); await p.waitForSelector('.step.start'); await shot('답하는중'); await p.waitForSelector('.step.done'); await idle(); await p.waitForTimeout(400);
    assert.equal(await p.locator('.msg.u').count(), 1); assert.equal(await p.locator('.msg.a').count(), 1); assert.equal(await p.locator('.step').count(), 3); assert.equal(await p.locator('.md script').count(), 0); assert.equal(await p.locator('.md a[href^="javascript"]').count(), 0); assert.equal(await p.locator('.md table').count(), 1);
    await shot('답'); await p.locator('.step>button').first().click(); assert.match(await p.locator('.step>div').textContent(), /example\.com\/a/); await p.locator('.fold>button').click(); await shot('도구자세히');
    await p.click('[data-copy]'); assert.match(await p.evaluate(() => navigator.clipboard.readText()), /def redraw/);
  });
  await step('그림 크게 보기', async () => { await p.locator('.pic button').first().click(); await p.waitForSelector('#view[open]'); await shot('크게보기'); assert.match(await p.textContent('#viewName'), /1 \/ 2/); await p.click('#viewNext'); assert.match(await p.textContent('#viewName'), /2 \/ 2/); assert.match(await p.getAttribute('#viewSave', 'href'), /alley/); await p.keyboard.press('Escape'); await p.waitForSelector('#view', { state: 'hidden' }); });
  await step('크레딧 카드', async () => {
    await send('크레딧으로 영상 하나'); await p.waitForSelector('.credit .solid'); await shot('크레딧'); await p.reload(); await p.waitForSelector('.credit .solid'); await p.click('.credit .solid'); await idle(); await p.waitForSelector('video'); await p.waitForTimeout(500); assert.ok(await p.$eval('video', v => v.readyState > 0 || v.networkState > 0)); await shot('영상');
    await send('크레딧으로 하나 더'); await p.locator('.credit .ghost').click(); await idle();
  });
  await step('멈춤 · 다음 말씀 · 위를 볼 때 그대로', async () => {
    await send('길게 말해 줘'); await p.waitForFunction(() => /9번째/.test(document.querySelector('#thread').textContent)); await p.waitForTimeout(700);
    await p.evaluate(() => { const s = document.querySelector('#scroll'); s.scrollTop -= 260; }); await p.waitForTimeout(120); const a = await p.$eval('#scroll', s => s.scrollTop); await p.waitForTimeout(900); assert.ok(Math.abs(await p.$eval('#scroll', s => s.scrollTop) - a) < 3, '끌어내림'); assert.ok(await p.isVisible('#toEnd'));
    await send('짧게 답해 줘'); assert.ok(await p.isVisible('#next')); await shot('다음말씀'); await p.click('#toEnd'); await p.click('#stop'); await idle(); assert.equal(await p.inputValue('#text'), '짧게 답해 줘'); await send('짧게 답해 줘'); await idle(); await p.waitForFunction(() => /짧게 답합니다/.test(document.querySelector('#thread').textContent));
  });
  await step('끊겨도 다시 이어짐', async () => {
    await send('새벽 항구 다시'); await p.waitForSelector('.step.start'); await p.evaluate(() => fetch('/mock/cut', { method: 'POST', headers: { 'X-House': '1' } })); await idle(); await p.waitForTimeout(500);
    const txt = await p.locator('.msg.a').last().innerText(); assert.equal((txt.match(/두 장의 차이/g) || []).length, 1); const one = await p.evaluate(async () => { const id = location.hash.split('/').pop(), c = await (await fetch('/api/convs/' + id)).json(); return c.messages.length; });
    const before = await p.locator('.msg.u').count(); await p.reload(); await p.waitForSelector('.msg.u'); await p.waitForTimeout(500); assert.equal(await p.locator('.msg.u').count(), before); assert.ok(one >= before);
  });
  await step('파일 붙이기', async () => {
    await p.setInputFiles('#file', [{ name: '한글 이름.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64') }, { name: '메모.txt', mimeType: 'text/plain', buffer: Buffer.from('가나') }]); await p.waitForSelector('.chip'); await shot('붙인파일'); await send('짧게 봐 줘'); await idle(); assert.equal(await p.locator('.msg.u').last().locator('.pic').count(), 1); assert.match(await p.locator('.msg.u').last().innerText(), /메모\.txt/);
  });
  await step('이름 바꾸기 · 지우기 · 되돌리기 · 찾기', async () => {
    if (touch) { await p.click('#sideShow'); await p.waitForTimeout(350); } await shot('목록');
    await p.locator('.room.on .ib').click(); await p.click('.menu button:has-text("이름 바꾸기")'); await p.fill('.room input', '항구 두 장'); await p.press('.room input', 'Enter'); await p.waitForSelector('.room a:has-text("항구 두 장")');
    await p.fill('#find', '긴'); assert.equal(await p.locator('.room').count(), 1); await p.fill('#find', '없는말'); assert.equal(await p.textContent('#rooms'), '그런 건 안 보입니다'); await p.fill('#find', '');
    await p.locator('.room.on .ib').click(); await p.click('.menu button:has-text("지우기")'); await p.waitForSelector('.back'); assert.equal(await p.locator('.room').count(), 1); await shot('되돌리기'); await p.click('.back button'); await p.waitForFunction(() => document.querySelectorAll('.room').length === 2 && document.querySelector('.msg.u'));
    if (touch && !(await p.locator('#app.drawer').count())) { await p.click('#sideShow'); await p.waitForTimeout(350); }
    await p.locator('.room:has-text("항구") .ib').click(); await p.click('.menu button:has-text("지우기")'); await p.waitForTimeout(5400); assert.equal(await p.evaluate(() => fetch('/api/convs').then(r => r.json()).then(l => l.length)), 1); if (touch && await p.locator('#app.drawer').count()) { await p.mouse.click(w - 10, 400); await p.waitForTimeout(350); }
  });
  await step('긴 대화 500개', async () => {
    if (touch) { await p.click('#sideShow'); await p.waitForTimeout(350); } const t = Date.now(); await p.click('.room a:has-text("긴 대화")'); await p.waitForFunction(() => /500번째/.test(document.querySelector('#thread').textContent)); const took = Date.now() - t; assert.ok(took < 1800, took + 'ms'); assert.ok(await p.locator('.msg').count() <= 60);
    assert.ok(await p.$eval('#scroll', s => s.scrollHeight - s.scrollTop - s.clientHeight) < 5); for (let i = 0; i < 12; i++) { await p.evaluate(() => { document.querySelector('#scroll').scrollTop = 0; }); await p.waitForTimeout(60); } assert.match(await p.locator('.msg').first().innerText(), /^1번째/); await send('짧게'); await idle(); assert.ok(await p.$eval('#scroll', s => s.scrollHeight - s.scrollTop - s.clientHeight) < 5); console.log(`    열기 ${took}ms`);
  });
  await step('창고: 찾기 · 자세히 · 받기 · 멈춤 · 이어받기', async () => {
    await nav('[data-go=store]'); await p.waitForSelector('.tile:not(.ghosted)'); await p.waitForTimeout(600); await shot('창고'); await p.click('[data-kind=lora]'); await p.waitForFunction(() => { const t = [...document.querySelectorAll('.tile .tag')]; return t.length && t.every(x => x.textContent === 'LoRA'); });
    await p.selectOption('[data-k=sort]', 'new'); await p.fill('.hunt input', '없는이름'); await p.click('.hunt .solid'); await p.waitForFunction(() => document.querySelector('.wall-end').textContent === '그런 건 안 보입니다'); await p.fill('.hunt input', ''); await p.click('[data-kind=image]'); await p.waitForSelector('.tile:not(.ghosted)'); await p.waitForTimeout(700);
    const c0 = await p.locator('.tile').count(); await p.evaluate(() => { const s = document.querySelector('#store'); s.scrollTop = s.scrollHeight; }); await p.waitForFunction(c => document.querySelectorAll('.tile').length > c, c0); await p.evaluate(() => { document.querySelector('#store').scrollTop = 0; });
    await p.locator('.tile .face-btn').nth(1).click(); await p.waitForSelector('.files button'); await shot('자세히'); assert.deepEqual(await p.locator('.fit').allTextContents(), ['좋음', '빠듯', '큼']); await p.locator('.files button').nth(1).click(); assert.equal(await p.locator('.files button').nth(1).getAttribute('aria-checked'), 'true'); await p.click('[data-a=use]'); await p.waitForSelector('#item', { state: 'hidden' });
    await p.waitForSelector('.jobline'); await p.locator('.tile .take').nth(2).click(); await p.waitForSelector('.more-jobs'); await p.click('.more-jobs'); await p.waitForTimeout(700); assert.equal(await p.locator('.jobline').count(), 2); await shot('받는중');
    await p.locator('.jobline [aria-label=멈춤]').last().click(); await p.waitForSelector('.jobline [aria-label=이어받기]'); await p.locator('.jobline [aria-label=이어받기]').click(); await p.click('.more-jobs');
    await nav('#newBtn'); assert.ok(await p.isVisible('.jobline')); const j = await p.locator('#jobs').boundingBox(), d = await p.locator('#dock').boundingBox(); assert.ok(j.y + j.height <= d.y); await shot('대화에서받는중'); await p.waitForSelector('#jobs', { state: 'hidden', timeout: 40000 });
    await nav('[data-go=store]'); await p.fill('.hunt input', 'https://civitai.com/models/70005/harbor'); await p.waitForSelector('#item[open] .files'); await p.keyboard.press('Escape'); await p.fill('.hunt input', '');
  });
  await step('내 모델: 끼우기 · 끌어 놓기 · 세기 · 한 벌 · 치우기', async () => {
    await nav('[data-go=shelf]'); await p.waitForSelector('.bay'); await p.waitForTimeout(600); await shot('내모델'); const name = await p.locator('.rack .tile:has(.tag.on:text-is("그림 · 실사")) .foot b').textContent();
    await p.locator('.mine:has-text("Copper Light") .face-btn').click(); await shot('끼우기'); await p.click('.menu button:has-text("그림 · 인물")'); await p.waitForFunction(() => /Copper Light/.test(document.querySelector('[data-slot=image_person]').textContent));
    if (!touch) { await p.locator('.mine:has-text("Night Tram") .face-btn').scrollIntoViewIfNeeded(); await p.evaluate(() => { const a = [...document.querySelectorAll('.mine')].find(x => /Night Tram/.test(x.textContent)), b = document.querySelector('[data-slot=image_art]'), t = new DataTransfer(); a.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: t })); b.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: t })); b.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: t })); a.dispatchEvent(new DragEvent('dragend', { bubbles: true, dataTransfer: t })); }); await p.waitForFunction(() => /Night Tram/.test(document.querySelector('[data-slot=image_art]').textContent)); }
    await p.locator('.lora input').first().scrollIntoViewIfNeeded(); await p.locator('.lora input').first().fill('1.2'); assert.equal(await p.locator('.lora output').first().textContent(), '1.20'); await shot('LoRA');
    await p.locator('.lora .ib').first().click(); await p.waitForSelector('.back button'); await p.click('.back button'); await p.waitForFunction(() => document.querySelectorAll('.lora input').length === 2);
    await p.fill('.set.new input', '새 한 벌'); await p.press('.set.new input', 'Enter'); await p.waitForSelector('.set:has-text("새 한 벌")'); await p.click('.set:has-text("수묵")'); await p.waitForSelector('.set.on:has-text("수묵")'); assert.ok(name);
    const c = await p.locator('.mine').count(); await p.locator('.mine:has-text("고운 VAE") .face-btn').click(); await p.click('.menu button:has-text("치우기")'); await p.waitForFunction(k => document.querySelectorAll('.mine').length === k - 1, c); await p.locator('.back button').last().click(); await p.waitForFunction(k => document.querySelectorAll('.mine').length === k, c);
  });
  await step('가르치기', async () => {
    await nav('[data-go=teach]'); await p.waitForSelector('.lesson'); await shot('가르치기'); await p.fill('.tell textarea', '새 약속 하나'); await p.click('.tell .solid'); await p.waitForSelector('.lesson:has-text("새 약속 하나")'); await p.locator('.lesson:has-text("새 약속") [aria-label=고치기]').click(); await p.fill('.lesson textarea', '고친 약속'); await p.press('.lesson textarea', 'Enter'); await p.waitForSelector('.lesson p:text-is("고친 약속")');
    await p.setInputFiles('.tell input[type=file]', { name: '자료.txt', mimeType: 'text/plain', buffer: Buffer.from('자료') }); await p.waitForSelector('.lesson:has-text("자료.txt"):not(.busy)'); await p.click('[data-tab=self]'); assert.equal(await p.locator('.lesson').count(), 2); await p.click('[data-tab=""]'); await p.locator('.lesson:has-text("고친 약속") [aria-label=지우기]').click(); await p.waitForSelector('.lesson:has-text("고친 약속")', { state: 'detached' }); await p.locator('.back button').last().click(); await p.waitForSelector('.lesson:has-text("고친 약속")');
  });
  await step('인테리어: 여섯 벌 · 막대 · 되돌리기 · 저장 · 말로 바꾸기', async () => {
    await nav('[data-go=look]'); await p.waitForSelector('.suit'); await shot('인테리어');
    for (const k of ['drive', 'gallery', 'garden', 'theatre', 'drafting']) { await p.click(`[data-id=p-${k}]`); await p.waitForFunction(x => document.documentElement.dataset.palette === x, k); await p.waitForTimeout(650); await shot('꾸밈_' + k); }
    await p.click('[data-a=back]'); assert.equal(await p.evaluate(() => document.documentElement.dataset.palette), 'theatre'); await p.click('[data-id=p-lobby]'); await p.locator('[data-r=scale]').fill('1.2'); assert.equal(await p.evaluate(() => getComputedStyle(document.documentElement).fontSize), '19.2px'); await p.click('[data-a=back]'); await p.click('[data-acc="#4f9fd8"]'); await p.fill('.save input', '푸른 로비'); await p.click('.save button'); await p.waitForSelector('[data-s=mine] .suit'); await p.click('[data-id=p-garden]'); await p.click('[data-s=mine] .suit'); await p.waitForFunction(() => houseLook.get().accent === '#4f9fd8'); await p.waitForTimeout(500);
    assert.equal(await p.evaluate(() => fetch('/api/look').then(r => r.json()).then(l => l.accent)), '#4f9fd8'); await p.click('[data-id=p-lobby]'); await p.waitForTimeout(900); await p.click('[data-a=x]'); await p.waitForTimeout(200); await send('방을 밤길로 꾸며 줘'); await p.waitForFunction(() => document.documentElement.dataset.palette === 'drive'); await idle();
    await p.goto(m.base + '/?plain'); await p.waitForSelector('#app:not([hidden])'); assert.equal(await p.evaluate(() => document.documentElement.dataset.palette), 'lobby'); await p.goto(m.base); await p.waitForSelector('#app:not([hidden])');
  });
  await step('어떤 배경에도 글자 대비 4.5', async () => {
    const res = []; await p.waitForTimeout(500);
    for (const theme of ['lobby', 'day', 'drive', 'gallery', 'garden', 'theatre', 'drafting']) for (const bg of [['scene', ''], ['image', '/media/white.svg'], ['image', '/media/black.svg'], ['image', '/media/noise.svg'], ['video', '/media/clip.webm']]) {
      await p.evaluate(([t, b]) => houseLook.set({ ...houseLook.get(), theme: t, accent: '', bg: { kind: b[0], url: b[1], dim: 0, blur: 0 } }), [theme, bg]); await p.waitForTimeout(650);
      // 글을 감춘 채 글 자리의 실제 바탕을 찍어 가장 나쁜 점과 견준다.
      const r = await p.locator('#helloText').boundingBox(); await p.addStyleTag({ content: '#helloText>*{visibility:hidden}' }).then(async s => { const px = await p.screenshot({ clip: r }); await s.evaluate(e => e.remove()); res.push([theme, bg[1] || bg[0], await p.evaluate(async ([d]) => { const i = new Image(); i.src = 'data:image/png;base64,' + d; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; const g = c.getContext('2d'); g.drawImage(i, 0, 0); const q = g.getImageData(0, 0, c.width, c.height).data, cs = getComputedStyle(document.documentElement), ink = cs.getPropertyValue('--ink').trim(); let lo = 99; for (let k = 0; k < q.length; k += 4 * 37) lo = Math.min(lo, houseLook.ratio(ink, '#' + [q[k], q[k + 1], q[k + 2]].map(v => v.toString(16).padStart(2, '0')).join(''))); return lo; }, [px.toString('base64')])]); });
    }
    const low = res.filter(x => x[2] < 4.5); console.log(`    첫 화면 가장 낮은 대비 ${Math.min(...res.map(x => x[2])).toFixed(2)}`); assert.deepEqual(low, []);
    // 대화 글(흐린 글·강조 글)도 같은 방법으로
    const res2 = []; await p.evaluate(() => { location.hash = '#/store'; }); await p.waitForTimeout(500);
    for (const theme of ['lobby', 'day', 'gallery', 'garden', 'drafting']) for (const u of ['/media/white.svg', '/media/black.svg', '/media/noise.svg']) {
      await p.evaluate(([t, b]) => houseLook.set({ ...houseLook.get(), theme: t, bg: { kind: 'image', url: b, dim: 0, blur: 0 } }), [theme, u]); await p.waitForTimeout(600); const s = await p.addStyleTag({ content: '#store .inner{visibility:hidden}' }); const b = await p.locator('#store').boundingBox(), px = await p.screenshot({ clip: b }); await s.evaluate(e => e.remove());
      res2.push([theme, u, await p.evaluate(async d => { const i = new Image(); i.src = 'data:image/png;base64,' + d; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; const g = c.getContext('2d'); g.drawImage(i, 0, 0); const q = g.getImageData(0, 0, c.width, c.height).data, cs = getComputedStyle(document.documentElement); let lo = 99; for (let k = 0; k < q.length; k += 4 * 97) { const h = '#' + [q[k], q[k + 1], q[k + 2]].map(v => v.toString(16).padStart(2, '0')).join(''); for (const n of ['--ink', '--dim', '--gold-t']) lo = Math.min(lo, houseLook.ratio(cs.getPropertyValue(n).trim(), h)); } return lo; }, px.toString('base64'))]);
    }
    console.log(`    글 화면 가장 낮은 대비 ${Math.min(...res2.map(x => x[2])).toFixed(2)}`); assert.deepEqual(res2.filter(x => x[2] < 4.5), []);
    await p.evaluate(() => { houseLook.set({ ...houseLook.get(), theme: 'gallery', bg: { kind: 'scene', url: '' } }); location.hash = '#/'; });
  });
  await step('설정', async () => {
    await p.evaluate(() => houseLook.set({ ...houseLook.data.default, name: '여울' })); await nav('#setBtn'); await p.waitForSelector('.brains button'); await p.waitForTimeout(300); await shot('설정'); await p.click('.brains button:has-text("날쌘")'); await p.waitForFunction(() => /날쌘/.test(document.querySelector('#brainBtn').textContent)); await p.fill('#persona', '천천히 말한다.'); await p.locator('.tools-list input').first().click(); await p.fill('.keys input >> nth=0', 'abc'); await p.press('.keys input >> nth=0', 'Enter'); await p.waitForTimeout(400);
    await p.click('#setTheme [data-v=day]'); assert.equal(await p.evaluate(() => document.documentElement.dataset.theme), 'light'); await shot('설정밝게'); await p.click('#setClose'); const s = await p.evaluate(() => fetch('/api/settings').then(r => r.json())); assert.equal(s.persona, '천천히 말한다.'); assert.equal(s.tools[0].on, false); assert.equal(s.brain, '날쌘두뇌 8B'); await shot('밝은첫화면');
  });
  if (!touch) await step('자판만으로', async () => { await p.keyboard.press('Control+k'); assert.equal(await p.evaluate(() => document.activeElement.id), 'find'); await p.locator('#newBtn').focus(); await p.keyboard.press('Enter'); assert.equal(await p.evaluate(() => document.activeElement.id), 'text'); });
  await step('콘솔 오류 0 · 바깥 주소 0', async () => { assert.deepEqual(errs, []); assert.deepEqual(out, []); });
  await ctx.close(); m.stop();
}
(async () => { const b = await chromium.launch(); for (const [w, h] of sizes) { console.log(w + '×' + h); await run(b, w, h); } await b.close(); console.log(bad ? `남은 것 ${bad}` : '모두 됨'); process.exit(bad ? 1 : 0); })();
