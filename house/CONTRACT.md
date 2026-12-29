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
