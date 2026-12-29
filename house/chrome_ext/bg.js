// 차선우 크롬 손 — 차선우 전용 크롬(이 확장을 넣은 프로필 하나)에서, 차선우가 연 탭만 이 컴퓨터 안의 앱(127.0.0.1)과 잇는다.
// - 다른 탭은 읽지도 만지지도 않는다: 모든 일은 mine 에 적힌 탭에서만 한다.
// - 연 주소·화면 글을 저장하거나 기록에 찍지 않는다(console 도 쓰지 않는다). 저장하는 것은 이 크롬의 번호 하나와 연 탭 번호뿐.
// - 짝 열쇠는 앱이 이 폴더에 써 둔 pair.json. 앱과 확장이 서로 열쇠를 가졌는지 확인한 뒤에만 일을 받는다(열쇠는 보내지 않는다).
"use strict";
const mine = new Map();      // 탭 번호 → {t: 크롬이 부르는 번호, o: 연 탭의 번호}
const loose = new Map();     // 크롬 위쪽 줄의 「취소」 를 누르셔서 손을 뗀 탭 — 다음에 일을 시키시면 그 탭에서 잇는다
const wants = [];            // 우리 탭에서 시작된 내려받기 {guid, url, id}
let door = 0, ws = null, ok = false, trying = false, seq = Promise.resolve(), ready = null;

const hex = (b) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
const rnd = () => hex(crypto.getRandomValues(new Uint8Array(16)));
async function mac(key, text) {
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(text)));
}
const send = (o) => { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); };
const tell = (o) => { if (ok) send(o); };
const say = (e) => String((e && e.message) || e || "").slice(0, 300);
const keep = () => chrome.storage.session.set({ mine: [...mine] });
const badge = (on) => { chrome.action.setBadgeText({ text: on ? "" : "!" }); chrome.action.setTitle({ title: on ? "차선우와 이어져 있습니다" : "차선우와 연결이 끊겼습니다" }); };

// 앱과 이을 때: 앞서 연 탭 가운데 아직 있는 것만 다시 잡는다(잠들었다 깨어난 뒤에도)
function wake() {
  return ready || (ready = (async () => {
    const { mine: old } = await chrome.storage.session.get("mine");
    await resting;      // 앞서 떼던 손이 다 떨어진 뒤에 다시 잡는다(떼는 중에 잡으면 잡은 손까지 떨어진다)
    for (const [tab, v] of mine.size ? [...mine] : old || [])
      for (let i = 0; ; i++) {
        try { await chrome.tabs.get(tab); } catch (e) { mine.delete(tab); break; }      // 정말 닫힌 탭만 뺀다
        try { await hold(tab, v.o); break; } catch (e) { if (i > 5) { mine.delete(tab); break; } await new Promise((r) => setTimeout(r, 200)); }
      }
    keep();
  })());
}
// 앱이 꺼졌을 때: 탭은 그대로 두고 손만 뗀다 — 세워 둔 요청이 풀려 화면이 멈추지 않는다
let resting = Promise.resolve();
function rest() { ready = null; resting = Promise.all([...mine.keys()].map((tab) => chrome.debugger.detach({ tabId: tab }).catch(() => {}))); }
async function hold(tab, opener) {
  try { await chrome.debugger.attach({ tabId: tab }, "1.3"); } catch (e) { if (!/already attached/i.test(say(e))) throw e; }      // 다른 것이 잡고 있으면 바로 아래 줄에서 막힌다
  const { targetInfo } = await chrome.debugger.sendCommand({ tabId: tab }, "Target.getTargetInfo");
  const v = { t: targetInfo.targetId, o: opener || 0 };
  mine.set(tab, v);
  return { tab, t: v.t, o: v.o, url: targetInfo.url, title: targetInfo.title };
}

// 앱이 크롬을 켜며 띄운 깨우기 탭(127.0.0.1/hello)
const hello = async (port) => (await chrome.tabs.query({ url: "http://127.0.0.1/hello*" })).filter((t) => (t.url || "").startsWith(`http://127.0.0.1:${port}/hello`));
// 이어지면 깨우기 탭만 닫고 보고 계시던 탭으로. 그 창의 하나뿐인 탭이면 창이 닫히므로 그대로 둔다
async function tidy(port) {
  for (const t of await hello(port))
    if ((await chrome.tabs.query({ windowId: t.windowId })).length > 1) { await back(t.id, 0).catch(() => {}); chrome.tabs.remove(t.id).catch(() => {}); }
}

const DO = {
  // 새 탭은 뒤에서 연다 — 보고 계신 탭이 바뀌지 않는다
  async new() {
    let w = null;
    try { w = await chrome.windows.getLastFocused({ windowTypes: ["normal"] }); } catch (e) { /* 창이 없음 */ }
    let tab;
    if (w && !w.incognito) tab = (await chrome.tabs.create({ windowId: w.id, url: "about:blank", active: false })).id;
    else tab = (await chrome.windows.create({ url: "about:blank" })).tabs[0].id;
    try { const r = await hold(tab); keep(); tidy(door).catch(() => {}); return r; } catch (e) { chrome.tabs.remove(tab).catch(() => {}); throw e; }
  },
  async cmd(m) { return await chrome.debugger.sendCommand(m.sid ? { tabId: m.tab, sessionId: m.sid } : { tabId: m.tab }, m.method, m.params || {}); },
  async regrab() {
    for (const [tab, v] of loose) try { await chrome.tabs.get(tab); const r = await hold(tab, v.o); tell({ e: "pop", ...r }); } catch (e) { /* 닫힌 탭 */ }
    loose.clear(); keep(); return {};
  },
  async fresh(m) { try { await chrome.debugger.detach({ tabId: m.tab }); } catch (e) { /* 이미 놓음 */ } await hold(m.tab, mine.get(m.tab).o); return {}; },
  // 하나뿐인 탭을 닫으면 크롬이 통째로 꺼진다: 빈 탭을 먼저 하나 열어 둔다
  async close(m) {
    const t = await chrome.tabs.get(m.tab);
    if ((await chrome.tabs.query({ windowId: t.windowId })).length < 2) await chrome.tabs.create({ windowId: t.windowId, active: false });
    await chrome.tabs.remove(m.tab); return {};
  },
  async front(m) { const t = await chrome.tabs.update(m.tab, { active: true }); await chrome.windows.update(t.windowId, { focused: true }); return {}; },
  async stopfile(m) { const w = wants.find((x) => x.guid === m.guid); if (w && w.id) await chrome.downloads.cancel(w.id); return {}; },
};
async function run(m) {
  const f = Object.hasOwn(DO, m.m) && DO[m.m];
  try {
    if (!f) throw new Error("unknown");
    if (!["new", "stopfile", "regrab"].includes(m.m) && !mine.has(m.tab)) throw new Error("not mine");
    tell({ id: m.id, r: (await f(m)) || {} });
  } catch (e) { tell({ id: m.id, x: say(e) }); }
}

async function join() {
  if (trying || (ws && ws.readyState <= 1)) return;
  trying = true;
  try {
    await wake();
    const pair = await (await fetch(chrome.runtime.getURL("pair.json"), { cache: "no-store" })).json();
    door = pair.port | 0;
    let { me } = await chrome.storage.local.get("me");
    if (!me) await chrome.storage.local.set({ me: (me = rnd()) });
    const s = new WebSocket(`ws://127.0.0.1:${pair.port | 0}/ext`), mineN = rnd();
    let appN = "";
    ws = s; ok = false;
    s.onmessage = (ev) => {
      let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (ok) { if (m.m) run(m); return; }
      seq = seq.then(async () => {
        if (ws !== s) return;
        if (m.t === "hi") {
          appN = String(m.n);
          send({ t: "hi", n: mineN, me, v: chrome.runtime.getManifest().version, ua: navigator.userAgent, mac: await mac(pair.key, `ext|${appN}|${mineN}|${me}`) });
        } else if (m.t === "ok" && appN && m.mac === await mac(pair.key, `app|${mineN}|${appN}`)) {
          if (m.v && m.v !== chrome.runtime.getManifest().version && !mine.size) {      // 앱이 새 판을 깔아 두었으면 한 번만 스스로 새로 읽는다
            const { again } = await chrome.storage.local.get("again");
            if (again !== m.v) { await chrome.storage.local.set({ again: m.v }); chrome.runtime.reload(); return; }
          }
          const tabs = [];
          for (const [tab, v] of mine) try { const t = await chrome.tabs.get(tab); tabs.push({ tab, t: v.t, o: v.o, url: t.url, title: t.title }); } catch (e) { mine.delete(tab); }
          ok = true; badge(true); tell({ e: "tabs", tabs }); tidy(door).catch(() => {});
        } else s.close();
      }).catch(() => s.close());
    };
    s.onclose = s.onerror = () => { if (ws === s) { ws = null; ok = false; badge(false); rest(); setTimeout(join, 1500); } };
    setTimeout(() => { if (ws === s && !ok) s.close(); }, 5000);
  } catch (e) { badge(false); } finally { trying = false; }
}

chrome.debugger.onEvent.addListener((src, method, params) => {
  if (!mine.has(src.tabId)) return;
  if (method === "Page.downloadWillBegin") { wants.push({ guid: params.guid, url: params.url, at: Date.now(), id: 0 }); if (wants.length > 50) wants.shift(); seek(); }
  tell({ e: "cdp", tab: src.tabId, sid: src.sessionId || "", method, params });
});
chrome.debugger.onDetach.addListener((src, why) => {
  if (!src.tabId || src.sessionId || !mine.has(src.tabId)) return;
  if (why === "canceled_by_user") loose.set(src.tabId, mine.get(src.tabId));
  mine.delete(src.tabId); keep(); tell({ e: "gone", tab: src.tabId, why });
});
chrome.tabs.onRemoved.addListener((tab) => { loose.delete(tab); if (mine.delete(tab)) { keep(); tell({ e: "gone", tab, why: "closed" }); } });
// 창마다 지금 앞에 있는 탭과 바로 앞의 탭(번호만, 크롬을 끄면 사라지는 자리에). 앞으로 튀어나온 우리 탭·깨우기 탭 대신 보고 계시던 탭으로 되돌리려고
let line = chrome.storage.session.get("seen").then(async ({ seen }) => {
  const m = seen || {};
  for (const t of await chrome.tabs.query({ active: true })) if (!m[t.windowId]) m[t.windowId] = { now: t.id, was: 0 };
  return m;
}).catch(() => ({}));
chrome.tabs.onActivated.addListener((a) => {
  line = line.then((m) => { const v = m[a.windowId]; if (!v || v.now !== a.tabId) { m[a.windowId] = { now: a.tabId, was: v ? v.now : 0 }; chrome.storage.session.set({ seen: m }); } return m; });
});
// from = 그 탭을 연 우리 탭. 그 탭을 보고 계셨으면 그대로 둔다
async function back(tab, from) {
  await new Promise((r) => setTimeout(r, 80));      // 「앞에 온 탭」 알림이 먼저 오게
  const v = (await line)[(await chrome.tabs.get(tab)).windowId];
  if (v && v.now === tab && v.was && v.was !== from) await chrome.tabs.update(v.was, { active: true });
}

// 우리 탭이 연 새 창·새 탭만 이어서 잡는다(직접 Ctrl+T 로 연 탭은 여기 오지 않는다)
chrome.webNavigation.onCreatedNavigationTarget.addListener(async (d) => {
  await wake();
  if (!mine.has(d.sourceTabId) || mine.has(d.tabId)) return;
  try { const r = await hold(d.tabId, d.sourceTabId); keep(); tell({ e: "pop", ...r }); await back(d.tabId, d.sourceTabId); } catch (e) { /* 이미 닫힘 */ }
});

// 내려받기: 우리 탭에서 시작된 것(주소가 같은 것)만 자리를 알린다
async function seek() {
  for (const w of wants.filter((x) => !x.id)) {
    const hit = (await chrome.downloads.search({ orderBy: ["-startTime"], limit: 8 })).find((d) => (d.url === w.url || d.finalUrl === w.url) && !wants.some((x) => x.id === d.id) && Date.parse(d.startTime) > w.at - 10000);
    if (hit && !w.id) { w.id = hit.id; if (hit.state !== "in_progress") done(w, hit); }
  }
}
function done(w, d) {
  const i = wants.indexOf(w);
  if (i < 0) return;
  wants.splice(i, 1);
  tell({ e: "file", guid: w.guid, path: d.state === "complete" ? d.filename : "", size: d.fileSize });
  if (d.state === "complete") chrome.downloads.erase({ id: d.id });
}
chrome.downloads.onCreated.addListener(() => { if (wants.length) seek(); });
chrome.downloads.onChanged.addListener(async (c) => {
  if (!wants.length) return;
  await seek();
  const w = wants.find((x) => x.id === c.id);
  if (w && c.state && c.state.current !== "in_progress") { const [d] = await chrome.downloads.search({ id: c.id }); if (d) done(w, d); }
});

// 앱이 크롬을 열며 띄우는 깨우기 화면이 이 확장을 깨운다. 그 밖에는 30초마다 한 번 다시 이어 본다
chrome.tabs.onUpdated.addListener((tab, c) => { if (c.status) join(); });
chrome.alarms.onAlarm.addListener(join);
chrome.alarms.get("join").then((a) => a || chrome.alarms.create("join", { periodInMinutes: 0.5 }));
setInterval(() => send({ t: "ping" }), 20000);
chrome.action.onClicked.addListener(join);
chrome.runtime.onStartup.addListener(join);
chrome.runtime.onInstalled.addListener(join);
join();
