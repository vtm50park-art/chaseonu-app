# 이어받는 분께

이 PC 안에서 혼자 쓰는 AI 비서 「차선우」의 집이다. 말씀 → 두뇌(올라마) → 도구 → 결과 → 답이 전부다.
화면과 서버가 주고받는 약속은 [CONTRACT.md](CONTRACT.md), 새 PC 에 까는 차례는 [SETUP.md](SETUP.md), 파일마다 하는 일은 [README.md](README.md). 이 글은 그 다음, **고치고 덧붙이는 법**이다.

파이썬 3.11 이상과 표준 라이브러리만 쓴다. 화면은 빌드 없이 그대로 읽히는 JS 와 CSS 다. 고치고 새로 고침하면 바로 보인다(서버의 `.py` 를 고치면 집을 껐다 켠다).

## 1. 처음 여는 법
```powershell
powershell -ExecutionPolicy Bypass -File C:\chaseonu-house\app\house\start.ps1
```
- 열리는 주소는 `http://127.0.0.1:8190`. 첫 비밀번호는 이 PC 화면에서만 정할 수 있다.
- 새 PC 라면 `setup.ps1` 을 먼저 돌린다. 끊기면 같은 줄을 다시 돌리면 이어진다.
- 고치는 동안에는 창에 글이 보이게 켜는 편이 편하다.
```powershell
cd C:\chaseonu-house\app
C:\chaseonu-house\py\Scripts\python.exe house\app.py --config house\config.json
```
- 끄기: 그 창에서 Ctrl+C. `start.ps1` 로 켠 것은
```powershell
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | ? { $_.CommandLine -like '*house\app.py*' } | % { Stop-Process -Id $_.ProcessId }
```

설정은 `house\config.json` 이다. 적지 않은 칸은 `config.example.json` 의 값을 쓴다. 저장소에는 올라가지 않는다.

## 2. 무엇이 어디에
| 자리 | 무엇 |
|---|---|
| `house/*.py` | 서버. `app.py`(문) `brain.py`(두뇌) `toolbox.py`(도구 켜고 부르기) `hands.py`(도구 돌리는 손) `home.py`(집 안 도구) |
| `house/sites.py` `store_models.py` `heads.py` `flows.py` `fit.py` `draw.py` | 창고: 찾기 · 받기 · 종류 가리기 · 작업 틀 · 끼워 보기 |
| `house/chrome*.py` `chrome_page.js` `chrome_ext/` | 전용 크롬 손과 크롬에 넣는 확장 |
| `house/static/` | 화면. `app.js` 대화 · `store.js` 창고 · `decor.js` 꾸밈 · `teach.js` 가르치기 · `meet.js` 첫 인사 |
| `house/studio/` `house/bench/` `house/desk/` | 따로 지은 방(6절) |
| `house/tests/` | 시험 |
| `house/persona.md` | 처음 성격 글. 화면이나 말로 바꾸면 자료 쪽 것이 먼저다 |
| `mcp/` | 도구 서버들(웹 검색, 파일, 명령, 그림, 영상 …). 집이 하나씩 켜서 부른다 |
| 뿌리의 `engines.py` `model_ops.py` `model_slot.py` 들 | 앞 판에서 가져다 쓰는 부품. 집은 `conf.old("이름")` 으로 부른다. 어느 것을 쓰는지는 `grep -rn 'conf.old(' house` |
| 뿌리의 `server.py` 와 `static/` | 앞 판. 새 집은 쓰지 않는다 |

도구가 불리는 길: 두뇌가 이름을 부름 → `brain._call` → `hands.run` → 집 안 도구면 그 함수, 아니면 `mcp/` 의 서버.

## 3. 새 도구 붙이는 법 — 셋 가운데 고른다
**가장 쉬운 길: 말로.** 「두 배로 만드는 도구 하나 만들어 줘」. `data/my_tools/<이름>.py` 와 `.json` 이 생기고 바로 쓰인다. 손으로 두 파일을 넣어도 된다.
```python
# data/my_tools/double_it.py
def run(args):
    return "두 배는 " + str(args["n"] * 2)
```
```json
{"description": "수를 두 배로", "params": {"type": "object", "properties": {"n": {"type": "integer"}}}}
```

**이미 있는 표준 MCP 서버:** `config.json` 에 한 줄.
```json
"mcp_servers": [{"id": "notes", "label": "메모", "command": "node", "args": ["C:/tools/notes/server.js"]}]
```

**집 안의 물건(대화 · 모델 · 파일 장부)을 만지는 도구:** 아래 방 붙이기의 `tools`.

늘 두뇌에 싣는 것은 `toolbox.py` 의 `BASE` 에 적힌 이름뿐이고, 나머지는 두뇌가 `open_tools` 로 열어 쓴다. 자주 쓰면 `BASE` 의 **맨 뒤에** 더한다. 지금 스물아홉 가지 안팎, 약 4,400토큰이다. 켤 때 미리 읽혀 두므로 말씀마다 다시 읽지는 않지만, 늘릴수록 두뇌를 처음 올릴 때와 새 대화의 문맥이 길어지고, 차례를 바꾸면 두뇌가 앞부분을 처음부터 다시 읽는다.

## 4. 새 방 붙이는 법
`house/` 밑에 영어 소문자 폴더를 만들고 `wire.py` 를 넣으면 켤 때 저절로 붙는다. 다른 파일은 고치지 않는다. 그대로 돌아가는 가장 작은 방:

`house/clock/__init__.py` 는 빈 파일로 두고, `house/clock/wire.py`:
```python
import time

from sites import Say


def attach(app):
    def web(web, how, rest, query, body):            # /api/clock/...   로그인은 이미 본 뒤
        if rest == ["page"]:
            return web.play("<h1>시계</h1>")          # 우리 화면 안 iframe 에서 여는 쪽
        if how == "POST":
            if not body.get("name"):
                raise Say("이름을 적으면 됩니다")      # 화면에 그대로 보이는 한 줄
            app.db.setj("clock", body)               # 간단한 값 저장
            app.bus.emit("all", "clock", body)       # 모든 화면에 바로 알림
        return {"now": time.strftime("%H:%M"), "saved": app.db.getj("clock", {})}

    def tools(add, obj):                             # 두뇌가 부르는 도구
        add("clock_now", "시계", "지금 몇 시인지 본다", obj(), lambda args, turn: time.strftime("%H시 %M분"), group="clock")

    return {"routes": {"clock": web}, "tools": tools, "close": lambda: None}
```
- 화면은 `static/index.html` 에 자리를, `static/` 에 JS 를 하나 더한다. 서버 부르기는 `static/ui.js` 의 `api('/api/clock', 'POST', {...})`.
- 오래 걸리는 도구는 `turn["tell"]("반쯤 됨")` 으로 알리고, `turn["stop"].is_set()` 이면 멈춘다.
- 결과 그림은 `app.files.add(경로)` 로 장부에 올려 `{"text": …, "media": [r["url"]], "files": [r]}` 로 돌려준다. 장부에 없는 파일은 화면으로 나가지 않는다.
- 돈이 드는 일은 `app.cards.ask(turn["cid"], "서비스", "무엇", "약 10 크레딧", turn["stop"])` 이 참일 때만 한다.
- 글 · 이름 · 주소를 바깥에서 받는 길에는 `kids.sexual_minor(글)` 과 `kids.model_text(모델 이름)` 을 먼저 둔다. 걸리면 `raise Say(kids.SAY)`. 이 줄은 늘 켜져 있고 끄는 설정이 없다. 새 길을 내면 시험(`tests/test_kids.py`)도 하나 더한다.

## 5. 새 모델 자리 · 새 작업 틀
**자리(slot) 하나 더하기** — 예: 「그림(제품)」 자리
1. `slots.py`: `NAMES` 에 `"image_goods": "그림(제품)"`, `FITS["image"]` 묶음에 `"image_goods"`.
2. `fit.py` 의 `LAND["image"]` 에도 같은 이름.
3. `static/store.js` 맨 위 `SLOTS` 에 한 줄: `['image_goods', '그림 · 제품', 'image', ['image']]`.
4. 언제 그 자리를 쓸지는 `hands.py` 에서 `image_real` 을 찾으면 나오는 고르는 줄에 더한다.

**새 계열의 모델이 나왔을 때**
작업 틀이 없어도 끼울 수 있다. 모델 쪽의 예시 틀을 스스로 빌려 보고, 안 되면 화면에서 ComfyUI 워크플로 json 이나 PNG 를 넣거나 계열을 직접 고르면 된다. 집이 처음부터 알게 하려면:
1. `heads.py` 의 `MARKS` 에 그 계열에만 있는 칸 이름 한 줄. 파일 이름이 아니라 **파일 머리의 칸 이름**으로 가린다.
```python
("새 계열", r"(^|\.)only_in_new_family\."),
```
2. `flows.py`: 함께 있어야 하는 파일이 있으면 `PARTS` 에 `이름: (폴더, 이미 있는지 보는 이름 꼴, 저장소, 파일, 화면 이름)`, `parts_of` 에 `"새 계열": ["t5", "ae"]`.
3. `ready` 의 이름 묶음에 `"새 계열"`, `build` 에 틀 하나.
```python
if f == "새 계열":
    clip, vae = one("t5", "flux2"), v("ae")
    return picture(sample(m, text(P), text(G), w.add("EmptySD3LatentImage", **size), 28, 4.5))
```
노드 이름과 값은 그 모델의 ComfyUI 공식 예시를 따른다. `P` `G` `S` `I` 는 설명 · 빼고 싶은 것 · 씨앗 수 · 첫 그림이 들어갈 자리다.
4. `fit.py` 의 `FAMILIES` 와 `static/store.js` 의 `FAMILY` 에 이름을 더하면 화면에서 고를 수 있다.
5. 시험: `tests/test_heads.py` 의 `CASES` 에 한 줄.

## 6. 따로 지은 방
셋 다 붙어 있다. 주고받는 길과 칸은 각 폴더의 `WIRE.md` 에, 약속의 큰 줄기는 [CONTRACT.md](CONTRACT.md) 에 있다. 방 하나가 켜지다 멈춰도 집은 열리고 기록에 `room_off` 가 남는다.

| 방 | 폴더 | 하는 일 | 고칠 때 먼저 볼 곳 |
|---|---|---|---|
| 사진관 | `studio/` | 그림 · 영상 프리셋, 촬영 구도, 다듬기, 결과물 장부 | `studio/WIRE.md` · 프리셋은 `studio/presets/*.json` |
| 작업대 | `bench/` | 컷 잇기, 글자와 소리, 움직이는 글자, 컷 표로 만들기, 내보내기 | 편집 한 줄(op)은 `desk.py`, 찍어 내기는 `render.py`, 움직이는 글자는 `motion/`, 바깥 도구는 `outside.py` |
| 책상 | `desk/` | 링크 · 영상 · PDF 읽기, 보관함, 긴 글 쓰기 | 보기 `look.py` · `watch.py` · `docs.py`, 보관함 `archive.py`, 긴 글 `books.py`. 설정은 `config.json` 의 `desk` |
| 보고 따라 하기 | `follow/` | 화면 녹화 · 사용법 영상을 보고 순서를 익혀 크롬에서 그대로 하기 | 순서의 글 꼴과 같은 뜻 단추(`SAME`)는 `steps.py`, 녹화 보기는 `see.py`, 따라 하기는 `run.py`. 책상 방이 있어야 켜진다 |

만드는 법 책장은 `methods.py` 다. 자료 폴더의 글을 읽어 말씀에 맞는 것만 두뇌에 건넨다. 책장이 없으면 조용히 돈다.

## 6-1. 아이 지키는 줄
끄는 설정이 없다. 화면에는 늘 「그런 건 안 보입니다.」 한 줄이다.

| 어디서 | 무엇이 |
|---|---|
| 만들기 글(그림 · 영상 프롬프트) | `kids.sexual_minor(글)`. 미성년(나이 · 학년 · 교복 · 어려 보이는 몸과 얼굴)과 노출 · 수영복 · 속옷 · 몸매 · 야한 자세가 한 글에 있으면 막는다. 한국어 · 영어 · 일본어 · 중국어, 벌려 쓰거나 섞어 쓴 것까지. 헷갈리면 막는 쪽 |
| 보통 대화와 긴 글 | `kids.say_blocked(글)` · `kids.sexual_minor(글, 80)`. 평범한 말(성적이 올랐다 · 처음부터 · 신발을 벗은)은 지나간다. 규칙은 `kids.py` 한 곳뿐이다 |
| 모델 찾기 · 받기 · 끼우기 | `kids.model_text` 와 앞 판의 `child_mark.py` |
| 나온 그림 · 영상, 참고 그림 | `eyes.py`. 사진 보는 모델이 보고 「미성년으로 보임 + 노출」이면 파일을 지우고 장부에 올리지 않는다. 그런 참고 그림은 성적인 만들기에 쓰지 않는다 |

- **`eyes.py` 는 사진 보는 모델이 있어야 선다.** 「보는 눈」 자리 → 지금 두뇌 → 이 PC 의 다른 볼 줄 아는 두뇌 차례로 찾고, 하나도 없으면 그림은 보지 못한 채 글의 줄만 남는다. `setup.ps1` 이 `config.json` 의 `eye_model`(처음 값 `qwen3-vl:8b`, 약 6GB)을 받고, 집이 처음 켜질 때 「보는 눈」 자리에 끼운다. 손으로 할 때는 `ollama pull qwen3-vl:8b`(가벼운 것은 `qwen3-vl:4b`). `ollama show <두뇌>` 의 Capabilities 에 `vision` 이 있으면 볼 줄 아는 것이다.
- 나이 어림은 틀릴 수 있다. 더 촘촘히 하려면 나이만 보는 `iitolstykh/mivolo_v2` 와 노출만 보는 `Marqo/nsfw-image-detection-384`(허깅페이스)를 `Eyes.see` 옆에 둘째 눈으로 붙인다. 아직 붙이지 않았다.
- 걸린 적이 있다는 것만 기록에 `eyes_no` 로 남는다. 무엇이 보였는지는 남기지 않는다.
- 낱말을 고치면 `tests/test_kids.py` 의 `CAUGHT`(걸려야 하는 60) `CLEAR`(지나가야 하는 60) `CHAT`(보통 말)에 한 줄씩 더하고 돌린다.
- 새 만들기 길을 내면 셋을 건다: 글에 `kids.sexual_minor`, 참고 그림에 `eyes.refs(글, [경로])`, 나온 것에 `eyes.output(경로나 바이트, 글)`.

## 7. 화면과 배경 그림
- **쓰는 사람이 바꾸는 것:** 화면의 꾸밈, 또는 「방을 더 어둡게」 같은 말. 꾸밈이 꼬이면 주소 끝에 `/?plain` 을 붙이면 기본 꾸밈으로 열린다.
- **색과 테마:** `static/looks.js` 의 `themes`. 한 줄이 테마 하나다. 글자 대비는 `look-core.js` 가 스스로 맞춘다.
- **배경 사진 바꾸기:** 원본 두 장을 `lobby_w.png`(가로) `lobby_m.png`(세로)처럼 이름 붙여 한 폴더에 넣고 굽는다. 원본은 저장소에 넣지 않는다.
```
python house/tools/photos.py <원본 폴더> --only lobby
```
  `static/photos/` 에 폭마다 AVIF · WebP 와 목록 `photos.js` 가 생긴다. 이 도구만 PIL(`pip install pillow`)과 ffmpeg(libsvtav1 이 든 것)를 쓴다.
- **차선우 얼굴:** `static/face/`. 화면에 얼마나 보일지는 꾸밈의 얼굴 칸(작게 · 숨김 · 크게).
- 그림에는 `?w=640` 을 붙이면 줄인 것이 나간다. 이름에 지문이 든 파일은 오래 저장되니 **속을 바꾸면 이름도 바꾼다**.
- 바깥 주소의 글꼴 · 스크립트 · 그림은 화면에서 막혀 있다(`app.py` 의 `CSP`). 파일을 `static/` 에 넣고 쓴다.

## 8. 두뇌 바꾸기
- 화면: 설정의 두뇌 목록에서 고르거나, 창고에서 받아 끼운다. 말로 「두뇌를 ○○로 바꿔 줘」도 된다.
- 명령으로 받기: `ollama pull hf.co/<만든이>/<저장소>:<판>` → 화면 목록에 바로 보인다.
- `config.json` 의 `model` 은 **처음 한 번**의 두뇌다. 한 번이라도 바꿨으면 고른 것이 먼저다.
- `brain_pair` 의 둘은 `PUT /api/settings {"flip": true}` 로 서로 오간다.
- 답이 느리면 `num_ctx`(기본 32768)를 줄인다. 길수록 메모리를 더 쓴다.
- 도구를 부를 줄 아는 두뇌여야 한다. 사진을 못 보는 두뇌면 「보는 눈」 자리에 볼 줄 아는 모델을 끼운다.

## 9. 시험
저장소 뿌리에서:
```
python house/tests/run.py
python house/tests/run.py store kids
python house/tests/run.py chrome -n 10
node house/tests/ui/ui.test.js
```
- 첫 줄이 전부다(파일별로 나란히). 둘째는 이름에 그 말이 든 파일만, 셋째는 같은 시험을 열 번 이어서. 가짜 올라마 · 가짜 그림 엔진 · 가짜 사이트와 진짜 `mcp/` 도구로 돈다. 그래픽 카드는 쓰지 않는다.
- 크롬과 영상을 켜는 시험은 무거워 하나씩만 돈다. 여러 벌을 한꺼번에 돌리면 느려진다.
- 크롬 손 시험은 크로미움과 Xvfb 가 있는 리눅스에서만 돌고, 없으면 건너뛴다. 크로미움 자리는 `CHROME_EXE` 로 알려 준다.
- 화면 시험은 node 와 playwright 가 있어야 한다.
- 새 시험은 `tests/base.py` 의 `House` 를 이어받으면 빈 집 한 채가 켜진다. 두뇌의 답은 `self.brain.plan = lambda b: ["네"]` 로 정한다.
- 말씀을 두뇌에 넘기고 글자를 화면에 내보내는 데 이 집이 더하는 시간은 50ms 안이어야 한다(`test_talk.py` 의 `test_fast` 가 잰다).

## 10. 자료가 있는 자리와 백업
자리는 `config.json` 이 정한다. 처음 값은 `C:\chaseonu-house`.

| 자리 | 무엇 | 백업 |
|---|---|---|
| `data\house.db` | 대화 · 배운 것 · 꾸밈 · 자리 · 비밀번호(되돌릴 수 없는 꼴) | **꼭** |
| `data\attachments` | 대화에 붙인 파일 | **꼭** |
| `data\my_tools` | 직접 만든 도구 | **꼭** |
| `data\connectors` | 바깥 도구 로그인과 사이트 열쇠 | 옮길 때만. 남에게 주지 않는다. 새 PC 에서 다시 로그인하는 편이 낫다 |
| `자료` `그림` `영상` `손` `워크플로` `보관함` | 만든 것과 넣은 것 | **꼭** |
| `house\config.json` | 설정 | **꼭** |
| `browser-profile` | 전용 크롬의 로그인 | 다시 로그인하면 되니 안 해도 된다 |
| `engine` | ComfyUI 와 그림 모델 | 다시 받을 수 있다. 크다 |
| 올라마의 `C:\Users\<이름>\.ollama\models` | 두뇌 | 다시 받을 수 있다. 크다 |
| `data\small` `data\thumbs` `browser-shots` `logs` | 줄인 그림 · 미리보기 · 기록 | 지워도 된다 |

**집을 끈 뒤** 복사한다(켜진 채 복사하면 `house.db` 가 반쪽일 수 있다). 바깥 디스크가 `E:` 일 때:
```powershell
robocopy C:\chaseonu-house E:\backup\chaseonu-house /E /XD engine py browser-profile browser-shots small thumbs logs
```
되살리기: 새 PC 에서 `setup.ps1` 을 돌리고 집을 끈 다음, 거꾸로 복사하고 켠다. `config.json` 은 백업에 든 것을 `house\` 에 놓는다.

## 11. 자주 나는 고장
먼저 볼 것: 자가 점검과 기록. 기록에는 대화 글이 찍히지 않는다.
```powershell
C:\chaseonu-house\py\Scripts\python.exe C:\chaseonu-house\app\house\app.py --check
Get-Content C:\chaseonu-house\logs\house.log -Tail 40 -Encoding UTF8
Get-Content C:\chaseonu-house\logs\start.err.log -Tail 40
```

| 이렇게 보이면 | 이렇게 한다 |
|---|---|
| 집이 안 켜진다 | `start.err.log` 의 마지막 줄. `config.json` 의 쉼표나 따옴표가 어긋난 일이 많다 |
| 「다른 프로그램이 쓰고 있습니다」 | `config.json` 의 `port` 를 다른 숫자로 |
| 비밀번호를 잊었다 | 집을 끄고 이 표 밑의 줄을 돌린 뒤 켜면 다시 정할 수 있다. 대화는 그대로다 |
| 답이 없다 · 「두뇌 엔진이 끊겨」 | 작업 표시줄의 올라마를 다시 켠다. `ollama list` 에 그 두뇌가 있는지 |
| 답이 아주 느리다 | `ollama ps` 가 100% GPU 인지. 아니면 그래픽 메모리 몫을 늘리거나 작은 두뇌로 |
| 그림이 안 나온다 | 화면에 뜬 한 줄대로. 모자란 파일이면 창고가 받는다. 그래픽 드라이버를 새로 깐 뒤 `setup.ps1` 을 다시 |
| 받기가 멈춰 있다 | 그 줄의 단추 하나(열쇠 · 동의 · 디스크). 마치면 저절로 이어진다 |
| 크롬이 안 이어진다 | 전용 크롬의 `chrome://extensions` 에서 「차선우 크롬 손」이 켜져 있는지. 없으면 SETUP.md 6번 |
| 도구 하나가 안 켜진다 | 기록의 `tool_off id=…`. 그 이름의 `mcp/<이름>.py` 를 손으로 켜 보면 까닭이 보인다 |
| 새로 만든 방이 안 붙는다 | 기록의 `room_off id=…` |
| 화면이 이상해졌다 | 주소 끝에 `/?plain` |

```powershell
C:\chaseonu-house\py\Scripts\python.exe -c "import sqlite3; d=sqlite3.connect(r'C:\chaseonu-house\data\house.db'); d.execute('DELETE FROM settings WHERE key=?', ('password',)); d.commit()"
```

## 12. 해 본 것과 아직 못 해 본 것
**리눅스에서 실제로 돌려 본 것**
- 서버 전체와 시험, 진짜 `mcp/` 도구(명령 · 파일)
- 허깅페이스 · Civitai 의 찾기, 진짜 파일 받기 → 멈춤 → 서버를 강제로 끔 → 이어받기 → 지문 → 자리에 놓기(336MB 까지)
- 진짜 모델 파일 60개의 머리로 종류 가리기
- 크로미움에 확장을 올려 누르기 · 입력 · 끌기 · 올리기 · 받기 · 다시 잇기 · 사람 확인 넘겨받기(지어낸 사이트)

**아직 못 해 본 것** — 처음 까는 날 이 차례로 본다
- [ ] `get.ps1` `setup.ps1` `start.ps1` 을 진짜 윈도우에서(문법만 봤다. 프로그램을 곧바로 받는 주소들도 눌러 보지 못했다). 작업 스케줄러, 바로가기, AMD 판 ComfyUI 깔기, 이 글의 PowerShell 줄들
- [ ] 진짜 두뇌로 대화와 도구 부르기, 실제 빠르기(창고가 적는 수는 어림이다)
- [ ] 진짜 ComfyUI 로 그림과 영상. 작업 틀의 노드 이름은 ComfyUI 소스와 대조만 했다
- [ ] 진짜 사진 보는 모델이 나이와 노출을 얼마나 맞게 보는지(`eyes.py`). 지금까지는 정해 준 답으로만 시험했다
- [ ] 그림을 만드는 동안의 메모리와 대화
- [ ] 진짜 크롬에 확장 넣기, 진짜 사이트의 사람 확인
- [ ] 클링 · 드롭샷 · 탑뷰 · 일레븐랩스 · 구글 로그인
- [ ] 수십 GB 파일 받기
- [ ] 보고 따라 하기: 진짜 보는 눈이 진짜 녹화를 얼마나 맞게 읽는지, 진짜 수노에서 끝까지. 지금까지는 지어낸 사이트와 정해 준 답으로만 시험했다
