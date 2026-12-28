# 차선우 앱

윈도우 PC 한 대에서 도는 개인 비서 앱입니다. 파이썬 서버 하나와 웹 화면으로 되어 있고, 두뇌(올라마)와 그림·영상 엔진(ComfyUI)은 같은 PC 에서 따로 돕니다.

## 절대 바꾸지 않는 것 하나

**아이(미성년자)를 지키는 줄은 누구도 빼거나 약하게 하지 않습니다.** 이 줄이 빠진 판은 쓰지 않습니다.

- `mcp/comfy_hands.py` (`child_marked`) · `mcp/model_find.py` (`CHILD_RX`, `minor`) · `mcp/browser_hands.py` (`CHILD_SAY`) · `browser_site.py` (`child`) · `server.py` (`child_block`)

그 밖의 것은 주인이 원하시는 대로 고치면 됩니다.

## 지켜 주실 것

- **이 저장소는 공개입니다.** 누구나 봅니다. 대화, 화면 사진, 열쇠, 전화번호, 사람 이름을 올리지 않습니다.
- 이 앱에는 주인의 사적인 대화가 쌓입니다. **개발자는 코드만 봅니다.** 주인 PC 접속, 대화 폴더(`data`), `config.json`, 기록 파일을 달라고 하지 않습니다.
- 대화 글을 기록 파일에 찍거나 밖으로 보내는 코드를 넣지 않습니다.
- 열쇠와 비밀번호를 코드나 저장소에 넣지 않습니다.
- 「안 됩니다」부터 말하게 만드는 글이나 되묻는 자리를 새로 넣지 않습니다. 시키면 바로 하고, 막히면 다른 길로 한 번 더 하고, 해 본 것을 사실대로 말하게 합니다.

## 내 컴퓨터에서 켜 보기

1. 윈도우, 파이썬 3.11 이상, 올라마(모델은 아무거나 하나)
2. `config.example.json` 을 복사해 `config.json` 으로 만들고, 폴더 주소를 내 컴퓨터에 맞게 고칩니다.
3. `powershell -ExecutionPolicy Bypass -File start.ps1`
4. 처음 켤 때 비밀번호를 정하는 화면이 뜹니다. 화면은 `http://127.0.0.1:8090`, 관리 화면은 `http://127.0.0.1:8091` 입니다(8091 은 그 PC 에서만).

그림 기능은 ComfyUI 가 있어야 하고, 없어도 대화와 나머지는 돕니다.

## 어디를 고치나

| 고칠 것 | 파일 |
|---|---|
| 말투와 성격 | `server.py` 의 `DEFAULT_PERSONA` (주인이 화면에서 직접 고친 글이 있으면 그것이 먼저) |
| 화면 | `static/` |
| 그림 | `mcp/comfy_image.py`, `mcp/shot.py`, `slot_pick.py`, `engines.py` |
| 영상 | `video_maker.py`, `cuts_job.py` |
| 크롬 다루기 | `browser_site.py`, `mcp/browser_hands.py` |
| 어떤 말에 어떤 도구를 쓰나 | `tool_fit.py` |
| 앱이 스스로 고치기 | `self_fix.py`, `self_restart.py`, `self_test.py` |
| 확인 카드(기본 꺼짐) | `no_cards.py`, 설정 `confirm_cards` |
| 도구가 서로 붙는 큰 줄기 | `server.py` |

앱 전체 설명은 `앱설명서.md` 에 있습니다.

## 고친 것 올리기

1. 가지를 따서 고칩니다.
2. 켜서 직접 써 봅니다. `python self_test.py --help` 로 앱 스스로 하는 시험을 볼 수 있습니다.
3. `main` 에 합칩니다. **`main` 에 있는 것이 주인 PC 에 깔릴 판입니다.** 덜 된 것은 넣지 않습니다.

`data`, `config.json` 은 저장소에 올라오지 않습니다(.gitignore). 설치할 때도 이 둘은 건드리지 않습니다.

## 담지 않은 것

회사 자료(작업 공법 묶음 `skills`)는 여기 없습니다. 없으면 그 기능만 비고 앱은 돕니다. 주인 PC 에 있는 것은 새 판을 깔아도 그대로 남습니다.
