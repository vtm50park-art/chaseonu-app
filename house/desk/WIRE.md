# 책상 붙이기 — 보관함 · 보기와 읽기 · 긴 글

붙이는 일은 `wire.py` 의 `attach(app)` 이 한다. `app.py` 가 저절로 부른다. 아래 셋만 다른 파일에서 손보면 다 맞물린다.

## 1. 다른 파일에서 할 것
1. **`app.py` 의 길 한 줄.** `/api/look` 은 꾸밈(`r_look`)이 먼저 받으므로 보기가 닿지 않는다. `route()` 의 `fn = getattr(…)` 다음에:
   ```python
   if p[0] == "look" and (how == "POST" or len(p) > 1):      # 보기와 읽기. GET · PUT /api/look 은 꾸밈
       fn = None
   ```
   이 줄이 없어도 같은 일이 `/api/see` 로 된다(`/api/look` 자리에 `see` 를 넣으면 똑같다).
2. **`toolbox.py` 의 `BASE`** 끝에 `"watch", "read_doc", "archive_find"` 를 더하면 두뇌가 바로 부른다. 없으면 「도구 더 열기」의 `desk` 묶음에서 부른다. 긴 글 `book` 은 묶음에 두면 된다.
3. **`setup.ps1`** 의 `"playwright", "pillow"` 를 받는 줄에 `"pypdfium2", "yt-dlp", "faster-whisper"` 를 더한다.

## 2. 깔 것
| 무엇 | 한 줄 | 없으면 |
|---|---|---|
| PDF | `pip install pypdfium2` (Apache-2.0 / BSD-3-Clause) | 글만 뽑고 쪽 번호와 스캔 읽기가 빠진다 |
| 링크 | `pip install -U yt-dlp` (Unlicense) | 영상 파일 주소와 올린 파일만 본다 |
| 받아쓰기 | `pip install faster-whisper` (MIT). 그래픽 카드 없이 CPU int8. 처음 한 번 `large-v3-turbo`(약 1.6GB)를 받는다 | 자막이 있는 영상만 말을 안다 |
| 장면 · 소리 | ffmpeg (setup 에 이미 있음) | 영상을 보지 못한다 |
| 뜻으로 찾기(골라서) | `ollama pull bge-m3` | 글자로만 찾는다 |

- PyMuPDF 는 AGPL 이라 쓰지 않았다.
- whisper.cpp 의 Vulkan 판이 있으면 설정에 자리를 적는다. AMD 그래픽으로 돈다(이 방에서는 돌려 보지 못했다).

설정 `config.json` 의 `desk`(모두 없어도 된다):
`{"archive_dir": "", "idle_sec": 20, "hear_model": "large-v3-turbo", "whisper": "", "whisper_model": "", "ytdlp": ""}`
`archive_dir` 를 비우면 자료 폴더 옆 `보관함`. 그림 폴더와 같은 드라이브면 하드 링크라 자리를 더 쓰지 않는다.

## 3. 길 (약속에 덧붙은 것)
**보관함** — `GET /api/archive?q=&kind=&day=&tag=&tool=&shelf=&trash=&n=&cursor=`
- kind: `image video audio text doc got`(got = 받은 것). day: `2026-12` · `2026-12-03` · `지난주`. q 에 「지난주에 만든 … 영상」 을 그대로 넣어도 알아듣는다.
- 항목: `{id,kind,title,line,thumb,url,time,tags,tool,model,from:"made"|"got",size,named,here}`. 자세히에는 `prompt talk text path conv shelves trash` 가 더 있다.
- `PATCH {title,line,tags,shelves:[번호]}` · `POST …/open|trash|restore`.
- 책꽂이: `GET /api/shelves` `[{id,name,kind:"work"|"who"|"scene"|"hand",label,count,thumb}]` · `GET /api/shelves/{id}` · `POST /api/shelves {name,items}` · `POST /api/shelves/{id} {name,add,drop,off}`.
- 집의 파일 장부에 적힌 것은 저절로 모인다. 사진관 · 작업대가 Seed 같은 것까지 남기려면 `app.desk.archive.add(경로, title=, tool=, model=, prompt=, tags=[], work=작업 이름)`.

**보기와 읽기** — `POST /api/look {url | file | files:[…], ask}` → `{ok,job,item}`
- `GET /api/look/{id}` → `{id,state,kind,title,ask,note,at:{n,total,unit},text,cuts,says,need,error}` · `GET /api/look/jobs` · `POST /api/look/{id}/stop|again`.
- state: `wait run need done fail stop`. `need` = `{what:"login",label,do,url}`: 크롬에서 로그인한 뒤 `again`.
- cuts: `[{n,start,end,sec,shot,camera,light,color,what,words,say,pic}]`. 작업대로 그대로 넘긴다.
- 흐름 `look`: `{job:{…}}` 진행 · `{id,delta}` 정리 글 · `{id,clear:true}` 글을 비우고 다시. **꾸밈이 바뀔 때도 같은 이름으로 `{look:{…}}` 이 오니 칸으로 가린다.**

**긴 글** — `/api/books…`
- 작품: `{title,kind:"novel"|"script"|"book"|"essay",bible,outline,style,words,chapters:[{id?,title,plan}]}`. bible 은 글이거나 `{people:[{name,age,about,talk}],world,rules,threads:[{text,open}]}`. words = 한 장의 글자 수(공백까지).
- `POST …/write {chapter,ask,part,words,from,to}`. part: `body` 이어 쓰기 · `again` 새로 · `fix` 고른 곳(from~to 글자 자리) · `bible` · `outline` · `plan` 장면표 · `check` 앞뒤 맞춤. chapter 를 비우면 쓰다 만 장, 다음 빈 장 차례.
- `POST …/stop` · `GET …/check` · `POST …/chapters {title,plan,at}` · `GET/PUT/DELETE …/chapters/{cid}` · `GET …/chapters/{cid}/versions[/{v}]` · `POST …/versions {id}` 되돌리기 · `POST …/chapters/{cid}/cuts {ask}` 컷 표 · `POST …/export {fmt}` → `{ok,file:{id,name,kind,url},archive}` · `POST /api/books/{id}/restore`.
- 장 state: `empty run stopped done`.
- 흐름 `book`: `{id,chapter,delta,at}` 글(at = 글자 자리) · `{id,chapter,trim:true,at}` 그 자리 뒤를 지움(반쯤 나온 문장을 걷어 냄) · `{id,chapter,part,state,note}` · 끝에 `{state:"done"|"stopped"|"fail",text,words,repeats|found|fixed}` · `{id,changed:true}`.

그 밖의 흐름: `archive {id}` · `shelves {}`.

## 4. 두뇌를 나눠 쓰는 법
- 두뇌에는 한 번에 하나만 묻는다. 말씀이 오면 하던 생성을 바로 끊고 비켰다가, 답이 끝나면 이어 한다. 긴 글은 마지막 온전한 문장부터, 나눠 읽기는 그 묶음부터.
- 문맥 길이(`num_ctx`)를 대화와 같게 써서 두뇌를 다시 올리지 않는다. 한가할 때 하는 이름 붙이기가 끝나면 대화 앞부분을 다시 데운다.
- 두뇌가 도구(`watch` `read_doc`)를 부른 동안은 그 대화의 두뇌를 함께 쓴다. 90초가 넘으면 번호만 주고 뒤에서 잇는다.
