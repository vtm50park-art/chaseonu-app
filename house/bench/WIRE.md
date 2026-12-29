# 작업대와 만드는 법 책장 붙이기

`house/bench/wire.py` 의 `attach(app)` 이 `{routes, tools, close}` 를 돌려준다. app.py 의 `MORE` 가 저절로 붙이므로 더 할 일은 없다. 사진관이 없어도 혼자 켜진다.
붙은 뒤 쓸 수 있는 것: `app.bench`(room.Room) · `app.methods`(methods.Methods).

## 화면 길 (/api/bench/…)
| 길 | 주고받는 것 |
|---|---|
| GET · POST `{name,size,fps}` | 목록 · 새 작업 |
| GET · PATCH · DELETE {id} | 작업(클립마다 `url thumb sec`, 소리는 `wave beats`; 바깥에 `undo redo total`) |
| POST {id}/do `{op,…}` 또는 `{ops:[…]}` | `{doc, clips, say?}`. 여러 줄은 한 걸음으로 되돌려진다 |
| POST {id}/undo · redo | 끝없이 |
| POST {id}/preview · export `{preset:세로\|가로\|정사각, codec:h264\|hevc}` | `{job}` |
| POST {id}/remake `{clips,tool,prompt,model?,refs?}` | `{job}`. 다 되면 같은 자리에 저절로 |
| GET {id}/jobs · POST {id}/jobs/{job}/stop | |
| GET bin `?q=` | 재료함: 사진관 결과물 · 올린 것 · 바깥에서 받은 것 · 소리 |
| GET motion · GET motion/{장면}/play `?v=` · POST motion `{id,name,sec,p,code}` | 움직이는 글자의 장면 · 화면 안에서 틀기 · 새 장면 저장(찍어 보고 되는 것만 남는다) |
| GET · POST shots `{brief,sec,ratio}` 또는 `{shots:[…]}` · POST shots/{id}/make `{only?}` · stop | 컷 표 |
| GET · POST methods | 책장 목록 · 다시 읽기 |

op: add text edit trim split move drop speed trans fit volume fade duck look grain sound sync replace set(desk.py) + `motion {scene,values,at,sec,clip,beat,behind,words}` · `beat {what:cuts|text|all, every}` · `match {clip}`(노래와 소리가 맞는 구간만 제자리에).
흐름 `bench`: `{bench,changed}` · `{bench,job}` · `{bench,shots}` · `{bin:true}`.
job: `{id,kind,state:queue|run|wait|done|fail|stop,progress,url,size,name,say,why:{text},credit}`.

## 두뇌의 손 (묶음 bench)
`bench_new` `bench_add` `bench_edit` `bench_redo_clip` `bench_export` `bench_shots` `motion_make` `motion_edit`.
늘 싣는 도구로는 `bench_shots` `bench_edit` `motion_make` 셋을 권한다. 나머지는 「더 있는 도구」 로도 충분하다.

## 바깥 도구 (클링 · 드롭샷 · 탑뷰 · 일레븐랩스)
- 한 벌만 있다. 이 집의 연결(`app.box.servers`)과 손(`app.hands`)을 그대로 지난다: 아이 지키는 줄 · 열쇠 가림 · 결과 가져오기가 늘 걸린다.
- 사진관이 붙어 있고 `studio.of(app).outside` 가 비어 있으면 같은 연결을 꽂아 준다(`tools · price · make`). 카드는 시작한 쪽이 한 장만 띄운다.
- 컷이 여럿이어도 카드 한 장. 승인받은 부르기마다 딱 한 번씩만 그냥 지나가고, 그 밖의 부르기는 늘 하던 대로 카드가 뜬다. **credit.py 는 고치지 않았다.**
- 모델 이름과 받는 값은 그 서비스의 차림표(크레딧이 들지 않는 조회)를 읽어 맞춘다. 컷에 `args: {tool, args}` 를 적으면 그대로 부른다.
- 맡긴 번호를 적어 두어서 집이 꺼졌다 켜져도 새로 만들지 않고 받아 오기만 한다.
- 있으면 좋은 것: `credit.estimate` 가 탑뷰를 물을 때 인자를 `{"req": {…}}` 한 겹 안에 넣으면 대화에서 바로 부를 때도 견적이 보인다. 작업대는 `room.estimate` 에서 이미 그렇게 묻는다.

## 만드는 법 책장 (house/methods.py)
- 자리: 설정 `"skills_dir"`, 없으면 앱 폴더의 `skills`. 저장소에는 책장이 없다. 없으면 모두 빈 값으로 조용히 돈다.
- `for_task(말씀) -> 짧은 글`(어림 150~850토큰) · `fields(말씀) -> 값 칸` · `check(말씀) -> 마지막에 볼 것`.
- 컷 표에는 저절로 들어간다: 모델 · 해상도 · 길이 · 덧붙일 말 · 뺄 말.
- 대화에는 `app.learn.near()` 의 끝에 이어 붙는다. 주인 말씀 바로 뒤라 두뇌가 간직한 앞부분은 그대로다. app.py 가 스스로 붙이려면 `App.METHODS_IN = True` 로 두고 `_answer` 의 `extra` 에 `self.methods.for_task(me["content"], sure=False)` 를 더하면 된다.
- `<이름>/use.json` = `{tasks, base, order, core, values:{video|speech|image|voice|music:{tools,models,res,max_sec,add,avoid,refs}}, check}`. 없으면 card.md 에서 꺼낸다. mcp/method_shelf.py 가 읽는 `index.json · card.md · pages.jsonl` 꼴 그대로다.

## 설정 (모두 없어도 된다)
`"bench": {"cache_gb": 20, "matte_python": ""}` · `"skills_dir": ""`
크롬이나 엣지가 있어야 움직이는 글자를 찍는다(크롬 손과 같은 것을 쓴다).

## 글자를 사람 뒤로 (`behind`)
사람만 오려 내는 모델 하나가 있어야 한다. 없으면 글자는 앞에 놓인다.
1. 자료 폴더 `bench/motion/models/` 에 `.onnx` 하나를 놓는다. MODNet(Apache-2.0, 한 장씩) 이나 RobustVideoMatting(GPL-3.0, 앞 장을 기억해 떨림이 적다) 두 꼴을 스스로 알아본다.
2. `numpy` 와 `onnxruntime-directml` 이 든 파이썬이 있어야 한다. 그림 엔진(ComfyUI)의 `python_embeded` 를 먼저 찾고, 다른 것을 쓰려면 `bench.matte_python` 에 적는다.
   `python_embeded\python.exe -m pip install onnxruntime-directml`
