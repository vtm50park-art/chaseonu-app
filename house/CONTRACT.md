# 새 집 — 약속 한 장 (서버와 화면이 함께 지키는 것)

목표 한 줄: **말씀 → 두뇌 → 도구 → 결과 → 답.** 그 사이에 아무것도 끼우지 않는다.

- 파이썬 3.11 표준 라이브러리만. 서버 `house/app.py` 와 작은 모듈 몇 개, 화면 `house/static/`.
- 기존 도구 서버 `mcp/*.py`(stdio MCP)를 그대로 불러 쓴다. 고치지 않는다.
- 기존 앱과 나란히 돈다: 기본 포트 8190, 자료 폴더 따로. 옛 앱의 폴더와 파일에는 쓰지 않는다.
- 화면 글은 쉬운 한국어. 대화 글을 기록 파일에 찍지 않는다. 바깥으로 보내지 않는다.

## API (JSON, 로그인 쿠키 필요. 바꾸는 요청에는 머리말 `X-House: 1`)
| 길 | 하는 일 | 답 |
|---|---|---|
| GET /api/state | 처음 켤 때 | `{setup:bool, login:bool, brain:{name,ok}, tools:[{id,label,on,ok}], title}` |
| POST /api/setup {password} · POST /api/login {password} · POST /api/logout | 로그인 | `{ok}` |
| GET /api/convs · POST /api/convs · PATCH /api/convs/{id} {title} · DELETE /api/convs/{id} | 대화방 | `[{id,title,updated}]` |
| GET /api/convs/{id} | 대화 글 | `{id,title,busy,messages:[M]}` |
| POST /api/convs/{id}/send {text, files:[fileId]} | 말씀. 바로 돌아오고 답은 아래 흐름으로 | `{ok,message:M}` |
| POST /api/convs/{id}/stop | 멈춤 | `{ok}` |
| GET /api/convs/{id}/events (SSE) | `text {id,delta}` · `think {id,delta}` · `tool {id,name,label,state:start|done|fail,summary,media:[url]}` · `credit {card:C}` · `done {id}` · `error {text}` · `ping` | |
| POST /api/files (몸통 = 파일, 머리말 X-Name) | 사진·파일 붙이기 | `{id,name,kind,url}` |
| GET /media/{이름} | 그림·영상·파일(Range 지원) | |
| POST /api/credit/{cardId} {ok:bool} | 크레딧 승인 | `{ok}` |
| GET/PUT /api/settings | 두뇌 고르기·성격 글·도구 켜고 끄기 | `{brains:[{name,size}],brain,persona,tools:[…]}` |

M = `{id, role:"user"|"assistant"|"tool", text, think, time, files:[{name,kind,url}], tools:[{name,label,state,summary,media:[url]}]}`
C = `{id, service, what, estimate, state:"wait"|"ok"|"no"}`

## 두뇌와 도구 사이
- 두뇌가 도구를 부르면 바로 돌리고 결과를 그대로 돌려준다. 되묻기·확인 카드·횟수 제한·답 고치기 없음. 끝은 두뇌가 도구 없이 답할 때, 또는 주인이 「멈춤」을 누를 때.
- 남기는 것 넷: ① 아이(미성년) 지키는 줄(도구 모듈에 이미 있는 것 그대로) ② 유료 크레딧 만들기만 승인 카드 ③ 비밀번호·열쇠를 화면과 기록에서 가림 ④ 똑같은 토막이 12번 넘게 이어지면 그 답의 생성만 끝냄.
- 그 밖의 막는 것, 지켜보는 것, 새로 여쭙는 것을 넣지 않는다.

---
# 둘째 장 — 창고와 인테리어 (집의 중심 기능)

**차선우가 스스로 찾고, 받고, 자리에 놓고, 바로 갈아 끼운다.** 주인은 말로 시켜도 되고 화면에서 눌러도 된다. 두 길은 같은 함수를 쓴다.

## 창고: 허깅페이스 · 씨비타이
| 길 | 하는 일 |
|---|---|
| GET /api/store/search?site=hf|civitai|all&q=&kind=&sort=&cursor= | 찾기. `{items:[{site,ref,name,by,kind,base,size,downloads,likes,thumb,licence,url,have:bool}],cursor}` |
| GET /api/store/item?site=&ref= | 판·파일·예시 그림·추천 설정. 파일마다 `{file,size,fits:"좋음"|"빠듯"|"큼",why}` |
| POST /api/store/get {site,ref,file?,use?} | 받기. 파일을 안 고르면 이 PC 에 맞는 것을 고른다. 주소를 그대로 붙여 넣어도 된다 |
| GET /api/store/jobs | 받는 중 목록 `{id,name,got,total,speed,left,state}` · 흐름은 GET /api/events(SSE) 의 `job` |
| POST /api/store/jobs/{id} {do:"pause"|"resume"|"cancel"} | 멈춤·이어받기·취소 |
| GET /api/shelf | 가진 모델 전부 `[{id,name,kind,size,site,thumb,used_by,trigger,note}]` |
| PATCH /api/shelf/{id} · POST /api/shelf/{id}/use {slot} · POST /api/shelf/{id}/remove | 이름표·끼우기·빼기(빼면 휴지통 자리로, 되돌릴 수 있음) |
| GET/PUT /api/keys | 사이트 열쇠 넣기. 돌려줄 때는 있다/없다만 |

- 종류: 두뇌(GGUF → 올라마), 그림 모델, 영상 모델, LoRA, VAE, 글 인코더, 확대, ControlNet, 임베딩, ComfyUI 워크플로. 받은 뒤 알맞은 자리에 스스로 놓고, 모자란 짝(VAE·인코더 등)이 있으면 같이 받는다.
- 끊기면 받던 데서 이어 받는다. 껐다 켜도 이어진다. 크기와 지문(SHA256)이 맞는지 본다. 여러 개를 나란히 받는다.
- 다 받으면 엔진 목록을 새로 읽혀 껐다 켜지 않고 바로 쓴다.
- 두뇌에게도 같은 도구를 준다: `store_search` `store_get` `shelf_list` `shelf_use` `shelf_remove`.

## 자리(slot)
두뇌 / 보는 눈 / 그림(실사·그림체·인물) / LoRA 여러 장(세기) / 영상 / 확대 / 목소리. 한 벌을 이름 붙여 저장하고 한 번에 갈아입는다: GET·POST /api/sets, POST /api/sets/{id}/use.

## 인테리어
| 길 | 하는 일 |
|---|---|
| GET/PUT /api/look | `{theme,accent,bg:{kind,url,dim,blur},font,scale,density,radius,motion,name,avatar,face,greeting,layout,css}`(face = small · hide · big) 바꾸면 모든 창에 바로 |
| GET/POST /api/looks · POST /api/looks/{id}/use | 꾸밈 저장·불러오기·되돌리기 |

- 두뇌 도구 `look_get` `look_set`: 「방을 더 어둡고 웅장하게」라고 말하면 차선우가 스스로 바꾼다. 배경 그림도 스스로 그려 건다.
- 차선우가 자기 도구를 새로 만들고(my_tools) 성격·기억·도구 묶음을 바꾸는 것도 화면과 말 양쪽에서.
- 꾸밈을 잘못 바꿔도 화면은 늘 다시 열린다: 주소 끝에 `?plain` 이면 기본 꾸밈.

---
# 셋째 장 — 첫 만남과 가르치기

비서는 처음부터 「차선우」이고 「본부장님」이라 부른다(성격은 persona.md 가 다 담는다). 새로 시작하는 것은 대화와 배운 것뿐이다. 옛 대화나 옛 기억을 불러오는 단추는 없다.

| 길 | 하는 일 |
|---|---|
| GET/PUT /api/hello | `{done,name,call_me,tone,traits,about}` 모두 글. 처음 값: name 「차선우」, call_me 「본부장님」, 나머지는 빈 글, done false. 첫 인사를 보인 뒤 `{done:true}`. 화면의 부름말은 늘 call_me |
| GET /api/learned | 배운 것 전부 `[{id,kind,label,text,source:"owner"|"self",from,path,state,files,time}]` 저절로 배운 것도 같이 보인다 |
| POST /api/learned | `{text,kind}` 말로 · `{path}` 이 PC 의 폴더나 파일 · `{file:fileId}` 화면에서 올린 자료 → `{ok,item}` |
| PATCH·DELETE /api/learned/{id} | 고치기 · 지우기. 지우면 다음 말씀부터 쓰이지 않는다 |

- kind: `taste` 취향 · `way` 일하는 법 · `remember` 기억할 것 · `folder` 자료 · `steps` 하는 순서(아래).
- 두뇌 도구: `learn_add` `learn_list` `learn_forget`, 자기소개 칸은 `self_set`.
- 배운 것은 이번 말씀과 이어지는 것만 골라 **말씀 뒤**에 짧게 붙는다. 앞부분(성격 · 도구 설명)은 늘 같은 글자라 두뇌가 다시 읽지 않는다. 지금 시각도 맨 뒤에 붙는다.
- 가르칠 때마다 `/api/events` 에 `learned`, 첫 만남이 바뀌면 `hello`.

## 보고 따라 하기 (`follow/`)
화면 녹화(반디캠 mp4 등)나 사용법 영상을 보고 하는 순서를 익히고, 말씀하시면 크롬에서 그대로 한다.
- 익히기: `POST /api/learned {kind:"steps", text}`(text = 링크 하나 · 순서 글 · 말하듯 적은 글), 또는 영상 파일을 `{file}` 로. 뒤에서 보고 `state` 에 「녹화 보는 중 · 3/12 장면」 이 적힌다. 고치기 · 지우기는 다른 배운 것과 같다.
- 간직하는 꼴은 카드의 글 그대로다. 첫 줄 이름, 「쓸 때: …」, 그다음 한 줄에 하나:
```
1. 열기 https://suno.com/create
2. 넣기 「Lyrics」 ← {가사}
3. 누르기 「Create」 · 되면 「Generating」
4. 기다리기 「{제목}」
5. 받기 「Download」 (곳: 맨 위 노래의 오른쪽) (확실하지 않음)
```
  동사: 열기 누르기 넣기 고르기(←) 끌기(→) 올리기 받기 기다리기(글자 또는 30초) 자판 넘기기 로그인. `{이름}` = 할 때마다 바뀌는 칸, `(있으면)` = 보일 때만.
- 두뇌 도구: `way_learn` 보고 익히기 · `way_do` 따라 하기(진행은 「2/7 가사 넣는 중」). 말씀과 맞는 순서는 「기억」 에 `way_do(way=번호, fill={…})` 로 붙는다.
- 따라 할 때는 좌표가 아니라 지금 화면의 글자로 찾는다. 이름이 바뀐 단추는 보는 눈에게 골라 달라고 하고, 다 해낸 뒤 달라진 줄만 고쳐 둔다.
- 비밀번호 칸은 「로그인」 한 줄로 바뀌고 글은 버린다. 녹화에서 뽑은 장면 그림은 다 보면 치운다.

## 앞 두 장에 덧붙은 길
| 길 | 하는 일 |
|---|---|
| GET /api/store/check?site=&ref=&file= | 받기 전에 먼저 보기 `{ok,need,name,size,kind,family,folder}` |
| GET /api/store/thumb?url= | 바깥 예시 그림을 집을 거쳐 |
| POST /api/shelf/{id}/flow {file} | 작업 틀 가져오기(워크플로 json · ComfyUI 가 만든 PNG) |
| GET /api/shelf?trash=1 · POST /api/shelf/{id}/restore | 휴지통 보기 · 되돌리기 |
| GET /api/slots | 자리마다 끼워진 것 |
| GET/POST /api/my_tools · DELETE /api/my_tools/{이름} | 두뇌가 만든 도구 |
| POST /api/connect/{서비스} {key?} · GET /api/connect | 바깥 도구 잇기. 로그인 주소를 주면 화면이 연다 |

- `need` = `{what:"key"|"agree"|"disk",site,do,label,url}`: 사람이 할 일 하나. `do` 는 그대로 보이면 되는 한 줄. 마치면 집이 알아채고 스스로 이어 받는다(그동안 job.state 는 `pause`).
- job.state: `wait` `run` `pause` `done` `fail` `cancel`. 맞는지 보기 · 자리에 놓기 · 그려 보기는 `run` 의 `note` 로 보인다.
- `POST /api/shelf/{id}/use` 몸통: `{slot,strength,off,with,kind,family}`. `with` = LoRA 와 같이 바꿀 모델 번호, `kind`·`family` = 못 가린 모델의 종류를 주인이 고를 때. 답 `{ok,text,job}`: job 이 있으면 짝을 받거나 작은 그림을 그려 보는 중이고, 되기 전까지 앞 모델이 그대로 끼워져 있다.
- shelf 의 LoRA: `fits`(true·false·null=모름) `fits_to` `swap:{id,name}` `find:{kind,q}`. 그림·영상 모델: `ask_kind` 이면 종류 고르는 칸을 보인다. 두뇌: `speed:{tps,chars,guess}`.
- state.brain: `speed:{tps,first_ms,tokens,house_ms,model}`(마지막 답) · `speeds`(두뇌마다). `pair:[깊은 두뇌, 빠른 두뇌]` = 단추 하나로 오갈 둘(이름). 이 PC 에 하나만 있으면 하나만 담긴다. `PUT /api/settings {flip:true}` = 두뇌 둘을 서로 바꾸기.
- 대화 흐름(SSE)에 `progress {id,name,summary}`(도구가 도는 동안) · `note {id,text}` · `title`. 전체 흐름에 `brain` `slots` `sets` `shelf` `learned` `hello`.
- 흐름은 끊겼다 이어도 빠지지 않는다: Last-Event-ID 또는 `?after=`.

## 크롬
| 길 | 하는 일 |
|---|---|
| GET /api/chrome · POST /api/chrome | `{on, folder, put}` on = 이어짐, put = 확장이 들어 있음, folder = 크롬에 넣을 폴더. POST 는 지금 열어 잇기 |
| GET /api/human | 사람인지 묻는 자리 `[{id,conv,say,title,w,h,shot,done}]` |
| GET /api/human/{id}/shot | 그 부분의 지금 그림(jpeg, 두 배 크기). 1초에 한 번쯤 다시 부르면 살아 움직인다 |
| POST /api/human/{id} | 누르신 자리를 그 창으로: `{x,y}` 누르기 · `{x,y,x2,y2}` 끌기 · `{text}` · `{key}` · `{skip:true}` 그냥 이어 가기. 자리는 그림 안에서 0~1 |

- 흐름(전체와 그 대화 둘 다): `human {human:{…}}` 뜸·자리 바뀜, `human {human:{id,done:true}}` 끝남 → 하던 일이 저절로 이어진다. `chrome {on,…}` 이어짐이 바뀔 때. state 에도 `chrome` 과 `human` 이 있다.

## 그림을 빠르게
- `GET /media/{이름}?w=<폭>` 과 `GET /api/store/thumb?url=&w=`(안 적으면 640): 줄인 WebP. 처음 한 번은 원본이 `no-store` 로 나가고, 다음부터 줄인 것이 나간다. 폭은 96 160 240 320 480 640 800 960 1280 1600 1920 2560 가운데 바로 위로 맞춘다.
- 이름에 지문이 든 정적 파일(`이름.3f9ac21b.avif` · `이름-3f9ac21b.webp`, 16진수 8자 이상)은 오래 저장된다. 글 파일은 gzip.

## 방 붙이기 (사진관 · 작업대 · 책상)
`house/<폴더>/wire.py` 에 `attach(app)` 하나. 폴더 이름은 영어 소문자, 있으면 켤 때 저절로 붙는다. 돌려주는 것 `{routes, tools, close}` 는 모두 없어도 된다.
- `routes = {"studio": fn}` : `/api/studio/...` 이 `fn(web, how, rest, query, body)` 로 온다(로그인과 X-House 는 이미 본 뒤). dict·list 를 돌려주면 JSON, `None` 이면 404, 스스로 보냈으면 `True`. 못 한 일은 `sites.Say("한 줄")`.
- `tools(add, obj)` : `add(이름, 화면 이름, 설명, obj([꼭 있어야 하는 칸], 칸=꼴), fn(args, turn), group="studio")`. `fn` 은 글이나 `{ok,text,summary,media,files,see}`. `turn["tell"](글)` = 진행, `turn["stop"]` = 멈춤.
- `close()` : 집을 끌 때.
- 우리 화면 안 네모(iframe)에서 열 쪽은 `return web.play(html)`: 우리 화면만 담을 수 있고 바깥 주소는 부르지 못한다. 파일은 `web._send(자리, 종류, [])`.
- 쓸 수 있는 것: `app.db app.eng app.shop app.slots app.files app.cards app.bus.emit(방, 이름, 값) app.log`, 그리고 `flows` `draw`.

## 아이 지키는 줄
말씀 · 도구에 넘기는 글 · 프롬프트 · 창고 찾기와 받기 · 끼우기 · 붙여 넣은 주소 · 워크플로 · 가르치기 · 새 도구 · 바깥 유료 도구 · 크롬으로 열고 넣고 받는 것에 같은 줄이 걸려 있다. 끄는 칸은 없다. 걸리면 「그런 건 안 보입니다.」 한 줄, 찾기에서는 아예 보이지 않는다.

## 화면이 더 바라던 것 — 넷 다 진짜 서버에 있다
- 도구 줄(`tool` · `progress` · 저장된 `tools`)에 `look:<보기 번호>`: `watch` · `read_doc` 이 연 일. 이 번호로 진행(몇 쪽 · 몇 분째)과 「본 것 펼치기」 를 그 줄 아래에 건다. 없으면 화면이 막 시작된 보기를 짐작해 잇는다.
- `GET /api/see/page?file=<media 이름>&n=12` → `{n,total,text,pic}`: 답 속의 「12쪽」 을 누르면 그 쪽이 열린다. `pic` 은 쪽 그림(없으면 글로).
- 대화 흐름 `page {title,url,shot}` · 끝나면 `page {done:true}`: 전용 크롬에서 일하는 동안 대화 안의 작은 화면. `shot` 은 지금 화면 그림을 주는 주소이고, 화면이 `?n=` 을 붙여 1.2초마다 다시 부른다.
- 보기의 흐름은 `/api/events` 의 `look` 을 꾸밈과 함께 쓴다: `job` · `delta` · `clear` 가 있으면 보기, 아니면 꾸밈.
- `shot` = `GET /api/chrome/shot?conv=<대화 번호>`: 그 대화가 보는 크롬 화면 JPEG. 저장하지 않는다. 볼 화면이 없으면 400.
- 재료함(`/api/bench/bin`)과 보관함에는 결과물과 붙이신 파일만 온다. 자료 폴더(`data_dir`)에서 붙인 파일 말고는, 그리고 앱 폴더의 것은 모두 집이 일하다 만든 것으로 본다(`app.files.inner`).
- 프리셋 견본: 한가할 때 그림 프리셋마다 한 장씩 스스로 찍어 `thumb` 에 채우고 `studio {presets:true}` 를 보낸다. 설정 `studio.samples: false` 면 찍지 않는다.
