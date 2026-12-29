# 사진관 붙이기

## 집에
`wire.py` 의 `attach(app)` 이 `{routes, tools, close}` 를 돌려준다. app.py 가 저절로 붙인다. 더 할 일은 없다.
직접 부를 때: `studio.of(app)`(집 하나에 하나) · `studio.routes(how, path, body, app, query)` · `studio.tools(app)`.

설정(모두 없어도 된다): `"studio": {"out_dir": "결과물 폴더", "vram_gb": 64, "keep_gb": 4}`
`vram_gb` 를 비우면 그림 엔진이 말해 준 값을 쓴다. `keep_gb` 는 늘 비워 두는 몫. 대화 두뇌가 쓰는 만큼은 그때그때 재서 뺀다.

## 화면 길 (/api/studio/…)
| 길 | 주고받는 것 |
|---|---|
| GET options `?for=image\|video` | `{models:[{id,name,family,on}], model, loras:[{id,name,group,two,model,clip,words,fits,note}], memory_gb, longest, tool:[{id,label}], shot:{framing,facing,angle,lens,light}, ratio, quality, fix, motion, camera, sound, can, values, favorites, notes}`. `for` 를 안 주면 마지막으로 plan 이 온 쪽 |
| GET presets · POST presets | 목록 · `{from,name}` 복제 · `{from,name, …지금 설정}` 저장 → 프리셋 그대로(`id`,`name`) |
| GET·PATCH·DELETE presets/{id} | PATCH = 새 판. 처음부터 있던 것을 고치면 주인 것으로 하나 떠서 고친다 |
| POST presets/{id}/restore `{version}` · GET presets/{id}/export · POST presets/import | import 는 내보낸 꾸러미, ComfyUI 작업 틀 JSON, `{file}` 로 PNG |
| POST plan | 화면의 설정(`for:"video"` 면 영상) → `{width,height,steps,stages,memory_gb,memory_total_gb,seconds,length,notes,credits}` |
| POST make · POST video | → `{ok,job}`. 시작도 못 하면 job.state 가 `fail` 이고 `job.why` 에 까닭과 할 일 |
| GET jobs `?all=1` · GET jobs/{id} · POST jobs/{id}/stop | |
| POST compare · POST change `{job, change}` | job 은 작업 번호나 결과 번호. 같은 Seed 로 change 만 바꾼다. compare 의 결과는 `compare:true, before:앞의 그림` |
| POST save `{job,name}` | 「이 설정 그대로」 |
| GET results `?for=&day=` | `{day, days:[{day,n}], items:[{id,job,url,before,kind,w,h,seed,preset,settings,thumb,compare,cut,seconds,fps}]}` |
| GET results/{id} | 위에 더해 `record`(만든 기록 전부) |
| POST open `{id\|day}` · POST trust `{preset}` | 폴더 열기 · 가져온 작업 틀 속의 코드 돌리는 부품 허락 |
| GET·POST loras/favorites · POST loras/check | 자주 쓰는 조합 `{name,loras}` · 겹침 살피기 |
| GET·POST methods | 만드는 법 책장의 값 칸 |

- 설정 몸통: `{preset,prompt,negative,quality,shot:{framing,facing,angle,lens,light,ratio,(custom 이면 w,h)},loras:[{id,model,clip,words}],fix:{face,hands},seed,refs:[{id,role:face|cloth|mood|pose}],model}`. `fix` 는 켠 것만 적는다(없으면 끔). 프리셋 값 그대로면 프리셋의 품질 규칙을 따라 빠르게에서는 쉰다.
- 영상: `{preset,prompt,cuts:[{prompt,seconds,framing,lens,light,motion,camera,sound,tool}],image:{id}|null,…}`. 한 번에 만드는 길이보다 긴 컷은 끝 장면에서 이어 만든다. 사진이 없으면 첫 사진부터 만든다.
- 흐름 `studio`: `{job:{…}}` · `{now:{…}}`(말로 바꾼 설정) · `{presets:true}` · `{options:true}`.
- job: `{id,state:wait|run|done|fail|stop,stage(이름),stages,step,steps,elapsed,preview,results,why:{kind,code,text,fix},notes,fixes,credit}`. `fix` 는 글이거나 `{label,path,body}`.

## 바깥 도구 (클링 · 탑뷰 …) — 잇는 쪽이 꽂는다
`studio.of(app).outside = 물건`. 꽂혀 있지 않으면 화면에는 「이 PC」 만 보인다. 물건은 셋을 할 줄 알면 된다.
- `tools()` → `[{id,label}]` 지금 이어져 있는 것만
- `price(cuts)` → `[{service,what,count,estimate}]` 서비스마다 한 줄
- `make(cut, stop, tell)` → `{path(mp4), service, model, credit?}`. `cut = {n,tool,prompt,seconds,ratio,quality,sound,motion,camera,seed,image(첫 장면 파일),end}`

카드는 사진관이 띄운다: `job.credit = {id,what,lines,estimate,state}` 한 장, 답은 `POST /api/credit/{id}`. 「승인」 전에는 `make` 를 부르지 않는다. 바깥 컷과 이 PC 컷은 순서대로 이어지고, 크기와 빠르기는 이 PC 컷에 맞춘다.

## 만드는 법 책장의 값 칸
`POST /api/studio/methods` 나 `studio.of(app).put_methods(o)`. 통째로 갈아 끼운다. `{}` 면 처음 값.
```
{"image": {"families": {"SDXL 계열": {"cfg": 5, "steps_x": 1.1}}, "presets": {"03-highend-runway": {"Flux 1": {"guidance": 2.6}}}},
 "video": {"families": {"wan22": {"steps": 24}}, "presets": {"v01-runway-walk": {"wan22": {"shift": 8}}}}}
```
칸: steps steps_x cfg guidance sampler scheduler shift area fps best longest. 계열 이름은 `families.ROWS`, 영상은 `video.ROWS`(wan22 wan21 wan5b ltx ltxav hunyuan hunyuan15).
사진은 표 → 책장 계열 → 프리셋 → 책장 프리셋 → 직접 고른 값 차례로 덮는다.

## 작업대 재료함이 읽을 것
`결과물/날짜/시각_이름_꼬리.png|mp4` 와 그 곁 `결과물/날짜/기록/같은이름.json`.
기록: `tool(studio 또는 바깥 도구) service kind model model_key family prompt positive negative seed width height seconds fps cut sound steps cfg sampler scheduler preset quality shot loras settings values graphs nodes engine job created mark`.
컷이 여럿이면 이은 것 하나(cut 없음)와 컷마다 하나(cut 1,2,…). 목록은 `studio.of(app).results.list(day)`, 하나는 `.get(id)`(둘 다 `path` 포함). 한 컷만 다시: `POST change {job, change:{cuts:[…]}}`.
