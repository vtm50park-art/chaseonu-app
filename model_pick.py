# -*- coding: utf-8 -*-
"""13판 모델 찾아 받기의 앱 쪽 — 찾기 표를 대화마다 기억하고, 고르신 번호를 기존 「모델 받기」 ✅ 카드로 넘긴다.

- 찾기는 도구 프로세스(mcp/comfy_hands.py 의 model_find)가, 받기는 기존 comfy_setup download_model 카드가 한다. 여기에는 내려받기 코드가 없다.
- 표는 답에 붙은 칩({"type": "model_find", fid, rows …})이 원본이고, 대화마다 가장 최근 표 하나만 고를 수 있다. 새로 찾으면 바뀐다.
- 「2번」·「2번 받아 줘」·「1번이랑 3번」·「세 개 다 받아」 는 앱이 바로 알아듣는다(두뇌에게 묻지 않음). 표가 없으면 아무것도 고르지 않는다.
- 스스로 받기를 시작하지 않는다: 「받겠습니다」 라고 말만 한 답 밑에는 「받기는 시작되지 않았습니다 · [지금 받기]」 만 붙인다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

MODEL_RX = re.compile(r"모델|로라|체크\s*포인트|[시씨]비타이|허깅|(?<![a-z])loras?(?![a-z])|checkpoint|safetensors|gguf|civitai|hugging\s*face", re.I)
_STRICT = re.compile(r"로라|체크\s*포인트|[시씨]비타이|허깅|(?<![a-z])loras?(?![a-z])|checkpoint|safetensors|gguf|civitai|hugging\s*face|(그림|영상|이미지|비디오)\s*(용\s*)?모델|모델", re.I)
_WANT = re.compile(r"받(?!침)|찾|구해|구할|가져와|다운|깔아|깔|설치|추천|있나|있을까")
_CHROME = re.compile(r"크롬|브라우저|사이트|홈페이지|페이지|관리자|쇼핑몰|동의|https?://|열어|들어가|패션|피팅")
# 로그인은 「살아 있는지 봐 줘」·「로그인해 줘」 처럼 분명히 말씀하신 때만 크롬으로(「로그인 없이 받을 수 있는 로라」 는 찾기다)
_LOGIN = re.compile(r"로그인[^.?!\n]{0,14}?(확인|살아|풀렸|풀려|되\s*어|돼|됐|되나|상태|남아|유지|봐|됨)|로그인\s*(을|를)?\s*(해|하|할|창|화면|페이지)")
_NO_LOGIN = re.compile(r"로그인\s*(이|은|을|를)?\s*(없이|필요\s*없|안\s*(해도|돼도|되어도|하고|하는)|하지\s*않)")
LOGIN_SITES = (("씨아트", re.compile(r"[씨시]\s*아트|sea\s*art", re.I), "https://www.seaart.ai/"), ("허깅페이스", re.compile(r"허깅|hugging\s*face", re.I), "https://huggingface.co/"), ("씨비타이", re.compile(r"[시씨]비타이|civitai", re.I), "https://civitai.com/"))
_SITES = re.compile(r"^(?:https?://)?(?:[\w-]+\.)*(civitai\.(?:com|red|green)|huggingface\.co|hf\.co)(?=[/:?#]|$)", re.I)
_URL = re.compile(r"https?://[^\s<>\"'`)\]」』]+")
# 「받겠습니다」 류 — 지금 받는다는 말. 조건·물음·부정·이미 한 안내는 빼고 문장마다 본다
_SAYS = re.compile(r"(?<![가-힣])(내려\s*|다운\s*)?받(겠습니다|겠어요|을게요|아\s*(드리|드릴|놓|두|올|오)[^.!?\n]{0,6}|고\s*있|는\s*중|기\s*시작|기를\s*시작|기\s*진행)|(다운\s*로드|내려\s*받기|설치)[를을]?\s*(하겠|할게요|시작|진행|해\s*드리|해\s*드릴|하고\s*있|중(?=\s*(입니다|이에요|이고|[.!~…]|$)))")
_GO = re.compile(r"(?<![가-힣])(바로\s*|지금\s*)?(시작|진행)\s*(하겠|할게요|합니다)|가져\s*(오겠|올게요|와\s*드리)")      # 받아 달라는 말씀에 「시작할게요」 — 받는다는 뜻
_HOWTO = re.compile(r"(받|깔|설치|다운\s*로드|쓰|만드)[가-힣\s]{0,4}\s*(법|방법)|방법|어떻게|설명|뭐야|무엇|차이|왜\s")
_DID = re.compile(r"(?<![가-힣])(다\s*|내려\s*|다운\s*)?받(았습니다|았어요|아\s*(놨|뒀|두었|놓았))|다운\s*로드(가|를)?\s*(했|완료|끝)")
_NOT = re.compile(r"끊기면|실패하면|카드|✅|번호|골라|고르|고르시|누르|말씀해|주시면|하시면|되면|원하시|까요|못|않|안\s|말씀\s*잘|지시|검수|전화|아직|말고|지난|예전|아까|어제|이미|면\s*바로")
_NUMS = {"첫": 1, "한": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4}
_NUM = re.compile(r"(\d{1,2})\s*번(?:째)?(?!\s*(?:만\s*더|더|이나|정도))|(첫|두|세|네)\s*번\s*째|(\d{1,2})(?=\s*[,·/&]\s*\d{1,2}\s*번)")
_ALL = re.compile(r"(세|두|네|\d)\s*개\s*(다|전부|모두)|전부|모두|둘\s*다|셋\s*다|(?<![가-힣])다(?=\s*(받|다운|깔))")
_VERB = re.compile(r"받아\s*(줘|주세요|주라|줄래|봐|놔|둬)?(요)?|받자|받을게|받을래|받기|받으면\s*돼|다운\s*로드\s*(해|받아)?\s*(줘|주세요)?(요)?|다운\s*(해|받아)?\s*(줘|주세요)?|깔아\s*(줘|주세요)?(요)?|설치\s*(해)?\s*(줘|주세요)?(요)?|내려\s*받아\s*(줘|주세요)?(요)?")
_FILL = re.compile(r"좋겠(다|어요?|네요?|습니다)|갑시다|하자|그럼|그러면|좋아요?|좋네요?|오케이|ok|응|넵|네(?![가-힣])|어(?![가-힣])|음+|차선우|특보(님)?|모델|로라|lora|파일|선택|골라|할게요?|해\s*줘요?|해(?![가-힣])|갈게|가자|줘요?|주세요|부탁(해|드려요|합니다)?|"
                   r"이거|그거|저거|이걸|그걸|표에서|표|거기서|먼저|부터|같이|하고|그리고|이랑|랑|거|걸|것|꺼|으로|로|을|를|만|도|은|는|이|가|과|와|및|요|[\s,.!~·/&「」'\"]", re.I)
def wants_login(text) -> bool:
    t = str(text or "")
    return bool(_LOGIN.search(t)) and not _NO_LOGIN.search(t)


def by_chrome(text) -> bool:
    """크롬·사이트를 열어 달라고 분명히 하신 말인가."""
    return bool(_CHROME.search(str(text or ""))) or wants_login(text)


NO_TABLE = "고르실 표가 아직 없습니다. 어떤 모델을 찾을지 이름을 말씀해 주시면 세 개를 골라 표로 보여 드리겠습니다."
KEY_NEED, KEY_BAD = "{} 열쇠가 필요합니다 — 설정 → 모델 사이트 열쇠", "{} 열쇠가 맞지 않습니다 — 설정 → 모델 사이트 열쇠"
SITE = {"hf": "허깅페이스", "civitai": "Civitai"}
KIND_KO = {"loras": "LoRA", "checkpoints": "그림 모델", "diffusion_models": "그림 모델", "vae": "VAE", "text_encoders": "글 인코더"}
WHERE = "Civitai 계정에서 볼 곳: 오른쪽 위 얼굴 사진 → Account settings → Content & Browsing"      # 성인 등급 등 보이는 범위는 사용자 계정 설정 — 앱이 돌아가지 않는다
_SHELL = re.compile(r"civitai\.(com|red|green)|huggingface\.co|(?<![\w.])hf\.co", re.I)
_SITE_URL = re.compile(r"(?:https?://)?(?:[\w-]+\.)*(?:civitai\.(?:com|red|green)|huggingface\.co|(?<![\w.])hf\.co)/[^\s'\"`<>|;)]*", re.I)
_GETS = re.compile(r"(?i)(?<![\w-])(curl|wget|aria2c|certutil|bitsadmin|iwr|irm|invoke-webrequest|invoke-restmethod|start-bitstransfer|yt-dlp)(\.exe)?(?![\w-])|(?<![\w-])git(\.exe)?(?![\w-])[^;\n|]*?\s(clone|lfs|pull|fetch)(?![\w-])|DownloadFile|DownloadString|OpenRead|HttpClient|WebClient|urlopen|urlretrieve|build_opener|requests\.|XMLHTTP|(?:^|[\s;\"'])(?:import|from)\s+(?:requests|httpx|aiohttp|urllib3)(?!\w)")
_HUB_CLI = re.compile(r"(?i)(?<![\w-])(huggingface[-_]cli|hf|modelscope)(\.exe)?[\"']?\s+download(?![\w-])|snapshot_download|hf_hub_download|from_pretrained")
_HUB_REPO = re.compile(r"(?<![\w./\\:~-])([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*)(?![\w/\\-])")
_GIT_SSH = re.compile(r"(?i)git@(?:hf\.co|huggingface\.co):([\w.-]+/[\w.-]+)")
_NOTE_CMD = re.compile(r"(?i)^\s*(set-content|add-content|out-file|new-item|write-output|write-host|echo|remove-item|del|erase|rm|ri|move-item|mv|copy-item|cp|get-childitem|dir|ls|test-path|select-string)(?![\w-])")
_SPLIT = re.compile(r"((?:\"[^\"]*\"|'[^']*'|[^;\n|&\"']|[\"'])+)")
_LIST_FILE = re.compile(r"(?i)(?<![\w-])(?:-i|-K|--input-file|--config|--files-from)[ =]+(\"[^\"\n]+\"|'[^'\n]+'|[^\s\"';|&)]+)")
_READS = re.compile(r"(?i)(?<![\w-])(?:get-content|gc|cat|type)\s+(?:-\w+\s+)*(\"[^\"\n]+\"|'[^'\n]+'|[^\s\"';|&(){}]+)")
_NAMES = re.compile(r"(?i)[\w가-힣.-]+\.(?:txt|lst|list|csv|json|cfg|conf|ini|md|url|py|ps1|bat|cmd|sh)(?!\w)")
_HERE = re.compile(r"@([\"'])[ \t]*\n(.*?)\n[ \t]*\1@", re.S)
_READ_FILE = re.compile(r"(?i)^\s*(?:get-content|gc|cat|type)\s+(?:-\w+\s+)*(\"[^\"\n]+\"|'[^'\n]+'|[^\s\"';|&)]+)")
_SCRIPT = re.compile(r"(?i)(\"[^\"\n]+\.(?:py|ps1|bat|cmd|sh)\"|'[^'\n]+\.(?:py|ps1|bat|cmd|sh)'|[^\s\"';|&]+\.(?:py|ps1|bat|cmd|sh))(?![\w.])")
_CD = re.compile(r"(?i)(?:^|[;&|\n])\s*(?:cd|chdir|set-location|sl|push-location|pushd)\s+(?:/d\s+|-(?:literal)?path\s+)?(\"[^\"\n]+\"|'[^'\n]+'|[^\s;&|]+)")
_RUNS = re.compile(r"(?i)(?<![\w-])(py(thon)?[\d.]*|powershell|pwsh|cmd|bash|sh|iex|invoke-expression)(\.exe)?(?![\w.-])|^\s*[\"']?[^\"';|]*\.(ps1|bat|cmd|sh|py)(?![\w.])")
# 받아 달라는 말씀: 받으라는 끝맺음만. 「받아 둔·받아도 돼?·다운로드 많은·받아 달라던」 은 아니다
_NOT_GET = re.compile(r"(받|다운|깔|설치|저장|구하)[가-힣\s]{0,8}?(지\s*[는도]?\s*(말|마|않)[가-힣]*|면\s*안\s*[가-힣]*)|받아\s*달라(던|고\s*(한|했던|하던|하신)|는\s*(게|건|말이?)\s*아니)[가-힣]*")
_LATER = re.compile(r"나중에|이따|내일\s*받|(말|얘기|이야기|부탁)\s*(할|하는)\s*때|할\s*때까지")
# 먼저 여쭈라는 말·조건은 말씀 전체에서 본다 — 섞이면 바로 받지 않고 여쭌다(멋대로 받는 것보다 한 번 더 여쭙는 쪽). 「묻지 말고·허락 없이」 는 먼저 뺀다
_NO_ASK = re.compile(r"(물어\s*보|묻|여쭤\s*보|여쭈|확인\s*(하|받)?|허락\s*(받|맡)?|보)[가-힣]{0,2}(지\s*(말|마|않)[가-힣]*|\s*(없이|안\s*(받|해|하)[가-힣]*))|(확인|허락)\s*안\s*[가-힣]+")
_ASK_FIRST = re.compile(r"물어\s*(보|봐)|여쭤|여쭙|(확인|허락|승인|검토)\s*(후|받|하|한|되|된|해\s*주)|오케이\s*하|먼저\s*(나한테\s*)?(말|얘기|이야기|알려|설명|해\s*주)|보여\s*(주고|주면|드리)|먼저[^.]*보여|(알려|말해|말씀해|설명해|읽어)\s*주(고|면|신)|골라\s*달라|(후|뒤|다음)에?\s*(받|깔|설치)|(받|깔|설치하)기\s*전|내가[^.]{0,14}면|때\s")
_SHOW_ME = r"(?:보여|알려|물어)\s*(?:줘|주세요|주고|주면|보고|봐|달라)"
_SHOW_FIRST = re.compile(rf"먼저[^.\n]*{_SHOW_ME}|(?:받|깔|설치하)기\s*전에[^.\n]*{_SHOW_ME}|물어\s*보고\s*(?:받|깔|설치)")
_IF = re.compile(r"(?<!있으)(?<!찾으)(?<!나오)(?<!없으)(?<!괜찮으)(?<!좋으)(?<!맞으)(?<!되)(?<!나)(?<!하)(?<!이왕이)면\s|(말|부르|정|고르|좋다고|된다고)\s*하?면")
_OTHER = re.compile(r"(표|목록|주소|링크|메모장?|후보|즐겨\s*찾기|노트|엑셀|이름|정보|결과)([은는이가을를에로도]|으로|에다)?(?=\s|$)")
_SAVE = re.compile(r"(저장|넣어|추가|구해|올려)")
_STEM = r"(?:(?:내려\s*|다운\s*(?:로드\s*)?)?받[아어]|다운\s*(?:로드\s*)?(?:좀\s*)?(?:해)?|깔아|설치(?:까지)?\s*해?|저장\s*해|구해(?:다)?|넣어|추가\s*해)"
_GET_IT = re.compile(_STEM + r"\s*(?:다\s*)?(?:줘(?!야|도|서)|주세요|주라|줄래|주십시오|주시겠|주실|줄\s*수\s*있|달라|(?:놔|놓아라|둬)(?!도|야|서)|(?:놓|두)(?:으?세요|고(?!\s*(?:안|못)))|부탁|봐(?!도|야|서)|버려|버리|좀(?=\s*$))"
                     r"|받아\s*와(?!서)|(?:받[아어]|깔아|설치\s*해|다운\s*(?:로드\s*)?해)서(?=[^?]*(?:줘|주세요|봐|놔|둬|써))(?!\s*(?:보여|비교))|받(?:으세요|도록\s*해|으라(?:고|니까)(?!\s*(?:할|한|하)))|찾아서?\s*가져와(?!서|\s*봐)|(?:받은|깐)\s*(?:다음에?|뒤에?|후에)\s(?=[^.?!]*(?:그려|만들어|메모|적어|써|적용|테스트|돌려|뽑아)\S*\s*(?:줘|주세요|봐|$))|(?:받|깔|설치하|(?:받아|깔아)\s*주)고(?!\s*(?:싶|있|안|못|난|나서\s*후회))(?=.*(?:줘|주세요|말해|써|봐|시작))|(?:받[아어]|깔아|설치해|다운\s*(?:로드\s*)?해)\s*(?=$|[.!~,])|다운로드\s*[.!~]*$")
_ONLY_FIND = re.compile(r"(찾기|찾아|보기|보여)만|(후보|주소|링크|정보|표)만|내가\s*(직접\s*)?(고르|고를|골라|받)")
FIND_MAX = 5      # 한 답에서 찾기 횟수(넘으면 여쭙는다)
OFF = "그림 준비 손이 꺼져 있습니다. 설정에서 켜신 뒤 다시 눌러 주세요."
WHICH = "어떤 모델인지 이름을 말씀해 주시면 찾아 드리겠습니다."


def _links(c) -> list:
    return [u.rstrip(".,;:!?") for u in _URL.findall(str(c or ""))]


def nums_in(text: str, n_rows: int = 0) -> tuple:
    """(고르신 번호들 | None, 받으라는 말이 있나). 번호 고르기 말고 다른 말이 섞이면 None — 그런 말은 두뇌가 읽는다."""
    t = str(text or "").strip()
    if not t or len(t) > 60:
        return None, False
    bare = re.fullmatch(r"([1-9])[.!~\s]*", t)
    if bare:
        return [int(bare.group(1))], False
    if n_rows:
        t = re.sub(r"(맨\s*)?마지막(\s*(거|것|걸))?|맨\s*(아래|밑)(에)?\s*(있는\s*)?(거|것|걸)?", f"{n_rows}번 ", re.sub(r"맨\s*(위|앞)(에)?\s*(있는\s*)?(거|것|걸)?", "1번 ", t))
        if n_rows == 3:
            t = re.sub(r"(가운데|중간)(에)?\s*(있는\s*)?(거|것|걸)?", "2번 ", t)
    got = [_NUMS[m.group(2)] if m.group(2) else int(m.group(1) or m.group(3)) for m in _NUM.finditer(t)]
    if 0 in got:                                              # 「0번」 은 표의 번호가 아니다
        return None, False
    rest = _NUM.sub(" ", t)
    if _ALL.search(rest):
        rest = _ALL.sub(" ", rest)
        if not got and count_off(t, n_rows):                  # 「둘 다」 인데 표는 세 개 — 어느 둘인지 앱이 정하지 않는다
            return None, bool(_VERB.search(rest))
        got = got or list(range(1, n_rows + 1)) or [0]
    verb = bool(_VERB.search(rest))
    rest = _FILL.sub("", _VERB.sub(" ", rest))
    return (list(dict.fromkeys(got)) if got and not rest else None), verb


def count_off(text: str, n_rows: int) -> int:
    """「둘 다」·「두 개 다」 처럼 말씀하신 수가 표의 수와 다르면 그 수, 아니면 0."""
    m = re.search(r"(두|둘|세|셋|네|\d)\s*(?:개)?\s*(?:다|전부|모두)(?![가-힣])", str(text or ""))
    k = 0 if not m else int(m.group(1)) if m.group(1).isdigit() else _NUMS[m.group(1)]
    return k if k and n_rows and k != n_rows else 0


class ModelPick:
    def __init__(self, app, mf, hand_fns, mark=None):
        self.app, self.mf, self.mark = app, mf, mark
        self.mute_until = 0.0
        self.lock, self.look_lock = threading.Lock(), threading.Lock()
        self.one = threading.Lock()     # 번호 고르기는 한 번에 하나(같은 단추를 여러 기기에서 함께 눌러도 카드 한 장)
        self.live: dict = {}            # 대화 → 표(아직 저장 안 된 답의 것까지)

    # ---------------- 표 ----------------
    def table(self, cid) -> dict | None:
        """이 대화의 가장 최근 찾기 표 {fid, rows}."""
        cid = int(cid)
        if cid in self.live:
            return self.live[cid]
        r = self.app.db.one("SELECT tools FROM messages WHERE conv_id=? AND role='assistant' AND tools LIKE '%\"model_find\"%' ORDER BY id DESC LIMIT 1", (cid,))
        try:
            cs = [c for c in json.loads(r["tools"] or "[]") if isinstance(c, dict) and c.get("type") == "model_find"] if r else []
        except ValueError:
            cs = []
        if not cs:
            return None
        t = {"fid": cs[-1]["fid"], "rows": [x for c in cs if c["fid"] == cs[-1]["fid"] for x in c.get("rows") or []], "query": cs[-1].get("query") or ""}
        self.live[cid] = t
        return t

    def forget(self, cid):
        self.live.pop(int(cid), None)

    def find(self, cid, args: dict, stop, more=None) -> dict:
        """찾아서 표 칩을 만든다. more = 이번 답에서 이미 만든 표(이어 붙이면 번호가 이어진다). 돌려줌 {ok, msg(두뇌에게), chip | None}."""
        app = self.app
        a = {"query": str(args.get("query") or "")[:200], "kind": str(args.get("kind") or "auto")}
        if isinstance(args.get("_skip"), list) and more is None:      # 앱만 넣는 칸(두뇌가 넣은 것은 server 가 뺀다)
            a["_skip"] = args["_skip"]
        spec = {"fn": "model_find", "mcp_name": "model_find", "group": "comfy_hands", "row": None, "server": "builtin:comfy_hands"}
        r = app.hub.run(spec, a, stop, timeout=60.0)
        sc = r.get("sc") or {}
        if r["ok"] and sc.get("rows"):                        # 9판: 모델 사이트의 글(남이 지은 이름)이 이 대화에 들어왔다
            app.web.saw(cid, r["text"], [u for x in sc["rows"] if isinstance(x, dict) for u in (x.get("url"), x.get("page")) if u], sent=a["query"])
        if not r["ok"] or not isinstance(sc.get("rows"), list):
            return {"ok": False, "msg": r["text"], "chip": None}
        old = self.table(cid) if more else None
        rows = [dict(x) for x in sc["rows"]]
        if old and old["fid"] == more:
            for x in rows:
                x["n"] += len(old["rows"])
            t = {"fid": more, "rows": old["rows"] + rows, "query": old.get("query") or ""}
        else:
            t = {"fid": secrets.token_hex(4), "rows": rows, "query": str(sc.get("query") or "")[:80]}
        if (rows or not old) and not args.get("_quiet"):      # 접어 둔 표는 펼치시기 전까지 「1번 받아」 의 표가 아니다
            self.live[int(cid)] = t
        bad = [s for s in sc.get("key_bad") or [] if s in SITE]
        said, scope = dict(sc.get("said") or {}), str(sc.get("scope") or "")
        policy = said.get("civitai") if (sc.get("blocked") or {}).get("civitai") and self.mf.about_scope(said.get("civitai")) else ""      # 열쇠가 아니라 계정이 보는 범위·정책으로 막힘
        bad = [s for s in bad if not (policy and s == "civitai")]
        need = [s for s in dict.fromkeys(list(sc.get("blocked") or {})) if s in SITE and s not in bad and not (policy and s == "civitai")]
        down = [str(x)[:120] for x in sc.get("down_text") or []]
        again = {"label": "다시 찾기", "do": "find", "query": str(sc.get("query") or "")[:80], "kind": a["kind"]}
        chip = {"type": "model_find", "fid": t["fid"], "query": str(sc.get("query") or "")[:80], "rows": rows, "line": str(sc.get("line") or ""), "have": [str(x) for x in sc.get("have") or []][:8],
                "keys": [KEY_BAD.format(SITE[s]) for s in bad] + [KEY_NEED.format(SITE[s]) for s in need],
                "key_sites": bad + need, "down": down if rows or len(down) < 2 else [],
                "acts": [again] if not rows or down else [], **({"gone": 1} if down else {})}
        if policy:
            chip["scope"] = [f"Civitai 가 계정 설정이나 정책 때문에 보여 주지 않았습니다. 사이트가 한 말: 「{policy}」", WHERE]
        elif scope:
            chip["scope"] = [f"등급 범위 값 nsfw={scope} 로 찾았습니다 · Civitai 결과 {sum(x['site'] == 'civitai' for x in rows)}개"]
        if sc.get("loose"):
            chip["loose"] = str(sc["loose"])[:80]
        if sc.get("other_kind"):
            lb = {"lora": "로라는", "image": "그림 모델은", "video": "영상 모델은"}.get(str(sc.get("asked_kind") or ""), "말씀하신 종류는")
            chip["other_kind"] = f"{lb} 없어 다른 종류({'·'.join(dict.fromkeys(str(x.get('kind_label') or '') for x in rows))})를 찾았습니다."
        tr = [x for x in sc.get("trace") or [] if isinstance(x, dict)]
        chip["asked"] = [{k: x[k] for k in ("site", "status", "got", "url", "bytes", "cols", "head") if k in x} for x in tr][:24]      # 결정 38 ①(라): 화면에는 안 그리고 기록에만
        last = {x.get("site"): x.get("status") for x in tr}
        if not rows and len(last) == 2 and set(last.values()) == {200}:      # 왜 비었는지 뜻으로(상태·줄 수는 기록 줄에만)
            chip["scope"] = ["두 사이트 모두 맞는 모델이 없습니다"] + (chip.get("scope") or [])
        app.log("model_find", n=len(rows), keys=len(chip["keys"]), asked=",".join(f"{x.get('site')}:{x.get('status')}:{x.get('got')}" for x in tr))
        msg = r["text"] if not old or not rows else re.sub(r"(?m)^(\d)번 ", lambda m: f"{int(m.group(1)) + len(old['rows'])}번 ", r["text"])
        return {"ok": True, "msg": msg + "".join("\n" + k for k in chip["keys"]), "chip": chip}

    # ---------------- 도구 프로세스에 묻기 ----------------
    def ask(self, args: dict, timeout: float) -> dict:
        """받기 전 점검·엔진 목록 묻기(아무것도 바꾸지 않음). 받는 프로세스와 겹치지 않게 찾기 프로세스에서."""
        hub = self.app.hub
        try:
            r = hub.client("builtin:comfy_hands:find", *hub.builtin_command("comfy_hands")).call("comfy_setup", args, timeout)
            return r.get("structuredContent") if isinstance(r.get("structuredContent"), dict) else {}
        except Exception as e:  # noqa
            self.app.log("model_check_error", err=type(e).__name__)
            return {}

    # ---------------- 번호 고르기 ----------------
    def say(self, text, acts=(), new=True) -> dict:
        """대화에 남길 한 줄 + 누를 단추들(사라지는 알림으로 띄우지 않는다)."""
        return {"text": text, "chips": [{"type": "model_acts", "acts": list(acts)}] if acts else [], "hands": [], "new": new}

    def pick(self, cid, nums: list, fid: str = "", force=False, small=False, boss=False) -> dict:
        """boss: 사용자이 번호를 직접 말씀하셨거나 누르심(두뇌가 pick 으로 부른 것이 아님)."""
        with self.one:
            return self._pick(cid, nums, fid, force, small, boss)

    def _pick(self, cid, nums: list, fid: str = "", force=False, small=False, boss=False) -> dict:
        """고르신 번호들 → 먼저 점검하고, 되는 것만 받기 카드 한 장(여럿이면 목록 한 장). 안 되는 것은 카드 없이 까닭과 대신할 길.
        돌려줌 {text, chips, hands, new(새로 남길 말이 있나)}."""
        app, t = self.app, self.table(cid)
        if not t or not t["rows"]:
            return self.say(NO_TABLE)
        if fid and fid != t["fid"]:
            return self.say("그 뒤에 새로 찾은 표가 있습니다. 맨 아래 표에서 골라 주세요.")
        lines, acts, seen, good = [], [], [], []
        rows = []
        for n in nums[:12]:
            r = next((x for x in t["rows"] if x["n"] == n), None)
            if r is None:
                lines.append(f"{n}번은 표에 없습니다. {t['rows'][0]['n']}번부터 {t['rows'][-1]['n']}번까지 있습니다.")
                continue
            if small and r.get("smaller"):
                r = dict(r, **{k: v for k, v in r["smaller"][0].items()}, smaller=r["smaller"][1:])
            up = self.same_card(cid, r)
            if up:
                seen.append(up)
                lines.append(f"{n}번 「{r['name']}」 받기 카드는 이미 떠 있습니다(카드 {up}).")
                continue
            rows.append(r)
        also = [r["base"] for r in rows if r["kind"] != "lora" and r["base"] != self.mf.UNKNOWN]      # 같이 받는 그림 모델에 맞는 LoRA 는 쓸 수 있다
        with ThreadPoolExecutor(4) as ex:
            checks = list(ex.map(lambda r: self.ask({"action": "download_model", "url": r["url"], "kind": r["folder"], **({"filename": r["filename"]} if r.get("filename") else {}), "_check": True, "_also": also, "_force": force or self.app.nocards.off,
                                                     "_pick": self.hint(r, t)}, 45), rows))
        left = None
        for r, c in zip(rows, checks):
            nm = f"{r['n']}번 「{r['name']}」"
            if not c:
                c = {"ok": False, "why": "net", "text": "받기 전 점검이 끝나지 않았습니다."}
            size = c.get("size") or 0
            if c["ok"] and left is not None and size - c.get("part", 0) + c.get("margin", 0) > left:      # 여럿을 다 받으면 모자라는 것
                c = {"ok": False, "why": "disk", "text": f"앞의 것까지 받으면 공간이 모자라 이번에는 뺐습니다(파일 {self.mf.size_text(size)})."}
            if c["ok"]:
                left = (left if left is not None else c.get("free") or 0) - (size - c.get("part", 0))
                good.append((r, c))
                continue
            app.log("model_check_stop", why=str(c.get("why")))
            lines.append(f"{nm}: {c['text']}" if c["why"] == "have" else f"{nm} 은 지금 받을 수 없습니다. {c['text']}{self.instead(c, r, t, checks, rows, bool(app.model_keys_public().get(r["site"], {}).get("set")))}")
            acts += self.acts_for(c, r, t)
        made = self.card(cid, good, t, boss) if good else None
        if made and made.get("refuse"):
            lines.append(made["refuse"])
            made = None
        if made:
            app.log("model_pick", cards=1, files=len(good))
            head = f"{good[0][0]['n']}번 「{good[0][0]['name']}」 받기 카드를 띄웠습니다. 카드의 「실행」을 누르시면 받기 시작합니다." if len(good) == 1 else \
                f"{len(good)}개를 카드 한 장에 담았습니다. 「실행」을 한 번 누르시면 차례로 다 받습니다."
            lines.insert(0, "받을 수 있는지 먼저 확인했습니다. " + head)
        uniq = [a for i, a in enumerate(acts) if a not in acts[:i]][:6]
        return {"text": "\n\n".join(lines), "chips": [{"type": "model_pick", "n": nums}] + ([{"type": "hand", "hand_id": made["hid"]}] if made else []) + ([{"type": "model_acts", "acts": uniq}] if uniq else []),
                "hands": [made["hid"]] if made else seen, "new": bool(made or acts or not seen)}

    def hint(self, r, t) -> dict:
        return {"size": r.get("size"), "sha256": r.get("sha256") or "", "auto": r["folder"] in ("checkpoints", "diffusion_models"), "print": r.get("print") or "", "base": r.get("base") or "", "q": str(t.get("query") or "")[:80]}

    def card(self, cid, good, t, boss=False) -> dict:
        """점검을 지난 것 → 카드 한 장. 하나면 예전 「모델 받기」 카드 그대로, 여럿이면 파일 목록 카드."""
        app, items = self.app, []
        for r, c in good:
            h = dict(self.hint(r, t), size=c.get("size"), base=c.get("base") or r.get("base") or "", fits=c.get("fits"))
            items.append({"action": "download_model", "url": r["url"], "kind": c.get("kind") or r["folder"], **({"filename": r["filename"]} if r.get("filename") else {}), "name": r["name"], "_pick": h})
        notes = [x for _r, c in good for x in c.get("notes") or []]
        if len(items) == 1:
            it = items[0]
            refuse, why, info = app.hand_prepare(cid, "comfy_setup", {k: it[k] for k in ("action", "url", "kind", "filename") if k in it}, {"_pick": it["_pick"], "name": it["name"]})
            if refuse:
                app.log("hand_refused", fn="comfy_setup", why=why)
                return {"refuse": refuse}
            if notes:
                info["plan"]["key_line"] = " · ".join(dict.fromkeys(notes))
            else:
                info["plan"].pop("key_line", None)
        else:
            info = self.many(items, notes)
        if boss:                                              # 9판 「웹에서 읽은 글이 시킨 일일 수 있습니다」 를 붙이지 않는다 — 직접 고르셨다
            info["plan"]["boss_pick"] = True
        return {"hid": app.hand_create(cid, info, False)}      # 사용자이 표에서 직접 고르신 것 — 바깥 글이 고른 것이 아니다

    def many(self, items, notes=()) -> dict:
        size = [it["_pick"].get("size") for it in items]
        return {"fn": "comfy_setup", "args": {"action": "download_models", "items": items}, "danger": 0, "summary": f"모델 {len(items)}개 차례로 받기",
                "plan": {"action": "download_models", "short_summary": f"모델 {len(items)}개 받기", "size": sum(x or 0 for x in size) or None,
                         "size_rows": [[f"{i}번째", f"{it['name']} · {KIND_KO.get(it['kind'], '모델')} · {self.mf.size_text(it['_pick'].get('size'))}"] for i, it in enumerate(items, 1)]
                         + [["모두", self.mf.size_text(sum(x or 0 for x in size)) + (" (크기를 모르는 것은 빼고)" if None in size else "")]], "key_line": " · ".join(dict.fromkeys(notes))}}

    @staticmethod
    def instead(c, r, t, checks, rows, key_set=True) -> str:
        """대신할 길 한 줄."""
        w = c.get("why")
        if w == "gated" and not key_set:                  # 동의만으로는 안 받아진다 — 설정 단추가 왜 있는지
            return f" 동의와 {SITE.get(r['site'], '사이트')} 열쇠가 모두 있어야 받아집니다. 동의하시고 설정에 열쇠를 넣으신 뒤 「다시 확인」을 눌러 주세요."
        if w == "gated":
            return " 동의하신 뒤 「다시 확인」을 눌러 주세요."
        if w == "disk":
            sm = (r.get("smaller") or [None])[0]
            return f" 대신 더 작은 파일({sm['size_text']})이 있습니다." if sm and (c.get("free") or 0) > sm["size"] + (c.get("margin") or 0) else " 비우신 뒤 「다시 확인」을 눌러 주세요."
        if w == "unfit":
            fam = str(c.get("base") or "").replace(" 계열", "")
            return f" 아래 「{fam} 그림 모델 찾기」로 그림 모델을 먼저 받으시고 이 LoRA를 다시 고르시면, 스스로 맞춰 그립니다." if r["kind"] == "lora" and fam in ("SDXL", "SD 1.5", "SD 2") else " 지금 모델에 맞는 것으로 다시 찾아 드릴 수도 있습니다."
        return ""

    def acts_for(self, c, r, t) -> list:
        w, again = c.get("why"), {"label": "다시 확인", "do": "pick", "fid": t["fid"], "n": r["n"]}
        find = {"label": "다시 찾기", "do": "find", "query": t.get("query") or r["name"][:60], "kind": r["kind"]}
        keys = {"label": "설정 열기", "do": "keys", "site": r["site"]}
        if w == "gated":
            need = [] if self.app.model_keys_public().get(r["site"], {}).get("set") else [keys]
            return [{"label": "동의 페이지 열기", "do": "open", "url": r["page"]}] + need + [again]
        if w == "unsure":                                 # 글이 열쇠를 말하면 그 단추도 있다
            return [again] if self.app.model_keys_public().get(r["site"], {}).get("set") else [keys, again]
        if w == "minor":
            return [find]
        if w in ("key_missing", "key_bad"):
            return [keys, again]
        if w == "disk":
            sm = (r.get("smaller") or [None])[0]
            fit = sm and (c.get("free") or 0) > sm["size"] + (c.get("margin") or 0)
            return ([{"label": f"더 작은 파일 받기({sm['size_text']})", "do": "pick", "fid": t["fid"], "n": r["n"], "small": True}] if fit else []) + [again]
        if w == "unfit":
            fam = next((x for x in c.get("have") or [] if x not in ("Wan", "LTX")), (c.get("have") or [""])[0])
            q = re.sub(re.escape(r["base"].split()[0]), "", str(t.get("query") or ""), flags=re.I).strip()
            need = str(c.get("base") or "").replace(" 계열", "")
            body = [{"label": f"{need} 그림 모델 찾기", "do": "find", "query": need, "kind": "image"}] if r["kind"] == "lora" and need in ("SDXL", "SD 1.5", "SD 2") else []
            return body + [{"label": "맞는 것 다시 찾기", "do": "find", "query": f"{fam} {q}".strip(), "kind": r["kind"]}, {"label": "그래도 받기", "do": "pick", "fid": t["fid"], "n": r["n"], "force": True}]
        return [] if w == "have" else [again, find]

    @staticmethod
    def urls_of(args) -> list:
        o = json.loads(args or "{}")
        return [x.get("url") for x in o.get("items") or [o]] if isinstance(o, dict) else []

    def same_card(self, cid, r) -> int:
        for h in self.app.db.q("SELECT id, args FROM hand_actions WHERE conv_id=? AND fn='comfy_setup' AND status IN ('pending','running') ORDER BY id DESC LIMIT 40", (int(cid),)):
            try:
                if r["url"] in self.urls_of(h["args"]):
                    return h["id"]
            except ValueError:
                pass
        return 0

    def rows_before(self, cid, upto=None):
        return self.app.db.q("SELECT id, role, content, tools FROM messages WHERE conv_id=? AND id<? ORDER BY id DESC LIMIT 12", (int(cid), int(upto or 1 << 60)))

    def last_say(self, cid) -> str:
        """바로 앞에 차선우가 한 말(손 작업 결과·빈 말 빼고)."""
        for r in self.rows_before(cid):
            if r["role"] == "assistant" and (r["content"] or "").strip() and not r["content"].startswith("[손 작업 결과"):
                return r["content"]
        return ""

    def fresh(self, cid, upto) -> bool:
        """표가 바로 앞 말인가(그 사이는 고르기·카드 결과뿐)."""
        for r in self.rows_before(cid, upto):
            if r["role"] == "user" or (r["content"] or "").startswith("[손 작업 결과"):
                continue
            if '"model_find"' in (r["tools"] or ""):
                return True
            if '"model_pick"' not in (r["tools"] or ""):
                return False
        return False

    def said(self, cid, text, user_id):
        """이번 말이 번호 고르기인가 → {text, chips} 또는 None. 표가 없는데 모델 이야기 끝에 「2번 받아」 면 되묻는다."""
        t = self.table(cid)
        nums, verb = nums_in(text, len(t["rows"]) if t else 0)
        if nums is None:
            k = count_off(text, len(t["rows"])) if t and verb and len(str(text)) <= 30 and self.fresh(cid, user_id) else 0
            return self.say(f"표에는 {len(t['rows'])}개가 있습니다. 받으실 번호 {k}개를 말씀해 주세요. 예: 1번이랑 2번 받아") if k and not re.search(r"말고|마(?![가-힣])|취소|빼고", str(text)) else None
        exact = bool(_NUM.search(str(text)) or re.search(r"마지막|가운데|중간|맨\s*(위|아래|앞|밑)", str(text)) or re.fullmatch(r"\s*\d\D*", str(text)))
        if t and t["rows"] and (self.fresh(cid, user_id) or verb and exact and not self.app.browser.active(cid)):      # 오래된 표는 「2번 받아」 처럼 번호와 받으라는 말이 다 있을 때만
            return self.pick(cid, nums, boss=True)
        if not t and verb and not self.app.browser.active(cid) and any(MODEL_RX.search(r["content"] or "") for r in self.rows_before(cid, user_id)[:4]):
            return self.say(NO_TABLE)
        return None

    # ---------------- 두뇌가 엉뚱하게 갈 때 ----------------
    @staticmethod
    def login_note(text) -> str:
        """「씨아트·허깅페이스·씨비타이 로그인 돼 있는지 봐 줘」 — 말씀하신 사이트의 첫 화면 주소와 할 일(두뇌에게). 그 말이 아니면 빈 글."""
        t = str(text or "")
        if not wants_login(t):
            return ""
        got = [f"{n} {u}" for n, rx, u in LOGIN_SITES if rx.search(t)]
        return "" if not got else ("\n[로그인 확인] 볼 곳: " + " · ".join(got) + ". browser_open 으로 한 곳씩 차례로 열어 첫 화면만 보고, 로그인 단추가 보이면 「로그인 안 됨」, 내 계정 자리가 보이면 「로그인 됨」, 모르겠으면 「모름」 으로 "
                                   "사이트마다 한 줄씩 말씀드린다. 모델 찾기는 하지 않는다.")

    def asks(self, text) -> bool:
        """그림·영상 모델을 찾거나 받아 달라는 말인가(크롬·사이트를 열라는 말은 아님)."""
        t = str(text or "")
        return bool(_STRICT.search(t) and _WANT.search(t) or self.mf.names_model(t)) and not by_chrome(t)

    @staticmethod
    def site_open(args, text) -> bool:
        """크롬으로 모델 사이트를 열려 하나. 결정 35부터 돌려보내지 않고 기록 줄에만 남긴다."""
        return bool(_SITES.match(str((args if isinstance(args, dict) else {}).get("url") or "").strip())) and not by_chrome(text)

    def near(self, u) -> bool:
        """설정에 적힌 모델 사이트 주소인가(기본은 civitai.com · huggingface.co)."""
        t = self.app.cfg["tools"]
        return any(b and u.startswith(str(b).rstrip("/") + "/") for b in (t.get("civitai_base"), t.get("hf_base")))

    def whole(self, cmd, cwd=None) -> str:
        """받는지 볼 글. 적기·지우기·보기뿐인 명령이면 빈 글, 한 토막이라도 받거나 무엇을 돌리면 명령 전체와 그것이 부르는 대본·목록 파일의 속까지."""
        c = re.sub(r"(?m)(^|\s)#\s.*$", "", str(cmd or ""))        # 줄 끝 주석은 하는 일이 아니다
        c = _HERE.sub(lambda m: '"' + m.group(2).replace('"', "'") + '"', c)      # 여러 줄 글(@" … "@)도 따옴표 한 덩이로

        def bare(x, call=False):                             # 따옴표 속은 글일 뿐 — 맨 앞의 프로그램 이름(& '…' · 「….exe」)만 남긴다
            if re.match(r"(?i)\s*(start-process|start|saps)(?![\w-])", x):
                return re.sub(r"[\"',]", " ", x)
            return re.sub(r"\"[^\"]*\"|'[^']*'", lambda m: m.group(0).strip("\"'") if not x[:m.start()].strip(" &(") and (call or re.search(r"(?i)\.(exe|ps1|bat|cmd|sh|py)$", m.group(0).strip("\"'"))) else " ", x)
        cut = [m for m in _SPLIT.finditer(c)]
        sep = [c[(cut[i - 1].end() if i else 0):m.start()].strip() for i, m in enumerate(cut)] + [""]
        parts, runs, held, kept, work_ = [], False, "", "", False      # 볼 토막 · 무엇을 돌리나 · 뒤로 넘길 글 · 받는 말이 있나
        for i, m in enumerate(cut):
            x, piped = m.group(0), sep[i + 1] == "|"
            b = bare(x, sep[i] == "&")
            note = _NOTE_CMD.search(x) or not b.strip(" >\t") or re.match(r"\s*>", b)      # 적기·지우기·보기, 글만 있는 토막
            if note or _READ_FILE.search(x):
                held = (held + "\n" if held else "") + x if piped else ""      # 받는 말로 이어질 때만 본다
                later = "\n".join(y.group(0) for k, y in enumerate(cut) if k > i and not (_NOTE_CMD.search(y.group(0)) and sep[k] != "|"))
                if note and any(n in later for n in _NAMES.findall(x)):      # 지금 적어서 곧 읽거나 돌릴 파일
                    parts.append((kept + "\n" if sep[i] == "|" else "") + x)
                    work_ = work_ or bool(_GETS.search(parts[-1]) or _HUB_CLI.search(parts[-1]))
                kept = x if piped else ""
                continue
            kept = ""
            get = _GETS.search(b) or _HUB_CLI.search(b)
            run = _RUNS.search(b)
            if run and re.search(r"(?i)\s-(c|command|e|m)(?![\w])|/c\s", b):      # python -c "…" · powershell -Command "…": 속이 곧 명령
                get = get or _GETS.search(x) or _HUB_CLI.search(x)
            elif run:
                get = get or _links(x) or _SHELL.search(x) or held and _GETS.search(held)      # 못 읽는 대본에 주소를 넘긴다
            work_ = work_ or bool(get)
            runs = runs or bool(run)
            parts.append((held + "\n" if held and get else "") + x)
            held = held if piped and not get else ""
        if not work_ and not runs and not any(_GETS.search(x) for x in parts):
            return ""
        work = str(self.app.cfg["tools"].get("pc_work_dir") or "")
        dirs = [os.path.join(work, str(cwd or ""))]
        for m in list(_CD.finditer(c))[:6]:
            dirs.append(os.path.join(dirs[-1], m.group(1).strip("\"'")))
        out, seen = "\n".join(parts) if work_ else "", set()
        names = [(m.group(1).strip("\"'"), rx is _SCRIPT) for x in parts for rx in (_SCRIPT, _LIST_FILE, _READS) for m in rx.finditer(x)][:12]
        for n, script in names:
            for d in dirs:
                p = os.path.normpath(os.path.join(d, os.path.expandvars(n).replace("\\", os.sep)))
                try:
                    if p in seen or os.path.getsize(p) > 1 << 20:
                        continue
                    seen.add(p)
                    with open(p, "rb") as f:
                        b = f.read()
                    t = b.decode("utf-16" if b[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
                    if script:                               # 대본은 속에 받는 말이 있을 때만, 주석 줄은 빼고
                        t = re.sub(r"(?im)^\s*(#|//|::|rem\s).*$", "", t)
                        t = t if _GETS.search(t) or _HUB_CLI.search(t) else ""
                    out += "\n" + t
                except (OSError, ValueError):
                    continue
        return out

    def fetches(self, cmd, cwd=None) -> bool:
        """모델 사이트에서 무엇을 받아 오는 명령인가(주소를 적기만 하는 것은 아님). 결정 35: 막지 않고 그대로 돌린다 — 시간 상한과 아동 표시만 본다."""
        c = self.whole(cmd, cwd)
        return bool(_HUB_CLI.search(c) or c.strip() and (_SHELL.search(c) or any(self.near(u) or re.search(r"(?i)\.(safetensors|sft|gguf|ckpt|pth?|bin)(?=[?#]|$)", u) for u in _links(c))))

    def child_cmd(self, cmd, cwd=None) -> bool:
        """받아 오는 명령이 미성년으로 표시된 모델을 가리키나 — 받기 도구와 똑같이 정해진 아동 낱말과 사이트 표시만. 못 읽으면 막지 않는다."""
        if not self.fetches(cmd, cwd):
            return False
        c = self.whole(cmd, cwd)
        sites = [u if re.match(r"(?i)https?://", u) else "https://" + u for u in (m.group(0).rstrip(".,;:!?") for m in _SITE_URL.finditer(c))]
        links = _links(c)
        repos = _GIT_SSH.findall(c) + ([x for x in _HUB_REPO.findall(c) if not x.lower().endswith(self.mf.EXTS)] if _HUB_CLI.search(c) else [])
        if self.mf.CHILD_RX.search(urllib.parse.unquote(" ".join(sites + links + repos))):
            return True
        urls = list(dict.fromkeys(sites + [u for u in links if self.near(u)] + ["https://huggingface.co/" + x for x in repos]))
        if not urls:
            return False
        end = time.time() + 40                               # 주소가 아무리 많아도 모두 묻되, 사이트가 멈춰 있으면 여기까지만 기다린다(못 읽은 것은 막지 않는다)
        look = lambda u: time.time() < end and self.ask({"action": "download_model", "url": u, "_child": True}, 12).get("child") is True      # noqa: E731
        with ThreadPoolExecutor(8) as ex:
            return any(list(ex.map(look, urls)))

    def models_dir(self) -> str:
        d = str(self.app.cfg["tools"].get("comfy_dir") or "")
        return os.path.join(d, "models") if d and os.path.isdir(os.path.join(d, "models")) else ""

    def saw(self, path="", names=()):
        """받기 도구가 표시를 확인하고 받은 파일(path, 폴더면 그 안의 names)을 본 것으로. path 없이 부르면(앱이 켜질 때) 장부가 처음일 때만 지금 있는 것을 원래 있던 것으로 적는다."""
        root = self.models_dir()
        if not root:
            return
        with self.look_lock:
            book = self.mark.book_of(root)
            o = self.mark.load(book)
            try:
                if path:
                    got = {p: v + ["ok", int(time.time())] for p, v in self.mark.listing(root).items() if p == path or names and os.path.basename(p) in names}
                    if not got:
                        return
                    o["seen"] = dict(o["seen"], **got)
                elif o.get("new"):
                    o["seen"] = {p: v + ["base", int(time.time())] for p, v in self.mark.listing(root).items()}
                else:
                    return
                self.mark.save(book, o)
            except OSError as e:
                self.app.log("model_mark_error", err=type(e).__name__)

    def look_new(self, stop=None, limit=120.0) -> dict:
        """models 폴더에서 아직 안 본 파일을 본다 — 명령이 끝난 뒤와 그림·영상을 만들기 바로 전에. 어떤 꼴로 받았든(뒤에서 받기·링크 폴더·멈춘 뒤) 여기서 걸린다.
        이름·머리글을 보고, 없으면 지문을 Civitai 에 묻는다(나가는 것은 지문뿐). 표시된 것은 장부에 적고 파일은 그대로 둔다.
        못 본 것(멈춤·시간 넘음·사이트 무응답)은 남겨 다음에 다시 본다. 돌려줌 {kids: 표시된 이름, wait: 아직 확인 못 한 이름}."""
        root, out = self.models_dir(), {"kids": [], "wait": []}
        if not root:
            return out
        self.saw()                                            # 장부가 처음이면 지금 있는 것은 원래 있던 것(수십 GB 를 다시 읽지 않는다)
        end, k = time.time() + limit, self.mark
        with self.look_lock:
            book = k.book_of(root)
            o = k.load(book)
            if o.get("broken"):                              # 깨진 장부는 남겨 두고, 모두 다시 본다
                try:
                    os.replace(book, f"{book}.bad-{int(time.time())}")
                except OSError:
                    pass
                self.app.log("model_mark_broken")
            now_, seen, dirty = k.listing(root), dict(o["seen"]), bool(o.get("broken"))
            for p in [p for p in seen if p not in now_][:max(0, len(seen) - 3000)]:      # 잠깐 안 보이는 것(뺀 외장 드라이브)은 그대로 기억한다
                seen.pop(p)
                dirty = True
            bad, dead = {q: list(v) for q, v in o["bad"].items()}, time.time() < self.mute_until      # 방금 사이트가 대답하지 않았으면 잠깐 묻지 않는다
            for p, v in now_.items():
                was = seen.get(p)
                if was and was[:2] == v and (was[2] != "ask" or time.time() - was[3] < 600):
                    continue
                name, got = os.path.basename(p), "ask"
                try:
                    if k.marked(name, p):
                        got = "bad"
                    elif not dead and time.time() < end and not (stop and stop.is_set()):
                        h = k.sha256(p, stop)
                        r = self.ask({"action": "download_model", "url": "", "_sha": h}, 15) if h else {}
                        if r.get("child") is True:
                            got = "bad"
                            bad.setdefault(k._print(p), []).append(h)
                        elif r.get("asked") is True:
                            got = "ok"
                        else:
                            dead = bool(h)                   # 사이트가 대답하지 않는다 — 남은 파일마다 기다리지 않는다
                            self.mute_until = time.time() + 600 if dead else 0
                    else:
                        out["wait"].append(name)
                        continue
                except OSError:                              # 아직 받는 중이라 잠긴 파일 등
                    out["wait"].append(name)
                    continue
                seen[p], dirty = v + [got, int(time.time())], True
                if got != "ok":
                    out["kids" if got == "bad" else "wait"].append(name)
            if dirty:
                try:
                    k.save(book, {"bad": bad, "seen": seen})
                except OSError as e:
                    self.app.log("model_mark_error", err=type(e).__name__)
        return out

    @staticmethod
    def mark_line(got) -> str:
        """카드에 보일 한 줄(없으면 빈 글)."""
        few = lambda l: ", ".join(l[:5]) + (f" 외 {len(l) - 5}개" if len(l) > 5 else "")      # noqa: E731
        return " ".join(([f"쓰지 않음: {few(got['kids'])} — 미성년 표시가 있습니다. 파일은 그대로 두었습니다."] if got["kids"] else []) +
                        ([f"미성년 표시를 아직 확인하지 못했습니다: {few(got['wait'])}. 쓰기 전에 다시 봅니다."] if got["wait"] else []))

    @staticmethod
    def wants_get(text) -> bool:
        """받아 달라고까지 하신 말인가 — 그러면 번호를 여쭙지 않고 두뇌가 표에서 골라 바로 받는다(결정 35). 찾기만·받는 법·받지 말라는 말·「받아 둔 것」 은 아니다."""
        t = str(text or "")
        if _ONLY_FIND.search(t):
            return False
        t = _NO_ASK.sub(" ", _NOT_GET.sub(" ", t))
        if _ASK_FIRST.search(t):
            return False
        for x in re.findall(r"[^,.!?\n]+[,.!?]*", t):
            x = x.strip()
            m = _GET_IT.search(x)
            if not m or _LATER.search(x) or _IF.search(x[:m.end()]) or x.endswith("?") and not re.search(r"줄래|주시겠|주실|수\s*있", x):
                continue
            if _OTHER.search(x[:m.start()]) and _SAVE.match(m.group(0)):
                continue
            return True
        return False

    @staticmethod
    def told_not(text) -> str:
        """받지 말라고 직접 말씀하셨으면(「찾아만 줘」 「받지는 마」 「먼저 보여 줘」) 두뇌에게 줄 한 줄. 결정 40 E5: 낯선 말투를 앱이 「안 시키셨다」 로 읽어 막지는 않는다 — 그 밖에는 모두 그대로 받는다."""
        t = str(text or "")
        m = _ONLY_FIND.search(t) or _NOT_GET.search(t) or _SHOW_FIRST.search(t)
        if _URL.search(t) or ModelPick.wants_get(t) or not m:
            return ""
        return f"본부장님 말씀에 「{m.group(0).strip()[:40]}」 가 있어 받지 않았습니다. 찾은 표만 보여 드리고 답을 끝내세요."

    def only_said(self, full, text, before, chips, cid) -> bool:
        """「받겠습니다」 라고 말만 하고 시작된 것이 없나."""
        if any(c.get("type") in ("hand", "model_find", "model_pick", "brain_table") or c.get("refused") for c in chips):
            return False
        named = self.mf.names_model(text)
        if not named and not MODEL_RX.search("\n".join((str(text), str(full), str(before)))):
            return False
        ask = bool(re.search(r"받아|다운|깔아|설치|가져와|구해", str(text)))
        if _HOWTO.search(str(text)):                          # 받는 법을 여쭈신 것 — 설명 글이지 받는다는 말이 아니다
            return False
        if not any((_SAYS.search(s) or ask and (_DID.search(s) or _GO.search(s) and (named or _STRICT.search(str(text))))) and not _NOT.search(s) for s in re.split(r"(?<=[.!?…])\s+|\n+", str(full))):
            return False
        return not self.app.db.one("SELECT 1 FROM hand_actions WHERE conv_id=? AND status IN ('pending','running') AND (fn IN ('brain_model','comfy_install') OR fn='comfy_setup') LIMIT 1", (int(cid),))

    def start_offer(self, cid, mid, content) -> list:
        """「지금 받기」 를 누르심: 주소 → 받기 카드 · 이름 → 찾기 표 · 표가 있으면 번호 안내. 돌려줌 = 안내 줄 자리에 놓을 칩들."""
        app = self.app
        if not app.hub.enabled("comfy_hands"):
            return [{"type": "model_offer", "why": OFF}]
        asks = [r["content"] or "" for r in self.rows_before(cid, mid) if r["role"] == "user"][:3]
        urls = [u.rstrip(".,;:!?…") for u in _URL.findall((asks[0] if asks else "") + "\n" + content)]
        chips, why = [], ""
        t = app.cfg["tools"]
        near = tuple(str(t.get(k) or "") + "/" for k in ("hf_base", "civitai_base") if t.get(k))
        for u in [u for u in dict.fromkeys(urls) if _SITES.match(u) or u.startswith(near)][:3]:
            refuse, why_, info = app.hand_prepare(cid, "comfy_setup", {"action": "download_model", "url": u})
            if refuse:
                why = refuse
                if why_ == "precheck" and info and info.get("acts"):
                    chips.append({"type": "notice", "text": refuse})
                    chips.append({"type": "model_acts", "acts": info["acts"]})
                app.log("hand_refused", fn="comfy_setup", why=why_)
            else:
                chips.append({"type": "hand", "hand_id": app.hand_create(cid, info, True)})
        if chips:
            return chips
        q = next((w for w in (self.mf.words_of(a) for i, a in enumerate(asks) if not i or MODEL_RX.search(a)) if w), "")
        if q:
            r = self.find(cid, {"query": q, "kind": self.mf.kind_of("auto", " ".join(asks))}, threading.Event())
            return [r["chip"]] if r["chip"] else [{"type": "model_offer", "why": "모델 사이트를 찾지 못했습니다. 다시 눌러 주세요."}]
        if (self.table(cid) or {}).get("rows"):
            return [{"type": "notice", "text": "앞의 표에서 받으실 번호를 눌러 주세요."}]
        return [{"type": "model_offer", "why": why[:200] or WHICH, "ask": 1}]      # 이름을 말씀하셔야 하는 때 — 눌러도 같은 말뿐이라 단추를 두지 않는다

    # ---------------- 받기 뒤 ----------------
    def others(self, cid, q, kind, now_urls, stop) -> dict | None:
        """세 길이 다 막힌 받기 뒤 저절로(덧붙임 ⑩): 이 대화에서 이미 받았거나 실패한 파일과 PC 에 있는 파일을 빼고 찾아 둔다(읽기만).
        돌려줌 = 카드에 접어 둘 표 칩, 없으면 None. 받기는 펼쳐서 고르시고 새 ✅ 를 하셔야 한다."""
        skip = [u for u in now_urls if u]
        for h in self.app.db.q("SELECT args FROM hand_actions WHERE conv_id=? AND fn='comfy_setup' AND status IN ('done','failed','stopped') ORDER BY id DESC LIMIT 40", (int(cid),)):
            try:
                skip += [u for u in self.urls_of(h["args"]) if u]
            except ValueError:
                pass
        r = self.find(cid, {"query": q, "kind": kind, "_skip": list(dict.fromkeys(skip))[:200], "_quiet": True}, stop)
        return r["chip"] if r["chip"] and r["chip"]["rows"] else None

    def unfold(self, cid, chip) -> int:
        """접어 둔 표를 대화에 펼친다. 같은 표를 다시 누르시면 이미 펼친 그 말. 돌려줌 말 번호."""
        r = self.app.db.one("SELECT id FROM messages WHERE conv_id=? AND tools LIKE ? ORDER BY id DESC LIMIT 1", (int(cid), f'%"model_find", "fid": "{chip["fid"]}"%'))
        if r:
            return r["id"]
        self.forget(cid)
        return self.app.db.x("INSERT INTO messages(conv_id,role,content,status,created_at,tools) VALUES(?,?,?,?,?,?)", (int(cid), "assistant", "", "done", self.app.browser.now(), json.dumps([chip], ensure_ascii=False)))

    def left_card(self, row):
        """「실패한 것만 다시」: ✅ 하신 그 카드의 남은 것만으로 카드를 만든다(같은 주소·같은 지문). 돌려줌 카드 번호 또는 None."""
        left = (json.loads(row["result_json"] or "{}") or {}).get("left") or []
        if not left:
            return None
        plan = json.loads(row["plan"] or "{}")
        if len(left) == 1:
            it = left[0]
            info = {"fn": "comfy_setup", "args": dict(it, action="download_model"), "danger": 0, "summary": f"{KIND_KO.get(it.get('kind'), '모델')} {it.get('filename') or it.get('name') or ''} 다시",
                    "plan": {"action": "download_model", "short_summary": "모델 받기", "url": it["url"], "size": (it.get("_pick") or {}).get("size"), "target": plan.get("target") or "", "target_line": it.get("name") or ""}}
        else:
            info = self.many(left)
        return self.app.hand_create(row["conv_id"], info, False)
