#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 browser_hands — 9판 「크롬 손」: 보이는 크롬 창 하나를 전용 프로필로 열어 두고 보고·찾고·누르고·입력한다.

사용: python browser_hands.py --profile-dir <폴더> --shots-dir <폴더> --download-dir <폴더> [--headless 0|1] …

- 이 서버는 부르면 바로 한다. 「사이트 단위 ✅」 「버튼 글자 ✅」 는 앱(server.py)이 지킨다. 앱은 실행 전에
  모델에게 안 보이는 _peek 로 **브라우저가 실제로 읽은 값**(현재 탭 사이트·버튼 글자)을 물어 판정하고, 실행 때 그 값을 _expect 로
  함께 넘긴다. 누르기 바로 전에 다시 읽어 하나라도 달라졌으면 누르지 않는다.
- 9판 r2 「나가는 요청 붙잡기」(--hold 1, 앱은 언제나 켬): 크롬 손의 동작 때문에 사이트로 나가려는 바꾸기·보내기 요청(POST·PUT·PATCH·DELETE)을
  **크롬 전체**에서 나가기 전에 세운다(새 창·안쪽 화면·양식·sendBeacon·keepalive·일꾼 스크립트 모두 한 곳). 앱이 카드를 띄우고 ✅ 뒤에 그 요청을 그대로 보낸다.
  세운 요청의 본문은 이 프로세스 기억에도 남기지 않는다(크롬이 들고 있음).
- 결정 30 ⑦: 화면이 저절로 내는 광고·추적 요청은 카드 없이 **막는다**(_why_drop — 보내는 것이 아니다). 카드는 차선우가 누르거나 넣은 것과, 보던 사이트 자신에게 가는 나머지만.
- 결정 32·33(_free, 앱의 설정 「확인 카드」 가 꺼져 있을 때 = 기본): 아무것도 세우지 않는다. 광고 서버로 가는 것만 막고 나머지는 그냥 보내며, 확인창(confirm)에도 확인을 누른다. 아래는 확인 카드를 켰을 때의 이야기.
- r4(길 1): 스스로 봐주는 자리가 없다. 그냥 보내는 것은 _why_free 한 곳에 적힌 넷뿐.
  ✅ 는 시간이 아니라 요청에 묶는다: 카드에 보인 요청(_release), 또는 ✅ 받은 버튼을 누른 그 순간의 화면 일(이벤트) 안에서 나온 단 하나(_prove).
  닫으신 요청은 사이트+주소+방식+작업 이름으로 기억해 값이 바뀌어도 다시 카드, 새 동작 없이 되풀이되면 조용히 막는다.
- Playwright 동기 API 는 한 스레드에서만 돈다 → 브라우저 일은 전용 작업 스레드 하나(Browser)가 줄 서서 한다.
- 로그인 유지: 전용 프로필(쿠키) + 크롬 자체 기능 --restore-last-session(이전 세션 이어 열기 — 만료 없는 세션 쿠키도 이어짐).
  쿠키를 따로 파일로 꺼내 저장하지 않는다.
- 어느 칸이든 넣은 값은 결과·기록에 싣지 않는다(「○○ 칸에 8자 입력함」). 비밀번호로 보이는 값은 뒤에 화면 글·주소에 나와도 가린다.
  화면 사진은 글자 칸을 모두 가리고 검색칸만 보인다.
- 자동화 표시를 숨기거나 봇 확인을 피해 가는 것은 넣지 않는다.
- 오류 출력(stderr)에는 사용자 글·화면 글을 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import queue
import re
import secrets as _secrets
import signal
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402
import chrome_profile  # noqa: E402
import browser_requests as reqs  # noqa: E402
import browser_points as points  # noqa: E402
import model_find  # noqa: E402
import browser_rows as rows  # noqa: E402
import browser_rules as rules  # noqa: E402

TEXT_MAX = 6000
CHILD_SAY = "미성년으로 표시된 파일이라 받지 않았습니다."
LIST_MAX = 160
TABLE_ROWS_MAX = 200
SHOT_RX = re.compile(r"^bs_\d{8}_\d{6}_[0-9a-f]{8}\.jpg$")
BEFOREUNLOAD_MSG = "저장하지 않은 내용이 있는데 이 화면을 떠날까요"

# ---------------------------------------------------------------- 화면에서 읽는 코드(페이지에 아무 표시도 남기지 않는다)
LIB = r"""
const T=(s,n)=>String(s==null?'':s).replace(/\s+/g,' ').trim().slice(0,n||120);
const par=e=>e.parentElement||(e.getRootNode&&e.getRootNode().host)||null;
const up=(e,f)=>{let a=e,i=0;while(a&&i++<60){if(f(a))return a;a=par(a);}return null;};
const vis=e=>{const r=e.getBoundingClientRect();if(r.width<1||r.height<1)return false;const c=getComputedStyle(e);
  if(c.visibility!=='visible'||c.display==='none')return false;
  return !up(e,a=>{const s=getComputedStyle(a);return s.display==='none'||(s.opacity==='0'&&a!==e);})&&!(c.opacity==='0'&&!/^(checkbox|radio|file)$/.test(e.type||''));};
const byIds=(e,at)=>T((e.getAttribute(at)||'').split(/\s+/).filter(Boolean).map(i=>{const x=(e.getRootNode().getElementById?e.getRootNode():document).getElementById(i);return x?(x.innerText||x.textContent):'';}).join(' '));
const isBtnInput=e=>e.tagName==='INPUT'&&/^(button|submit|reset|image)$/i.test(e.type);
const kind=e=>{const t=e.tagName,r=(e.getAttribute('role')||'').toLowerCase();
  if(t==='SELECT')return'select';if(isBtnInput(e))return'button';
  if(t==='INPUT'&&/^(checkbox|radio)$/i.test(e.type)||/^(checkbox|radio|switch)$/.test(r))return'check';
  if(t==='INPUT'||t==='TEXTAREA'||e.isContentEditable||/^(textbox|searchbox)$/.test(r))return'input';
  if((t==='A'&&e.hasAttribute('href'))||r==='link')return'link';return'button';};
const labels=e=>{const k=kind(e),o=[];const add=x=>{x=T(x);if(x&&!o.includes(x))o.push(x);};
  if(k==='button'||k==='link'){add(e.innerText!=null?e.innerText:e.textContent);}
  if(k==='input'||k==='select'||k==='check'){for(const l of (e.labels||[]))add(l.contains(e)?[...l.childNodes].filter(c=>c!==e&&!(c.contains&&c.contains(e))).map(c=>c.nodeType===3?c.data:(c.innerText||'')).join(' '):l.innerText);}
  add(e.getAttribute('aria-label'));add(byIds(e,'aria-labelledby'));
  if(isBtnInput(e)){add(e.value);add(e.alt);}
  if(k==='input'||k==='select')add(e.getAttribute('placeholder'));
  if(k==='check'&&!o.length)add(e.innerText);
  add(e.getAttribute('title'));
  if(k==='button'||k==='link'){for(const m of e.querySelectorAll('img[alt],svg title,[aria-label],[title]'))add(m.getAttribute('alt')||m.getAttribute('aria-label')||m.getAttribute('title')||m.textContent);}
  if(!o.length&&(k==='input'||k==='select')){const td=up(e,a=>/^(TD|DD)$/.test(a.tagName));const p=td&&td.previousElementSibling;if(p)add(p.innerText);
    if(!o.length){const pv=e.previousElementSibling;if(pv&&!/^(INPUT|SELECT|BUTTON)$/.test(pv.tagName))add(T(pv.innerText,40));}
    if(!o.length)add(e.name||e.id);}
  return o;};
const PWRX=/passw|passwd|pwd|passcode|cc-csc|cc-number|cvc|cvv|one-time-code|비밀\s*번호|비\s*번(?![가-힣])|패스\s*워드|암호(?!화)|인증\s*번호|인증\s*코드|보안\s*코드/i;
// 칸 옆·위에 따로 적힌 이름표(표의 앞 칸, 바로 앞 글). 칸 안에 안내 글이 있어도 늘 같이 본다
const side=e=>{const o=[];const td=up(e,a=>/^(TD|DD)$/.test(a.tagName));if(td&&td.previousElementSibling)o.push(T(td.previousElementSibling.innerText,60));
  let a=e,i=0;while(a&&i++<4){const p=a.previousSibling&&a.previousSibling.nodeType===3&&T(a.previousSibling.data)?a.previousSibling:a.previousElementSibling;
    if(p){const x=T(p.nodeType===3?p.data:p.innerText,61);if(x&&x.length<=60&&!(p.querySelector&&p.querySelector('input,select,textarea')))o.push(x);if(x)break;}a=par(a);}return o;};
const SK=new Set((arg&&arg.sk)||[]);
const pwKey=e=>location.origin+location.pathname+'|'+(e.name||'')+'|'+(e.id||'')+'|'+(labels(e)[0]||'');
const sens=e=>{if(e.tagName!=='INPUT'||/^(button|submit|reset|image|checkbox|radio|file|hidden)$/i.test(e.type))return false;if(e.type==='password')return true;
  const s=[e.name,e.id,e.autocomplete,e.placeholder,...labels(e),...side(e)].join(' ');
  if(PWRX.test(s)||/(^|[^a-z])(otp|pin|pw)([^a-z]|$)/i.test(s.replace(/([a-z0-9])([A-Z])/g,'$1 $2')))return true;
  return SK.has(pwKey(e));};
const SRX=/search|keyword|query|(^|[^a-z])(q|kw|sch|srch)([^a-z]|$)|검색|찾을|찾기/i;
const isSearch=e=>!sens(e)&&e.tagName==='INPUT'&&/^(text|search|)$/i.test(e.type||'')&&(e.type==='search'||(e.getAttribute('role')||'')==='searchbox'||SRX.test([e.name,e.id,e.placeholder,e.getAttribute('aria-label')].join(' ')));
const isText=e=>(e.tagName==='INPUT'&&!/^(button|submit|reset|image|checkbox|radio|file|hidden|range|color)$/i.test(e.type))||e.tagName==='TEXTAREA'||e.isContentEditable||/^(textbox|searchbox)$/.test(e.getAttribute('role')||'');
const dlgOf=e=>up(e,a=>{if(a===e||a===document.body||a===document.documentElement)return false;if(a.tagName==='DIALOG'||/^(dialog|alertdialog)$/.test((a.getAttribute&&a.getAttribute('role'))||'')||(a.getAttribute&&a.getAttribute('aria-modal'))==='true')return true;
  const c=String(a.className&&a.className.baseVal===undefined?a.className:'')+' '+a.id;const p=getComputedStyle(a).position;
  return /(modal|popup|dialog|layer|swal|alert|confirm)/i.test(c)&&/^(fixed|absolute)$/.test(p);});
const btns=r=>[...r.querySelectorAll('button,input[type=button],input[type=submit],input[type=image],[role=button],[onclick],a.btn,a[class*=button]')].filter(vis);
const sansBtns=(r,n)=>{let t=T(r.innerText,1500);for(const b of btns(r)){const x=T(b.innerText||b.value);if(x)t=t.replace(x,' ');}return T(t,n||600);};
const rowOf=e=>{const r=up(e,a=>a!==e&&(/^(TR|LI)$/.test(a.tagName)||a.getAttribute&&a.getAttribute('role')==='row'));if(!r)return'';
  const cs=r.cells?[...r.cells]:[...r.querySelectorAll('[role=cell],[role=gridcell]')];
  return T((cs.length?cs.filter(c=>!c.contains(e)).map(c=>T(sansBtns(c,80))).filter(Boolean).join(' · '):sansBtns(r,160)),160);};
const facts=e=>{const k=kind(e),d=dlgOf(e);
  let near='';{let a=par(e),i=0;while(a&&i++<5&&a!==document.body&&a!==document.documentElement){if(T(a.innerText,900).length>700)break;const t=sansBtns(a,600);if(t.length>3){near=t;break;}a=par(a);}}
  return{kind:k,type:(e.type||'').toLowerCase(),labels:labels(e),href:/^https?:/i.test(e.href||'')?e.href:'',dialog:d?sansBtns(d,600):'',near,row:rowOf(e),
    password:sens(e),search:isSearch(e),disabled:!!e.disabled||e.getAttribute('aria-disabled')==='true',connected:e.isConnected};};
"""

# 사람 눈에 보이는 링크: 크기·글자 크기·투명도·글자(또는 그림)·화면 안·다른 것에 가려지지 않음. listed 면 지금 화면 밖(아래로 내리면 보이는 곳)도 됨
SEEN_JS = "(arg)=>{" + LIB + r"""
const clear=e=>{let o=1;up(e,a=>{o*=parseFloat(getComputedStyle(a).opacity||'1');return false;});return o>=0.3;};
const alpha=c=>{const m=/rgba?\(([^)]+)\)/.exec(c);if(!m)return 1;const p=m[1].split(/[,\/\s]+/).filter(Boolean);return p.length>3?parseFloat(p[3]):1;};
const pic=e=>[...e.querySelectorAll('img,svg')].some(i=>{const r=i.getBoundingClientRect();return vis(i)&&r.width>=12&&r.height>=12;});
return [...document.querySelectorAll('a[href]')].filter(e=>e.href===arg.u).filter(e=>{
  if(!vis(e)||!clear(e))return false;const c=getComputedStyle(e);
  const tx=T(e.innerText).replace(/[\u00ad\u200b-\u200f\u2060\ufeff\u3164]/g,'').trim();
  if(!(tx&&parseFloat(c.fontSize)>=8&&alpha(c.color)>=0.3)&&!pic(e))return false;
  return [...e.getClientRects()].some(r=>{if(r.width<8||r.height<8)return false;
    if(arg.listed)return r.right+scrollX>0&&r.bottom+scrollY>0&&r.left+scrollX<Math.max(document.documentElement.scrollWidth,innerWidth);
    const x0=Math.max(0,r.left),x1=Math.min(innerWidth,r.right),y0=Math.max(0,r.top),y1=Math.min(innerHeight,r.bottom);if(x1-x0<4||y1-y0<4)return false;
    const h=document.elementFromPoint((x0+x1)/2,(y0+y1)/2);return !!h&&(h===e||e.contains(h));});}).slice(0,5);}"""


def light_gap(png: bytes) -> int:
    """사진(PNG)에서 가장 밝은 점과 가장 어두운 점의 밝기 차이(0~255)."""
    i, data, w, h, n = 8, b"", 0, 0, 3
    while i < len(png):
        k = int.from_bytes(png[i:i + 4], "big")
        tag, body = png[i + 4:i + 8], png[i + 8:i + 8 + k]
        if tag == b"IHDR":
            w, h, n = int.from_bytes(body[:4], "big"), int.from_bytes(body[4:8], "big"), {0: 1, 2: 3, 4: 2, 6: 4}[body[9]]
        elif tag == b"IDAT":
            data += body
        i += 12 + k
    raw, step, old, lo, hi = zlib.decompress(data), w * n, bytes(w * n), 255, 0
    for r in range(h):
        f, line = raw[r * (step + 1)], bytearray(raw[r * (step + 1) + 1:(r + 1) * (step + 1)])
        for x in range(step):
            a, b, c = line[x - n] if x >= n else 0, old[x], old[x - n] if x >= n else 0
            if f == 4:
                p = a + b - c
                d = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            else:
                d = (0, a, b, (a + b) // 2)[f]
            line[x] = (line[x] + d) & 255
        for x in range(0, step, n):
            g = line[x] if n < 3 else (line[x] * 3 + line[x + 1] * 6 + line[x + 2]) // 10
            lo, hi = min(lo, g), max(hi, g)
        old = line
    return hi - lo


# 버튼이 표·목록의 줄에 있을 때 카드 때와 견줄 것. 어느 줄이 누구와 짝인지, 값이 번호인지 차례인지 알아맞히지 않는다
#  → 언제나 버튼이 든 표·목록의 글 전부. 버튼에 번호가 실려도 그것이 주문의 번호인지 상품의 번호인지 화면만으로는 알 수 없다
ROWX = r"""const isRW=a=>/^(TR|LI)$/.test(a.tagName)||a.getAttribute&&a.getAttribute('role')==='row';
const rowIn=e=>{const R=up(e,a=>a!==e&&isRW(a));return R&&T(R.innerText,1001).length<=1000?R:null;};      // 화면을 통째로 싼 큰 줄은 줄로 치지 않는다
const boxOf=R=>R.tagName==='TR'?R.closest('table'):R.closest('[role=table],[role=grid],[role=treegrid]')||R.parentElement;
const cellsOf=q=>q.cells?[...q.cells]:[...q.querySelectorAll('[role=cell],[role=gridcell],[role=rowheader],[role=columnheader]')];
const TOKN=/csrf|xsrf|token|viewstate|validation|nonce|stamp/i;
const peersOf=e=>[...document.querySelectorAll('button,a,input,select,textarea,[role=button],[onclick]')].filter(x=>x===e||kind(x)===kind(e)&&(labels(x)[0]||'')===(labels(e)[0]||'')&&vis(x));
const sendOf=e=>{const f=e.form||up(e,x=>x.tagName==='FORM');return[...['onclick','href','formaction','value','name'].map(k=>k+'='+(e.getAttribute(k)||'')),...Object.entries(e.dataset).map(x=>x.join('=')),...(f?[...f.elements].filter(x=>x.type==='hidden'&&!TOKN.test(x.name)).map(x=>x.name+'='+x.value):[])];};
const spanCells=R=>{const out=[];if(R.cells){const rs=[...R.parentElement?R.parentElement.rows:[]],at=rs.indexOf(R);for(let i=0;i<at;i++)for(const c of rs[i].cells)if(c.rowSpan===0||c.rowSpan>at-i)out.push(c);}return out;};
const shown=(R,e)=>{const cs=cellsOf(R).filter(c=>!c.contains(e)).map(c=>sansBtns(c,800)).filter(Boolean);let t=cs.join(' · ');if(!t){t=sansBtns(R,1500);const l=e.tagName==='A'?T(e.innerText):'',k=l?t.lastIndexOf(l):-1;if(k>=0)t=T(t.slice(0,k)+' '+t.slice(k+l.length),1500);}
  return[...spanCells(R).map(c=>sansBtns(c,300)),t].filter(Boolean).join(' · ');};      // 카드에 적는 것: 그 줄과 윗줄에서 내려온 칸만
// 카드 알림(「누구 것인지 확실하지 않습니다」)만을 위한 것: 줄에 번호도 이름처럼 보이는 글도 없거나, 같은 이름 버튼이 든 다른 줄과 똑같음. 누를지 말지에는 쓰지 않는다
const FAM='[김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉사부가복태목형피두감음빈동온호범좌팽승간]';
const sureOf=(R,e,ps)=>{const me=shown(R,e),t=me.replace(/\d[\d,.:\-/]*\s*(원|개|건|명|회|잔|호|번|초|분|시간?|일|월|년)?\s*(전|후)?/g,' ').replace(/배송\s*(비|료|중)?|택배비?|운송비|결제|입금|완료|준비|취소|환불|반품|교환|처리|진행|발송|도착|확인|서비스|요금|추가|기본|상품|옵션|사은품|포장|할인|쿠폰|합계|소계|금액|수수료|비회원|문의|주문|접수|제목|없음|대기자?|번호|재고|조회|수량|남은/g,' ');
  const kin=ps.map(x=>x!==e&&rowIn(x)!==R&&rowIn(x)&&shown(rowIn(x),x)).filter(Boolean);
  const nos=me.match(/(?<![\d,.:-])\d{4,}(?![\d,.:-]|\s*원)/g)||[],same=kin.includes(me);
  if(!same&&(nos.some(n=>!kin.some(q=>q.includes(n)))||/[가-힣A-Za-z]\s*(님|씨)(\s|$)|[가-힣][*○●]+[가-힣]?/.test(me)||new RegExp('(^|[^가-힣])'+FAM+'[가-힣]{1,3}(?![가-힣])').test(t)))return true;
  // 번호는 없어도 상품 이름 같은 글이 있고 다른 줄과 다름 → 'text'(카드의 말만 다름)
  return!same&&!nos.length&&!/\d{2,4}-\d{3,4}-\d{4}/.test(me)&&/[가-힣]|[A-Za-z]{2,}/.test(t.replace(/(^|[\s·:])(총|전체|매출|전표|묶음|새|메모|요청|잔여|개수|오늘|아침|점심|저녁|예약|비고|금일)(?=$|[\s·:])/g,'$1'))&&'text';};
const rowx=(e,first)=>{const R=rowIn(e);if(!R)return null;const ps=peersOf(e),sure=!first||sureOf(R,e,ps);let left=20000,skip=null;const pics=[],ids=[],cells=[],box=boxOf(R)||R;
  const rd=x=>{if(left--<0)return x.nodeType===3?x.data:'';if(x.nodeType===3)return x.data;if(x.nodeType!==1||x===e||skip&&skip.has(x)||/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(x.tagName))return'';
    const ty=(x.type||'').toLowerCase();if(x.tagName==='INPUT'&&ty==='hidden')return TOKN.test(x.name)?'':' ['+x.name+'='+x.value+'] ';
    const c=getComputedStyle(x);if(c.display==='none')return'';for(const[k,v]of Object.entries(x.dataset))if(/\d/.test(v)&&/(id|no|num|seq|idx|sn|key|code)$/i.test(k))ids.push(k+'='+v.slice(0,200));
    if(x.tagName==='A'&&/^https?:/.test(x.href)){const u=new URL(x.href);for(const k of ['_','t','ts','v'])u.searchParams.delete(k);ids.push(u.pathname+u.search);}
    if(/^(INPUT|TEXTAREA|SELECT)$/.test(x.tagName))return' '+(x.tagName==='SELECT'?[...x.selectedOptions].map(o=>o.text).join(','):/^(checkbox|radio)$/.test(ty)?(x.checked?'켬':'끔'):sens(x)?'●'.repeat(x.value.length):x.value)+' ';
    const pic=v=>pics.push(v.slice(0,3000));if(x.tagName==='IMG')pic('i'+(x.getAttribute('src')||'').replace(/#.*$|([?&])(_|t|ts|v|ver)=[^&]*|\d{10,}/g,'$1'));if(/url\(/.test(c.backgroundImage))pic('b'+c.backgroundImage);      // 이름이 그림이나 CSS 로만 있는 줄
    for(const q of ['::before','::after']){const v=getComputedStyle(x,q).content;if(v&&!/^(none|normal|""|'')$/.test(v))pic(q+v);}
    if(x.tagName==='svg'||x.tagName==='SVG'){pic(x.outerHTML.replace(/\s(id|class|style)="[^"]*"|url\([^)]*\)|href="#[^"]*"/g,''));return' ['+T(x.textContent,200)+'] ';}
    let s=c.visibility==='visible'?[x.tagName==='IMG'?x.alt:'',x.getAttribute('aria-label'),x.getAttribute('title')].filter(Boolean).map(v=>' ['+v+'] ').join(''):'';
    for(const n of (x.shadowRoot||x).childNodes)if(n.nodeType!==3||c.visibility==='visible')s+=rd(n);return x.tagName==='BR'||!/^(inline|contents)/.test(c.display)?' '+s+' ':s;};
  const all=box.rows?[...box.rows]:box.matches('[role=table],[role=grid],[role=treegrid]')?[...box.querySelectorAll('[role=row]')]:[...box.children],heads=all.slice(0,3).map(cellsOf).find(h=>h.length>1&&h.every(c=>c.tagName==='TH'||c.getAttribute('role')==='columnheader'));
  skip=new Set(all);cells.push([T(rd(box),2000),'',0]);skip=null;      // 줄에 들지 않은 글(표 제목, 줄 밖에 흘러나온 글)
  for(const q of all){const cs=cellsOf(q),t=[...(q===R?spanCells(R):[]),...(cs.length?cs:[q])].map(c=>T(rd(c),2000)),k=t.length-Math.max(cs.length,1);
    t.forEach((x,i)=>cells.push([x,i>=k&&heads&&heads.length===cs.length?T(heads[i-k].innerText,40):i?t[i-1].slice(0,40):'',q===R?1:0]));}
  const kin=ps.filter(x=>x!==e&&box.contains(x)).map(x=>rowIn(x)).filter(Boolean),alike=first&&kin.length>0&&all.length-(heads?1:0)<=kin.length+1&&kin.every(q=>shown(q,e)===shown(R,e));      // 모든 줄이 글자까지 똑같음: 다시 그리면 자리로도 못 가림
  return{cells,lines:all.length,ids:ids.slice(0,3000),pics:pics.slice(0,400),sure,alike,at:[ps.indexOf(e),ps.length]};};
"""

COLLECT_JS = "(arg)=>{" + LIB + r"""
const prev=arg.prev?arg.prev.els:[],pn=arg.prev?arg.prev.nums:[];let next=arg.next;
const SEL='a[href],button,input:not([type=hidden]),textarea,select,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[role=checkbox],[role=radio],[role=switch],[role=combobox],[role=textbox],[role=searchbox],[contenteditable=""],[contenteditable=true],[onclick]';
const all=[];const seen=new Set();let budget=9000;
const walk=root=>{for(const e of root.querySelectorAll('*')){if(budget--<0)return;
    if(e.shadowRoot)walk(e.shadowRoot);
    let ok=e.matches(SEL);
    if(!ok&&e.children.length<4&&!/^(HTML|BODY|LABEL|OPTION)$/.test(e.tagName)){const c=getComputedStyle(e);if(c.cursor==='pointer'){const p=par(e);if(!(p&&getComputedStyle(p).cursor==='pointer')&&T(e.innerText))ok=true;}}
    if(ok&&!seen.has(e)&&vis(e)){const q=up(par(e)||e,a=>a!==e&&seen.has(a)&&/^(A|BUTTON)$/.test(a.tagName));if(!q){seen.add(e);all.push(e);}}}};
walk(document);
const H=innerHeight;const inV=e=>{const r=e.getBoundingClientRect();return r.bottom>0&&r.top<H;};
let use=all;let more=0;
if(all.length>arg.max){const v=all.filter(inV),o=all.filter(e=>!inV(e));const keep=new Set([...v,...o].slice(0,arg.max));use=all.filter(e=>keep.has(e));more=all.length-use.length;}
const els=[],nums=[],info=[],sec=[],sv=[],keys=[];const cnt={};const psec=arg.prev?arg.prev.sec:[];
for(const e of use){const l=labels(e)[0]||'';cnt[l]=(cnt[l]||0)+1;}
for(const e of use){const i=prev.indexOf(e);const n=i>=0?pn[i]:next++;els.push(e);nums.push(n);
  const k=kind(e),L=labels(e),s=sens(e)||(i>=0&&psec[i]===true);sec.push(s);if(s){keys.push(pwKey(e));if(e.value&&e.value.length>3)sv.push(e.value);}const o={n,kind:k,type:(e.type||'').toLowerCase(),label:L[0]||'',password:s,inView:inV(e),disabled:!!e.disabled||e.getAttribute('aria-disabled')==='true'};
  if(k==='input')o.value=s?(e.value?'●●●●':''):T(e.isContentEditable?e.innerText:e.value,60);
  if(k==='check')o.on=e.checked===true||e.getAttribute('aria-checked')==='true';
  if(k==='select'){o.value=T(e.selectedOptions[0]&&e.selectedOptions[0].text,40);o.options=[...e.options].slice(0,12).map(x=>T(x.text,30));o.optn=e.options.length;}
  if(k==='link'){try{const u=new URL(e.href);if(/^https?:$/.test(u.protocol)&&u.host!==location.host)o.ext=u.host;}catch(x){}}
  if(cnt[L[0]||'']>1){const r=rowOf(e);if(r)o.row=r.slice(0,60);}
  info.push(o);}
const tabs=[...document.querySelectorAll('table,[role=table],[role=grid]')].filter(t=>vis(t)&&!t.querySelector('table'));
const tinfo=tabs.map(t=>({rows:t.rows?t.rows.length:t.querySelectorAll('[role=row]').length,cap:T((t.caption&&t.caption.innerText)||t.getAttribute('aria-label')||'',40)}));
const pw=[...document.querySelectorAll('input[type=password]')].filter(vis).length;
const inputs=info.filter(o=>o.kind==='input').length;
return{els,nums,next,sec,data:{info,sv,keys,more,next,tables:tinfo,text:(document.body?document.body.innerText:'').replace(/[ \t\u00a0]+/g,' ').replace(/\n\s*\n+/g,'\n').trim().slice(0,arg.text),
  title:document.title,pw,inputs,y:Math.round(scrollY),h:document.documentElement.scrollHeight,vh:H}};}"""

FACTS_JS = "(e,arg)=>{" + LIB + ROWX + r"""
if(!e.isConnected)return{connected:false};
const f=facts(e);
// 누르면 딸려 갈 수 있는 것: 값, data- 값, 보낼 주소, onclick 속의 글자·숫자
const bits=[];if(f.kind==='button'||f.kind==='check')bits.push(e.value||'');for(const v of Object.values(e.dataset||{}))bits.push(v);bits.push(e.getAttribute('formaction')||'');
for(const m of (e.getAttribute('onclick')||'').matchAll(/'([^']*)'|"([^"]*)"|`([^`]*)`|(\d+)/g))bits.push(m[1]||m[2]||m[3]||m[4]||'');
f.load=f.password?[]:bits.filter(Boolean).slice(0,12).map(v=>String(v).slice(0,300));
if(arg&&arg.submit){const fm=e.form||up(e,a=>a.tagName==='FORM');let c=[],sure=false;const one=e.tagName==='INPUT';
  // 양식 안의 한 줄 칸: 엔터가 누르는 것은 양식의 첫 제출 버튼 하나로 정해져 있다
  const el=fm?[...fm.elements].filter(x=>(x.tagName==='BUTTON'||x.tagName==='INPUT')&&/^(submit|image)$/.test((x.type||'').toLowerCase())&&!x.disabled):[];
  if(one&&el.length){c=[el[0]];sure=true;}
  // 그 밖(양식 없음·여러 줄 칸): 표·목록이 끼기 전까지 같은 자리의 버튼 전부
  else{let a=par(e),i=0,hit=0;while(a&&i++<8&&hit<3){if(hit&&a.querySelector('table,ul,ol,[role=grid]'))break;const b=btns(a).filter(x=>x!==e&&!x.contains(e));if(b.length>12&&c.length)break;if(b.length>c.length){c=b;hit++;}if(a===document.body)break;a=par(a);}}
  f.enter={sure,cands:c.slice(0,30).map(facts)};}
if(e.tagName==='SELECT')f.options=[...e.options].map(o=>({t:T(o.text,80),v:o.value}));
return f;}"""

TABLES_JS = "(arg)=>{" + LIB + r"""
const ts=[...document.querySelectorAll('table,[role=table],[role=grid]')].filter(t=>vis(t)&&!t.querySelector('table'));
return ts.map(t=>{const rs=t.rows?[...t.rows]:[...t.querySelectorAll('[role=row]')];
  return{total:rs.length,head:!!(rs[0]&&rs[0].cells&&rs[0].cells.length>1&&[...rs[0].cells].every(c=>c.tagName==='TH'))||!!(rs[0]&&rs[0].querySelector('[role=columnheader]')),rows:rs.slice(0,arg.max).map(r=>(r.cells?[...r.cells]:[...r.querySelectorAll('[role=cell],[role=gridcell],[role=columnheader],[role=rowheader]')]).map(c=>{
    const i=c.querySelector('input:not([type=hidden]),select,textarea');let x=T(c.innerText,200);
    if(!x&&i)x=sens(i)?'●●●●':T(i.tagName==='SELECT'?(i.selectedOptions[0]||{}).text:(/^(checkbox|radio)$/.test(i.type)?(i.checked?'켜짐':'꺼짐'):i.value),80);return x;}))};});}"""

# 카드를 띄울 때와 누를 때의 화면을 견줄 글: 보이는 글 자리 전부 + 칸의 값 + 나갈 요청에 실릴 것. 표·목록의 줄에 있는 버튼이면 그 줄과 제목 줄만(다른 줄이 늘고 주는 것은 상관없음)
SNAP_JS = "([e,first])=>{const arg=null;" + LIB + ROWX + r"""
const JOB=e=>[e.getAttribute("onclick"),e.getAttribute("href"),e.getAttribute("formaction"),e.value,e.name].join("|")+JSON.stringify(e.dataset);const slots=[],TOK=TOKN,isRow=a=>/^(TR|LI)$/.test(a.tagName)||a.getAttribute&&a.getAttribute('role')==='row';
const R=e&&up(e,a=>a!==e&&isRow(a)),box=R&&(R.parentElement||R);let nb=e;for(let i=0;e&&i<4&&par(nb)&&par(nb)!==document.body&&T(par(nb).innerText,400).length<=300;i++)nb=par(nb);      // 버튼 가까이
const me=e?labels(e)[0]||'':'',peer=c=>[...c.querySelectorAll('button,a,input[type=button],input[type=submit],[role=button],[onclick]')].some(b=>(labels(b)[0]||'')===me);      // 같은 버튼이 달린 다른 줄
const isH=x=>/^(H[1-6]|LEGEND|CAPTION|TH|DT)$/.test(x.tagName)||x.getAttribute('role')==='heading'||/(^|[-_\s])(title|tit|heading|name|subject)([-_\s]|$)/i.test(typeof x.className==='string'?x.className:'')&&T(x.innerText,130).length<=120;
const ON=/(^|[-_\s])(on|active|selected|sel|current|picked|chosen|highlight(ed)?)([-_\s]|$)/i;
const fnv=v=>{let h=2166136261;for(const c of v)h=Math.imul(h^c.codePointAt(0),16777619)>>>0;return'#'+h;};let left=15000;const seen=x=>x.getClientRects().length>0&&getComputedStyle(x).visibility!=='hidden';
const add=(p,k,t)=>{t=T(t,2000);if(t)slots.push([p,k,t]);};
const RX=e&&e.isConnected?rowIn(e):null,RW=RX?rowx(e,first):null,BX=RX&&(boxOf(RX)||RX);let ZN=e;for(let i=0;e&&i<12&&par(ZN)&&!/^(BODY|HTML)$/.test(par(ZN).tagName)&&T(par(ZN).innerText,1501).length<=1500;i++)ZN=par(ZN);      // 버튼이 든 구역
// 긴 카드 틀(글이 많아 위 구역에 다 안 듦): 틀 맨 위의 제목까지 구역에 넣는다 — 버튼을 싼 가장 가까운 틀과, 같은 버튼을 가진 형제가 나란한 틀
const isF=x=>/^(ARTICLE|FIELDSET|DIALOG|FORM)$/.test(x.tagName)||/^(dialog|alertdialog|article|listitem)$/.test(x.getAttribute('role')||'')||/(^|[-_\s])(card|panel|modal|popup|layer|dialog|item|detail)([-_\s]|$)/i.test(typeof x.className==='string'?x.className:'')||par(x)&&[...par(x).children].some(y=>y!==x&&y.tagName===x.tagName&&y.className===x.className&&peer(y));
if(e){let near=false;for(let a=BX?par(BX):par(e),i=0;a&&i<30&&!/^(BODY|HTML)$/.test(a.tagName);a=par(a),i++){if((!near||!/FORM/.test(a.tagName))&&isF(a)&&(!near||par(a)&&[...par(a).children].some(y=>y!==a&&y.tagName===a.tagName&&y.className===a.className&&peer(y)))){near=true;if(!ZN.contains(a)&&a.contains(ZN))ZN=a;}}}
const walk=(x,p,h)=>{if(x&&x===BX)p+='§';if(left--<0||/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|HEAD|IFRAME)$/.test(x.tagName))return;const t=x.tagName;
  if(t==='INPUT'||t==='TEXTAREA'||t==='SELECT'){const nm=x.name||x.id||'',ty=(x.type||'').toLowerCase();
    if(ty==='hidden'){if(!TOK.test(nm))add(p,'D',nm+'='+x.value);}
    else if(ty==='checkbox'||ty==='radio')add(p,'D',nm+(x.checked?' 켬':' 끔'));
    else if(seen(x))add(p,isSearch(x)?'T':'D',nm+'='+(t==='SELECT'?[...x.selectedOptions].map(o=>o.text).join(','):sens(x)?fnv(x.value):x.value));return;}
  {const cn=typeof x.className==='string'?x.className:'',as=x.getAttribute('aria-selected'),ac=x.getAttribute('aria-current'),pick=as==='true'||ac&&ac!=='false'||isRow(x)&&ON.test(cn)&&!x.closest('nav,[role=navigation],[role=tablist]');if(isRow(x)||as||ac||ON.test(cn)||cn&&[...x.childNodes].some(c=>c.nodeType===3&&c.data.trim())||/background|outline|border/.test(x.getAttribute('style')||'')){const c=(typeof x.className==='string'?x.className:'').split(/\s+/).filter(z=>z&&!/hover|focus|over$|ripple/i.test(z)).sort().join(' ')+'|'+(x.getAttribute('aria-selected')||'')+(x.getAttribute('aria-current')||'')+'|'+(x.getAttribute('style')||'');if(c!=='||')slots.push([p+'@',pick?'D':'T',c.slice(0,400)]);}
  const al=(t==='IMG'&&x.alt||'')+(x!==e&&x.getAttribute('aria-label')||'');if(al&&seen(x))add(p+'~'+(ZN&&ZN.contains(x)?'≋':''),nb&&nb.contains(x)?'N':'T',al);}
  h=h||isH(x);let s='';for(const c of x.childNodes)if(c.nodeType===3)s+=c.data+' ';
  if(/^[\d,.:\s원]+$/.test(s)&&x.parentElement){const q=T(x.parentElement.innerText,60);if(q.length<=40)s=q;}      // 접속 <b>12</b>명 — 무엇을 센 숫자인지 함께
  if(s.trim()&&seen(x)){const c=nb&&nb.contains(x);add(p+(c?'≈':'')+(ZN&&ZN.contains(x)?'≋':''),h?'H':c?'N':'T',s);}
  let i=0;const go=c=>{i++;if(box===x&&c!==R&&isRow(c)&&peer(c))return;walk(c,p+'/'+i,h);};
  if(x.shadowRoot)for(const c of x.shadowRoot.children)go(c);for(const c of x.children)go(c);};
if(document.body)walk(document.body,'',false);
add('제목','H',document.title.replace(/^\s*[(\[]\d+\+?[)\]]\s*/,''));add('주소','D',location.pathname+location.search);
const ids=[],idn=n=>/(^|_|-)(id|no|num|seq|idx|sn)$/i.test(n.replace(/([a-z])([A-Z])/g,'$1_$2'));
if(e){let a=e,i=0;while(a&&i++<9){for(const[k,v]of Object.entries(a.dataset||{})){add('data'+i+k,'D',k+'='+v);if(idn(k)&&/^\d+$/.test(v)&&+v)ids.push([k,v]);}a=par(a);}
  slots.push(['할 일','D',JOB(e)]);
  const f=e.form||up(e,x=>x.tagName==='FORM');if(f){add('양식','D',f.getAttribute('action')+'|'+f.method);for(const x of f.elements)if(x.name&&(x.type==='hidden'||x.readOnly)&&idn(x.name)&&/^\d+$/.test(x.value)&&+x.value)ids.push([x.name,x.value]);}}
// 윗 제목부터 버튼 바로 위 제목까지(큰 제목 › 작은 제목). 떠 있는 창 안이면 그 창의 것만
const d=e&&dlgOf(e),st=[];for(const x of (d||document).querySelectorAll('h1,h2,h3,h4,h5,h6,legend,caption,[role=heading]')){if(e&&!(e.compareDocumentPosition(x)&2)||x.contains(e)||!vis(x))continue;const t=T(x.innerText,600);if(!t)continue;
  if(R&&(box.contains(x)&&!R.contains(x)||st.length))continue;const l=/^H\d/.test(x.tagName)?+x.tagName[1]:+(x.getAttribute('aria-level')||7);while(st.length&&st[st.length-1][0]>=l)st.pop();st.push([l,t]);}
let near='';if(e){let a=par(e),i=0;while(a&&i++<5&&a!==document.body&&a!==document.documentElement){if(T(a.innerText,1600).length>1500)break;const t=sansBtns(a,1500);if(t.length>3){near=t;break;}a=par(a);}}
const ck=[...document.querySelectorAll('input[type=checkbox]:checked,input[type=radio]:checked')].slice(0,80).map(c=>rowOf(c)||labels(c)[0]||c.value);
// 누구(무엇)인지 알려 주는 것: 둘레 입력칸의 값 · 고른 줄 · 이름표와 값 · 「○○ 님」
const who=[],put=t=>{t=T(t,300);if(t&&who.length<12&&!who.some(w=>w.includes(t)))who.push(t);};
if(e&&!R){let a=par(e),i=0,fs=[];while(a&&i++<6&&a!==document.body&&!fs.length){fs=[...a.querySelectorAll('input,textarea,select')].filter(x=>(isText(x)||x.tagName==='SELECT')&&vis(x)&&!sens(x)&&!isSearch(x)&&x!==e&&(x.value||'').trim());a=par(a);}
  for(const x of fs.slice(0,8)){const l=side(x)[0]||labels(x)[0]||'';put((l.length<=20?l+' ':'')+(x.tagName==='SELECT'?[...x.selectedOptions].map(o=>o.text).join(','):T(x.value,200)));}
  const rows=[...document.querySelectorAll('tr,li,[role=row],[role=option],[aria-selected]')].filter(x=>vis(x)&&!x.contains(e)),bg=x=>getComputedStyle(x).backgroundColor;
  const on=rows.filter(x=>x.getAttribute('aria-selected')==='true'||ON.test(typeof x.className==='string'?x.className:'')&&!x.closest('nav,[role=navigation],[role=tablist]')
    ||x.parentElement&&!x.matches(':hover')&&x.parentElement.children.length>1&&[...x.parentElement.children].filter(y=>y!==x&&y.tagName===x.tagName&&bg(y)===bg(x)).length===0&&!/^rgba\(0, 0, 0, 0\)$/.test(bg(x))&&!x.querySelector('th'));
  for(const x of on.slice(0,3))put('고른 줄 '+T(x.cells?[...x.cells].map(c=>T(c.innerText)).filter(Boolean).join(' '):x.innerText,200));
  const LB=/^(이름|성함|성명|회원\s*명|회원|고객\s*명?|아이디|닉네임|받는\s*(분|사람)|보낸\s*(분|사람)|주문\s*번호|회원\s*번호|번호|상품\s*명?|제목|name|id|user|order)\s*[:：]?$/i;
  let m=0;for(const x of document.querySelectorAll('dt,th,td,label,span,b,strong,p,div')){if(m>=3||x.children.length||!LB.test(T(x.innerText,30))||!vis(x))continue;const y=x.nextElementSibling;if(y&&!/^(INPUT|SELECT|TEXTAREA)$/.test(y.tagName)&&T(y.innerText)&&T(y.innerText).length<=120){put(T(x.innerText)+' '+T(y.innerText));m++;}}
  if(!who.length)for(const x of document.querySelectorAll('p,div,span,b,strong,h1,h2,h3,h4,li,td')){const t=T(x.innerText,60);if(t.length<=40&&/\S\s*(님|씨)(\s|$|[은는이가을를의께])/.test(t)&&vis(x)&&!x.contains(e)){put(t);break;}}}
return{gone:!!e&&!e.isConnected,rowx:RW,unsure:!!RW&&RW.sure!==true&&(RW.sure||'none'),who,slots,ids,heads:st.map(x=>x[1]),near,row:R?shown(R,e):'',checked:ck};}"""

# 표를 다시 그려 버튼이 새것이 됨: 이름이 같은 버튼들 [보낼 값까지 똑같은가, 그 줄의 글]. 고르는 것은 _renew
SIGN = r"""const sign=e=>{const r=up(e,a=>a!==e&&isRW(a));let c=e,d=[],i=0;while((c=par(c))&&i++<6)d.push(JSON.stringify(c.dataset||{}));return[kind(e),labels(e),JSON.stringify(sendOf(e)),r?d.slice(0,2):d,r&&!rowIn(e)?sansBtns(r,1500):'',r?T(shown(r,e),1500):''];};"""
SIGN_JS = "(e)=>{const arg=null;" + LIB + ROWX + SIGN + "return JSON.stringify(sign(e));}"
FIND_JS = "(want)=>{const arg=null;" + LIB + ROWX + SIGN + r"""const k=JSON.parse(want),els=[...document.querySelectorAll('button,a,input,select,textarea,[role=button],[onclick]')].filter(e=>vis(e)&&kind(e)===k[0]&&(labels(e)[0]||'')===(k[1][0]||''));
return{els,info:els.map(e=>{const s=sign(e);return[JSON.stringify(s.slice(0,5))===JSON.stringify(k.slice(0,5)),s[5]];})};}"""

SCROLL_JS = r"""(d)=>{const c=[document.scrollingElement,...document.querySelectorAll('*')].filter(e=>e&&e.scrollHeight>e.clientHeight+40&&e.clientHeight>120&&(e===document.scrollingElement||/(auto|scroll)/.test(getComputedStyle(e).overflowY)));
 let best=c[0]===document.scrollingElement?c[0]:null;if(!best)best=c.sort((a,b)=>b.clientHeight*b.clientWidth-a.clientHeight*a.clientWidth)[0];
 if(!best)return false;const y=best.scrollTop;best.scrollTop=y+d*Math.round((best===document.scrollingElement?innerHeight:best.clientHeight)*0.85);return Math.abs(best.scrollTop-y)>2;}"""

# 사진에서 가릴 것: 글자 칸 전부, 검색칸만 빼고. 그림자 안(shadow) 칸은 차례를 못 믿어 통째로
TEXT_CSS = 'input:not([type=button]):not([type=submit]):not([type=reset]):not([type=image]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=range]):not([type=color]), textarea, [contenteditable]:not([contenteditable=false]), [role=textbox], [role=searchbox]'
MASK_JS = "(arg)=>{" + LIB + r"""
const all=[...document.querySelectorAll(arg.css)];
let shadow=false,n=0;for(const e of document.querySelectorAll('*')){if(n++>20000){shadow=true;break;}if(e.shadowRoot&&e.shadowRoot.querySelector('input,textarea,[contenteditable]')){shadow=true;break;}}
return{n:all.length,show:shadow?[]:all.map((e,i)=>isSearch(e)?i:-1).filter(i=>i>=0)};}"""

# 사람이 이 크롬 창을 직접 만졌다는 신호(진짜 입력만) + 진짜 입력 하나를 화면이 처리한 앞뒤 시각(m: 시작·끝)과 그 안에서 보내진 양식의 주소(d).
# 화면은 한 번에 한 가지 일만 하므로, 그 앞뒤 시각 안에 나온 요청은 그 입력이 낸 것이다. 이름은 켤 때마다 새로 지어 페이지가 흉내 내지 못하게 바로 숨긴다
HUMAN_JS = r"""(()=>{const f=globalThis['%s'];if(!f)return;try{delete globalThis['%s'];}catch(x){}if(top===self)f('b');let t=0;
const N=Date.now.bind(Date),A=addEventListener.bind(globalThis),MC=MessageChannel;let i=0,cur=0;
const g=e=>{if(!e.isTrusted)return;const n=N();if(n-t<120)return;t=n;f('h');};for(const k of['pointerdown','keydown','touchstart'])A(k,g,{capture:true,passive:true});
const w=e=>{if(!e.isTrusted||e.type==='submit'&&cur)return;const k=++i;cur=k;f('m',k,N(),0);const c=new MC();c.port1.onmessage=()=>{if(cur===k)cur=0;f('m',k,0,N());c.port1.close();};c.port2.postMessage(0);};
for(const k of['pointerdown','pointerup','mousedown','mouseup','click','keydown','keypress','keyup','submit'])A(k,w,{capture:true,passive:true});
// 화면을 만짐(누르기·넣기·고르기). 마우스 움직임·넘기기(바퀴·막대·넘기는 글쇠)는 아님
const hit=e=>{if(!e.isTrusted)return;const x=e.target,tx=x&&(/^(INPUT|TEXTAREA|SELECT)$/.test(x.tagName)||x.isContentEditable);
  if(e.type==='mousedown'&&(e.clientX>=document.documentElement.clientWidth||e.clientY>=document.documentElement.clientHeight))return;
  if(e.type==='keydown'&&(/^(Shift|Control|Alt|Meta|CapsLock|NumLock|F\d+|Escape)$/.test(e.key)||!tx&&/^Page(Up|Down)$/.test(e.key)))return;f('t');};
for(const k of['mousedown','click','keydown','input','change','drop'])A(k,hit,{capture:true,passive:true});
A('formdata',e=>{if(!cur)return;let u='';try{const s=document.activeElement;u=String(new URL(HTMLFormElement.prototype.getAttribute.call(e.target,'action')||location.href,document.baseURI));f('d',cur,u,(s&&s.formAction&&s.form===e.target&&s.hasAttribute('formaction'))?s.formAction:'');}catch(x){}},true);})()"""

# 고르기를 이 안에서 하고 앞뒤 시각을 잰다(✅ 받은 고르기에만)
HITS_JS = "()=>{const s={n:0,c:0},f=e=>{if(e.isTrusted){s.n++;s.c+=e.type==='click';}};for(const k of ['pointerdown','mousedown','click'])addEventListener(k,f,true);setTimeout(()=>{for(const k of ['pointerdown','mousedown','click'])removeEventListener(k,f,true);},8000);return s;}"
PICK_JS = r"""(e,v)=>{const a=Date.now();const o=[...e.options].find(x=>x.value===v[0]&&(v[0]||x.text.replace(/\s+/g,' ').trim()===v[1]));if(!o)throw new Error('no option');
o.selected=true;e.dispatchEvent(new Event('input',{bubbles:true,composed:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return[a,Date.now()];}"""


VIEW_SAY = "이 판에서는 누르지 않습니다(보기 전용). 어디를 누르면 되는지 본부장님께 알려 드리고, 하셨다고 하면 browser_look 으로 이어서 보세요."
OPEN_TRIES = 2       # 창 열기가 이만큼 이어서 안 되면 멈추고 까닭 한 줄
LOCKED_RX = re.compile(r"(?i)ProcessSingleton|SingletonLock|profile appears to be in use|existing browser session|already in use|exitCode=21\b")
OPEN_FAIL, OPEN_HINT = "사이트가 열리지 않습니다", "주소가 맞는지, 인터넷이 되는지 봐 주세요"


# 「사람인지 확인」 에서 막힌 화면인가. 문의 양식 옆에 늘 붙어 있는 작은 확인 칸은 막힌 것이 아니므로, 그림 고르기 창이 떴거나 화면에 그것뿐일 때만
CHECK_JS = r"""()=>{const big=(e,w,h)=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return r.width>=w&&r.height>=h&&r.bottom>0&&r.top<innerHeight&&c.visibility!=='hidden'&&c.display!=='none'&&c.opacity!=='0';};
const up=e=>{for(let a=e;a;a=a.parentElement){const c=getComputedStyle(a);if(c.visibility==='hidden'||c.display==='none'||c.opacity==='0')return false;}return true;};
const fs=[...document.querySelectorAll('iframe')].map(e=>[e,String(e.src||'')]),tx=(document.body?document.body.innerText:'').trim(),few=tx.length<900;
if(/(^|\.)google\.[a-z.]+$/.test(location.hostname)&&location.pathname.startsWith('/sorry'))return true;
if(fs.some(([e,s])=>/recaptcha\/(api2|enterprise)\/bframe|hcaptcha\.com.*frame=challenge|captcha-delivery\.com/.test(s)&&big(e,200,200)&&up(e)))return true;
if(few&&fs.some(([e,s])=>/recaptcha\/(api2|enterprise)\/anchor|hcaptcha\.com|challenges\.cloudflare\.com/.test(s)&&big(e,60,30)&&up(e)&&!/size=invisible/.test(s))&&!document.querySelector('textarea:not([name*=captcha]):not([name*=turnstile]):not([style*="display: none"]),input[type=password]'))return true;
return few&&/^(just a moment|잠시만 기다리십시오|attention required|사람인지 확인)/i.test(document.title.trim());}"""


LINK_RX = re.compile(r"ws://127\.0\.0\.1:\d{1,5}/cdp/[\w-]+")


LINK_KEY = os.environ.pop("CHASEONU_LINK_KEY", "")      # 앱이 이 프로세스에만 준 열쇠. 이 아래에서 켜는 것에는 넘어가지 않는다
# 확인 카드가 켜져 있을 때: 보내기 양식이 새 탭으로 가면 붙잡기 전에 나가 버린다 → 같은 탭에서 열리게 해 평소처럼 카드가 뜨게 한다
SAME_JS = r"""()=>{const W=window,out=t=>{t=String(t||'').trim();if(!t||/^_(self|top|parent)$/i.test(t))return false;if(/^_blank$/i.test(t))return true;
  for(let w=W;;w=w.parent){try{if([...w.document.querySelectorAll('iframe,frame')].some(f=>f.name===t)||w.name===t)return false;}catch(x){}if(w===w.parent)break;}return true;};
const put=(f,b)=>/^(get|dialog)$/i.test((b&&b.getAttribute('formmethod'))||f.getAttribute('method')||'get')?null:(b&&b.hasAttribute('formtarget')?b.getAttribute('formtarget'):f.getAttribute('target')||'');
const far=[...document.forms].some(f=>out(put(f))||[...f.elements].some(b=>b.hasAttribute('formtarget')&&out(put(f,b))));
if(W.__cs_same){W.__cs_same.t=Date.now();return far;}const S={t:Date.now()};Object.defineProperty(W,'__cs_same',{value:S});
addEventListener('submit',e=>{const f=e.target,b=e.submitter;if(Date.now()-S.t>7000||!out(put(f,b)))return;      // 차선우가 누른 때만, 새 창으로 가는 것만(안쪽 창으로 보내는 양식은 그대로)
  const o=b&&b.hasAttribute('formtarget')?[b,'formtarget']:[f,'target'],was=o[0].getAttribute(o[1]);o[0].setAttribute(o[1],'_self');setTimeout(()=>o[0].setAttribute(o[1],was),0);},true);return far;}"""


def sorry_query(url: str) -> str:
    """구글이 막은 화면이면 찾으려던 말(없으면 빈 글)."""
    try:
        p = urllib.parse.urlsplit(url)
        if not p.path.startswith("/sorry"):
            return ""
        c = (urllib.parse.parse_qs(p.query).get("continue") or [""])[0]
        return (urllib.parse.parse_qs(urllib.parse.urlsplit(c).query).get("q") or [""])[0][:200]
    except ValueError:
        return ""


class Canceled(Exception):
    pass


class Browser(points.Points, threading.Thread):
    """브라우저 전용 작업 스레드 하나. 다른 스레드는 run(fn, ctx) 로 일을 맡기고 기다린다."""

    def __init__(self, a):
        super().__init__(name="browser", daemon=True)
        self.a = a
        self.root, self.prof = chrome_profile.split(a.profile_dir)      # 13판 ㉖: 사용자 데이터 폴더 + (적으셨으면) 프로필 이름
        self.fronted = ""
        self.link_url = getattr(a, "link", "") or ""      # 결정 54: 차선우 전용 크롬에 잇는 자리(비면 예전처럼 창을 띄운다)
        self.view = getattr(a, "act", 0) not in (1, True)      # 보기 전용(기본): 누르기·넣기·고르기를 스스로 거절
        self.q: queue.Queue = queue.Queue()
        self.pw = self.ctx = self.page = None
        self.frames = []            # [(frame, JSHandle, {n: i}, info)]
        self.items: dict = {}       # n → (frame, handle, i, info)
        self.next_n = 1
        self.notes: list = []
        self.blocked = None
        self.accept = None
        self.free = False           # 확인 카드가 꺼져 있나(결정 32, 앱이 부를 때마다 _free 로 넘긴다): 세우지 않고 그냥 보내고, 광고 서버만 막는다
        self.busy = False
        self.new_pages: list = []
        self.dls: list = []
        self.crashed: list = []
        self.hidden: list = []      # 비밀번호 칸에 넣은 값(기억 안에만)
        self.pw_keys: list = []     # 한 번이라도 비밀번호 칸이던 칸(화면 주소·이름·이름표) — 「보기」 로 바뀌어도 계속 비밀 칸
        self.reopened = False
        self.ever = False
        self.gone = False           # 크롬이 스스로 「닫혔다」 고 알렸나
        self.noopen = False         # 이번 일에서는 창을 새로 열지 않음(앱이 카드를 기다리는 동안)
        self.ctx_cancel = None
        # 나가는 요청 붙잡기
        self.net = None             # 크롬 전체를 보는 통로
        self.act = None             # 크롬 손의 마지막 동작 {id, kind, label, ok(✅ 받음), no(취소함), t}
        self.act_n = 0
        self.actor = None           # 마지막으로 크롬을 움직인 쪽: None | "hand" | "human"
        self.hand_t = 0.0           # 크롬 손이 마지막으로 누르거나 넣은 때
        self.human_at: dict = {}    # 탭 → 사람이 그 화면을 만진 때
        self.human_live: dict = {}  # 탭 → 사람이 만졌거나 사람이 한 요청의 답이 온 때
        self.opener: dict = {}      # 탭 → 그 탭을 연 탭
        self.mains: dict = {}       # 탭 → 바깥 화면 번호
        self.owner: dict = {}       # 탭 → "hand" | "human" (없으면 아무도 안 만진 탭)
        self.tids: dict = {}        # 탭 → 크롬이 부르는 번호
        self.hand_docs: set = set()     # 크롬 손이 만진 화면 + 그 손길이 닿을 수 있는 다른 탭(연 창·열린 창·같은 사이트)
        self.human_docs: set = set()    # 사람이 넘긴 새 화면
        self.hand_sites: set = set()    # 크롬 손이 연·만진 사이트
        self.risky: set = set()         # 요청을 세운 적이 있는 탭 — 창을 닫을 때 비워 다음에 저절로 다시 열려 보내지 않게
        self.held: list = []        # 세워 둔 요청
        self.passed_ids: dict = {}  # 보내기로 한 요청 → 무엇이었나(같은 요청이 옮겨 가는 주소를 견주려고)
        self.closed: dict = {}      # 사용자이 닫으신 요청(사이트+주소+방식+작업 이름의 지문) — 값이 바뀌어도, 어떤 ✅ 뒤에도 다시 카드
        self.lost: set = set()      # 카드를 기다리다 끊긴 요청(지문) — 「다시 누를까요」 ✅ 는 이것에 묶인다
        self.book: list = []        # 사용자이 「조회예요」 하신 것(앱이 부를 때마다 넘겨 줌)
        self.back = None            # 창을 켜며 이전 화면을 이어 연 동작
        self.touch_n, self.touches = 0, {}      # 탭 → 마지막으로 만졌거나 넘어간 차례
        self.ids: list = []         # 누르는 순간 버튼에 달린 번호들
        self.checked: list = []     # 누르기 바로 앞에 견준 화면
        self.watch = None           # 지켜보는 카드 [카드, 다음에 볼 때]
        self.arounds: dict = {}     # 카드 → 그때 버튼 둘레의 글(기억 안에만)
        self.nonce = _secrets.token_hex(4)
        self.silent = 0             # 조용히 막은 되풀이 수
        self.ads = self.lost_n = 0  # 여쭙지 않고 막은 광고·추적 요청 수(모두 / 두뇌에게 아직 안 알린 이름 모를 것)
        self.tops: dict = {}        # 탭 → 지금 열리는 화면의 주소
        self.opening, self.clean, self.used = set(), set(), set()      # 크롬 손이 여는 중인 탭 · 연 뒤 아무도 안 만진 탭 · 한 번이라도 만진 탭
        self.far_tab = None         # 파일을 받으려고 잠깐 연 탭(바깥 주소)
        self.left: dict = {}        # 여는 중인 탭 → 떠난 화면의 사이트
        self.waits = 0              # 사람이 누른 화면에 그대로 서 있는 다른 사이트 요청 수(누른 일이 이것을 기다릴 수 있다)
        self.mute: list = []        # 화면이 저절로 내서 카드 없이 세워만 둔 요청
        self.auto: set = set()      # 저절로 나온 추적 꼴 주소
        self.passed: list = []      # 카드 없이 보낸 요청의 까닭(시험·보고용, 기억 안에만)
        self.typed: list = []       # 넣은 글(기억 안에만 — 찾는 글이 바뀌어도 같은 조회로 알아보려고)
        self.seen: dict = {}        # 바로 앞에 본 화면(주소·제목·사진 이름)
        self.answers: list = []     # 보낸 요청에 사이트가 답한 것
        self.init_points(LIB)       # 51판: 자리로 다루기(browser_points)

    # ---------- 줄 서기 ----------
    def run_job(self, fn, ctx, timeout):
        job = {"fn": fn, "ev": threading.Event(), "res": None, "err": None, "skip": False, "ctx": ctx}
        self.q.put(job)
        t0 = time.time()
        while not job["ev"].wait(0.1):
            if ctx is not None and ctx.cancelled.is_set():
                job["skip"] = True
                raise base.ToolError("본부장님이 멈췄습니다.", "멈춤", {"canceled": True})
            if time.time() - t0 > timeout:
                job["skip"] = True
                raise base.ToolError("화면이 오래 대답하지 않습니다. 잠시 뒤 다시 보세요.", "화면이 대답하지 않음")
        if job["err"] is not None:
            raise job["err"]
        return job["res"]

    def run(self):
        while True:
            job = self._next_job()
            if job is None:
                self._close()
                return
            if job["skip"]:
                job["ev"].set()
                continue
            self.ctx_cancel = job["ctx"].cancelled if job["ctx"] is not None else None
            try:
                job["res"] = job["fn"](job)
            except base.ToolError as e:
                job["err"] = e
            except Canceled:
                job["err"] = base.ToolError("본부장님이 멈췄습니다.", "멈춤", {"canceled": True})
            except Exception as e:  # noqa — 오류 종류만(화면 글·주소 없음)
                job["err"] = self._plain_error(e)
            finally:
                self.busy = False
                self.accept = None
                self.ctx_cancel = None
                job["ev"].set()

    def _next_job(self):
        """일이 올 때까지 기다림. 요청을 세우는 동안에는 쉬는 때도 크롬의 알림을 계속 받아야 한다(안 받으면 사람이 쓰는 화면까지 멈춘다)."""
        while self.net is not None and self.ctx is not None:
            try:
                return self.q.get_nowait()
            except queue.Empty:
                pass
            try:
                p = next((x for x in self.ctx.pages if not x.is_closed() and x not in self.crashed), None)
                if p is None:
                    break
                p.wait_for_timeout(40)
                for x in [x for x in self.mute if x["ping"] and time.time() - x["t"] > 1]:
                    self.mute.remove(x)
                    self._stop(x["rid"])
                if self.watch and time.time() >= self.watch[1]:
                    self._watch_card()
            except Exception:  # noqa — 창이 닫힘: 다음 일이 올 때 스스로 다시 연다
                break
        return self.q.get()

    def shutdown(self):
        self.q.put(None)
        self.join(timeout=12)

    @staticmethod
    def _plain_error(e):
        n, m = type(e).__name__, str(e)
        if "ERR_CERT" in m:
            return base.ToolError("사이트가 열리지 않습니다. 사이트의 안전 인증서가 맞지 않습니다.", OPEN_FAIL, {"hint": "사이트의 안전 인증서가 맞지 않습니다. 주소를 다시 봐 주세요"})
        if "ERR_" in m or "goto" in m:
            return base.ToolError("사이트가 열리지 않습니다. " + OPEN_HINT + ".", OPEN_FAIL, {"hint": OPEN_HINT})
        if "intercepts pointer events" in m:
            return base.ToolError("다른 창이 위를 덮고 있어 누르지 못했습니다. 화면을 다시 보고 그 창부터 닫으세요.", "다른 창이 덮음")
        if n == "TimeoutError":
            return base.ToolError("화면이 제때 움직이지 않아 하지 못했습니다. browser_look 으로 다시 보세요.", "화면이 움직이지 않음")
        return base.ToolError("크롬 손에서 오류가 났습니다(" + n + "). browser_look 으로 다시 보세요.", "화면 오류")

    def check_cancel(self):
        if self.ctx_cancel is not None and self.ctx_cancel.is_set():
            raise Canceled()

    # ---------- 창 ----------
    def _alive(self) -> bool:
        """지금 창이 정말 살아 있나. 한 번 삐끗했다고(탭이 닫히는 중·화면이 넘어가는 중) 닫혔다고 보지 않는다 — 크롬이 닫혔다고 알렸거나 세 번 다 안 될 때만."""
        for k in range(3):
            if self.ctx is None:
                return False
            if self.gone:
                break
            if self._look_alive():
                return True
            if k < 2:
                time.sleep(0.25)
        self._close()
        return False

    def _look_alive(self) -> bool:
        try:
            pages = [p for p in self.ctx.pages if not p.is_closed()]
            if not pages:
                raise RuntimeError("no page")
            pages[-1].wait_for_timeout(1)      # 밀린 알림(창 닫힘·새 탭·내려받기)을 먼저 받는다
            if self.ctx is None:
                return False
            if self.crashed:                       # 죽은 탭은 버리고 같은 주소를 새 탭으로
                dead, self.crashed = self.crashed, []
                for p in dead:
                    u = p.url
                    np = self.ctx.new_page()
                    self.owner[np] = "hand"
                    p.close()
                    if rules.host_key(u):
                        np.goto(u, wait_until="commit", timeout=20000)
                    self.page = np
                self.reopened = True
            if self.page is None or self.page.is_closed():
                self.page = [p for p in self.ctx.pages if not p.is_closed()][-1]
            return True
        except Exception:  # noqa — 사람이 창을 닫음·크롬이 꺼짐·못 살리는 탭
            return False

    def _busy_profile(self) -> bool:
        """전용 프로필을 다른 크롬이 쓰고 있나(보기만 — 잠금 파일을 지우지도, 그 크롬을 끄지도 않는다)."""
        d = self.root
        try:
            if os.name == "nt":                     # 크롬이 켜져 있는 동안만 있고, 그동안은 아무도 못 연다
                p = os.path.join(d, "lockfile")
                if not os.path.exists(p):
                    return False
                try:
                    with open(p, "r+b"):
                        return False
                except PermissionError:
                    return True
            host, _, pid = os.readlink(os.path.join(d, "SingletonLock")).rpartition("-")
            if host != socket.gethostname():
                return False
            os.kill(int(pid), 0)
            return True
        except PermissionError:
            return True
        except (OSError, ValueError):
            return False

    def _cant_open(self, why: str, raw: str = ""):
        """안 뜬 까닭 한 줄: 프로필 잠김 / 그 밖의 원문."""
        if why in chrome_profile.LINE:
            line, hint = chrome_profile.LINE[why]
        elif why == "locked":
            line, hint = "크롬 손 전용 크롬이 다른 창으로 이미 열려 있습니다", "로그인하실 때 여신 그 크롬 창을 닫으신 뒤 「다시 열기」 를 눌러 주세요"
        else:
            line, hint = "크롬이 열리지 않습니다", "크롬 창을 모두 닫고 「다시 열기」를 눌러 주세요. 그래도 안 되면 컴퓨터를 껐다 켜 주세요"
        return base.ToolError(f"{line}. {hint}.", line, {"open_fail": why, "hint": hint, "raw": raw[:1500]})

    @staticmethod
    def _raw_line(e) -> str:
        """펼쳐 볼 원문: 크롬이 실제로 남긴 말([err] 줄)을 먼저, 그다음 도구가 알린 첫 줄."""
        m = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
        said = [re.sub(r"^.*?\[err\]\s*", "", x).strip() for x in m.splitlines() if "[err]" in x]
        ls = [x.strip() for x in m.splitlines() if x.strip() and not re.match(r"^[=\s-]+$|^(Call log|Browser logs)", x.strip())]
        return "\n".join(dict.fromkeys([x for x in said if x][:12] + [type(e).__name__ + " · " + (ls[0] if ls else "")]))

    def _close(self):
        self.gone = False
        ctx, pw, self.ctx, self.pw, self.page = self.ctx, self.pw, None, None, None
        self.items, self.frames = {}, []
        for x in self.held:
            x["dead"] = True                      # 창과 함께 사라진 요청 — 몰래 다시 보내지 않고 「다시 누를까요」 로 알린다
        for x in self.held:
            if self.net is not None:
                self._stop(x["rid"])
        if self.net is not None:
            self._mute_off()
        risky = set(self.risky)
        self.old_ways.clear()
        self.eye = self.chooser = self.hears = None
        self.net, self.owner, self.tids = None, {}, {}
        for d in (self.human_at, self.human_live, self.opener, self.mains, self.tops, self.hand_docs, self.human_docs, self.hand_sites, self.risky, self.passed_ids, self.opening, self.clean, self.used, self.auto, self.mute, self.left):
            d.clear()
        self.act = None
        if ctx is not None:
            try:
                pages = ctx.pages
                if pages:
                    pages[-1].wait_for_timeout(50)
                self._save_downloads()
                for p in pages:
                    if p in risky and not p.is_closed():      # 열리자마자 보내는 화면이 다음에 켤 때 카드보다 먼저 보내지 않게
                        p.goto("about:blank", wait_until="commit", timeout=3000)
            except Exception:  # noqa
                pass
            try:
                if not self.link_url:              # 차선우 전용 크롬은 본부장님 것 — 닫지 않고 손만 뗀다
                    ctx.close()
            except Exception:  # noqa
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:  # noqa
                pass

    def ensure(self):
        """창이 떠 있으면 그대로, 없거나 사람이 닫았으면 스스로 (다시) 연다."""
        if self._alive():
            return
        if self.noopen:                        # 카드가 ✅ 를 기다리는 동안에는 창을 새로 열지 않는다
            raise base.ToolError("승인을 기다리는 중이라 크롬 창을 새로 열지 않았습니다.", "승인 기다리는 중", {"waiting": True})
        was = self.ever                        # 앞서 한 번 떠 있던 창이면 「다시 열었습니다」 한 줄
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:  # noqa
            if not isinstance(e, ModuleNotFoundError):         # 깔려 있는데 못 읽음 — 다시 깔아도 같으므로 원문을 보인다
                raise self._cant_open("other", self._raw_line(e))
            raise base.ToolError("크롬을 움직이는 묶음(playwright)이 아직 없습니다. 앱이 설치 카드를 띄웁니다.", "설치 필요",
                                 {"needs_install": "playwright", "python": sys.executable})
        if self.link_url:
            return self._ensure_link(sync_playwright, was)
        bad = chrome_profile.problem(self.root, self.prof, bool(getattr(self.a, "profile_new", 1)))
        if bad:                                # 크롬을 켜 보지도, 폴더를 만들지도 않는다
            raise self._cant_open(bad, self.a.profile_dir)
        os.makedirs(self.root, exist_ok=True)
        os.makedirs(self.a.download_dir, exist_ok=True)
        opts = {"headless": bool(self.a.headless), "args": ["--restore-last-session"], "chromium_sandbox": bool(self.a.sandbox),
                "accept_downloads": True, "timeout": 40000, "locale": "ko-KR", "service_workers": "block"}
        if self.a.headless:
            opts["viewport"] = {"width": 1360, "height": 900}
        else:
            opts["no_viewport"] = True
            opts["args"].append("--start-maximized")
        if self.prof:                          # 적으신 그 프로필만(같은 폴더의 다른 계정 프로필은 열지 않는다)
            opts["args"].append(f"--profile-directory={self.prof}")
        ways = [{"executable_path": self.a.executable}] if self.a.executable else [{"channel": "chrome"}] + ([] if self.prof else [{}])      # 쓰시던 크롬 프로필을 다른 판 크로미움으로 열지 않는다
        for _ in range(16):                    # 방금 닫은 창이 프로필을 아직 잡고 있을 때(최대 8초). 잠긴 채로 띄우면 그 크롬에 빈 창만 자꾸 생긴다
            if not self._busy_profile():
                break
            self.check_cancel()
            time.sleep(0.5)
        else:
            raise self._cant_open("locked")
        self.gone = False
        try:
            self.pw = sync_playwright().start()
        except Exception as e:  # noqa
            raise self._cant_open("other", self._raw_line(e))
        last, missing, fails, locked = None, 0, 0, False
        for w in ways:
            while fails < OPEN_TRIES and not locked:
                try:
                    self.ctx = self.pw.chromium.launch_persistent_context(self.root, **opts, **w)
                    break
                except Exception as e:  # noqa
                    last = e
                    m = str(e)
                    if re.search(r"(?i)executable doesn't exist|is not found at|ENOENT", m):
                        missing += 1
                        break
                    fails += 1
                    locked = bool(LOCKED_RX.search(m)) or self._busy_profile()
                    if fails < OPEN_TRIES and not locked:
                        time.sleep(1.5)
            if self.ctx is not None:
                break
        if self.ctx is None:
            try:
                self.pw.stop()
            except Exception:  # noqa
                pass
            self.pw = None
            if missing == len(ways):
                raise base.ToolError("이 컴퓨터에서 크롬을 찾지 못했습니다. 앱이 설치 카드를 띄웁니다.", "설치 필요",
                                     {"needs_install": "chromium", "python": sys.executable})
            raise self._cant_open("locked" if locked else "other", self._raw_line(last))
        self.ctx.set_default_timeout(8000)
        me = self.ctx
        self.ctx.on("close", lambda *_: setattr(self, "gone", True) if self.ctx is me else None)
        self.ctx.on("page", self._on_page)
        self.ctx.on("dialog", self._on_dialog)
        for p in self.ctx.pages:
            self._hook(p)
        if self.a.hold:
            self._watch_net()
        for _ in range(15):                    # 이전 세션의 탭이 이어서 열리기를 잠깐 기다림
            if any(p.url not in ("", "about:blank") for p in self.ctx.pages):
                break
            self.ctx.pages[-1].wait_for_timeout(100)
        real = [p for p in self.ctx.pages if p.url not in ("", "about:blank")]
        self.page = real[-1] if real else self.ctx.pages[-1]
        if real and self.net is not None:
            self._reopen(real)
        if real:
            for p in list(self.ctx.pages):
                if p.url in ("", "about:blank"):
                    try:
                        p.close()
                    except Exception:  # noqa
                        pass
            self._settle(first=True)
        self.new_pages = []
        self.reopened = was
        self.ever = True

    def _ensure_link(self, sync_playwright, was):
        """결정 54: 본부장님이 로그인해 두신 차선우 전용 크롬에 앱의 중계(chrome_link.py)로 잇는다. 새 창을 따로 띄우지 않고, 안 이어지면 까닭 한 줄로 멈춘다."""
        os.makedirs(self.a.download_dir, exist_ok=True)
        u = urllib.parse.urlsplit(self.link_url)
        if not LINK_RX.fullmatch(self.link_url):      # 이 컴퓨터 안의 앱 중계만. 바깥이나 다른 조종 자리에는 붙지 않는다
            raise base.ToolError("차선우 크롬과 연결이 끊겼습니다. 앱을 한 번 껐다 켜 주세요.", "차선우 크롬과 연결이 끊겼습니다", {"open_fail": "link", "hint": "앱을 한 번 껐다 켜 주세요"})
        try:
            q = urllib.request.Request(f"http://{u.netloc}/ready", headers={"X-Key": LINK_KEY})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=45) as r:
                d = json.loads(r.read().decode("utf-8"))
        except (OSError, ValueError):
            d = {"ok": False, "line": "차선우 크롬과 연결이 끊겼습니다", "hint": "앱을 한 번 껐다 켜 주세요"}
        if not d.get("ok"):
            raise base.ToolError(f"{d['line']}. {d['hint']}.", d["line"], {"open_fail": "link", "hint": d["hint"]})
        self.gone = False
        self.link_url = f"ws://{u.netloc}/cdp/{d['once']}"      # 한 번 쓰면 버려지는 자리
        try:
            self.pw = sync_playwright().start()
            br = self.pw.chromium.connect_over_cdp(self.link_url, timeout=20000)
            self.ctx = me = br.contexts[0]
            br.on("disconnected", lambda *_: setattr(self, "gone", True) if self.ctx is me else None)
            self.ctx.set_default_timeout(8000)
            self.ctx.on("page", self._on_page)
            self.ctx.on("dialog", self._on_dialog)
            for p in self.ctx.pages:
                self._hook(p)
            if self.a.hold:
                self._watch_net()
            pages = [p for p in self.ctx.pages if not p.is_closed()]
            self.page = pages[-1] if pages else self.ctx.new_page()
            for p in pages or [self.page]:
                self.owner.setdefault(p, "hand")
        except base.ToolError:
            raise
        except Exception as e:  # noqa
            self._close()
            raise base.ToolError("차선우 크롬과 연결이 끊겼습니다. 「다시 잇기」 를 눌러 주세요.", "차선우 크롬과 연결이 끊겼습니다", {"open_fail": "link", "hint": "「다시 잇기」 를 눌러 주세요", "raw": re.sub(r"/cdp/[\w-]+", "/cdp/", self._raw_line(e))[:1500]})
        self.new_pages = []
        self.reopened = False
        self.ever = True

    def human_check(self) -> str:
        """지금 화면이 「사람인지 확인」 에서 막혀 있나: "" 아님 · "go" 막힘 · "?" 넘어가는 중이라 모름. 보기만 한다 — 풀거나 피해 가지 않는다."""
        try:
            return "go" if self.page.evaluate(CHECK_JS) else "" if self.page.evaluate("document.readyState") != "loading" else "?"
        except Exception:  # noqa — 넘어가는 중
            return "?"

    def t_human(self, args):
        """앱이 속으로 물음: 본부장님이 누르셨나. 창을 새로 열거나 화면을 만지지 않는다."""
        if self.ctx is None or self.gone or self.page is None or self.page.is_closed():
            return {"text": "", "structured": {"gone": True}}
        self.page.wait_for_timeout(1)
        return {"text": "", "structured": {"human": bool(self.human_check())}}

    def _reopen(self, pages):
        """이어 열린 화면은 붙잡기를 켜기 전에 열려 그 화면의 요청이 붙잡히지 않는다 → 같은 주소를 한 번 새로 연다. 크롬 손이 연 것으로 본다."""
        self.act = self.back = self._new_act("browser_open", "이전 화면 이어 열기")
        for p in pages:
            self.owner[p] = "hand"
            self.hand_sites.add(rules.site_of(p.url))
        for p in pages:
            try:
                p.goto(p.url, wait_until="commit", timeout=20000)
            except Exception:  # noqa — 안 열리면 그 화면 그대로(다음 보기에서 드러남)
                pass

    def _on_page(self, p):
        self._hook(p)
        self.new_pages.append(p)
        op = p.opener()
        if op is not None:
            self.opener[p] = op
        if self.actor == "human" and not self.busy or self.view and op is not None and self.human_at.get(op, 0) > self.hand_t:
            self.owner[p] = "human"
            if op in self.hand_docs:
                self.hand_docs.add(p)          # 크롬 손이 만진 화면이 연 창은 누가 열었는지 증명할 수 없다
            else:
                self.human_at[p] = self.human_live[p] = time.time()
        elif self.act is not None and (self.busy or time.time() - self.act["t"] < 30 or p.opener() is not None):
            self.owner[p] = "hand"

    def _hook(self, p):
        p.on("download", lambda d: self.dls.append(d))
        at = [p.url.split("#")[0]]

        def moved(f):
            if f is p.main_frame and f.url.split("#")[0] != at[0]:      # 화면 안에서 주소만 바꾸는 사이트도
                at[0] = f.url.split("#")[0]
                self._touched(p)
        p.on("framenavigated", moved)
        p.on("domcontentloaded", lambda *_: self._on_doc(p))
        p.on("crash", lambda *_: self.crashed.append(p))        # 탭 하나만 죽음(메모리 부족 등)

    def _on_doc(self, p):
        """새 화면이 열림."""
        if self.act is not None and self.act["page"] is p:
            self.act["fresh"] = True
        self._touched(p)

    def _on_move(self, p):
        """그 탭이 새 화면으로 넘어가기 시작함. 사람이 방금 만져서 넘어가는 것이면 사람의 화면, 아니면 사람이 만졌다는 표시를 지운다(새 화면을 다시 만지셔야 사람 것)."""
        if (self.view or not self.busy and self.actor == "human") and time.time() - self.human_live.get(p, 0) < 1 and self.human_at.get(p, 0) > self.hand_t:
            self.hand_docs.discard(p)
            self.human_docs.add(p)
            return
        self.human_docs.discard(p)
        self._mute_off(p)
        self.human_at.pop(p, None)
        if not self.linked(p) & self.hand_docs - {p}:      # 크롬 손이 연 새 화면 하나뿐 = 열기만 한 화면
            self.hand_docs.discard(p)

    def linked(self, p) -> set:
        """그 탭과 서로 닿을 수 있는 탭들: 연 창·열린 창으로 이어지거나 같은 사이트(함께 쓰는 저장소·방송·메시지)."""
        out, todo = {p}, [p]
        pages = [x for x in self.ctx.pages if not x.is_closed()]
        while todo:
            a = todo.pop()
            for b in pages:
                if b not in out and (self.opener.get(b) is a or self.opener.get(a) is b or rules.site_of(a.url) and rules.site_of(a.url) == rules.site_of(b.url)):
                    out.add(b)
                    todo.append(b)
        return out

    def _on_dialog(self, d):
        try:
            typ, msg = d.type, rules.norm(d.message)[:300]
            if typ == "alert":
                d.accept()
                if self.busy:
                    self.notes.append(f"알림창: 「{self.hide(msg)}」 (읽고 닫음)")
                return
            if typ == "beforeunload":
                msg = BEFOREUNLOAD_MSG
            seen = self.busy and self.accept is not None and self.accept[0] == typ and self.accept[1] in (msg, self.hide(msg))
            if seen or self.busy and self.free or (self.busy and self.act is not None and self.act["ok"] and typ in ("confirm", "beforeunload")):
                self.accept = None            # 사용자이 이 문구를 보고 ✅ 하셨거나, 이미 ✅ 받은 동작이 되묻는 것(한 동작에 카드 한 장)
                d.accept()
                self.notes.append(f"확인창 「{self.hide(msg)}」 창에 확인을 눌렀습니다")
                return
            d.dismiss()
            if self.busy:
                self.blocked = {"type": typ, "message": self.hide(msg)}
        except Exception:  # noqa — 사람이 이미 닫은 창
            pass

    # ---------- 나가는 요청 붙잡기 ----------
    def _watch_net(self):
        br = self.ctx.browser
        if br is None:
            self._close()
            raise base.ToolError("크롬을 움직이는 묶음(playwright)이 오래된 판이라 보내기 전에 멈출 수 없습니다. 새 판으로 다시 깔아 주세요.", "묶음이 오래됨")
        self.net = br.new_browser_cdp_session()
        self.net.on("Fetch.requestPaused", self._on_request)
        self.net.send("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
        nm = "f" + _secrets.token_hex(12)
        js = HUMAN_JS % (nm, nm)
        self.ctx.expose_binding(nm, lambda src, *a: self._on_mark(src["page"], *a))
        self.ctx.add_init_script(js)
        for p in self.ctx.pages:
            for f in p.frames:
                try:
                    f.evaluate(js)
                except Exception:  # noqa — 아직 열리는 중이면 새 문서에서 저절로 붙는다
                    pass
        self.ctx.on("response", self._on_response)

    def _on_response(self, r):
        try:
            p = r.request.frame.page if not r.request.is_navigation_request() else None
            if p in self.human_live and self.actor == "human" and self._by_human(p, None):
                self.human_live[p] = time.time()
        except Exception:  # noqa — 일꾼이 낸 것·사라진 화면
            pass
        try:
            if r.request.method.upper() not in reqs.READ:
                self.answers = (self.answers + [(r.request.method.upper(), r.url, r.status)])[-40:]
        except Exception:  # noqa
            pass

    # ----- ✅ 받은 누르기가 낸 요청 하나 -----
    def _on_mark(self, p, what="h", n=0, a=0, b=0):
        """화면이 진짜 입력 하나를 처리한 앞뒤 시각. 우리가 손댄 때의 것인지는 _prove 에서 시각으로 가린다."""
        try:
            if what == "b":                              # 새 화면의 첫머리(떠나는 화면이 마지막에 보내는 것은 이보다 먼저 온다)
                if p in self.opening:
                    self.opening.discard(p)
                    self.clean.add(p)
                return
            if what == "h":
                self._dirty(p)
                self._on_human(p)
                self.waits = sum(x["page"] is p and x["why"] == "저절로" for x in self.mute)
                if self.busy and not self.view and not self.free:          # 일하는 중에 온 누름은 누구 것인지 모른다 — 바로 앞에 세워 둔 것은 카드로
                    for y in [y for y in self.mute if y["page"] is p and time.time() - y["t"] < 0.3]:
                        self.mute.remove(y)
                        self.act = self.act or self._new_act("browser_look", "크롬 열기")
                        self.held.append(dict(y, act=self.act, ck="", heads=None, forms=None, late=bool(self.act["ok"])))
                return
            if what == "t":
                return self._touched(p)
            x = self.act
            if x is None or not x["ok"] or p is not x["page"]:
                return
            if what == "m":
                m = x["marks"].get(n)
                if a:
                    x["marks"][n] = {"a": float(a), "b": 0.0, "forms": []}
                elif b and m is not None:
                    m["b"] = float(b)
            elif what == "d" and n in x["marks"]:
                x["marks"][n]["forms"] += [str(u).split("#")[0] for u in (a, b) if u]
        except Exception:  # noqa
            pass

    def _fire(self, fn):
        """화면에 실제로 손대는 바로 그 순간. ✅ 받은 동작이면 그 화면 요청이 나온 시각을 함께 적는다."""
        self._done_watch()
        if self.link_url and not self.free and self.net is not None:
            for f in self.page.frames:
                try:
                    self.act["far"] = f.evaluate(SAME_JS) or self.act.get("far")      # 새 탭으로 보내려던 양식이 있던 화면
                except Exception:  # noqa — 넘어가는 중인 안쪽 화면
                    pass
            self.net.send("Chaseonu.guard", {"on": True})      # 못 켜면 여기서 멈춘다 — 막지 못한 채 누르지 않는다
        x, c = self.act, None
        if x["ok"] and self.net is not None:
            try:
                c = self.ctx.new_cdp_session(self.page)
                c.on("Network.requestWillBeSent", lambda e: x["born"].setdefault(e.get("requestId"), float(e.get("wallTime") or 0) * 1000))
                c.send("Network.enable")
            except Exception:  # noqa — 못 재면 증명할 수 없으므로 카드로 여쭌다
                c = None
        x["fires"].append([time.time() * 1000 - 5, 1e15])
        try:
            r = fn()
        finally:
            x["fires"][-1][1] = time.time() * 1000 + 5
            x["watch"] = c
        return r

    def _prove(self):
        """✅ 받은 버튼을 누른 순간의 화면 일 안에서 나온 요청이 꼭 하나이고 같은 사이트로 가면 그것만 보낸다. 여럿이거나 증명이 안 되면 전부 카드.
        늦은 타이머·되풀이·답을 받은 뒤 이어서 내는 것은 그 순간 밖이라 여기서 통과하지 못한다."""
        x = self.act
        if x is None or not x["ok"] or x["used"] or not x["watch"]:
            return
        end = time.time() + 1.5
        while time.time() < end:                       # 끝 시각이 오기를(보통 몇 밀리초). 화면이 답을 기다리며 멈춰 있으면 안 온다
            self.page.wait_for_timeout(60) if not self.page.is_closed() else time.sleep(0.06)
            if (x["marks"] and all(m["b"] for m in x["marks"].values()) or not x["marks"]) and time.time() > end - 1.3:
                break
        mine, marks = [], [m for m in x["marks"].values() if any(a <= m["a"] <= b for a, b in x["fires"])]
        for y in self.held:
            if y["act"] is not x or y["dead"] or y["addr"] in self.closed:      # 닫으신 것은 이 순간에 겹쳐 나와도 절대 통과하지 않는다
                continue
            t = x["born"].get(y["nid"])
            for m in marks:
                hit = y["url"].split("#")[0] in m["forms"] if y["nav"] else t is not None and m["a"] <= t < (m["b"] or 1e15) + 1
                if hit:
                    y["late"] = False
                    mine.append(y)
                    break
        x["used"] = bool(mine) or x["used"]
        if len(mine) == 1 and reqs.other_id(mine[0]["cells"], self.ids):      # 화면(숨은 칸·data-)이 말하는 번호와 다른 번호가 실림
            return
        if mine and x.get("far") and mine[0]["nav"]:        # 새 창으로 보내던 것은 예전처럼 무엇이 나가는지 카드로 보여 드린다
            return
        if len(mine) == 1 and mine[0]["page"] is x["page"] and rules.site_of(mine[0]["url"]) == x["site"]:
            self.held.remove(mine[0])
            self._go(mine[0]["rid"], mine[0])
            x["sent"] += 1
            x["did"].append(mine[0]["kind"] or mine[0]["how"])
            self._note("카드 받은 누르기", mine[0])

    def _done_watch(self):
        x = self.act
        if x is not None and x["watch"]:
            try:
                x["watch"].detach()
            except Exception:  # noqa
                pass
            x["watch"] = None

    def _on_human(self, p):
        """사람이 창을 직접 만짐 — 그 탭은 사람의 것. 우리가 누르는 중에 온 신호는 우리 것이라 안 센다."""
        if self.busy and not self.view:            # 보기 전용이면 우리가 내는 진짜 입력은 없으므로 언제 와도 사람의 것
            return
        self.actor = "human"
        self.human_at[p] = self.human_live[p] = time.time()
        self.owner[p] = "human"
        for x in [x for x in self.mute if x["idle"] and time.time() - x["t"] < 0.25 and x["page"] is p and self._by_human(p, x["addr"])]:
            self.mute.remove(x)
            self.ads, self.lost_n = self.ads - 1, max(0, self.lost_n - 1)
            self._go(x["rid"])
        for x in [x for x in self.held if x["idle"] and time.time() - x["t"] < 0.25 and x["page"] is p and self._by_human(p, x["addr"])]:      # 누름 신호보다 요청이 한 발 먼저 온 경우
            self.held.remove(x)
            self._go(x["rid"])

    def _touched(self, p):
        """누가 만졌든 그 탭의 화면이 달라졌을 수 있다 → 그 전에 띄운 카드의 ✅ 로는 누르지 않는다."""
        self.touch_n += 1
        self.touches[p] = self.touch_n

    def _by_human(self, p, addr) -> bool:
        """사람이 한 것이라고 말할 수 있나. 모두 맞을 때만: 크롬 손이 움직이는 중이 아님 · 마지막에 만진 쪽이 사람 · 크롬 손의 마지막 동작 뒤에 사람이 바로 그 화면을 만짐
        · 크롬 손이 만졌거나 그 손길이 닿을 수 있는 화면이 아님. 닫으신 요청은 사람이 넘긴 새 화면에서만."""
        if self.view and p is not None:            # 보기 전용: 크롬 손은 누른 적이 없다 — 마지막으로 열거나 넘긴 뒤에 사람이 그 화면을 만졌으면 사람의 것
            return self.human_at.get(p, 0) > self.hand_t and (p in self.human_docs or addr not in self.closed)
        if self.busy or self.actor != "human":
            return False
        if p is None:
            return not self.hand_docs and addr not in self.closed
        return self.human_at.get(p, 0) > self.hand_t and p not in self.hand_docs and (p in self.human_docs or addr not in self.closed)

    def _note(self, why, info):
        self.passed = (self.passed + [{"why": why, "method": info["method"], "site": info["site"], "path": info["path"]}])[-200:]

    def _go(self, rid, info=None, pin=None) -> bool:
        """그대로 보냄. pin(머리글)을 주면 견준 그 쿠키로 못 박아, 견준 뒤 화면이 쿠키를 바꿔도 바뀐 것이 실리지 않는다. info 를 주면 그 요청이 다른 주소로 옮겨 갈 때 견줄 것을 적어 둔다."""
        if info is not None and info.get("nid"):
            self.passed_ids[info["nid"]] = {k: info[k] for k in ("url", "method", "kind", "op")}
            while len(self.passed_ids) > 2000:
                self.passed_ids.pop(next(iter(self.passed_ids)))
        try:
            fixed = {"headers": [{"name": k, "value": str(v)} for k, v in pin.items()]} if pin and any(k.lower() == "cookie" for k in pin) else {}
            self.net.send("Fetch.continueRequest", {"requestId": rid, **fixed})
            return True
        except Exception:  # noqa — 페이지가 이미 그만둔 요청
            return False

    def _stop(self, rid):
        """조용히 막음."""
        try:
            self.net.send("Fetch.failRequest", {"requestId": rid, "errorReason": "Aborted"})
        except Exception:  # noqa
            pass

    def _page_of(self, fid):
        """이 요청을 낸 탭. 모르면(새 창이 열리는 중·따로 도는 스크립트) None."""
        if not fid:
            return None
        for again in (False, True):
            for p, t in list(self.tids.items()):
                if fid in t:
                    return p
            if again:
                return None
            for p in list(self.ctx.pages):
                self._learn_frames(p)
        return None

    def _learn_frames(self, p):
        if any(x["nav"] or x.get("ice") for x in self.held):       # 넘어가던 화면은 대답하지 않는다 — 묻다가 함께 멈추지 않게
            return
        try:
            c = self.ctx.new_cdp_session(p)
            tree, ids = [c.send("Page.getFrameTree", timeout=1500)["frameTree"]], set()
            root = tree[0]["frame"]["id"]
            while tree:
                n = tree.pop()
                ids.add(n["frame"]["id"])
                tree += n.get("childFrames") or []
            self.tids[p] = ids
            self.mains[p] = root
            c.detach()
        except Exception:  # noqa
            pass

    def _why_free(self, m, url, info, page, headers) -> str:
        """카드 없이 보낼 까닭(없으면 빈 글 = 세운다). r4: 여기 적힌 것이 전부다. 주소·본문 모양을 보고 봐주는 것은 없다."""
        if reqs.outside(m, url, page.url if page is not None else ""):
            return "측정 서비스"
        if self._by_human(page, info["addr"]):
            return "사람이 한 것"
        if page is not None and self.owner.get(page) != "hand" and rules.site_of(url) not in self.hand_sites and not any(self.owner.get(x) == "hand" or rules.site_of(x.url) in self.hand_sites for x in self.linked(page)):
            return "손대지 않은 탭"
        if info["addr"] not in self.closed and self.book and reqs.known(info["forms"], self.book, self._cookies(url, headers)):
            return "조회예요"
        return ""

    def _why_drop(self, url, info, page, e) -> str:
        """카드 없이 막을 까닭(없으면 빈 글). 결정 30 ⑦: 화면이 저절로 내는 광고·추적 요청은 사용자께 여쭙지 않는다. 어느 쪽이든 사이트에는 0번 나간다.
        광고 회사·광고 입찰 전용 주소는 언제나. 그 밖은 크롬 손이 연 뒤 사람도 크롬 손도 만지지 않은 화면(clean)에서만 — 만진 뒤의 것은 누른 것이 낸 것일 수 있다.
        화면을 통째로 넘기는 것, 지우기·결제 등으로 읽히는 것은 늘 카드."""
        if e.get("resourceType") == "Document" and (page is None or self.mains.get(page) == e.get("frameId")):
            return ""
        pages = [page] if page is not None else [p for p in self.ctx.pages if not p.is_closed() and p.url != "about:blank"]
        sites = {rules.site_of(x) for p in pages for x in (p.url, self.tops.get(p) or "")} | (self.hand_sites if page is None else set())
        sites.discard("")
        if not sites:
            return ""
        why = reqs.ad(url, sites)
        if self.free:                                            # 결정 33 ②: 광고 서버만 조용히 막고 나머지는 그냥 보낸다
            return why
        if not why and not info["kind"]:
            if self.view and info["addr"] in self.auto and time.time() - max([self.human_at.get(p, 0) for p in pages] or [0]) > 5:         # 보기 전용은 크롬 손이 누르는 일이 없다 — 사람 것(위에서 이미 보냄)이 아니면 앞에 나온 그 추적
                return "추적"
            if pages and all(p in self.clean or p in self.opening and self._new_doc(p, e) for p in pages):
                why = reqs.by_itself(url, sites, e.get("resourceType") == "Ping")
        return why

    def _drop_it(self, why, rid, info, page, e):
        """광고는 곧바로 막는다. 그 밖은 카드 없이 **세워만 둔다**(mute): 막아 버리면 사이트가 되풀이해 보내고, 그 되풀이가 사람이 누른 것과 섞인다."""
        self.ads += 1
        if why == "광고":
            return self._stop(rid)
        self.lost_n += 1                                         # 화면에 빠진 것이 있을 수 있어 두뇌에게 알린다
        if why == "추적":
            self.auto.add(info["addr"])
        if (e.get("request") or {}).get("initialPriority") == "VeryHigh" and e.get("resourceType") == "XHR":      # 답이 올 때까지 화면을 얼리는 요청(동기 XHR) — 세워 두면 화면이 멈추므로 막고, 되풀이하면 카드
            self.closed[info["addr"]] = True
            return self._stop(rid)
        ping = e.get("resourceType") == "Ping"
        if ping and self.busy:                                   # 답을 안 쓰는 신호는 되풀이도 없다 — 쌓아 두면 크롬의 신호 한도만 찬다
            return self._stop(rid)
        if sum(x["page"] is page for x in self.mute) >= 300:      # 끝없이 쌓임: 막되 주소를 기억해, 되풀이가 사람 것으로 섞여 나가지 않게
            self.closed[info["addr"]] = True
            return self._stop(rid)
        self.mute.append(dict(info, ping=ping, why=why, rid=rid, page=page, t=time.time(), idle=not self.busy, dead=False, nav=False, act=None))

    def _new_doc(self, p, e) -> bool:
        """여는 중인 탭에서 온 요청이 떠나는 옛 화면이 아니라 새 화면의 것인가: 보낸 곳(Referer)이 옛 사이트가 아니라 새 사이트일 때만."""
        ref = next((str(v) for k, v in ((e.get("request") or {}).get("headers") or {}).items() if k.lower() == "referer"), "")
        new = rules.site_of(self.tops.get(p) or "")
        return bool(new) and rules.site_of(ref) == new != self.left.get(p)

    def _mute_off(self, p=None):
        """떠난 화면(또는 모두)이 세워 둔 채 남긴 것을 버린다."""
        for x in [x for x in self.mute if p is None or x["page"] is p]:
            self.mute.remove(x)
            self._stop(x["rid"])

    def _dirty(self, p):
        """누가 만짐 → 그 화면과 서로 닿는 화면은 이제 「저절로」 라고 말할 수 없다."""
        far = self.linked(p)
        self.clean -= far
        self.opening -= far
        self.used |= far

    def _cookies(self, url, headers) -> str:
        """그 요청에 실릴 쿠키의 지문: 크롬 저장소에서 그 주소로 갈 것 + 붙잡은 요청에 적힌 것. 원문은 여기서 버린다. 못 읽으면 빈 글 = 조회로 치지 않음."""
        try:
            mine = [x.strip().partition("=") for k, v in (headers or {}).items() if k.lower() == "cookie" for x in str(v).split(";")]
            return reqs.cookie_print(self.ctx.cookies([url]) + [{"name": n, "value": v, "domain": "(요청)"} for n, _, v in mine])
        except Exception:  # noqa
            return ""

    def _same_move(self, nid, m, url, info) -> bool:
        """보내기로 한 요청이 사이트의 대답(307·308)으로 옮겨 감: 같은 사이트이고 하는 일이 같을 때만 이어 보낸다."""
        was = self.passed_ids.get(nid) if nid else None
        return bool(was) and (was["url"] == url or rules.site_of(was["url"]) == rules.site_of(url)) and all(was[k] == info[k] for k in ("method", "kind", "op")) and info["addr"] not in self.closed

    def _on_request(self, e):
        rid, nid, rq = e.get("requestId"), e.get("networkId"), e.get("request") or {}
        m = reqs.verb(rq.get("method"), rq.get("headers"))
        try:
            if e.get("resourceType") == "Document":
                q = self._page_of(e.get("frameId"))
                if q is not None and self.mains.get(q) == e.get("frameId"):
                    self.tops[q] = str(rq.get("url") or "")      # 새 화면의 주소(p.url 은 한 발 늦게 바뀜)
                    if m in reqs.READ:
                        self._on_move(q)
                if self.far_tab and (q is None or q is self.far_tab[0]) and rules.inner(str(rq.get("url") or ""), self.far_tab[1]):
                    self._stop(rid)
                    return
            if m in reqs.READ:
                self._go(rid)
                return
            if e.get("resourceType") == "CSPViolationReport":      # 브라우저가 사이트에 스스로 알리는 보고 — 보내지 않아도 화면은 그대로
                self._stop(rid)
                return
            url = str(rq.get("url") or "")
            info = reqs.read(m, url, rq.get("headers"), rq, set(self.typed))
            page = self._page_of(e.get("frameId"))
            info.update(rid=rid, nid=nid, url=url)
            why = "같은 요청이 옮겨 감" if self._same_move(nid, m, url, info) else self._why_free(m, url, info, page, rq.get("headers"))
            drop = "" if why == "측정 서비스" else self._why_drop(url, info, page, e)
            if drop == "광고" or drop and not why:
                self._drop_it(drop, rid, info, page, e)
                return
            if not why and self.free:
                why = "확인 카드 꺼짐"
            if why:
                if why == "사람이 한 것" and page is not None and e.get("resourceType") == "Document" and self.mains.get(page) == e.get("frameId"):
                    self._on_move(page)
                self._note(why, info)
                self._go(rid, info if why in ("조회예요", "같은 요청이 옮겨 감") else None, rq.get("headers") if why == "조회예요" else None)
                return
            if self.act is None:
                self.act = self._new_act("browser_look", "크롬 열기")
            leaving = self.act["kind"] == "browser_open" and not self.act["fresh"] and page is self.act["page"] and info["addr"] in self.closed      # 닫으신 것을 떠나는 화면이 마지막으로 또 보냄
            if self.act["no"] or leaving or sum(x["act"] is self.act for x in self.held) >= 60:      # 사용자이 닫으신 뒤 새 동작 없이 사이트가 스스로 다시 보냄(또는 끝없이 쌓임) → 카드 없이 막아 둔다
                self.silent += 1
                self._stop(rid)
                return
            if page is not None:
                self.risky.add(page)
            act, ck = self.act, self._cookies(url, rq.get("headers")) if info["forms"] else ""
            if not ck:
                info["forms"] = None
            self.held.append(dict(info, ck=ck, heads=dict(rq.get("headers") or {}) if ck else None, act=act, t=time.time(), idle=not self.busy, page=page, dead=False, late=bool(act["ok"]), nav=e.get("resourceType") == "Document"))
        except Exception:  # noqa — 읽다가 틀어지면 보내지 않고 세워 둔다
            if self.free:
                self._go(rid)
                return
            if not any(x["rid"] == rid for x in self.held):
                self.act = self.act or self._new_act("browser_look", "크롬 열기")
                self.held.append({"rid": rid, "nid": nid, "act": self.act, "t": time.time(), "idle": not self.busy, "page": None, "url": "", "dead": False, "nav": False, "late": bool(self.act["ok"]), "sig": rid, "kind": "모름",
                                  "method": m, "how": reqs.HOW.get(m, "보내기"), "site": rules.host_key(rq.get("url") or ""), "path": "/", "op": "", "forms": None, "num": "", "addr": "", "ck": "", "heads": None, "cells": {}})

    def waiting(self) -> dict | None:
        """앱이 카드로 여쭐 것: 가장 먼저 세운 동작의 요청들(본문·입력값 없음)."""
        hs = list(self.held)
        if not hs:
            return None
        a = hs[0]["act"]
        mine = [x for x in hs if x["act"] is a]
        ids = a["shown"]                            # 카드에 한 번 보인 묶음은 그대로 — 그 뒤 같은 동작에서 더 나온 것은 막아 둔 채 이 카드가 끝난 뒤에
        if not any(x["rid"] in ids for x in mine):
            ids = a["shown"] = [x["rid"] for x in sorted(mine, key=lambda x: (x["kind"] != "지우기", not x["kind"]))[:12]]      # 지우기부터 보이게. 카드가 다 보여 줄 수 있는 만큼만
        mine = sorted((x for x in mine if x["rid"] in ids), key=lambda x: ids.index(x["rid"]))
        late = any(x["late"] for x in mine)        # ✅ 받은 동작보다 늦게 나온 것: 그 앞 동작의 것일 수도 있다
        num = mine[0]["num"] if len(mine) == 1 and not rules.danger_word(a["label"]) else ""
        return {"token": a["id"], "free": self.free, "late": late, "act": f"{a['prev']} 또는 {a['label']}" if late and a["prev"] and a["prev"] != a["label"] else a["label"], "fn": a["kind"], "ids": [x["rid"] for x in mine], "can_query": all(x["forms"] for x in mine),
                "num": self.hide(num)[:40], "items": [{k: self.hide(str(x[k])) for k in ("method", "how", "kind", "site", "path", "op")} for x in mine], "n": len(mine)}

    def _new_act(self, kind, label, ok=False, prev=""):
        self.act_n += 1
        return {"id": f"{self.nonce}-{self.act_n}", "kind": kind, "label": self.hide(label)[:80], "ok": ok, "no": False, "t": time.time(), "prev": prev, "fires": [], "sent": 0, "did": [], "shown": [],
                "marks": {}, "born": {}, "watch": None, "used": False, "fresh": False, "page": self.page, "site": rules.site_of(self.page.url) if self.page is not None else ""}

    def start_act(self, kind: str, label: str, args: dict):
        """이제부터 나가는 바꾸기·보내기 요청은 이 동작의 것."""
        self._done_watch()
        self.act = self._new_act(kind, label, args.get("_approved") is True, self.act["label"] if self.act is not None else "")
        self.ids = self.ids if args.get("_around") else []
        self.act["retry"] = args.get("_retry") is True
        self.actor = "hand"
        self.owner[self.page] = "hand"
        self.human_docs.discard(self.page)
        self.hand_t = time.time()
        self.hand_sites |= {rules.site_of(self.page.url)} - {""}
        if kind != "browser_scroll":
            self._touched(self.page)
        if kind in HANDS + ("browser_download",) and not self.view:
            self._dirty(self.page)
            if kind in points.CHOOSE_FNS:
                self._hear()
        elif kind == "browser_back" and self.page in self.used:      # 만졌던 옛 화면이 그대로 되살아날 수 있다
            self.clean.discard(self.page)
        if kind != "browser_open" and not self.view:
            self.hand_docs |= self.linked(self.page)
        if self.net is not None:
            self._learn_frames(self.page)
        self.typed = self.typed[-200:]

    def _again(self):
        """「다시 누를까요」 ✅: 그 카드가 말한 끊긴 요청과 글자까지 같은 것 하나."""
        x = self.act
        if x is None or not x.get("retry") or x["used"]:
            return
        y = next((y for y in self.held if y["act"] is x and y["sig"] in self.lost and not y["dead"]), None)
        if y is not None:
            x["used"] = True
            self.lost.discard(y["sig"])
            self.held.remove(y)
            if self._go(y["rid"], y):
                x["sent"] += 1
                x["did"].append(y["kind"] or y["how"])

    def _hold_first(self):
        """앞 동작이 늦게 내보내려던 요청이 서 있으면 새 동작을 하지 않고 그것부터 여쭌다."""
        if self.held:
            r = self.look("앞 동작이 사이트로 보내려던 요청이 있어 먼저 멈췄습니다. 방금 시킨 동작은 하지 않았습니다.", "보내기 전에 멈춤")
            r["structured"]["not_done"] = True
            r["structured"]["summary"] = "다른 카드가 먼저라 아직 하지 않음"
            return r
        return None

    # ---------- 가리기 ----------
    def remember_secret(self, v: str):
        if v and v not in self.hidden:
            self.hidden.append(v)

    def hide(self, t: str) -> str:
        return rules.cover(t, self.hidden, True)

    # ---------- 멈춰 선 화면 ----------
    def _answers(self, ms) -> bool:
        """화면이 대답하나. 답을 기다리며 얼어 있는 화면(동기 보내기)에 물으면 끝없이 기다리게 되므로 때를 정해 놓고 묻는다."""
        try:
            self.page.wait_for_selector("html", state="attached", timeout=ms)
            return True
        except Exception as e:  # noqa
            return type(e).__name__ != "TimeoutError"

    def _need_answer(self):
        if not self.held and not self._answers(9000):
            raise base.ToolError("화면이 멈춰 있어 읽지 못했습니다. 사이트가 스스로 멈춘 것이라 앱이 풀 수 없습니다. 잠시 뒤 다시 보거나 browser_open 으로 새로 여세요. "
                                 "마지막에 한 일이 끝났는지는 확인하지 못했습니다.", "화면이 멈춰 읽지 못함", {"hint": "사이트 화면이 멈춰 있습니다. 잠시 뒤 다시 시켜 주세요"})

    def _stuck(self) -> bool:
        """세워 둔 요청 때문에 화면을 읽을 수 없나: 화면을 통째로 넘기는 요청이거나, 답이 올 때까지 화면을 얼리는 요청."""
        new = [x for x in self.held if not x.get("asked")]
        if new and not any(x["nav"] for x in self.held):
            ice = not self._answers(900)
            for x in new:
                x["asked"], x["ice"] = True, ice
        return any(x["nav"] or x.get("ice") for x in self.held)

    # ---------- 화면 가라앉기 ----------
    def _settle(self, first=False, wait_ms=0):
        p = self.page
        if wait_ms:
            p.wait_for_timeout(wait_ms)
        t0 = time.time()
        while time.time() - t0 < 12 and not self.held:
            self.check_cancel()
            try:
                p.wait_for_load_state("domcontentloaded", timeout=500)
                break
            except Exception as e:  # noqa
                if type(e).__name__ != "TimeoutError":
                    break
        t0 = time.time()
        while time.time() - t0 < (4 if first else 2.5):
            self.check_cancel()
            if self.held:                          # 요청이 서 있으면 화면은 더 안 움직인다 — 같이 나오는 것만 잠깐 모으고 끝
                p.wait_for_timeout(300)
                break
            if any(x["page"] is p for x in self.mute) and time.time() - t0 > 1.2:      # 세워 둔 것이 있으면 「조용해짐」 은 오지 않는다
                break
            try:
                p.wait_for_load_state("networkidle", timeout=400)
                break
            except Exception as e:  # noqa
                if type(e).__name__ != "TimeoutError":
                    break

    def _follow(self):
        """누른 뒤: 새 탭이 떴으면 그쪽으로, 지금 탭이 닫혔으면 남은 탭으로."""
        np = [p for p in self.new_pages if not p.is_closed()]
        self.new_pages = []
        if np:
            self.page = np[-1]
            self.notes.append("새 탭이 열려 그쪽을 봅니다")
            if self.link_url and not self.free and self.page.url.startswith("chrome-error:"):
                self.notes.append("새 창으로 보내려던 것은 확인 카드가 켜져 있어 보내지 않고 막았습니다. 보냈다고 말하지 말고, 본부장님께 크롬에서 직접 눌러 주시면 된다고 말씀드리세요")
        elif self.page is None or self.page.is_closed():
            rest = [p for p in self.ctx.pages if not p.is_closed()]
            if not rest:
                self.ensure()
                return
            self.page = rest[-1]
            self.notes.append("그 탭이 닫혀 남은 탭을 봅니다")

    # ---------- 내려받기 ----------
    @staticmethod
    def safe_name(n: str) -> str:
        n = re.split(r"[\\/]", str(n or ""))[-1]
        n = re.sub(r'[<>:"|?*\x00-\x1f]', "_", n).strip(" .") or "내려받은 파일"
        if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", n):
            n = "_" + n
        b, e = os.path.splitext(n)
        return b[:100] + e[:16]

    def _free_path(self, name: str) -> str:
        b, e = os.path.splitext(self.safe_name(name))
        p, k = os.path.join(self.a.download_dir, b + e), 2
        while os.path.exists(p):
            p, k = os.path.join(self.a.download_dir, f"{b} ({k}){e}"), k + 1
        return p

    def _save_downloads(self) -> list:
        out = []
        while self.dls:
            d = self.dls.pop(0)
            if model_find.CHILD_RX.search(urllib.parse.unquote(f"{d.suggested_filename} {d.url}")):      # 결정 33: 넘겨받은 주소·실제 파일 이름까지 보는 아동 거르개
                try:
                    d.cancel()
                except Exception:  # noqa
                    pass
                self.notes.append(CHILD_SAY)
                out.append({"name": "", "bytes": 0, "child": True})
                continue
            try:
                p = self._free_path(d.suggested_filename)
                d.save_as(p)
                out.append(self._got(p))
            except Exception:  # noqa
                out.append({"name": "", "bytes": 0, "why": "받는 중에 끊겼습니다"})
        for x in (x for x in out if not x.get("child")):
            self.notes.append(f"받았습니다: {x['name']} ({x['bytes']:,}바이트)" if x["name"] else f"못 받았습니다: {x['why']}")
        return out

    @staticmethod
    def _got(p) -> dict:
        """결정 44: 파일이 실제로 있고 비어 있지 않을 때만 받은 것. 빈 파일은 남기지 않는다."""
        n = os.path.getsize(p) if os.path.isfile(p) else 0
        if n:
            return {"name": os.path.basename(p), "bytes": n}
        if os.path.isfile(p):
            os.remove(p)
        return {"name": "", "bytes": 0, "why": "사이트가 빈 파일을 보냈습니다"}

    def _files_say(self, got) -> tuple:
        """(받은 이름들, 못 받은 까닭 한 줄, 못 받은 수)."""
        bad = [x.get("why") or CHILD_SAY.rstrip(". ") for x in got if not x["name"]]
        return [x["name"] for x in got if x["name"]], bad[0] if bad else "", len(bad)

    def _with_files(self, head, did, extra=None, shown=None) -> dict:
        """그 사이 받아진 파일까지 넣어 화면을 돌려준다. 하나도 못 받았으면 「못 받았습니다」, 섞였으면 둘 다 적는다."""
        ok, bad, n = self._files_say(self._save_downloads())
        if self.held or not (ok or n):
            return self.look(head, did, extra=extra)
        if not ok and not (extra or {}).get("files"):
            r = self._not_got(bad, n)
            r["structured"]["summary"] = f"{did} · 못 받았습니다: {bad}"[:78]
            return r
        ex = dict(extra or {}, files=((extra or {}).get("files") or []) + ok, files_bad=(extra or {}).get("files_bad", 0) + n)
        return self.look(head, did[:40] + (f" · 받았습니다: {', '.join(ok)[:24]}" if ok else "") + (f" · {n}개는 못 받았습니다" if n else ""), extra=ex)

    def _not_got(self, why, n=1) -> dict:
        r = self.look(f"못 받았습니다. {why}. 받았다고 말하지 마세요.", f"못 받았습니다 · {why}", extra={"files_bad": max(1, n)})
        r["is_error"] = True
        return r

    # ---------- 화면 읽기 ----------
    def _collect(self, text_max=TEXT_MAX):
        items, frames, infos, texts, tables = {}, [], [], [], []
        pw = inputs = more = 0
        meta = None
        old = {id(f[0]): f for f in self.frames}
        left, room = LIST_MAX, text_max
        for fr in self.page.frames:
            if fr is not self.page.main_frame:
                try:
                    el = fr.frame_element()
                    if not el.is_visible():
                        continue
                except Exception:  # noqa
                    continue
            prev = old.get(id(fr))
            h = None
            for ph in ((prev[1], None) if prev else (None,)):
                try:
                    h = fr.evaluate_handle(COLLECT_JS, {"prev": ph, "sk": self.pw_keys, "next": self.next_n, "max": max(10, left), "text": max(200, room)})
                    break
                except Exception:  # noqa — 앞 화면의 것이 사라졌으면(새 문서) 처음부터
                    continue
            if h is None:
                continue
            d = h.evaluate("o=>o.data")
            self.next_n = max(self.next_n, int(d["next"]))
            for v in d.pop("sv"):                       # 사람이 직접 넣은 비밀번호도: 기억 안에만 두고 모든 글에서 가린다(내보내지 않음)
                self.remember_secret(v)
            for v in d.pop("keys"):
                if v not in self.pw_keys:
                    self.pw_keys = (self.pw_keys + [v])[-300:]
            frames.append((fr, h))
            for i, o in enumerate(d["info"]):
                items[o["n"]] = (fr, h, i, o)
                infos.append(o)
            left -= len(d["info"])
            more += d["more"]
            pw += d["pw"]
            inputs += d["inputs"]
            for t in d["tables"]:
                tables.append(t)
            tx = d["text"]
            if tx and (meta is None or room > 200):
                if meta is not None:
                    texts.append("(안쪽 화면)")
                texts.append(tx[:max(0, room)])
                room -= len(tx)
            if meta is None:
                meta = d
        for f in self.frames:
            try:
                f[1].dispose()
            except Exception:  # noqa
                pass
        self.frames, self.items = frames, items
        return {"info": infos, "text": "\n".join(texts), "tables": tables, "pw": pw, "inputs": inputs, "more": more,
                "meta": meta or {"title": "", "y": 0, "h": 0, "vh": 0}}

    @staticmethod
    def line(o: dict) -> str:
        k = {"button": "버튼", "link": "링크", "input": "입력칸", "select": "선택칸", "check": "체크칸"}[o["kind"]]
        s = f"[{o['n']}] {k} 「{o['label'] or '글자 없음'}」"
        if o["kind"] == "input" and o.get("value"):
            s += f" = 「{o['value']}」"
        if o["kind"] == "input" and o.get("password"):
            s += " (비밀번호 칸)"
        if o["kind"] == "check":
            s += " (켜짐)" if o.get("on") else " (꺼짐)"
        if o["kind"] == "select":
            s += f" = 「{o.get('value') or ''}」 (고를 것: {', '.join(o.get('options') or [])}" + \
                (f" 외 {o['optn'] - len(o['options'])}개" if o.get("optn", 0) > len(o.get("options") or []) else "") + ")"
        if o.get("ext"):
            s += f" → 다른 사이트 {o['ext']}"
        if o.get("row"):
            s += f" — 줄: {o['row']}"
        if o.get("disabled"):
            s += " (흐림 — 지금은 못 누름)"
        return s

    def shot(self) -> str:
        try:
            os.makedirs(self.a.shots_dir, exist_ok=True)
            name = time.strftime("bs_%Y%m%d_%H%M%S_") + _secrets.token_hex(4) + ".jpg"
            path = os.path.join(self.a.shots_dir, name)
            for again in (False, True):
                mask, was = [], []
                for f in self.page.frames[:20]:
                    try:
                        m = f.evaluate(MASK_JS, {"sk": self.pw_keys, "css": TEXT_CSS})
                        if self.hidden and self.hide(t := f.evaluate("()=>document.body?document.body.innerText.slice(0,200000):''")) != t:
                            return ""                     # 화면 글 속에 비밀번호가 찍힌 화면은 사진을 남기지 않는다
                    except Exception:  # noqa — 못 읽은 안쪽 화면은 통째로 가린다
                        mask.append(f.locator("body"))
                        continue
                    was.append((f, m))
                    show = set(m["show"]) if m["n"] <= 60 and not again else set()
                    box = f.locator(TEXT_CSS)
                    mask += [box.nth(k) for k in range(m["n"]) if k not in show] if show else [box]
                mask += [self.page.frame_locator("iframe").locator("body")] if len(self.page.frames) > 20 else []
                self.page.screenshot(path=path, type="jpeg", quality=68, scale="css", timeout=8000, mask=mask, mask_color="#3A3F4B")
                try:
                    if again or all(f.evaluate(MASK_JS, {"sk": self.pw_keys, "css": TEXT_CSS}) == m for f, m in was):
                        break                             # 찍는 사이 칸이 바뀌었으면 글자 칸을 전부 가리고 다시
                except Exception:  # noqa
                    continue
            self.clean_shots()
            return name
        except Exception:  # noqa — 사진이 없어도 일은 계속
            return ""

    def clean_shots(self):
        """이 앱이 만든 이름(bs_…jpg)만, 이 폴더 안에서만, 개수·시간 상한을 넘은 오래된 것부터 지운다."""
        try:
            fs = []
            with os.scandir(self.a.shots_dir) as it:
                for e in it:
                    if SHOT_RX.match(e.name) and e.is_file(follow_symlinks=False):
                        fs.append((e.stat(follow_symlinks=False).st_mtime, e.path))
            fs.sort(reverse=True)
            cut = time.time() - self.a.shots_hours * 3600
            for i, (mt, p) in enumerate(fs):
                if i >= self.a.shots_keep or mt < cut:
                    os.remove(p)
        except OSError:
            pass

    def look(self, head: str = "", did: str = "", shot=True, extra=None) -> dict:
        self.check_cancel()
        if self._stuck():       # 화면을 통째로 넘기는 요청이 서 있는 동안 크롬은 그 화면을 읽게 해 주지 않는다 → 바로 앞에 본 화면으로 답한다
            return self._look_paused(did, extra)
        self._need_answer()
        gate = self.link_url and self.human_check() == "go"      # 읽는 사이에 넘어가도 확인 화면의 글을 「막히지 않은 화면」 으로 넘기지 않게 앞뒤로 본다
        for k in range(3):
            try:
                c = self._collect()
                if self.frames:
                    break
            except Exception:  # noqa — 읽는 사이 화면이 넘어감
                if k == 2:
                    raise
            self._settle(wait_ms=300)
        url = self.hide(self.page.url)
        title = self.hide(rules.norm(c["meta"]["title"])[:120])
        text = self.hide(c["text"])[:TEXT_MAX]
        lines = [self.hide(self.line(o)) for o in c["info"]]
        failed = self.page.url.startswith("chrome-error:")
        blank = not rules.host_key(self.page.url) and not failed
        few = bool((c["pw"] and c["inputs"] <= 4) or (c["inputs"] and c["inputs"] <= 3 and not c["tables"]))
        named = " ".join([self.page.url, title] + [o["label"] for o in c["info"] if o["kind"] == "button"])
        login = few and bool(re.search(r"(?i)(/|\b)(log-?in|sign-?in|signin|auth)(\b|/|\.)|로그인", named))
        ask_pw = bool(c["pw"]) and few and not login               # 비밀번호 바꾸기·다시 확인 화면 — 로그인 화면이 아니다
        google = rules.company_google(self.page.url, self.a.company_hosts)
        pages = [p for p in self.ctx.pages if not p.is_closed()]
        m = c["meta"]
        out = []
        if head:
            out.append(head)
        if self.reopened:
            out.append("크롬 창이 닫혀 있어 다시 열었습니다.")
            self.reopened = False
        out += self.notes
        if failed:
            out.append("사이트가 화면을 보내지 못했습니다. browser_back 으로 돌아가거나 주소를 다시 여세요.")
        if blank:
            out.append("아직 연 사이트가 없습니다. browser_open(url) 로 여세요.")
        out += [f"주소: {url}", f"제목: {title or '(없음)'}"]
        if len(pages) > 1:
            out.append(f"탭: {len(pages)}개 중 {pages.index(self.page) + 1}번째")
        if google:
            out.append("회사 구글 화면입니다 — 더 하지 말고 본부장님께 한 줄로 알리세요.")
        if login:
            out.append("로그인 화면입니다 — 저장된 로그인이 없습니다. 본부장님께 「크롬 창에서 한 번 로그인해 주세요. 로그인하신 뒤 여기에 『로그인했어』라고 말씀해 주세요」 하고 기다리세요. "
                       "비밀번호를 묻거나 대신 넣지 마세요.")
        human = self.link_url and (self.human_check() == "go" or gate)
        if human:
            out.append("「사람인지 확인」 화면입니다 — 대신 풀지 않습니다. 본부장님이 크롬 화면의 확인 칸을 한 번 눌러 주시면 앱이 알아채고 멈춘 자리부터 이어 줍니다.")
        if self.link_url and (human or login or ask_pw) and self.fronted != self.page.url:      # 본부장님 손이 필요한 화면일 때만, 한 번만 그 탭을 앞으로
            self.fronted = self.page.url
            try:
                self.page.bring_to_front()
            except Exception:  # noqa
                pass
        if not (human or login or ask_pw):
            self.fronted = ""
        if ask_pw:
            out.append("비밀번호를 넣는 화면입니다 — 본부장님께 「크롬 창에서 직접 넣어 주세요」 하고 기다리세요. 비밀번호를 묻거나 대신 넣지 마세요.")
        if m["h"] > m["vh"] + 80:
            out.append(f"화면 위치: 전체의 {min(100, round((m['y'] + m['vh']) * 100 / max(1, m['h'])))}%까지 보임")
        spot = len(out)
        out.append("누를 수 있는 것·입력칸(이 번호로 고르세요):")
        out += lines or ["(없음)"]
        if c["more"]:
            out.append(f"(이 밖에 {c['more']}개 더 있음 — browser_scroll 로 내려 보세요)")
        for i, t in enumerate(c["tables"], 1):
            out.append(f"표 {i}: {t['rows']}줄" + (f" 「{t['cap']}」" if t["cap"] else "") + f" — browser_table({i}) 로 읽기")
        out += ["보이는 글:", text or "(글 없음)"]
        fp = hashlib.sha1((self.page.url + text[:3000] + "\n".join(lines) + str(m["y"])).encode("utf-8")).hexdigest()[:12]
        sc = {"summary": did or "화면 봄", "url": url, "show_url": self.hide(rules.show_url(self.page.url)), "host": rules.host_key(self.page.url),
              "title": title, "shot": self.shot() if shot else "", "login": login, "ask_pw": ask_pw, "company_google": google, "external_text": True,
              "fp": fp, "notes": [self.hide(x) for x in self.notes], "n_items": len(lines), "n_tables": len(c["tables"])}
        if human:
            sc["human"], sc["human_q"] = True, sorry_query(self.page.url)
        more_out: list = []
        self.look_points(more_out, sc)            # 그림판 자리는 번호 목록 앞에(긴 화면에서 잘리지 않게)
        out[spot:spot] = more_out
        if self.blocked:
            sc["confirm"] = self.blocked
            sc["summary"] = "확인창이 떠서 멈춤"
        sc.update(extra or {})
        w = self.waiting()
        if self.act is not None and self.act["ok"] and self.busy:
            sc.setdefault("sent", self.act["sent"])
            sc["did"] = [str(k) for k in self.act["did"]]      # ✅ 받고 곧바로 나간 요청이 한 일(지우기·결제·보내기 …)만. 주소·본문은 없음
        if w:
            sc["held"], sc["summary"] = w, "보내기 전에 멈춤"
            out.insert(0, "사이트로 나가려던 바꾸기·보내기 요청을 나가기 전에 멈췄습니다. 아직 아무것도 보내지 않았습니다. 앱이 본부장님께 카드로 여쭙니다.")
        if self.waits and any(x["page"] is self.page for x in self.mute):
            out.append(f"(본부장님이 누르신 이 화면에, 열릴 때 저절로 다른 사이트로 보내려던 요청 {self.waits}건이 보내지 않은 채 서 있습니다. 누르신 것이 안 됐으면 이 때문일 수 있다고 말씀드리세요)")
            self.lost_n = 0
        self.waits = 0
        if self.lost_n:
            out.append(f"(이 화면이 저절로 보내려던 광고·추적·다른 사이트 요청 {self.lost_n}건은 앱이 보내지 않고 막았습니다. 본부장님께 여쭐 일이 아닙니다. 보여야 할 것이 비어 있을 때만 이 까닭일 수 있다고 말씀드리세요)")
            self.lost_n = 0
        self.notes, self.blocked = [], None
        self.seen = {k: sc[k] for k in ("url", "show_url", "host", "title", "shot", "company_google")}
        return {"text": "\n".join(out), "structured": sc}

    def _look_paused(self, did, extra):
        w = self.waiting()
        out = ["사이트로 나가려던 바꾸기·보내기 요청을 나가기 전에 멈췄습니다. 아직 아무것도 보내지 않았습니다. 앱이 본부장님께 카드로 여쭙니다."] + self.notes
        sc = dict({"url": "", "show_url": "", "host": "", "title": "", "shot": "", "company_google": False}, **self.seen)
        sc.update(summary="보내기 전에 멈춤", login=False, ask_pw=False, external_text=True, fp=f"held{w['token']}" if w else "", notes=[self.hide(x) for x in self.notes],
                  n_items=0, n_tables=0, held=w)
        self.notes, self.blocked = [], None
        return {"text": "\n".join(out + [f"주소: {sc['url']}", f"제목: {sc['title']}"]), "structured": dict(sc, **(extra or {}))}

    # ---------- 번호 → 실제 요소 ----------
    def find(self, args, want=None):
        """(n, frame, ElementHandle, info). text 로 누르기가 여러 개와 맞으면 누르지 않고 후보 번호를 돌려준다."""
        n = args.get("n")
        if isinstance(n, str) and re.fullmatch(r"\s*\[?\d+\]?\s*", n):
            n = int(re.sub(r"\D", "", n))
        text = rules.norm(args.get("text")) if want == "click" else ""
        if isinstance(n, bool) or not isinstance(n, int):
            if not text:
                raise base.ToolError("번호(n)가 없습니다. browser_look 의 번호로 고르세요.", "번호 없음")
            self._collect()
            key = lambda s: rules.norm(s).replace(" ", "").lower()
            pool = [(k, v) for k, v in self.items.items() if not v[3].get("disabled")]
            hit = [(k, v) for k, v in pool if key(v[3]["label"]) == key(text)] or \
                  [(k, v) for k, v in pool if key(text) in key(v[3]["label"])]
            if not hit:
                raise base.ToolError(f"「{text[:40]}」 글자의 버튼이 지금 화면에 없습니다. browser_look 으로 다시 보세요.", "그 글자 없음")
            if len(hit) > 1:
                raise base.ToolError("같은 글자가 여러 개라 누르지 않았습니다. 번호로 고르세요:\n"
                                     + "\n".join(self.hide(self.line(v[3])) for _k, v in hit[:20]), f"같은 글자 {len(hit)}개",
                                     {"candidates": [k for k, _v in hit[:20]]})
            n = hit[0][0]
        it = self.items.get(n)
        if it is None:
            raise base.ToolError(f"[{n}] 번호가 지금 화면에 없습니다. browser_look 으로 다시 보고 새 번호로 고르세요.", "없는 번호", {"changed": True})
        fr, h, i, o = it
        try:
            el = h.evaluate_handle("(o,i)=>o.els[i]", i).as_element()
        except Exception:  # noqa
            el = None
        c = self.arounds.get(str(args.get("_around") or args.get("_prev") or ""))
        if c is not None:                          # 카드의 버튼: 표를 다시 그렸으면 같은 버튼을 다시 찾는다
            el, fr = self._renew(c, ask=not args.get("_around")), c["fr"]
            if el is None:
                raise base.ToolError("화면이 바뀌었습니다. 카드의 버튼이 없어졌거나 같은 것이 여럿이라 누르지 않았습니다. browser_look 으로 다시 보고 고르세요.", "화면이 바뀌어 누르지 않음", {"changed": True, "around": True})
        if el is None:
            raise base.ToolError("화면이 바뀌었습니다. browser_look 으로 다시 보고 고르세요.", "화면이 바뀜", {"changed": True})
        return n, fr, el, o

    def facts(self, el, fr, submit=False, known=None) -> dict:
        try:
            f = el.evaluate(FACTS_JS, {"submit": bool(submit), "sk": self.pw_keys})
        except Exception:  # noqa
            f = {"connected": False}
        if not f.get("connected"):
            raise base.ToolError("화면이 바뀌었습니다. browser_look 으로 다시 보고 고르세요.", "화면이 바뀜", {"changed": True})
        f["host"] = rules.host_key(self.page.url)
        f["password"] = bool(f["password"] or (known or {}).get("password"))      # 목록에서 비밀 칸이던 칸은 계속 비밀 칸
        u = fr
        while u is not None and not rules.host_key(u.url):
            u = u.parent_frame                 # about:blank·srcdoc 안쪽 화면은 바깥 화면의 사이트로
        f["frame_host"] = rules.host_key(u.url) if u is not None else f["host"]
        f["sig"] = hashlib.sha1(json.dumps([f["host"], f["frame_host"], f["kind"], f["type"], f["labels"], f["href"], f["dialog"], f["row"],
                                            f["password"], f["near"] if rules.asks(f["near"])[1] else "",
                                            [c.get("labels") for c in (f.get("enter") or {}).get("cands") or []]], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        # 카드의 버튼이 줄 안에 있으면 줄 글은 same_around 가 칸·숫자마다 더 꼼꼼히 견준다 → 줄 글만 뺀 것
        f["_loose"] = json.dumps([f["host"], f["frame_host"], f["kind"], f["type"], f["labels"], f["href"], re.sub(r"\d+", "#", f["dialog"]), f["password"],
                                  f["near"] if len(f["row"]) <= 3 and rules.asks(f["near"])[1] else "",
                                  [c.get("labels") for c in (f.get("enter") or {}).get("cands") or []]], ensure_ascii=False) if f["row"] else ""
        return f

    def expect(self, args, f):
        """✅ 를 받을 때(또는 판정할 때) 읽은 값과 지금 값이 같은지. 다르면 누르지 않는다."""
        x = args.get("_expect")
        c = self.arounds.get(str(args.get("_around") or "")) or {}
        loose = f["_loose"] and isinstance(x, dict) and c.get("sig") == x.get("sig") and c.get("loose") == f["_loose"]      # 줄 글만 다름 — 바로 뒤 same_around 가 본다
        if isinstance(x, dict) and (x.get("sig") != f["sig"] and not loose or x.get("host") != f["host"]):
            raise base.ToolError("그 사이 화면이 바뀌어 누르지 않았습니다. browser_look 으로 다시 보고 고르세요.", "화면이 바뀌어 누르지 않음",
                                 {"changed": True, **({"around": True} if args.get("_around") else {})})

    @staticmethod
    def _still(t: str) -> str:
        """먼 글의 지금 시각을 한 모양으로."""
        now = time.localtime()
        m = now.tm_hour * 60 + now.tm_min

        def clock(x):
            d = abs((int(x[1]) * 60 + int(x[2]) - m) % 720)
            return "~지금~" if min(d, 720 - d) <= 2 else x[0]
        return re.sub(r"(?<![\d:])(\d{1,2}):(\d{2})(:\d{2})?(?![\d:])", clock, t)

    def snap(self, el, fr, first=False) -> dict:
        """누를 때의 화면: 자리마다 (자리, 종류, 글). 종류 H 제목 · D 나갈 요청에 실릴 것(숨은 칸·data-·주소·고른 칸) · N 버튼 둘레 · T 그 밖. 안쪽 화면까지 전부, 기억 안에만."""
        out, main = [], {}
        for k, f in enumerate(self.page.frames):
            try:
                if f is not self.page.main_frame and f is not fr and not f.frame_element().is_visible():
                    continue
                d = f.evaluate(SNAP_JS, [el, first] if f is fr else [None, False])
            except Exception:  # noqa — 넘어가는 중이거나 못 읽는 안쪽 화면: 그 사실을 한 자리로(카드 때와 다르면 바뀐 것)
                out.append((f"{k}", "T", "(못 읽음)"))
                continue
            out += [(f"{k}{p}", kind, self._still(t) if kind == "T" and "≋" not in p else t) for p, kind, t in d["slots"] if kind == "D" or "§" not in p or p.endswith("@")]      # 표·목록의 글은 따로(rows)
            if f is fr:
                main = d
            elif f is self.page.main_frame:
                main.setdefault("outer", d["heads"])
        if fr is not self.page.main_frame and not main.get("outer"):
            main["outer"] = next((h for h in [self._heads(self.page.main_frame)] if h), [])
        x = main.get("rowx")
        return {"slots": out, "main": main, "row": rows.read(x), "t": time.time()}

    @staticmethod
    def _heads(f) -> list:
        try:
            return f.evaluate(SNAP_JS, [None, None])["heads"]
        except Exception:  # noqa
            return []

    @staticmethod
    def _diff(a: list, b: list) -> list:
        """두 화면에서 달라진 자리들 [(앞 자리들, 뒤 자리들)]. 글의 차례로 견주므로 무엇이 끼어들어 자리가 밀려도 바뀐 글만 나온다."""
        x, y = [(k, t) for _p, k, t in a], [(k, t) for _p, k, t in b]
        i = 0
        while i < len(x) and i < len(y) and x[i] == y[i]:
            i += 1
        m, n = len(x), len(y)
        while m > i and n > i and x[m - 1] == y[n - 1]:
            m, n = m - 1, n - 1
        if i == m and i == n:
            return []
        out = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x[i:m], y[i:n], autojunk=False).get_opcodes():
            if op != "equal":
                p, q = a[i + i1:i + i2], b[i + j1:i + j2]
                out += [([u], [v]) for u, v in zip(p, q)] if len(p) == len(q) else [([u], []) for u in p] + [([], [v]) for v in q]
        return out

    def _observe(self, c: dict, now: list):
        """만짐 없이 저절로 바뀐 것을 자리마다 센다: cnt 바뀐 횟수, words 숫자 말고 글이 바뀐 횟수."""
        for a, b in self._diff(c["last"], now):
            word = not a or not b or rows.scan(a[0][2], tally="far")[0] != rows.scan(b[0][2], tally="far")[0]
            nums = lambda x: [t["v"] for t in rows.scan(x[0][2], tally="far")[1] if t["kind"] == "num"] if x else []      # noqa: E731 — 「총 12,000원 · 12:35」 의 시계가 돈 것을 총액이 바뀐 것으로 세지 않게
            num = nums(a) != nums(b)
            for p in {x[0] for x in a + b}:
                c["cnt"][p] = c["cnt"].get(p, 0) + 1
                c["nums"][p] = c["nums"].get(p, 0) + num
                c["words"][p] = c["words"].get(p, 0) + word
        c["last"] = now

    def _excused(self, c, a, b, el) -> bool:
        """이 바뀜을 봐줄까. 어느 자리든 시간이 흐른 것뿐일 때만(rows.ticked). 아니면 새 카드.
        하나만 예외 — 버튼이 든 구역(≋) 밖의 먼 글: 세는 수(「접속 57명」)나 글자까지 두 번 넘게 바뀐 것(공지·알림 띠). 카드의 대상에 나온 글이나 번호·이름처럼 보이는 글은 아님."""
        ps = [x[0] for x in (a, b) if x]
        if any(x[1] == "D" for x in ps):
            return False
        far = all(x[1] == "T" and "≋" not in x[0] for x in ps)
        if a and b and rows.ticked(a[0][2], b[0][2], el, max(c["cnt"].get(x[0], 0) for x in ps), far, max(c["nums"].get(x[0], 0) for x in ps)):
            return True
        far = all((x[1] == "T" and "≋" not in x[0] or x[0].endswith("@")) and c["words"].get(x[0], 0) >= 2 for x in ps)
        who = lambda t: t in c["ident"] or any(w in t for w in c["who"]) or re.search(r"\S\s*(님|씨)(\s|$)|고객|#\s*\d|번호|\d{4,}", t)      # noqa: E731
        return far and not any(len(rules.norm(x[2])) >= 2 and not x[0].endswith("@") and who(rules.norm(x[2])) for x in ps)

    def _untouched(self, c) -> bool:
        return c["page"] is self.page and not any(self.touches.get(p, 0) > c["seq"] for p in self.linked(self.page))

    def note_around(self, el, fr, prev=None) -> tuple:
        """카드를 띄우기 전: 1초 남짓 두고 두 번 읽어 저절로 바뀌는 자리를 재고, 뒤에 읽은 것을 카드의 화면으로 적는다.
        prev = 만짐 없이 화면만 바뀌어 못 누른 앞 카드. 그동안 센 것을 이어받는다(같은 자리 때문에 카드가 되풀이되지 않게)."""
        old = self.arounds.get(str(prev or ""))
        a = self.snap(el, fr, first=True)
        w = {"el": el, "fr": fr, "sign": el.evaluate(SIGN_JS), "row": rows.Watch()}
        w["row"].start(a["row"], a["t"])
        if old is not None and self._untouched(old) and old["sign"] == w["sign"]:
            old["row"].see(a["row"], a["t"])
            w["row"].follow(old["row"])
        self.page.wait_for_timeout(1100)
        b = self.snap(el, fr)
        if b["main"].get("gone", True) and self._renew(w) is not None:      # 그 1초 사이 표를 다시 그림
            el = w["el"]
            b = self.snap(el, fr)
        if a["main"].get("gone", True) or b["main"].get("gone", True):      # 읽는 사이 없어짐: 없어진 줄의 글로 카드를 만들지 않는다
            raise base.ToolError("화면이 바뀌었습니다. browser_look 으로 다시 보고 고르세요.", "화면이 바뀜", {"changed": True})
        if b["main"].get("rowx"):
            b["main"]["unsure"] = a["main"].get("unsure")
        w["row"].see(b["row"], b["t"])
        c = {"row": w["row"], "slots": b["slots"], "last": a["slots"], "cnt": {}, "nums": {}, "words": {}, "seq": self.touch_n, "page": self.page, "el": el, "fr": fr, "sign": w["sign"], "ident": "", "who": [], "t": time.time(), "t0": b["t"]}
        if old is not None and self._untouched(old):
            c.update(cnt=old["cnt"], nums=old["nums"], words=old["words"])
            self._observe(old, a["slots"])
            was, now = old["row"].base, b["row"]      # 카드의 까닭 한 줄만을 위한 것(견주기에는 안 씀): 표 전체를 견주는 목록에 줄이 더 생겼나
            b["main"]["grew"] = bool(was and now and now["lines"] > was["lines"] and not rows._grown(was, now))
        self._observe(c, b["slots"])
        c["row"].start(b["row"] or a["row"], b["t"] if b["row"] else a["t"])
        k = _secrets.token_hex(6)
        self.arounds[k] = c
        while len(self.arounds) > 60:
            self.arounds.pop(next(iter(self.arounds)))
        self.watch = [c, time.time() + 1]
        return k, b["main"]

    def name_target(self, k, ident: str, who: list):
        """카드의 「대상」 에 나온 글을 적어 둔다(먼 글이라도 이것이 바뀌면 새 카드)."""
        c = self.arounds[k]
        c["ident"], c["who"] = ident, [w for w in who if len(w) >= 2]

    def _watch_card(self):
        """카드가 떠 있는 동안 가볍게 지켜보며(쉬는 때 1초에 한 번, 5분까지) 저절로 바뀌는 자리를 센다."""
        c = self.watch[0]
        age = time.time() - c["t"]
        self.watch[1] = time.time() + (1 if age < 60 else 3)
        if age > 300 or self.held or not self._untouched(c) or not self._answers(400):
            self.watch = None
            return
        try:
            el = self._renew(c)
            got = self.snap(el, c["fr"]) if el is not None else {"main": {"gone": True}}
            if el is None:
                c["row"].lost()
            if not got["main"].get("gone"):
                self._observe(c, got["slots"])
                c["row"].see(got["row"], got["t"])
        except Exception:  # noqa — 못 보면 안 센다(누를 때 다시 견줌)
            pass

    def _renew(self, c, ask=False):
        """카드의 버튼. 표를 다시 그려 새것이 됐으면 그 자리의 버튼(줄에 들지 않은 버튼은 같은 값을 보내는 하나뿐인 것 · 줄 글이 숫자 말고는 같고, 표의 모든 줄이 똑같지는 않을 때 — 나머지 글은 same_around 가 견준다). 아니면 None.
        ask = 새 카드로 다시 여쭐 버튼(누르지 않음): 없어졌으면 같은 값을 보내는 하나뿐인 것, 줄 글이 같은 것, 그것도 없으면 그 자리의 것.
        찾기만 한다 — 눌러도 되는지는 same_around 가 정한다."""
        try:
            if c["el"].evaluate("e=>e.isConnected"):
                return c["el"]
        except Exception:  # noqa
            pass
        try:
            r = c["fr"].evaluate_handle(FIND_JS, c["sign"])
            d = r.evaluate("r=>r.info")
            me, w = re.sub(r"\d+", "#", json.loads(c["sign"])[5]), c["row"]
            job = [i for i, x in enumerate(d) if x[0]]
            txt = [i for i, x in enumerate(d) if re.sub(r"\d+", "#", x[1]) == me]
            at = w.base["at"] if w.base else [0, 0]
            if w.base is None:
                hit = job if len(job) == 1 else []
            else:
                hit = [at[0]] if len(d) >= at[1] and at[0] in txt and at[0] in job and not w.alike else []
            if not hit and ask:
                hit = (job if len(job) == 1 else []) or (txt if len(txt) == 1 else []) or [min(max(at[0], 0), len(d) - 1)] * bool(d)
            el = r.evaluate_handle("(r,i)=>r.els[i]", hit[0]).as_element() if hit else None
            r.dispose()
        except Exception:  # noqa
            el = None
        if el is not None and not ask:
            c["el"] = el
        return el

    def _look_at(self, args, want, submit):
        """카드에 적을 버튼과 그 값. 읽는 사이 표를 또 다시 그렸으면 다시 찾는다."""
        for left in (2, 1, 0):
            try:
                n, fr, el, o = self.find(args, want)
                return n, fr, el, o, self.facts(el, fr, submit=submit, known=o)
            except base.ToolError:
                if not left or not args.get("_prev"):
                    raise
                self.page.wait_for_timeout(500)    # 「불러오는 중」 으로 잠깐 비는 표도 기다려 본다

    def same_around(self, args, el, fr, quick=False):
        """✅ 를 받은 카드가 말한 대상이 지금도 그 대상인가.
        ① 카드가 뜬 뒤 그 탭이나 이어진 창을 크롬 손이나 사람이 누르거나 넣거나 고르거나 화면이 넘어갔으면 누르지 않는다(화면 모양을 가리지 않음).
        ② 만지지 않았어도 스스로 바뀐 것: 버튼이 든 표·목록은 칸·숫자마다(ROWX, browser_rows — 이어서 흐르는 것을 본 시간과 재고·조회 수만 봐줌), 그 밖은 카드 때의 화면 글 전부(안쪽 화면까지)와 견주어, 저절로 바뀌는 자리(_excused)의 것이 아닌 바뀜이 하나라도 있으면 누르지 않는다.
        quick = 누르기 바로 전 한 번 더: 버튼을 화면에 들이느라 새로 나타난 먼 글은 빼고 제목·둘레·실릴 것만."""
        k = args.get("_around")
        if not k:
            return
        c = self.arounds.get(str(k))
        if c is not None and (quick or self._untouched(c)):
            keep = lambda xs: [x for x in xs if not quick or x[1] != "T"]      # noqa: E731
            was, t0 = (keep(self.checked[0]), self.checked[1]) if quick else (c["slots"], c["t0"])
            for again in (False, True):
                if again:
                    self.page.wait_for_timeout(1150)
                got = self.snap(el, fr)
                self.ids = got["main"].get("ids") or []
                if got["main"].get("gone"):
                    break
                if not quick:
                    self._observe(c, got["slots"])
                c["row"].see(got["row"], got["t"])
                now = keep(got["slots"])
                if c["row"].same(got["row"], got["t"]) and all(self._excused(c, p, q, got["t"] - t0) for p, q in self._diff(was, now)):
                    self.checked = [got["slots"], got["t"]]
                    return
        raise base.ToolError("화면이 바뀌었습니다. 카드를 띄운 뒤 화면을 만졌거나 글이 달라져 누르지 않았습니다. 앱이 새 카드로 다시 여쭙니다.", "화면이 바뀌어 누르지 않음", {"changed": True, "around": True})

    def painted(self, el) -> bool:
        """그 자리에 정말 글자나 그림이 그려져 있나: 화면을 그 칸만 찍어 밝기 차이를 본다(바탕과 같은 색 글씨·위에 덮은 막은 한 가지 색으로 찍힌다)."""
        b, v = el.bounding_box(), self.page.evaluate("()=>[innerWidth,innerHeight,scrollX,scrollY]")
        if not b:
            return False
        full = b["y"] < 0 or b["y"] + b["height"] > v[1]
        x, y = max(0, b["x"] + (v[2] if full else 0)), max(0, b["y"] + (v[3] if full else 0))
        png = self.page.screenshot(clip={"x": x, "y": y, "width": max(1, min(b["width"], 400)), "height": max(1, min(b["height"], 120))}, full_page=full, scale="css", type="png", timeout=5000)
        return light_gap(png) >= 40

    # ---------- 도구 ----------
    def begin(self, args):
        self.ensure()
        self.page.wait_for_timeout(1)
        self.notes, self.blocked, self.new_pages = [], None, []
        a = args.get("_accept")
        self.accept = [str(a[0]), str(a[1])] if isinstance(a, list) and len(a) == 2 else None
        self.busy = True

    def t_peek(self, args):
        """모델에게 안 보이는 조회(아무것도 바꾸지 않음): 지금 탭의 사이트 + n번 요소의 실제 글자."""
        fn = str(args.get("fn") or "")
        if fn in points.POINT_FNS:
            return self.peek_point(args, fn)
        self.ensure()
        self.page.wait_for_timeout(1)
        if self.held:                              # 앞 동작의 요청이 서 있으면 새로 볼 것 없이 그것부터
            return {"text": "", "structured": dict(self.seen, held=self.waiting())}
        self._need_answer()
        if fn == "has_link":                       # 이 주소가 지금 화면에서 사람 눈에 보이는 링크로 글자 그대로 있나(맞다·아니다만)
            want = str(args.get("url") or "")
            has = False
            for fr in self.page.frames:
                try:
                    if fr is not self.page.main_frame and not fr.frame_element().is_visible():
                        continue
                    els = fr.evaluate_handle(SEEN_JS, {"u": want, "listed": bool(args.get("listed"))})
                    has = has or any(self.painted(e.as_element()) for e in els.get_properties().values() if e.as_element())
                except Exception:  # noqa — 사라진 틀
                    continue
            return {"text": "", "structured": {"has_link": has}}
        sc = {"host": rules.host_key(self.page.url), "url": self.hide(self.page.url), "show_url": self.hide(rules.show_url(self.page.url)),
              "company_google": rules.company_google(self.page.url, self.a.company_hosts), "title": self.hide(rules.norm(self.page.title())[:80]),
              "fp": hashlib.sha1((self.page.url + str(self.page.evaluate("()=>scrollY+'|'+(document.body?document.body.innerText:'').slice(0,3000)"))
                                  ).encode("utf-8")).hexdigest()[:12]}
        if fn in ("browser_click", "browser_type", "browser_select", "browser_download") or fn == "browser_open" and args.get("n") is not None:
            n, fr, el, o, f = self._look_at(args, "click" if fn == "browser_click" else None, bool(args.get("submit")))
            if fn == "browser_select":
                op = self._option(f, args.get("value"))
                f["option"], f["option_value"] = op["t"], op["v"]
            f.pop("options", None)
            jd = rules.judge(f) if fn != "browser_select" else rules.judge_option(f)
            if args.get("submit") and not jd["danger"]:
                jd = rules.judge_submit(f)
            if jd["danger"] or args.get("_sure"):
                for left in (2, 1, 0):
                    try:
                        f["around"], ar = self.note_around(el, fr, args.get("_prev"))
                        n, fr, el, o, g = self._look_at(dict(args, n=n, _prev=f["around"]), None, bool(args.get("submit")))
                        break
                    except base.ToolError:         # 새 카드를 만드는 사이 표를 또 다시 그림: 말없이 끝내지 않게 처음부터 다시 읽는다
                        if not left or not args.get("_prev"):
                            raise
                        n, fr, el, o, _g = self._look_at(args, None, bool(args.get("submit")))
                f = dict(g, around=f["around"], **({"option": f["option"], "option_value": f["option_value"]} if "option" in f else {}))      # 카드에 적는 것은 뒤에 읽은 화면
                f.pop("options", None)
                self.arounds[f["around"]].update(sig=f["sig"], loose=f["_loose"])
                hs = [rules.norm(x) for x in [*(ar.get("outer") or []), *(ar.get("heads") or [])] if rules.norm(x)]
                near, ck = rules.norm(ar.get("near")), [rules.norm(x) for x in ar.get("checked") or []]
                for h in hs:
                    near = near.replace(h, "", 1).strip(" ·")
                f["row_all"] = rules.norm(ar.get("row"))
                who = [x for x in map(rules.norm, ar.get("who") or []) if x and not any(x in h for h in hs)]
                for x in who:
                    near = near.replace(x, "", 1)
                near = re.sub(r"^[\s·]+|[\s·]+$", "", near)
                self.name_target(f["around"], " · ".join([*hs, *who, f["row_all"], *ck]), [*who, f["row_all"]])
                named = " ".join([*hs, *re.findall(r"\S*\d{3,}\S*|\S+\s*님", near)])
                unsure = bool(ar.get("unsure"))               # 줄 밖 이름의 짝이 확실하지 않음: 남의 이름을 적지 않고 그렇다고만 알린다
                f["grew"] = bool(ar.get("grew"))
                f["unknown"] = ("text" if ar["unsure"] == "text" else "unsure") if unsure else not (f["row_all"] or who or ck or rules.specific(named))      # 제목이 「회원 관리」 뿐이고 이름표도 고른 줄도 없음
                f["about"] = " · ".join(x for x in (" › ".join(dict.fromkeys(hs)), *who, "" if f["row_all"] or unsure else near, f"골라 둔 것 {len(ck)}개({', '.join(ck[:20])})" if ck else "") if x)
            sc.update(n=n, facts=json.loads(self.hide(json.dumps(f, ensure_ascii=False))), label=self.hide(o["label"]))
            sc["facts"]["sig"] = f["sig"]
            sc["facts"].pop("_loose", None)
        return {"text": "", "structured": sc}

    def link(self, args) -> str:
        """보기 전용: n 번 링크의 http(s) 주소. 누르지 않는다. 되돌릴 수 없는 말이 글자나 주소에 있으면 열지 않는다."""
        n, fr, el, o = self.find(args)
        f = self.facts(el, fr, known=o)
        self.expect(args, f)
        href = f["href"]
        if not href or o["kind"] != "link" or href.split("#")[0] == self.page.url.split("#")[0] and "#" in href:
            raise base.ToolError(f"[{n}] 은 주소가 있는 링크가 아닙니다. " + VIEW_SAY, "이 판에서는 누르지 않음", {"view": True})
        if reqs.never_open(f["labels"], href):
            raise base.ToolError(VIEW_SAY, "이 판에서는 누르지 않음", {"view": True})
        return href

    def t_open(self, args):
        if self.view:
            if args.get("n") is not None and not args.get("url"):
                self.ensure()
                args = dict(args, url=self.link(args))
            if reqs.never_open([], args.get("url")):
                raise base.ToolError(VIEW_SAY, "이 판에서는 누르지 않음", {"view": True})
        url, why = rules.check_url(args.get("url"))
        if not url:
            raise base.ToolError(why, "열 수 없는 주소")
        self.begin(args)
        self.check_cancel()
        for x in [x for x in self.held if x["act"] is self.back]:      # 켜며 이어 연 화면이 보내려던 것: 곧 다른 곳으로 가므로 여쭙지 않고 버린다
            self.held.remove(x)
            self._stop(x["rid"])
        if self.held:
            return self._hold_first()
        self.start_act("browser_open", "사이트 열기", args)
        self.hand_docs.discard(self.page)
        self.hand_sites.add(rules.site_of(url))
        if self.page in self.used and self.page not in self.clean:      # 만졌던 화면을 떠남: 그 화면이 마지막으로 보내는 것과 새 화면의 것을 가려야 한다
            self.opening.add(self.page)
            self.left[self.page] = rules.site_of(self.page.url)
        else:
            self.clean.add(self.page)
        try:
            self._fire(lambda: self.page.goto(url, wait_until="commit", timeout=30000))
        except Exception as e:  # noqa
            self.opening.discard(self.page)            # 새 화면이 안 열림(파일이거나 끊김)
            self.page.wait_for_timeout(300)
            if self.blocked:
                return self.look("화면을 떠나기 전 확인이 필요해 그대로 두었습니다.", "그대로 둠")
            if self.dls:
                got = self._save_downloads()
                if any(x.get("child") for x in got):
                    raise base.ToolError(CHILD_SAY, "받지 않음")
                ok, bad, n = self._files_say(got)
                if not ok:
                    return self._not_got(bad or "받는 중에 끊겼습니다", n)
                return self.look(f"받았습니다: {', '.join(ok)} (폴더: {self.a.download_dir})", f"받았습니다 · {', '.join(ok)}"[:60] + (f" · {n}개는 못 받았습니다" if n else ""), extra={"files": ok, "files_bad": n})
            if "ERR_ABORTED" not in str(e) and "interrupted by another navigation" not in str(e):
                raise
        self._again()
        self._settle(first=True)
        self._again()
        self._follow()
        self._save_downloads()
        if self.page.url.startswith("chrome-error:"):
            raise base.ToolError("사이트가 열리지 않습니다. " + OPEN_HINT + ".", OPEN_FAIL, {"hint": OPEN_HINT})
        return self.look("사이트를 열었습니다.", "사이트 엶")

    def t_look(self, args):
        self.begin(args)
        return self._with_files("", "화면 봄")

    def _after(self, head, did, wait_ms=250, extra=None):
        self.page.wait_for_timeout(wait_ms) if not self.page.is_closed() else None
        self._again()
        self._prove()
        if self._stuck():
            return self.look(head, did, extra=extra)
        if not self.view and not self.free and not self.held and self.act is not None and self.act["kind"] in HANDS:
            for x in [x for x in self.mute if x["page"] is self.page and x["why"] == "저절로" and not x["ping"]]:      # 누른 일이 이 답을 기다리고 있을 수 있다(화면이 넘어갔으면 이미 버려져 없음)
                self.mute.remove(x)
                self.held.append(dict(x, act=self.act, ck="", heads=None, forms=None, late=bool(self.act["ok"])))
        self._follow()
        self._settle()
        self._again()
        self._done_watch()
        self._follow()
        if self.blocked:
            head = f"확인창 「{self.blocked['message']}」 창이 떠서 확인을 누르지 않고 닫았습니다. 앱이 본부장님께 카드로 여쭙니다."
        return self._with_files(head, did, extra)

    def t_click(self, args):
        self.begin(args)
        if self.held:
            return self._hold_first()
        for left in range(4, -1, -1):
            try:
                n, fr, el, o = self.find(args, "click")
            except base.ToolError:                 # 「불러오는 중」 으로 잠깐 비는 표
                if not left or not args.get("_around"):
                    raise
                self.page.wait_for_timeout(500)
                continue
            try:
                name = self._ready(args, n, fr, el, o)
                break
            except Exception as e:  # noqa — 보는 사이 표를 다시 그려 버튼이 새것이 됨: 같은 버튼을 다시 찾아 처음부터 견준다
                if not args.get("_around") or el.evaluate("e=>e.isConnected"):
                    raise
                if not left:                       # 볼 때마다 새로 그려짐: 아직 누르지 않았으니 새 카드로
                    raise base.ToolError("화면이 자꾸 새로 그려져 누르지 않았습니다. 앱이 새 카드로 다시 여쭙니다.", "화면이 바뀌어 누르지 않음", {"changed": True, "around": True}) from e
        try:
            hits = fr.evaluate_handle(HITS_JS)          # 이 창에 정말 눌림이 들어갔는지 센다(페이지에는 보이지 않음)
        except Exception:  # noqa
            hits = None
        try:
            self._fire(lambda: el.click(timeout=3000, no_wait_after=True))
        except Exception as e:  # noqa
            if not self.blocked and not self.notes and not self.held:
                try:
                    n_hit, clicked = hits.evaluate("s=>[s.n,s.c]") if self._answers(1500) else (-1, 0)      # 멈춘 화면에는 묻지 않는다
                except Exception:  # noqa — 화면이 넘어감: 눌렸는지 모른다
                    n_hit, clicked = -1, 0
                if n_hit == 0 and args.get("_around"):      # 누르기 직전에 버튼이 새것으로 바뀜. 아직 아무것도 안 눌림 → 새 카드
                    self.act.update(ok=False, fires=[])
                    raise base.ToolError("누르기 직전에 화면이 새로 그려져 누르지 않았습니다. 앱이 새 카드로 다시 여쭙니다.", "화면이 바뀌어 누르지 않음", {"changed": True, "around": True}) from e
                if n_hit != 0 and not clicked:     # 눌림이 끝까지 들어간 것(clicked)이면 누른 것으로 보고 그대로 이어 간다
                    raise base.ToolError(f"「{name}」 버튼을 눌렀는지 확인하지 못했습니다. 다시 누르지 않았습니다. 크롬 창에서 됐는지 확인해 주세요.", "눌렸는지 모름 — 크롬 창에서 확인해 주세요") from e
                if not clicked:
                    raise
        return self._after(f"[{n}] 「{name}」 누름.", f"「{name}」 누름")

    def _ready(self, args, n, fr, el, o) -> str:
        f = self.facts(el, fr, known=o)
        self.expect(args, f)
        self.same_around(args, el, fr)
        if f["disabled"]:
            raise base.ToolError(f"[{n}] 「{o['label'][:40]}」 버튼은 지금 흐려서 누를 수 없습니다.", "흐린 버튼")
        if f["type"] == "file":
            raise base.ToolError("파일 올리기 칸은 누르지 않습니다. browser_upload(n, files) 로 올리세요.", "파일 올리기 칸")
        name = self.hide(rules.norm((f["labels"] or [o["label"]])[0])[:40]) or "글자 없는 버튼"
        el.scroll_into_view_if_needed(timeout=4000)
        el.click(trial=True, timeout=6000)          # 누르지 않고 누를 수 있는지만
        self.check_cancel()
        self.expect(args, self.facts(el, fr, known=o))       # 누르기 바로 전 한 번 더
        self.same_around(args, el, fr, quick=True)
        self.start_act("browser_click", f"「{name}」 누르기", args)
        return name

    def t_type(self, args):
        self.begin(args)
        if self.held:
            return self._hold_first()
        text = args.get("text")
        if not isinstance(text, str):
            text = "" if text is None else str(text)
        n, fr, el, o = self.find(args)
        f = self.facts(el, fr, submit=bool(args.get("submit")), known=o)
        self.expect(args, f)
        self.same_around(args, el, fr)
        if f["kind"] != "input":
            raise base.ToolError(f"[{n}] 은 글을 넣는 칸이 아닙니다.", "입력칸 아님")
        secret = f["password"] or (not f["search"] and rules.looks_secret(text))
        if secret:
            self.remember_secret(text)
        if text.strip():
            self.typed.append(text.strip())
        self.check_cancel()
        name = self.hide(rules.norm((f["labels"] or [o["label"]])[0])[:40]) or "입력칸"
        self.start_act("browser_type", f"「{name}」 칸에 " + ("넣고 엔터" if args.get("submit") else "넣기"), args)
        el.scroll_into_view_if_needed(timeout=4000)
        try:
            self._fire(lambda: el.fill(text, timeout=5000))
        except Exception:  # noqa — 날짜 칸 등
            el.click(timeout=3000)
            self.page.keyboard.press("Control+A")
            self.page.keyboard.type(re.sub(r"[\r\n]+", " ", text))      # 줄바꿈이 엔터(보내기)로 눌리지 않게
        did = rules.typed_note(name, text, secret)
        if args.get("submit"):
            self.check_cancel()
            if self.held:                          # 글을 넣는 것만으로 나가려는 요청이 생김 — 엔터는 아직 치지 않는다
                return self._after(f"[{n}] {did}. 엔터는 아직 치지 않았습니다.", did, 120)
            self.expect(args, self.facts(el, fr, submit=True, known=o))
            self._fire(lambda: el.press("Enter", timeout=3000, no_wait_after=True))
            did += " · 엔터"
        return self._after(f"[{n}] {did}.", did, 300 if args.get("submit") else 120)

    @staticmethod
    def _option(f, value):
        ops = f.get("options")
        if ops is None:
            raise base.ToolError("고르는 칸(선택칸)이 아닙니다. browser_click 으로 눌러 여세요.", "선택칸 아님")
        k = lambda s: rules.norm(s).replace(" ", "").lower()
        v = k(value)
        hit = [o for o in ops if k(o["t"]) == v] or [o for o in ops if k(o["v"]) == v and v] or [o for o in ops if v and v in k(o["t"])]
        if len(hit) != 1:
            raise base.ToolError("그 값으로 고를 수 없습니다. 고를 것: " + ", ".join(o["t"] for o in ops[:30]), "고를 것 없음")
        return hit[0]

    def t_select(self, args):
        self.begin(args)
        if self.held:
            return self._hold_first()
        n, fr, el, o = self.find(args)
        f = self.facts(el, fr, known=o)
        op = self._option(f, args.get("value"))
        self.expect(args, f)
        self.same_around(args, el, fr)
        self.check_cancel()
        self.start_act("browser_select", f"「{op['t'][:30]}」 고르기", args)
        if self.act["ok"]:
            def pick():
                a, b = el.evaluate(PICK_JS, [op["v"], op["t"]])
                self.act["marks"]["pick"] = {"a": float(a), "b": float(b), "forms": []}
            self._fire(pick)
        else:
            self._fire(lambda: el.select_option(value=op["v"], timeout=4000) if op["v"] else el.select_option(label=op["t"], timeout=4000))
        return self._after(f"[{n}] 에서 「{op['t']}」 고름.", f"「{self.hide(op['t'][:30])}」 고름")

    def t_scroll(self, args):
        self.begin(args)
        if self.held:
            return self._hold_first()
        self.start_act("browser_scroll", "화면 넘기기", args)
        d = -1 if str(args.get("direction") or "down").lower().startswith(("up", "위")) else 1
        moved = self.page.evaluate(SCROLL_JS, d)
        self.page.wait_for_timeout(350)
        self._settle()
        w = "아래" if d > 0 else "위"
        return self.look(f"{w}로 내렸습니다." if d > 0 and moved else (f"{w}로 올렸습니다." if moved else f"더 {w}로 갈 곳이 없습니다."), f"{w}로 넘김")

    def t_back(self, args):
        self.begin(args)
        if self.held:
            return self._hold_first()
        self.start_act("browser_back", "이전 화면으로", args)
        try:
            self.page.go_back(wait_until="commit", timeout=15000)
        except Exception:  # noqa
            if not self.blocked and not self.held:
                raise
        return self._after("이전 화면으로 돌아갔습니다.", "이전 화면으로 돌아감")

    def t_wait(self, args):
        self.begin(args)
        try:
            s = float(args.get("seconds", 3))
        except (TypeError, ValueError):
            s = 3.0
        s = max(0.5, min(30.0, s))
        end = time.time() + s
        while time.time() < end:
            self.check_cancel()
            self.page.wait_for_timeout(min(200, max(1, int((end - time.time()) * 1000))))
        self._follow()
        return self._with_files(f"{s:g}초 기다렸습니다.", f"{s:g}초 기다림")

    def t_table(self, args):
        self.begin(args)
        ts = []
        for fr in self.page.frames:
            try:
                ts += fr.evaluate(TABLES_JS, {"max": TABLE_ROWS_MAX, "sk": self.pw_keys})
            except Exception:  # noqa
                pass
        if not ts:
            raise base.ToolError("지금 화면에 표가 없습니다. browser_look 의 보이는 글에서 찾으세요.", "표 없음")
        n = args.get("n")
        if n in (None, "", 0):
            i = max(range(len(ts)), key=lambda k: ts[k]["total"])
        else:
            try:
                i = int(n) - 1
            except (TypeError, ValueError):
                i = -1
            if not 0 <= i < len(ts):
                raise base.ToolError(f"표 번호는 1~{len(ts)} 입니다.", "없는 표 번호")
        t = ts[i]
        rows = [" | ".join(str(c).replace("|", "/") for c in r) for r in t["rows"]]
        url = self.hide(self.page.url)
        head = f"표 {i + 1}/{len(ts)} · {t['total']}줄 · 주소: {url}" + (f" (앞 {len(rows)}줄만 — 검색칸으로 좁혀 보세요)" if t["total"] > len(rows) else "")
        fp = hashlib.sha1((url + "\n".join(rows)).encode("utf-8")).hexdigest()[:12]
        return {"text": self.hide(head + "\n" + "\n".join("| " + r + " |" for r in rows)),
                "structured": {"summary": f"표 읽음 · {t['total'] - 1}건" if t.get("head") else f"표 읽음 · {t['total']}줄", "url": url, "show_url": self.hide(rules.show_url(self.page.url)),
                               "host": rules.host_key(self.page.url), "title": self.hide(rules.norm(self.page.title())[:120]), "shot": self.shot(),
                               "rows": t["total"], "external_text": True, "fp": fp, "login": False,
                               "company_google": rules.company_google(self.page.url, self.a.company_hosts)}}

    def _fetch_file(self, args):
        """보기 전용: 링크의 주소로 바로 받는다(누르지 않음). 로그인 쿠키는 이 창의 것."""
        try:
            url = self.link(args)
        except base.ToolError as e:
            if e.extra.get("view") or "링크가 아닙니다" in str(e):
                raise base.ToolError("이 파일은 주소로 받을 수 없습니다. 본부장님께 「크롬 창에서 직접 눌러 받아 주세요」 하고 알려 드리세요.", "크롬 창에서 직접 눌러 받아 주세요", {"view": True})
            raise
        self.start_act("browser_download", "파일 받기", args)
        near = not rules.inner(url, self.page.url)              # 카드 없이 온 바깥 주소면 안쪽 기계로 넘기는 것도 따라가지 않는다
        t, back = self.ctx.new_page(), self.page               # 따로 연 탭에서 주소로(지금 보던 화면은 그대로)
        self.owner[t] = "hand"
        self.far_tab = (t, back.url) if near and not self.free else None      # 결정 33: 확인 카드가 꺼져 있으면 이 PC·집 안 주소의 파일도 그냥 받는다
        self.dls, r, nm, got = [], None, "", []
        try:
            try:
                r = t.goto(url, referer=back.url, wait_until="commit", timeout=60000)
            except Exception:  # noqa — 파일이면 화면 대신 내려받기가 시작됨
                pass
            end = time.time() + (3 if r is not None else 20)
            while time.time() < end and not self.dls and not (r is not None and "html" in r.headers.get("content-type", "")):
                self.check_cancel()
                t.wait_for_timeout(100)
            if self.dls:
                got = self._save_downloads()
                nm = got[0]["name"]
                if got[0].get("child"):
                    raise base.ToolError(CHILD_SAY, "받지 않음")
            elif r is not None and model_find.CHILD_RX.search(urllib.parse.unquote(r.url)):
                raise base.ToolError(CHILD_SAY, "받지 않음")
            elif r is not None and r.ok and "html" not in r.headers.get("content-type", ""):      # 그림·PDF 처럼 크롬이 바로 보여 주는 파일
                p = self._free_path(urllib.parse.unquote(urllib.parse.urlsplit(r.url).path.rsplit("/", 1)[-1]))
                with open(p, "wb") as f:
                    f.write(r.body())
                got = [self._got(p)]
                nm = got[0]["name"]
        finally:
            for x in [x for x in self.held if x["page"] is t]:      # 파일이 아니라 화면이었으면 그 화면이 보내려던 것은 버린다
                self.held.remove(x)
                self._stop(x["rid"])
            self.far_tab = None
            t.close()
            self.page, self.new_pages, self.notes = back, [], []
        if not nm and self._files_say(got)[1]:
            return self._not_got(self._files_say(got)[1])
        if not nm:
            raise base.ToolError("그 주소는 파일이 아니라 화면이거나 사이트가 주지 않았습니다. browser_open(n) 으로 열어 보거나, 본부장님께 「크롬 창에서 직접 눌러 받아 주세요」 하고 알려 드리세요.", "크롬 창에서 직접 눌러 받아 주세요", {"view": True})
        return self.look(f"파일을 받았습니다: {nm} (폴더: {self.a.download_dir})", f"받았습니다 · {nm}"[:60], extra={"files": [nm]})

    def t_view_only(self, args):
        raise base.ToolError(VIEW_SAY, "이 판에서는 누르지 않음", {"view": True})

    def t_download(self, args):
        self.begin(args)
        if self.held:
            return self._hold_first()
        if self.view:
            return self._fetch_file(args)
        n, fr, el, o = self.find(args)
        f = self.facts(el, fr, known=o)
        self.expect(args, f)
        self.same_around(args, el, fr)
        self.start_act("browser_download", f"「{self.hide(o['label'][:40])}」 눌러 파일 받기", args)
        el.scroll_into_view_if_needed(timeout=4000)
        el.click(trial=True, timeout=6000)
        self.check_cancel()
        self.expect(args, self.facts(el, fr, known=o))
        self.same_around(args, el, fr, quick=True)
        try:
            self._fire(lambda: el.click(timeout=3000, no_wait_after=True))
        except Exception:  # noqa
            if not self.blocked and not self.held:
                raise
        return self._catch_file()

    def _catch_file(self):
        self._again()
        self._prove()
        end = time.time() + 20
        while time.time() < end and not self.dls and not self.blocked and not self.held:
            self.check_cancel()
            self.page.wait_for_timeout(150) if not self.page.is_closed() else time.sleep(0.15)
        got = self._save_downloads()
        ok = [x for x in got if x["name"]]
        if not ok and not self.blocked and not self.held:
            self._follow()
            return self._not_got(self._files_say(got)[1] or "사이트가 파일을 보내 주지 않았습니다", len(got))
        bad = len(got) - len(ok)
        ex = {"files": [x["name"] for x in ok], "files_bad": bad}
        return self._after(f"파일을 받았습니다: {', '.join(ex['files'])} (폴더: {self.a.download_dir})" if ok else "",
                           f"받았습니다 · {', '.join(ex['files'])}"[:60] + (f" · {bad}개는 못 받았습니다" if bad else "") if ok else "파일 받기", extra=ex if ok else None)

    # ---------- 세워 둔 요청 보내기·그만두기(앱만 부름) ----------
    def t_release(self, args):
        """✅: 카드에 보인 그 요청들만 그대로 보낸다(다시 만들지 않는다). query=true 면 「조회예요」 — 기억할 지문도 돌려준다(_key = 이 대화의 무작위 열쇠).
        num=true 면 카드에 보인 번호 칸 하나는 달라도 되게."""
        tok, ids = args.get("token"), set(args.get("ids") or [])
        hs = [x for x in self.held if x["act"]["id"] == tok and x["rid"] in ids]
        query = args.get("query") is True and all(x["forms"] for x in hs) and bool(re.fullmatch(r"[0-9a-f]{32,}", str(args.get("_key") or "")))
        if self.view and (not query or any(x["kind"] for x in hs)):      # 보기 전용: 화면이 스스로 낸 조회만 보낼 수 있다
            raise base.ToolError("보기 전용 판이라 보내지 않았습니다.", "사이트에 보내지 않음", {"view": True})
        w = self.waiting() or {}
        num = w.get("num") and hs[0]["num"] if query and args.get("num") is True and w.get("token") == tok and len(hs) == 1 else ""
        for x in hs:
            self.closed.pop(x["addr"], None)       # 바로 그 요청을 카드에서 보고 ✅ 하심 = 닫으신 것을 거두심
        if self.ctx is None or not hs or all(x["dead"] for x in hs):
            self.lost = {x["sig"] for x in hs}
            self.held = [x for x in self.held if x not in hs]
            return {"text": "기다리는 사이 요청이 끊겨 보내지 않았습니다.", "structured": {"summary": "요청이 끊겨 보내지 않음", "gone": True}}
        fresh = [p for p in self.new_pages if not p.is_closed()]
        self.begin(args)
        self.new_pages = fresh                     # 이 요청이 열던 새 창을 보낸 뒤 따라가게
        act = hs[0]["act"]
        if self.act is act:
            self.actor = "hand"
        keys = []
        for x in hs if query else []:
            fps = [reqs.seal(args["_key"], x["forms"][k]) for k in ("same", "token")] + ([reqs.seal(args["_key"], x["forms"]["num"][num])] if num else [])
            keys.append({"key": fps[0], "fps": sorted(set(fps)), "num": num, "k": args["_key"], "ck": reqs.seal(args["_key"], x["ck"])})      # 주소·작업 이름은 돌려주지 않는다(기억에는 지문만)
            self.book = self.book + [(args["_key"], set(fps), num, reqs.seal(args["_key"], x["ck"]))]      # 쿠키는 카드를 띄울 때의 것
        self.answers = []
        sent, twins = [], [x for x in self.held if x not in hs]
        for x in hs:
            if self._go(x["rid"], x, x["heads"] if query else None):
                sent.append(x)
                continue
            y = next((y for y in twins if y["sig"] == x["sig"] and self._go(y["rid"], y)), None)      # 끊긴 것을 사이트가 똑같이 다시 보내 놓았으면 그 하나만
            if y is not None:
                twins.remove(y)
                sent.append(y)
        done = {x["sig"] for x in sent}
        for y in list(twins):
            if y["act"] is act and y["addr"] not in self.closed and reqs.known(y["forms"], self.book, y["ck"]):      # 카드가 떠 있는 동안 쌓인 같은 조회(2~3초마다 보내는 알림 등)
                twins.remove(y)
                self._go(y["rid"], y, y["heads"])
            elif y["act"] is act and y["sig"] in done:      # 방금 보낸 것과 글자까지 같은 되풀이 — 두 번 보내지 않는다
                twins.remove(y)
                self._stop(y["rid"])
        self.held = twins
        act["shown"] = []
        if not sent:
            self.lost = {x["sig"] for x in hs}
            return {"text": "기다리는 사이 요청이 끊겨 보내지 않았습니다.", "structured": {"summary": "요청이 끊겨 보내지 않음", "gone": True, "keys": keys}}
        end, codes = time.time() + 20, []
        while time.time() < end:
            self.check_cancel()
            got = list(self.answers)
            codes = [next((c for m, u, c in got if (m, u) == (x["method"], x["url"])), None) for x in sent]
            if all(codes) or any(x["page"] is None or x["page"].is_closed() for x in sent) and time.time() > end - 18:
                break
            self.page.wait_for_timeout(100) if not self.page.is_closed() else time.sleep(0.1)
        bad = [c for c in codes if c and c >= 400]
        lost = len(hs) - len(sent)
        say = f"사이트가 받지 않았습니다(응답 {bad[0]})" if bad else ("보냈습니다. 사이트가 받았습니다" if all(codes) else "보냈습니다. 사이트의 답은 아직 확인하지 못했습니다")
        if lost:
            say += f" · {lost}건은 기다리는 사이 끊겨 보내지 않았습니다"
        ex = {"sent": len(sent), "lost": lost, "codes": codes, "keys": keys}
        if act["kind"] == "browser_download":
            r = self._catch_file()
            r["structured"].update(ex)
            return r
        did = ("조회 보냄" if query else act["label"].replace("누르기", "누름").replace("넣고 엔터", "넣고 엔터 침").replace("고르기", "고름")) + (" · 사이트가 받음" if all(codes) and not bad else "")
        return self._after(say + ".", say if bad or lost else did, extra=ex)

    def t_drop(self, args):
        """취소·「그만」: 세워 둔 것을 보내지 않고 끝낸다. 닫으신 것은 주소로 기억하고, 새 동작 없이 다시 보내려 하면 조용히 막는다."""
        n = 0
        for x in self.held:
            x["act"]["no"] = True
            if x["addr"]:
                self.closed.pop(x["addr"], None)
                self.closed[x["addr"]] = True
            if not x["dead"] and self.net is not None:
                self._stop(x["rid"])
                n += 1
        while len(self.closed) > 2000:
            self.closed.pop(next(iter(self.closed)))
        self.held = []
        if self.act is not None and args.get("all"):
            self.act["no"], self.act["ok"] = True, False
        return {"text": "", "structured": {"dropped": n}}

    @staticmethod
    def read_book(rows) -> list:
        return [(str(x["k"]), {str(f) for f in x["fps"]}, str(x.get("num") or ""), str(x.get("ck") or "")) for x in rows if isinstance(x, dict) and re.fullmatch(r"[0-9a-f]{32,}", str(x.get("k") or "")) and isinstance(x.get("fps"), list)]

    def t_held(self, args, _ctx=None):
        if args.get("_free") is False:                           # 확인 카드를 켜시면 다음 동작을 기다리지 않고 바로 문을 닫는다
            self.free = False
        """앱이 틈틈이 묻는 것(줄을 서지 않고 바로 답함): 늦게 나가려다 세워진 요청이 있나."""
        if isinstance(args.get("_known"), list):
            self.book = self.read_book(args["_known"])
        return {"text": "", "structured": {"held": self.waiting(), "passed": list(self.passed), "silent": self.silent, "ads": self.ads}}

    def t_tabs(self, args):
        self.begin(args)
        ps = [p for p in self.ctx.pages if not p.is_closed()]
        ls = []
        for i, p in enumerate(ps, 1):
            try:
                t = rules.norm(p.title())[:80]
            except Exception:  # noqa
                t = ""
            ls.append(self.hide(f"{i}. {t or '(제목 없음)'} — {rules.show_url(p.url)}" + (" ← 지금" if p is self.page else "")))
        return {"text": "\n".join(ls), "structured": {"summary": f"탭 {len(ps)}개", "url": self.hide(self.page.url), "show_url": self.hide(rules.show_url(self.page.url)),
                                                      "host": rules.host_key(self.page.url), "title": "", "shot": "", "external_text": True,
                                                      "fp": hashlib.sha1("\n".join(ls).encode()).hexdigest()[:12]}}

    def t_tab(self, args):
        self.begin(args)
        ps = [p for p in self.ctx.pages if not p.is_closed()]
        try:
            i = int(args.get("i"))
        except (TypeError, ValueError):
            i = 0
        if not 1 <= i <= len(ps):
            raise base.ToolError(f"탭 번호는 1~{len(ps)} 입니다.", "없는 탭")
        self.page = ps[i - 1]
        if not self.link_url:                      # 차선우 전용 크롬에서는 본부장님이 보고 계신 탭을 바꾸지 않는다(뒤에서도 보이고 눌린다)
            self.page.bring_to_front()
        self._settle()
        return self.look(f"{i}번째 탭을 봅니다.", f"{i}번째 탭으로")


def make_handlers(b: Browser):
    def h(fn, timeout=75):
        def go(args, ctx):
            if isinstance(args.get("_known"), list):
                b.book = b.read_book(args.pop("_known"))
            if fn.__name__ not in ("t_peek", "t_release", "t_drop", "t_human"):      # 앱이 속으로 묻는 것은 동작이 아니다
                b.stale_before, b.stale_now = b.stale_now, False
            noopen, free = args.pop("_noopen", None) is True, args.pop("_free", None) is True
            eye, unit = args.pop("_eye", None) is True, str(args.pop("_unit", "") or "")

            def job(_job):
                b.noopen = noopen
                if free and not b.free and b.net is not None:      # 카드를 끄시기 전에 세워 둔 것은 보내지 않고 버린다(그때는 여쭙던 것)
                    for x in b.held:
                        b._stop(x["rid"])
                    b.held = []
                    b._mute_off()
                b.free = free
                b.want_eye, b.unit, b.mix_fp = eye, unit, False
                try:
                    return fn(args)
                finally:
                    b.want_eye = b.mix_fp = False
                    b._deaf()                      # 고르기 창 듣기는 크롬 손이 움직이는 동안만
            return b.run_job(job, ctx, timeout)
        return go
    no = b.view and h(b.t_view_only)
    return {"browser_open": h(b.t_open), "browser_look": h(b.t_look), "browser_click": no or h(b.t_click), "browser_type": no or h(b.t_type),
            "browser_select": no or h(b.t_select), "browser_scroll": h(b.t_scroll), "browser_back": h(b.t_back), "browser_wait": h(b.t_wait),
            "browser_table": h(b.t_table), "browser_download": h(b.t_download, 600), "browser_tabs": h(b.t_tabs), "browser_tab": h(b.t_tab),
            "browser_mouse": no or h(b.t_mouse), "browser_keys": no or h(b.t_keys), "browser_upload": no or h(b.t_upload, 180), "browser_calc": points.t_calc,
            "_human": h(b.t_human), "_peek": h(b.t_peek), "_release": h(b.t_release), "_drop": h(b.t_drop), "_held": b.t_held}


def _t(name, desc, props=None, req=()):
    return {"name": name, "description": desc, "inputSchema": {"type": "object", "properties": props or {}, "required": list(req)}}


_N = {"type": "integer", "description": "browser_look 번호"}
TOOLS = [
    _t("browser_open", "크롬 창에서 주소를 열고 화면(번호 목록·글)을 돌려준다. 로그인이 필요한 관리자 사이트도 된다.", {"url": {"type": "string"}}, ("url",)),
    _t("browser_look", "지금 크롬 화면: 주소·누를 수 있는 것 번호 목록·보이는 글."),
    _t("browser_click", "번호(n)로 누른다. 번호를 모르면 text(버튼 글자).", {"n": _N, "text": {"type": "string"}}),
    _t("browser_type", "입력칸 n 에 글을 넣는다. submit=true 면 엔터까지.", {"n": _N, "text": {"type": "string"}, "submit": {"type": "boolean"}}, ("n", "text")),
    _t("browser_select", "선택칸 n 에서 value(보이는 글)를 고른다.", {"n": _N, "value": {"type": "string"}}, ("n", "value")),
    _t("browser_scroll", "화면을 넘긴다.", {"direction": {"type": "string", "enum": ["down", "up"]}}),
    _t("browser_back", "이전 화면으로."),
    _t("browser_wait", "기다린 뒤 다시 본다(30초까지).", {"seconds": {"type": "number"}}),
    _t("browser_table", "화면의 표를 줄·칸 글자로 읽는다. n = 표 번호(비우면 가장 큰 표).", {"n": {"type": "integer"}}),
    _t("browser_download", "번호 n 을 눌러 파일을 받는다.", {"n": _N}, ("n",)),
    _t("browser_tabs", "열린 탭 목록."),
    _t("browser_tab", "i 번째 탭으로 옮긴다.", {"i": {"type": "integer"}}, ("i",)),
] + points.tools(_t, _N)

LINK_SAY = " 어느 크롬인지 본부장님께 되묻지 않는다."
HANDS = ("browser_click", "browser_type", "browser_select") + points.POINT_FNS
VIEW_TOOLS = [t for t in TOOLS if t["name"] not in HANDS + ("browser_open", "browser_download")] + [
    _t("browser_open", "크롬 창에서 주소(url)나 browser_look 의 링크 번호(n)를 열고 화면(번호 목록·글)을 돌려준다. 로그인이 필요한 관리자 사이트도 된다.", {"url": {"type": "string"}, "n": _N}),
    _t("browser_download", "파일 링크 번호 n 의 파일을 받는다.", {"n": _N}, ("n",))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile-dir", required=True)
    ap.add_argument("--profile-new", type=int, default=1)   # 0 = 폴더가 없으면 만들지 않고 멈춘다(앱이 정해 넘긴다)
    ap.add_argument("--shots-dir", required=True)
    ap.add_argument("--download-dir", required=True)
    ap.add_argument("--headless", type=int, default=0)      # 시험에서만 1
    ap.add_argument("--sandbox", type=int, default=1)       # 크롬 안전 상자. 시험 방(관리자 계정 리눅스)에서만 0
    ap.add_argument("--executable", default="")             # 비우면 설치된 크롬 → 없으면 Playwright 크로미움
    ap.add_argument("--shots-keep", type=int, default=200)
    ap.add_argument("--shots-hours", type=float, default=72)
    ap.add_argument("--company-hosts", default="")
    ap.add_argument("--max-chars", type=int, default=14000)
    ap.add_argument("--hold", type=int, default=0)          # 1 = 나가는 바꾸기·보내기 요청을 세운다(앱은 언제나 1. 카드를 띄울 앱이 없으면 세워도 풀 사람이 없음)
    ap.add_argument("--link", default="")                   # 결정 54: 앱의 중계 자리(ws://127.0.0.1:…). 있으면 창을 띄우지 않고 차선우 전용 크롬에 잇는다
    ap.add_argument("--act", type=int, default=0)           # 1 = 누르기·입력도 함. 0(기본) = 보기 전용
    a = ap.parse_args()
    a.company_hosts = [x.strip() for x in a.company_hosts.split(",") if x.strip()]
    b = Browser(a)
    b.start()

    def bye(*_):
        b.shutdown()
        os._exit(0)
    for s in ("SIGTERM", "SIGINT", "SIGBREAK"):
        if hasattr(signal, s):
            try:
                signal.signal(getattr(signal, s), bye)
            except (ValueError, OSError):
                pass
    tools = VIEW_TOOLS if b.view else TOOLS
    if b.link_url:
        tools = [dict(t, description="본부장님이 로그인해 두신 차선우 전용 크롬에서 " + t["description"].replace("크롬 창에서 ", "") + LINK_SAY) if t["name"] == "browser_open" else t for t in tools]
    base.serve_threaded("chaseonu-browser-hands", "9.8", tools, make_handlers(b), max_chars=a.max_chars)
    b.shutdown()              # 앱이 꺼지면(표준입력 닫힘) 크롬을 얌전히 닫아 로그인을 남긴다


if __name__ == "__main__":
    main()
