#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""12판 「영상 만들기」 앱 쪽 — 첫 그림 고르기 · 바로 시작하는 카드 · 모델 받기 카드 · 도는 동안의 진행 · 만든 영상 찾기.

- 돈이 들지 않고 이 PC 안에서만 도는 일이라 그림처럼 ✅ 를 묻지 않고 바로 시작한다. 오래 걸리므로 답이 끝난 뒤에도 카드 하나로 계속 돈다
  (진행·남은 시간·「중단」·결과 영상이 그 카드에). ✅ 를 묻는 것은 모델 받기(큰 내려받기)뿐이다.
- 첫 그림: 모델이 적은 이름은 그림 폴더에 실제로 있는 앱이 지은 이름일 때만. 없으면 이 대화에서 가장 최근 그림(그린 것·넣으신 사진).
- 로그에는 도구 이름·성공 여부·걸린 초만(설명 글·파일 이름 없음).
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import urllib.parse

import video_speed

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp"))
import comfy_image as ci  # noqa: E402
import shot  # noqa: E402  구도(그림과 같은 규칙)

FN = "comfy_video"
NO_IMAGE_RX = re.compile(r"(그림|사진|이미지)\s*(없이|말고\s*글)|글(?:만으로|로만|만\s*(?:가지고|갖고|보고|써서|으로))")
FINISH_RX = re.compile(r"(?i)업\s*스케일|마무리|다듬|부드럽|보간|프레임|선명|고화질|화질.{0,8}(올|높|키|좋)|크게|2k|4k|1440|60\s*fps")
FINISH_SURE_RX = re.compile(r"업\s*스케일(?!.{0,6}(?:말|없|빼|안\s*해))|(?:영상|비디오).{0,12}다듬|(?:영상|비디오).{0,8}마무리")
VID = r"(?:동영상|영상|비디오)"
# 앞 영상을 분명히 가리킬 때만 「마무리만」 — 「이거·그거」 는 그림일 수도 있어 치지 않는다
THAT_VIDEO_RX = re.compile(rf"(?:방금|아까|앞|바로\s*앞|직전|이전|위|지난)(?:에|의|에서|서)?\s*(?:(?:만든|뽑은|나온|그|한)\s*)?(?:\d+\s*초\s*)?{VID}|(?:만든|뽑은|나온|그|저|이|완성된)\s*{VID}|방금\s*(?:만든|뽑은|나온)?\s*(?:거|것|건)")
MAKE_RX = re.compile(rf"{VID}\s*(?:으)?로\s*(?:\S+\s*)?(?:만들|만드|뽑|바꾸|바꿔|제작)|{VID}\s*(?:을|를|도)?\s*(?:하나|한\s*편|새로|또|더)\s*(?:더\s*)?(?:만들|뽑|제작)|{VID}(?:을|를|도)?\s*(?:만들|뽑아|제작)")
# 「방금 거 영상으로 하고 업스케일도」 = 새 영상. 「방금 영상으로 하고」 처럼 앞 영상 자체를 가리키면 아니다
MAKE_DO_RX = re.compile(rf"(?<!\S)(?P<old>(?:방금|아까|앞|직전|이전|위|지난|이|그|저|만든|뽑은|나온|완성된)\s*(?:(?:만든|뽑은|나온)\s*)?)?(?:\d+\s*초\s*)?{VID}(?:으)?로\s*(?:하고|하자|해(?!상))")
# 「방금 거 움직이게 하고 업스케일도」 도 새 영상. 「방금 영상 더 부드럽게 움직이게」 는 앞 영상 이야기
MOVE_RX = re.compile(r"움직이(?:게|도록)|영상화")
OLD_VIDEO_RX = re.compile(rf"(?<!\S)(?:이|그|저|앞|방금|아까|직전|이전|지난)\s*(?:(?:만든|뽑은|나온|보낸|올린)\s*)?{VID}|(?<!\S)(?:만든|뽑은|나온|보낸|올린|찍은|완성된)\s*{VID}")
VIDEO_WORD_RX = re.compile(VID + r"|화질용|빠른\s*시험용")
# 영상 부탁: 「영상·영상으로·화질용으로」 바로 뒤에 「(하나·5초로·예쁘게 …) 만들어/뽑아/제작해/바꿔 … 줘」 가 붙은 말. 「영상 콘티 만들어 줘」 처럼 다른 것이 끼면 아니다
_HOW = (r"(?:(?:딱\s*)?(?:하나|한\s*편|한\s*개|두\s*편|두\s*개|세\s*편|세\s*개)(?:만|더)?|\d+\s*초(?:짜리)?(?:로|만)?|\d{1,2}\s*:\s*\d{1,2}\s*(?:으?로)?|(?:세로|가로|정사각)(?:로|으로)?|"
        r"(?:이|그|방금|아까)\s*(?:그림|사진|이미지)(?:으로|로)|(?:화질용|빠른\s*시험용)(?:으로)?|좀|바로|다시|더|또|새로|얼른|빨리|같이|나란히|(?!어떻게)\S+(?:게|히|처럼)(?=\s))")
_GIVE = (r"(?:줘(?:요|라|봐)?(?!\s*\?)|주세요|주라|주십시오|(?:줄래|주실래|주시겠어)(?:요)?\s*\?*|(?:줄|주실)\s*수\s*있(?:어|나|니|을까)(?:요)?\s*\?*|"
         r"봐(?:요|라|줘)?(?!\s*\?)|(?:주면|주시면|줬으면|주셨으면)\s*(?:좋겠|고맙겠|해)[가-힣]*)")
_PLEASE = r"부탁(?:해|드려|드립니다|합니다|이야)?(?:요)?"
_END = rf"(?:\s*(?:{_HOW}|제발|고마워(?:요)?|{_PLEASE}))*(?=\s*(?:$|\n|[ㄱ-ㅎㅏ-ㅣ]|[^\w\s\"'”’」』?]))"
_DO = (rf"(?:(?:{VID}(?:으?로|을|를|도|만)?|(?:화질용|빠른\s*시험용)으로)\s*(?:{_HOW}\s*)*(?:만들어|뽑아|제작해|생성해)|{VID}으?로\s*(?:{_HOW}\s*)*(?:바꿔|해)|{VID}화\s*해|"
       rf"(?:그림|사진|이미지|이거|이걸|이것|그거|그걸|거|걸)(?:을|를|도)?\s*(?:\S+\s+){{0,3}}?(?:움직이(?:게|도록)\s*(?:{_HOW}\s*)*(?:해|만들어)|움직여))")
_AND = (rf"(?:{_DO}(?:서|\s*주고|\s*주시고)|{VID}(?:으?로|을|를|도)?\s*(?:{_HOW}\s*)*(?:만들|뽑|제작하|생성하)고|{VID}으?로\s*하고|움직이게\s*하고)(?!\s*(?:나|싶|있|남|보))"
        rf"[^.!?\n]*(?:도|까지|업\s*스케일|다듬|부드럽)")
REQUEST_RX = re.compile(rf"{_DO}\s*{_GIVE}{_END}|{_DO}(?=[\s.!~]*$)|{VID}(?:으?로|을|를|도)?\s*(?:{_HOW}\s*)*(?:만들|뽑)자{_END}|{VID}(?:으?로|을|를|도|만)?\s*(?:{_HOW}\s*)*{_PLEASE}{_END}|{_AND}(?:[^.!?\n]*{_GIVE})?{_END}")
# 바깥 도구로 만들어 달라는 말, 남에게 전할 말을 옮겨 적으신 것은 이 PC 의 영상 부탁이 아니다
ELSEWHERE_RX = re.compile(r"클링|탑뷰|드롭샷|시댄스|런웨이|소라로|캡컷|힉스필드|(?i:kling|topview|sora|veo|runway|capcut)|번역해|전해|냐면|(?<!\S)왜(?!\S)|[:：]\s+")
# 「영상」 이 든 말에서 그림이 부탁의 목적어인가: 그림 말 바로 뒤에 조사·수량만 두고 부탁 말이 와서 말이 끝나거나(「영상 표지 그림 하나 보여 줘」) 영상 부탁으로 넘어갈 때(「그림 그리고 영상도」)만.
# 사이에 다른 말이 끼면(「이미지 목록 정리해 줘」 「썸네일 만드는 법」) 저절로 걸리지 않는다
_PIC = r"(?:그림|사진|이미지|일러스트|포스터|썸네일|짤)"
_MANY = r"(?:(?:하나|한\s*장|두\s*장|세\s*장|\d+\s*장|몇\s*장)(?:만|씩)?|먼저|좀|새로|다시|더|빨리|얼른|바로|실사로|예쁘게|멋지게|크게)"
PICTURE_ASK_RX = re.compile(rf"(?:{_PIC}(?:을|를|이|가|도|만)?\s*(?:{_MANY}\s*)*(?:그려|뽑아|만들어|생성해|준비해|해)|(?:{_PIC}(?:을|를|도|만|으로|로)?|실사로)\s*(?:{_MANY}\s*)*(?:그려|띄워|보여|보내)|{_PIC}(?:을|를|도)?\s*(?:{_MANY}\s*)*(?=줘|주))"
                            rf"\s*(?:{_GIVE}{_END}|(?:서|주고)\s*[^.!?\n]{{0,40}}(?:{VID}|보여))|"
                            rf"{_PIC}(?:을|를|도|만)?\s*(?:{_MANY}\s*)*(?:그리|뽑|만들)고(?!\s*(?:싶|있|나|남))[^.!?\n]{{0,40}}{VID}|"
                            rf"{_PIC}(?:을|를|이|가|도|만|으로|로)?\s*(?:{_MANY}\s*)*(?:{_PLEASE}|필요(?:해|합니다)(?:요)?){_END}|(?:{_PIC}\s*(?:하나|한\s*장|\d+\s*장)(?:\s*더)?|실사로){_END}|"
                            rf"(?<!\S)(?!\S*(?:표|콘티|도|차트|그래프)(?:를|을|로|으로)?\s)\S+\s+(?:{_MANY}\s*)*그려\s*{_GIVE}{_END}")
MAKE_VIDEO_RX = re.compile(rf"{VID}(?:으?로|을|를|도|만)?\s*(?:만들|뽑|제작|생성|바꾸|바꿔)")
# 「영상 표지 그림 만들어 줘」 에 「만들었어요」 는 무엇을 만들었다는 말인지 알 수 없다 — 「그렸어요」 처럼 그림이 분명한 답만 그림 이야기로 본다
_VAGUE_ASK_RX = re.compile(r"만들|뽑|해\s*(?:줘|주세요)")
_VAGUE_DONE_RX = re.compile(r"만들었|만들어\s*(?:드렸|놨|놓았)|뽑았|뽑아\s*(?:드렸|놨)|나왔|완성|다\s*됐|시작|(?:만들|뽑)(?:게요|을게요|겠)")
# 답에서 「만들었어요」 바로 앞이 영상인가(「영상을 (다시) 만들었어요」). 「영상 배경을·영상용으로 만들었어요」 는 아니다
_ON_VIDEO_RX = re.compile(rf"{VID}\s*$|{VID}(?:을|를|이|가|도|은|는|으로)\s+(?:(?!\S*(?:을|를|은|는|이|가|도|의)\s)\S+\s+){{0,2}}$")
ONE_RX = re.compile(rf"{VID}(?:으로|을|를|도)?\s*(?:딱\s*)?(?:하나|한\s*(?:편|개))(?!\s*(?:씩|더|랑|이랑|하고|는|은))")
NEED_IMAGE = "빠른 시험용은 첫 그림이 필요해요. 그림을 먼저 부탁하신 뒤 눌러 주세요."
TOOL_OFF = "「영상」 이 꺼져 있어요. 켜신 뒤 눌러 주세요."
LICENSE = "화질용은 회사에서 무료로 씁니다(연매출 조건 있음)."
LICENSE_RAW = "화질용(LTX-2.5): LTX-2.x Community License 와 LTX 사용 정책 — 연매출 1천만 달러 미만 무료"
SETS = {"fast": ("빠른 시험용", "시험 삼아 빨리 봅니다"), "best": ("화질용", "곱게 뽑는 대신 오래 걸립니다")}
VIDEO_PROMPT_SYSTEM = ("Write ONE short English prompt for an image-to-video generator from the user's Korean request: what moves, how it moves, and the camera. "
                       "Only the prompt line, no quotes, no explanation.")


def near(text: str) -> str:
    """부탁은 말의 앞이나 뒤에 있다 — 아주 긴 글(붙여 넣은 자료)은 앞뒤 600자씩만 읽는다."""
    return text if len(text) <= 1200 else text[:600] + "\n" + text[-600:]


def asks_video(text: str) -> bool:
    """이 PC 에서 새 영상을 만들어 달라는 말인가(안내 줄을 붙일 만큼). 이미 있는 영상을 고쳐 달라는 말(「이 영상 짧게 만들어 줘」)은 아니다."""
    text = near(text)
    old = [o.span() for o in OLD_VIDEO_RX.finditer(text)]
    return any(not any(a <= m.start() < b for a, b in old) for m in REQUEST_RX.finditer(text)) and not ELSEWHERE_RX.search(text)


def picture_mode(text: str, called: bool = False) -> str:
    """이 말의 답에 그림 쪽 장치(답 글 고치기·대신 그리기)를 어떻게 걸까. called = 두뇌가 이 말에 영상 도구를 불렀다.
    "on" 영상 이야기가 없는 말 — 원래대로 · "off" 영상 이야기(쉬는 것이 기본) · "both" 영상 이야기지만 그림이 부탁의 목적어 · "sure" 그중 그림이 분명한 답(「그렸어요」)에만."""
    t = near(text)
    request = bool(REQUEST_RX.search(t))
    if not called and not request and not VIDEO_WORD_RX.search(text):
        return "on"
    m, v = PICTURE_ASK_RX.search(t), MAKE_VIDEO_RX.search(t)
    if not m or (v and v.start() < m.start()):      # 「영상 만들 때 쓸 그림 …」 처럼 영상 만들기가 먼저인 말도 쉰다
        return "off"
    return "sure" if "영상" in t and not request and _VAGUE_ASK_RX.search(t) else "both"


def says_picture_done(mode: str, full: str, done_rx) -> bool:
    """답에 그림이 다 됐다는 말이 있는가. 영상 이야기가 섞인 말이면 영상을 두고 한 「만들었어요」 는 빼고 본다."""
    if mode == "on":
        return bool(done_rx.search(full))
    if mode == "off" or (mode == "sure" and _VAGUE_DONE_RX.search(full)):
        return False
    return any(not _ON_VIDEO_RX.search(re.split(r"[.!?\n]", full[:m.start()][-200:])[-1]) for m in done_rx.finditer(full))


def finish_only(text: str, arg_video, has_prompt: bool) -> bool:
    """앞에 만든 영상을 마무리만 하는 부탁인가 — 앞 영상을 분명히 가리킬 때만. 「이거 영상으로 만들고 업스케일까지」 는 새 영상이다."""
    t = near(str(text or ""))
    if MAKE_RX.search(re.sub(rf"(?:만든|뽑은|나온)\s*{VID}", "영상", t)) or not FINISH_RX.search(t) or any(not m.group("old") for m in MAKE_DO_RX.finditer(t)) \
            or (MOVE_RX.search(t) and not OLD_VIDEO_RX.search(t)):
        return False
    return bool(THAT_VIDEO_RX.search(t)) or bool((arg_video or not has_prompt) and not re.search(r"그림|사진|이미지|이거|그거|이걸|이것", t))


def gb(n) -> str:
    return f"{float(n or 0) / 1073741824:.1f}GB"


def big(n) -> str:
    return f"{float(n or 0) / 1073741824:.0f}GB"


def more_room(n) -> str:
    """모자란 만큼(올림) — 「38GB 더 비우시면 됩니다」"""
    return f"{math.ceil(float(n) / 1073741824)}GB 더 비우시면 됩니다"


class VideoMaker:
    def __init__(self, app, name_rx, image_dims, sniff_image):
        self.app, self.name_rx = app, name_rx
        self.image_dims, self.sniff_image = image_dims, sniff_image
        self.jobs: set = set()             # 엔진에 넣어 둔 영상이 있는 카드 번호 — 있으면 엔진을 껐다 켜지 않는다(engines.ensure_comfy)
        self.scenes: dict = {}             # 17판: 뜬 장면 → 어느 영상에서 떴나
        self.closing = False               # 앱을 끄는 중
        self.back: set = set()             # 앱이 다시 켜져 이어 볼 카드 번호
        self.offer_lock = threading.Lock()  # 안내 줄의 「지금 만들기」 는 한 번에 하나씩(두 번 눌러도 한 편)

    # ---------- 파일 ----------
    def path(self, name):
        """영상 폴더 바로 안의 앱이 지은 이름만."""
        if not self.name_rx.match(str(name or "")):
            return None
        root = os.path.realpath(self.app.cfg["tools"]["videos_dir"])
        p = os.path.join(root, name)
        return None if os.path.islink(p) or os.path.dirname(os.path.realpath(p)) != root or not os.path.isfile(p) else p

    def public(self, vs) -> list:
        """카드 결과의 영상 기록 → 화면에 보낼 것(파일이 남아 있는 것만)."""
        out = []
        for v in vs if isinstance(vs, list) else []:
            if isinstance(v, dict) and self.path(v.get("name")):
                out.append({"src": "/api/videos/" + v["name"], "width": v.get("w"), "height": v.get("h"), "duration": v.get("dur"), "size": v.get("size"),
                            "name": v["name"], "kind": "made", "label": v.get("label") or "", "took": v.get("took"), "made_with": v.get("made_with") or ""})
        return out

    def last_video(self, cid, text=""):
        """이 대화에서 마지막으로 만든 영상 기록. 나란히 뽑은 것이면 말씀하신 쪽, 없으면 화질용."""
        want = "빠른 시험용" if re.search(r"빠른|시험", text) else "화질용"
        for r in self.app.db.q("SELECT result_json FROM hand_actions WHERE conv_id=? AND fn=? AND result_json LIKE '%\"videos\"%' ORDER BY id DESC LIMIT 20", (cid, FN)):
            vs = [v for v in json.loads(r["result_json"] or "{}").get("videos") or [] if self.path(v.get("name"))]
            if vs:
                return next((v for v in vs if len({x.get("label") for x in vs}) > 1 and v.get("label") == want), vs[0])
        return None

    def first_image(self, cid, arg, text, chips, upto=None) -> tuple:
        """(기록용 이름, 알릴 말). 이름 = 그림 폴더의 파일 이름, 넣으신 사진이면 「attach:이름」, 없으면 빈 글."""
        app, note = self.app, ""
        a = str(arg or "").strip()
        if a.lower() in ("none", "없음") or NO_IMAGE_RX.search(text):
            return "", ""
        if a and a.lower() != "last":
            n = re.split(r"[\\/]", a)[-1]
            if n == a and app.hub.image_path(n):
                return n, ""
            note = "말씀하신 이름의 그림을 그림 폴더에서 찾지 못해 바로 앞 그림으로 합니다."
        # 가장 최근 것부터(upto = 그 답까지만): 이번 답에서 막 그린 그림 → 넣으신 사진 · 앞서 그린 그림
        rows = [("assistant", json.dumps(chips, ensure_ascii=False), "")] + [(x["role"], x["tools"], x["images"]) for x in app.db.q(
            "SELECT role, tools, images FROM messages WHERE conv_id=? AND (tools<>'' OR images<>'') AND id<? ORDER BY id DESC LIMIT 60", (cid, upto or 2 ** 62))]
        for role, tools, images in rows:
            if role == "user":
                for n in reversed(app.msg_images(images)):
                    if app.attachment_path(cid, n):
                        return "attach:" + n, note
                continue
            try:
                cs = json.loads(tools or "[]")
            except ValueError:
                continue
            for c in reversed(cs if isinstance(cs, list) else []):
                if not isinstance(c, dict):
                    continue
                urls = c.get("images") or []
                if c.get("type") == "hand_result":
                    h = app.db.one("SELECT result_json FROM hand_actions WHERE id=?", (c.get("hand_id"),))
                    urls = (json.loads(h["result_json"] or "{}").get("images") or []) if h else []
                for u in reversed(urls if isinstance(urls, list) else []):
                    n = str(u).rsplit("/", 1)[-1]
                    if app.hub.image_path(n):
                        return n, note
        return "", ("말씀하신 이름의 그림을 그림 폴더에서 찾지 못했습니다." if note else "")

    def adopt(self, name) -> str:
        """편집 폴더의 영상(ed_)을 영상 폴더에 cv_ 이름으로도 둔다(같은 디스크면 자리를 더 쓰지 않는다). 돌려줌: 새 이름 또는 빈 글."""
        src = self.app.cuts.file(name)
        if not src:
            return ""
        new = "cv_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4) + ".mp4"
        dst = os.path.join(os.path.realpath(self.app.cfg["tools"]["videos_dir"]), new)
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                os.link(src, dst)
            except OSError:
                shutil.copyfile(src, dst)
            return new
        except OSError:
            return ""

    def last_scene(self, name) -> tuple:
        """그 영상의 마지막 장면을 떠서 (편집 폴더의 그림 이름, 못 떴으면 까닭)."""
        p = self.app.cuts.file(name)
        if not p:
            return "", f"영상 {name} 을 찾지 못했습니다"
        if not self.app.cuts.look(name).get("has_video"):
            return "", f"영상 {name} 은 파일이 깨졌습니다"
        r = self.app.hub.v5_call("media_edit", "video_snapshot", {"input": p, "at": 1e6, "mode": "plan"}, plan=True)
        c = r["sc"].get("card") if r["ok"] else None
        if c:
            r = self.app.hub.v5_call("media_edit", "video_snapshot", {"input": p, "at": 1e6, "mode": "run", "output_name": c["output_name"], "plan_id": c["plan_id"]}, plan=True, timeout=60.0)
            if r["ok"] and self.real_image(0, "edit:" + c["output_name"]):
                self.scenes["edit:" + c["output_name"]] = name
                return c["output_name"], ""
        return "", f"영상 {name} 의 마지막 장면을 뜨지 못했습니다(" + (r["text"] or "편집 도구가 대답하지 않음")[:120] + ")"

    def named_image(self, cid, arg) -> tuple:
        """두뇌가 적은 그림 이름 → (기록용 이름, 못 쓰는 까닭). 앱이 지은 이름만: 그린 그림 cs_ · 넣으신 사진 · 편집에서 뜬 그림 ed_ · 만든 영상(그 마지막 장면)."""
        a, app = str(arg or "").strip(), self.app
        n = re.split(r"[\\/]", a)[-1]
        if n != a:                                    # 폴더째 적었으면 정말 그 파일일 때만
            real = next((p for p in (app.hub.image_path(n), self.real_image(cid, "edit:" + n), app.cuts.file(n)) if p), "")
            if not real or os.path.realpath(a) != os.path.realpath(real):
                return "", f"그림 {n} 을 그림 폴더에서 찾지 못했습니다"
        if app.hub.image_path(n):
            return n, ""
        if self.real_image(cid, "edit:" + n):
            return "edit:" + n, ""
        if app.cuts.file(n):
            got, why = self.last_scene(n)
            return ("edit:" + got, "") if got else ("", why)
        if app.attachment_path(cid, n):
            return "attach:" + n, ""
        return "", f"그림 {n} 을 그림 폴더에서 찾지 못했습니다"

    def job_image(self, cid, arg, text, chips, upto) -> tuple:
        """여러 컷 일·편집 이름을 적은 부름의 첫 그림 → (기록용 이름, 알릴 말, 시작하지 않는 까닭). 못 찾으면 다른 그림을 대신 넣지 않는다."""
        a, job = str(arg or "").strip(), self.app.cuts.here(cid)
        if a.lower() in ("none", "없음") or a.lower() in ("", "last") and NO_IMAGE_RX.search(text):
            return "", "", ""
        if a and a.lower() != "last":
            n, why = self.named_image(cid, a)
            if n or job or re.match(r"(?:ed|cv)_", re.split(r"[\\/]", a)[-1]):
                pics = self.app.cuts.pictures(job) if job else []
                return n, "", "" if n else why + ". 다른 그림을 대신 넣지 않았습니다." + (" 쓸 수 있는 그림: " + ", ".join(pics[-8:]) if pics else "")
        elif job and not self.app.cuts.pictures(job):      # 그림을 안 그렸으면 카드에 적힌 그림만 — 앞 대화의 그림을 몰래 가져오지 않는다
            return next((f for f in self.app.cuts.spec(job).get("files") or [] if not f.startswith("video:") and self.real_image(cid, f)), ""), "", ""
        elif job and len(self.app.cuts.pictures(job)) > 1:
            return "", "", "그림이 여러 장이라 어느 것이 이 컷의 첫 그림인지 모릅니다. image 에 파일 이름을 적으세요: " + ", ".join(self.app.cuts.pictures(job)[-8:])
        elif job:                                     # 이 일에서 그린 단 한 장. 그 뒤에 따로 부탁하신 그림이 있어도 섞지 않는다
            return self.app.cuts.pictures(job)[0], "", ""
        return (*self.first_image(cid, arg, text, chips, upto), "")

    def real_image(self, cid, name):
        if not name:
            return ""
        if name.startswith("edit:"):                  # 편집 폴더에 뜬 장면(video_snapshot)
            p = os.path.join(self.app.cfg["media_edit"]["out_dir"], name[5:])
            return p if self.app.cuts.is_edit_image(name[5:]) and os.path.isfile(p) and not os.path.islink(p) else ""
        return (self.app.attachment_path(cid, name[7:]) if name.startswith("attach:") else self.app.hub.image_path(name)) or ""

    def size_of(self, path) -> list:
        try:
            with open(path, "rb") as f:
                b = f.read(256 * 1024)
            d = self.image_dims(b, self.sniff_image(b))
            return [int(d[0]), int(d[1])] if d else [0, 0]
        except (OSError, TypeError, ValueError, IndexError):
            return [0, 0]

    # ---------- 시작 ----------
    def running(self) -> bool:
        return bool(self.app.db.one("SELECT 1 FROM hand_actions WHERE fn=? AND status='running' LIMIT 1", (FN,)))

    @staticmethod
    def waiting(progress) -> bool:
        """아직 엔진 차례가 오지 않은 카드인가(진행 기록으로)."""
        try:
            return "기다리는 중" in str(json.loads(progress or "{}").get("message") or "기다리는 중")
        except ValueError:
            return True

    def models_card(self, cid, sets, outside) -> tuple:
        """모자란 모델 받기 카드. 같은 카드가 떠 있거나 받는 중이면 새로 띄우지 않는다. 돌려줌 (카드 번호 | None, 모델에게, 카드가 없을 때 「지금 만들기」 옆에 적을 까닭 한 줄)."""
        app = self.app
        want = ",".join(sets)
        for r in app.db.q("SELECT id, args, plan, status FROM hand_actions WHERE fn='comfy_setup' AND status IN ('pending','running') AND args LIKE '%download_video_models%'"):
            can = set(str(json.loads(r["args"] or "{}").get("sets") or "").split(","))
            if r["status"] == "pending":
                can |= {x for c in json.loads(r["plan"] or "{}").get("choices") or [] for x in str(c.get("sets") or "").split(",")}
            if set(sets) <= can:
                fact = "영상 모델 받기 카드가 이미 떠 있어요. 「받기」 를 누르시면 받고, 다 받은 뒤 다시 말씀해 주시면 만들게요." if r["status"] == "pending" else \
                    "영상 모델을 받는 중이에요. 다 받은 뒤 다시 말씀해 주시면 만들게요."
                return None, f"영상은 시작하지 않았습니다. {fact} (카드 {r['id']})", "영상 모델 받기 카드가 이미 떠 있어요. 모델을 다 받은 뒤 눌러 주세요." if r["status"] == "pending" else "영상 모델을 받는 중이에요. 다 받은 뒤 눌러 주세요."
        refuse, _why, info = app.hand_prepare(cid, "comfy_setup", {"action": "download_video_models", "sets": want})
        if refuse:
            return None, refuse, "영상 모델 받기 카드를 띄우지 못했어요. 다시 눌러 주세요."
        hid = app.hand_create(cid, info, outside)
        fact = "영상 모델이 아직 없어 받기 카드를 띄웠어요. 「받기」 를 누르시면 받고, 다 받은 뒤 다시 말씀해 주시면 만들게요."
        return hid, f"{fact} (카드 {hid} — 받을 용량과 남은 디스크가 카드에 있습니다. 아직 만든 것이 없습니다.)", ""

    def choose(self, row, sets) -> dict | None:
        """받기 카드에서 묶음을 고르셨다 → 카드의 인자·용량을 그 묶음으로 바꾼다. 카드에 적힌 묶음이 아니면 그대로."""
        app, plan = self.app, json.loads(row["plan"] or "{}")
        if sets == json.loads(row["args"] or "{}").get("sets") or sets not in [c.get("sets") for c in plan.get("choices") or []]:
            return None
        refuse, _why, info = app.hand_prepare(row["conv_id"], "comfy_setup", {"action": "download_video_models", "sets": sets})
        if not refuse:
            app.db.x("UPDATE hand_actions SET args=?, plan=?, summary=? WHERE id=? AND status='pending'",
                     (json.dumps(info["args"], ensure_ascii=False), json.dumps(info["plan"], ensure_ascii=False), info["summary"], row["id"]))
        return app.db.one("SELECT * FROM hand_actions WHERE id=?", (row["id"],))

    def start(self, cid, text, args, chips, device_id, outside, seen=None, upto=None, direct=False) -> dict:
        """영상 만들기를 시작한다. 돌려줌 {hands:[도는 카드], cards:[✅ 기다리는 카드], notices:[화면에 한 줄], msg: 모델에게, ok, why: 카드가 하나도 안 생겼을 때 「지금 만들기」 옆에 적을 까닭 한 줄}.
        seen: 이번 답에서 이미 시작한 것 → 카드 번호. 똑같은 것만 거른다(결정 40 E8 — 몇 편인지 앱이 짐작해 줄이지 않는다).
        upto: 지난 답에서 시작할 때 그 답의 번호(첫 그림을 그 답까지에서 고른다)."""
        app = self.app
        if not app.cuts.here(cid) and app.cuts.waiting(cid):      # 결정 24: 시작 카드가 떠 있는 대화에서는 어느 길로도 만들지 않는다
            return {"hands": [], "cards": [], "notices": [], "msg": app.cuts.gate(cid, FN), "ok": False, "why": "앞 영상의 시작 카드가 떠 있어요. 그 카드를 시작하시거나 취소하신 뒤 눌러 주세요."}
        seen = {} if seen is None else seen
        out = {"hands": [], "cards": [], "notices": [], "msg": "", "ok": False, "why": "영상을 시작하지 못했어요. 다시 눌러 주세요."}
        a = args if isinstance(args, dict) else {}
        prompt = re.sub(r"\s+", " ", str(a.get("prompt") or "")).strip()[:4000]
        job, stepped = app.cuts.here(cid), app.cuts.step_finish(cid)      # 17판: 여러 컷 일의 답인가 · 단계에 업스케일이 적혀 있나
        may = bool(FINISH_RX.search(text)) or stepped
        want_finish = (not job and bool(FINISH_SURE_RX.search(text))) or (a.get("finish") is True and may)
        if job and not app.cuts.spec(job).get("up"):      # 결정 41: 시작 카드에 「업스케일 안 함」 이라 적었으면 컷을 뽑으면서도 다듬지 않는다(따로 다듬는 부름은 다시 여쭌다)
            want_finish = False
        video = None
        if (job or stepped) and a.get("video"):       # 이미 나온 영상(컷·이어 붙인 것)을 크게 다듬는 단계
            n = str(a["video"]).strip()
            if n == "last" and job and app.cuts.final(job)[1]:      # 이은 뒤의 「last」 는 이은 영상
                n = app.cuts.final(job)[1]
            src = re.split(r"[\\/]", n)[-1]
            if n != "last" and src.startswith("ed_") and app.cuts.file(src):
                i = app.cuts.look(src)
                video = {"name": self.adopt(src), "w": i.get("width"), "h": i.get("height"), "dur": i.get("duration"), "fps": i.get("fps"), "src": src}
            else:
                video = self.last_video(cid, text) if n == "last" else next((v for v in self.found(src)), None) if self.path(src) else None
            if not video or not video["name"]:
                return dict(out, msg=f"다듬을 영상 {src} 을 찾지 못해 시작하지 않았습니다. 앱이 알려 준 파일 이름을 적으세요.")
            want_finish = True
        elif not job and finish_only(text, a.get("video"), bool(prompt)):
            n = str(a.get("video") or "last").strip()
            video = self.last_video(cid, text) if not self.path(n) else next((v for v in self.found(n)), {"name": n})
            if not video:
                out["msg"] = "마무리할 영상을 찾지 못했습니다(이 대화에서 만든 영상이 없음). 새로 만들지 본부장님께 여쭈세요."
                out["why"] = "이 대화에 마무리할 영상이 아직 없어요. 영상을 먼저 만드신 뒤 눌러 주세요."
                return out
            want_finish = True
        img, note, no = ("", "", "") if video else self.job_image(cid, a.get("image"), text, chips, upto)
        if no:                                        # 17판: 말한 그림을 못 쓰면 다른 그림으로 바꿔 넣지 않고 까닭을 말한다
            out["notices"], out["msg"], out["why"] = [] if job else [no], "영상을 시작하지 않았습니다. " + no, no
            return out
        notes = [note] if note else []
        real = self.real_image(cid, img)
        say_no = app.slots.on_draw("video", text, direct)      # 결정 46: 말로 고르신 영상 모델
        if say_no:
            out["notices"].append(say_no)
        ask = {"_plan": True, "_text": app.cuts.cut_text(cid, text) if job else app.slots.again(cid, text, "video"), "_image": bool(real), "_image_wh": self.size_of(real) if real else [0, 0], "_video": bool(video),
               "aspect_ratio": a.get("aspect_ratio"), "seconds": a.get("seconds"), "quality": a.get("quality"), "finish": want_finish, **app.slots.args("video", text), **({"_noask": True} if app.engines.outside() else {})}
        try:
            p = self.plan_call(ask)
        except Exception as e:  # noqa
            app.log("video_plan_error", err=type(e).__name__)
            out["msg"] = "영상 도구가 대답하지 않아 시작하지 못했습니다."
            out["why"] = "영상 도구가 대답하지 않았어요. 다시 눌러 주세요."
            return out
        notes += p.get("notes") or []
        if p.get("slot_was"):
            app.slots.fell("video", p)      # 칸 옆에 까닭을 남기고, 다른 모델로 이어서 뽑는다
        if p.get("slot_no"):      # 선택한 모델의 문제를 표시한다
            out["slot_no"], out["why"] = p["slot_no"], f"고르신 모델로 뽑을 수 없습니다. {p['slot_no'].get('why')}"
            out["msg"] = f"고르신 영상 모델로는 지금 뽑을 수 없어 시작하지 않았습니다. 까닭: {p['slot_no'].get('why')}. 다른 모델로 바꾸지도 않았습니다. 까닭과 단추는 앱이 화면에 이미 적는다. 같은 이야기를 또 하지 말고, 다른 부탁이 있었으면 그것만 답하고 끝낸다."
            app.slots.fell("video", p)
            return out
        if p.get("need_image"):
            out["msg"] = "빠른 시험용은 첫 그림이 있어야 합니다. 먼저 comfy_image 로 한 장 뽑은 뒤 comfy_video 를 다시 부르세요(그 그림이 첫 그림이 됩니다)."
            out["why"] = NEED_IMAGE
            return out
        more = ""
        lack, started, again = list(p.get("missing") or []), [], []
        jobs = [j for j in p.get("jobs") or [] if (not lack if j["mode"] == "finish" else ("best" if j["mode"] == "best" else "fast") not in lack)]
        if jobs:
            j = jobs[0]
            if j["mode"] == "finish":
                run = {"video": video["name"], "meta": {k: video.get(k) for k in ("w", "h", "dur", "fps")}, **({"src": video["src"]} if video.get("src") else {})}
                head, rows = "영상 마무리", [["무엇을", "2배로 크게 다듬고 장면 사이를 채웁니다"], ["어느 영상", "이어 붙인 영상" if video.get("src") else "앞에 만든 영상"]]
                key = ("finish", video["name"])
            else:
                pair = len(jobs) > 1                          # 「나란히」: 카드 하나에서 빠른 시험용 → 화질용 차례로
                sec = f"{round(float(j['seconds']), 1):g}초"
                run = {"mode": j["mode"], "ratio": j["ratio"], "seconds": j["seconds"], "prompt": (prompt or text[:1000]) if real else shot.for_video(prompt or text[:1000], ask["_text"], shot.people_in(ci.is_person, prompt, ask["_text"]), "" if job else app.whole.kept(cid)[0]), "image": img, "seed": secrets.randbelow(2 ** 31), "finish": bool(p.get("finish")),
                       "loras": a.get("loras") if isinstance(a.get("loras"), list) else [], "lora_force": bool(a.get("lora_force"))}
                run.update({k[1:]: ask[k] for k in ("_pick", "_only", "_prev", "_drop") if ask.get(k)})      # 결정 46: 고르신 영상 모델(pick · prev · drop)
                if img in self.scenes:
                    run["scene_of"] = self.scenes[img]
                if pair:
                    run["modes"] = [x["mode"] for x in jobs]
                head = f"{sec} 영상 두 편 나란히" if pair else f"{sec} 영상 · {j['label']}"
                size = lambda x: f"{x['size'][0]}×{x['size'][1]}"  # noqa: E731
                rows = [["차례", " → ".join(x["label"] for x in jobs)], ["크기", f"{j['ratio']} · 둘 다 {sec}"]] if pair else [["크기", f"{j['ratio']} {size(j)} · {sec}"]]
                if run["loras"]:
                    rows.append(["LoRA", ", ".join(str((x or {}).get("name") if isinstance(x, dict) else x) for x in run["loras"])])
                rows.append(["첫 그림", "넣으신 사진" if img.startswith("attach:") else "앞 영상의 장면" if img.startswith("edit:") else "앞에서 그린 그림" if job and img in app.cuts.pictures(job) else "바로 앞 그림" if img and (not a.get("image") or a.get("image") == "last" or note) else "고르신 그림" if img else "없음(글만으로)"])
                was = video_speed.known(app, j["ratio"], j["seconds"])      # 13판 ⑳ 이 PC 에서 잰 적이 있을 때만
                if was:
                    rows.append(["전에 잰 시간", was])
                if run["finish"]:
                    rows.append(["마무리", "2배로 크게 다듬고 장면 사이 채우기까지"])
                if job:
                    at = app.cuts.place(cid)
                    head = f"컷 {at} · {sec}"
                    rows.insert(0, ["컷", at.replace("/", "번째 / 모두 ") + "개"])
                key = (tuple(x["mode"] for x in jobs), j["ratio"], float(j["seconds"]), run["prompt"].lower(), img, run["finish"], json.dumps(run["loras"], sort_keys=True), run.get("pick"))
            full = app.cuts.refuse(cid, run) if job and key not in seen else ""
            if full:
                out["msg"] = full
                return out
            if key in seen:
                again.append(seen[key])
            else:
                info = {"fn": FN, "args": run, "danger": 0, "summary": head, "plan": {"short_summary": head, "rows": rows, "pair": len(jobs) > 1, "steps": {x["label"]: x.get("steps") for x in jobs},
                                                                                    "raw_rows": [["모델", " / ".join(dict.fromkeys(x["model"] for x in jobs if x.get("model")))]] if j.get("model") else []}}
                more = app.cuts.beyond(cid, run) if job else ""      # 결정 24: 시작 카드에 없던 컷·그림·업스케일은 다시 ✅
                if more:
                    info["plan"]["rows"] = [["다시 여쭙는 까닭", more]] + info["plan"]["rows"]
                away = app.engines.outside()                  # 결정 13: 엔진이 이 PC 밖이면 스스로 시작하지 않고 ✅ 를 기다린다
                if away:
                    info["plan"]["rows"] = [["보낼 곳", away]] + ([["설명 글", app.redact_text(run["prompt"])]] if run.get("prompt") else []) \
                        + ([["하신 말씀", app.redact_text(app.web.said_line(text))]] if text.strip() and text.strip() != run.get("prompt") else []) + rows
                hid = app.hand_create(cid, info, False)
                seen[key] = hid
                app.cuts.attach(cid, hid)
                st = "ask" if away or more else app.hand_start(app.db.one("SELECT * FROM hand_actions WHERE id=?", (hid,)), device_id)
                app.cuts.still(cid, hid)
                (out["hands"] if st == "started" else out["cards"]).append(hid)
                started.append(f"카드 {hid} — {head}" + (f"({j['ratio']})" if j["mode"] != "finish" else "") + ("" if st in ("started", "ask") else " · 엔진 설치가 끝난 뒤 카드의 실행을 누르셔야 시작"))
        msg = []
        if started and app.engines.outside():
            msg.append("그림 엔진이 이 PC 밖에 있어 확인 카드를 띄웠습니다: " + " / ".join(started) + ". ✅ 전에는 아무것도 보내지도 만들지도 않습니다. 시작했다고 말하지 말고, 카드를 봐 주시면 된다고 한 줄로만 말씀드리세요.")
        elif started and job and more:
            msg.append(f"{more}. 그래서 확인 카드를 띄웠습니다: " + " / ".join(started) + ". ✅ 전에는 만들지 않습니다. 시작했다고 말하지 말고 답을 한 줄로 끝내세요.")
        elif started:
            msg.append("영상 만들기를 시작했습니다: " + " / ".join(started) + ". 오래 걸리며 진행과 남은 시간은 카드에 보이고, 다 되면 영상이 이 대화에 붙습니다. 아직 나온 것이 아니니 「만들었다」 고 말하지 말고 시작했다고만 짧게 말씀드리세요.")
        if job and started and not more and not app.engines.outside():
            msg = ["컷을 뽑기 시작했습니다: " + " / ".join(started) + ". 엔진은 하나씩 차례로 뽑습니다. 첫 그림이 정해진 다른 컷이 남았으면 지금 이어서 comfy_video 를 부르고, 앞 컷의 끝에서 이어 갈 컷은 앞 컷이 나온 뒤에 부르세요. "
                   "컷이 나오면 앱이 파일 이름과 함께 알려 드립니다. 다 부르셨으면 시작했다고만 한 줄로 말하고 답을 끝내세요."]
        if again:
            msg.append(f"똑같은 영상을 카드 {again[0]} 에서 이미 시작했으므로 한 번 더 시작하지 않았습니다. 더 부르지 말고 시작했다고만 짧게 말씀드리세요.")
        if lack:
            hid, line, why = self.models_card(cid, lack, outside)
            if hid:
                out["cards"].append(hid)
                app.cuts.attach(cid, hid)
            msg.append(line)
            if not started and not again:
                out["why"] = why
            elif "finish" in lack:
                notes.append("마무리에 쓰는 모델이 아직 없어 이번에는 마무리 없이 뽑습니다." + (" 받기 카드를 띄웠습니다." if hid else ""))
            else:
                notes.append(f"{SETS[lack[0]][0]} 모델이 아직 없어 이번에는 {j['label']}만 뽑습니다." + (" 받기 카드를 띄웠습니다." if hid else ""))
        out.update(ok=bool(started or again), msg="\n".join(msg + notes), notices=[] if again and not started else notes)
        return out

    def found(self, name) -> list:
        out = []
        for r in self.app.db.q("SELECT result_json FROM hand_actions WHERE fn=? AND result_json LIKE ? ORDER BY id DESC LIMIT 3", (FN, f"%{name}%")):
            out += [v for v in json.loads(r["result_json"] or "{}").get("videos") or [] if v.get("name") == name]
        return out

    # ---------- 도구 부르기 ----------
    def plan_call(self, args) -> dict:
        hub = self.app.hub
        r = hub.builtin_client(FN).call(FN, args, 40.0)
        if r.get("isError"):
            raise RuntimeError("plan")
        return r.get("structuredContent") or {}

    def busy(self) -> bool:
        """엔진에 넣어 둔 영상이 있는가 — 있으면 대답이 늦어도 엔진을 껐다 켜지 않는다."""
        return bool(self.jobs)

    def resume(self):
        """앱이 다시 켜졌다 → 돌던 영상 카드를 이어 지켜본다(엔진은 따로 도는 프로그램이라 계속 뽑고 있다)."""
        for r in self.app.db.q("SELECT id FROM hand_actions WHERE fn=? AND status='running' ORDER BY id", (FN,)):
            stop = threading.Event()
            self.back.add(r["id"])
            self.app.hands_running[r["id"]] = stop
            threading.Thread(target=self.app._hand_run, args=(r["id"], stop), name=f"hand-{r['id']}", daemon=True).start()

    def engine_open(self, stop, wait=6.0) -> bool:
        """엔진의 문이 열려 있는가(대답이 늦어도 문은 열려 있다). 꺼져 있으면 False."""
        u = urllib.parse.urlsplit(self.app.engines.comfy_url())
        end = time.time() + wait
        while not stop.is_set():
            try:
                socket.create_connection((u.hostname or "127.0.0.1", u.port or 8188), 3).close()
                return True
            except OSError:
                if time.time() > end:
                    return False
                time.sleep(0.5)
        return False

    def run(self, row, args, stop, progress) -> dict:
        """카드 하나를 끝까지. 「나란히」 면 빠른 시험용이 끝난 뒤 화질용(먼저 나온 것은 바로 카드에 보인다).
        엔진 작업 번호와 먼저 나온 영상을 result_json 에 적어 두어, 앱이 다시 켜져도 그 자리에서 잇는다."""
        hid, t0 = row["id"], time.time()
        back = hid in self.back
        self.back.discard(hid)
        video_speed.begin(self.app, row, back)
        try:
            kept = json.loads(row["result_json"] or "{}") if back else {}
        except ValueError:
            kept = {}
        parts = args.get("modes") or [args.get("mode")]
        got = kept.get("parts") or []
        job = kept.get("job") if isinstance(kept.get("job"), dict) else None
        t_from = row["decided_at"] if back and row["decided_at"] else t0
        fresh = back and not job and not got and not kept.get("sent") and self.app.cuts.is_job(row["task_id"])      # 차례를 기다리다 앱이 꺼진 컷 — 엔진에 넣은 적이 없으니 처음부터
        if back and not job and not got and not fresh:
            return video_speed.after(self.app, row, args, self.close(args, [self.lost()], t_from, stop), back)

        def save(job_):
            self.app.db.x("UPDATE hand_actions SET result_json=? WHERE id=?",
                          (json.dumps({"job": job_, "parts": got, "videos": [v for g in got for v in g["sc"].get("videos") or [] if g["ok"]][:4]}, ensure_ascii=False), hid))
        try:
            for i in range(len(got), len(parts)):
                name = SETS.get("best" if parts[i] == "best" else "fast", ("",))[0] if len(parts) > 1 else ""

                def say(pr, name=name):
                    if pr.get("job"):
                        try:
                            save(json.loads(pr["job"]))
                            self.jobs.add(hid)
                        except (ValueError, TypeError):
                            pass
                        return
                    msg_ = str(pr.get("message") or "")
                    if self.app.cuts.is_job(row["task_id"]):      # 17판: 엔진의 「12/30단계」 는 일의 단계와 섞이지 않게 몇 % 로
                        msg_ = re.sub(r"뽑는 중 (\d+)/(\d+)단계(?: · )?", lambda m: f"{int(m.group(1)) * 100 // int(m.group(2))}% · 이 컷 ", msg_)
                        msg_ = re.sub(r" · 이 컷 $", "", msg_)
                    progress(dict(pr, message=(name + " · " if name else "") + msg_))
                no = "" if job else self.app.cuts.my_turn(row, stop, progress)
                if no:
                    got.append({"ok": False, "text": no, "summary": "뽑지 않음", "plain": None, "sc": {}, "err": "late", "stopped": False})
                    break
                if not job:
                    self.app.db.x("UPDATE hand_actions SET result_json=? WHERE id=?", (json.dumps({"sent": 1, "parts": got, "videos": [v for g in got for v in g["sc"].get("videos") or [] if g["ok"]][:4]}, ensure_ascii=False), hid))
                r = self.one(row, dict(args, mode=parts[i]), job, stop, say)
                self.jobs.discard(hid)
                job = None
                got.append({k: r[k] for k in ("ok", "text", "summary", "plain", "sc", "err", "stopped")})
                if stop.is_set():
                    break
                save(None)
        finally:
            self.jobs.discard(hid)
        return video_speed.after(self.app, row, args, self.close(args, got, t_from, stop), back)

    @staticmethod
    def lost() -> dict:
        t = "영상을 이어 찾지 못했습니다. 다시 만들어 드릴까요?"
        return {"ok": False, "text": t, "summary": "이어 찾지 못함", "plain": None, "sc": {}, "err": "lost", "stopped": False}

    @staticmethod
    def close(args, got, t_from, stop) -> dict:
        """조각들(보통 하나, 나란히면 둘) → 카드 결과 하나."""
        good = [g for g in got if g["ok"]]
        secs = round(max(0.0, time.time() - t_from), 1)
        if len(got) == 1 and not args.get("modes"):
            return dict(got[0], seconds=secs)
        vids = [g["sc"]["videos"][0] for g in good if g["sc"].get("videos")]
        both, bad = len(good) > 1, [g for g in got if not g["ok"] and not g["stopped"]]
        names = [SETS["best" if m == "best" else "fast"][0] for m in args.get("modes") or []]
        notes = [f"{names[i]}은 나오지 않았습니다. " + g["text"].split("\n")[0] for i, g in enumerate(got) if g in bad]
        notes += ["중단하셔서 화질용은 뽑지 않았습니다."] if good and not both and not bad and stop.is_set() else []
        head = (good[0]["sc"].get("summary") or "").split(" 영상")[0] + " 영상 두 편 나란히" if both else good[0]["plain"] if good else ""
        for g in good:
            notes += [n for n in g["sc"].get("notes") or [] if n not in notes]
        if not good:
            last = next((g for g in got if not g["stopped"]), got[-1] if got else VideoMaker.lost())
            return dict(last, seconds=secs, text="\n".join(notes) if len(notes) > 1 else last["text"])
        text = head + "\n" + "영상 폴더에 저장했습니다(파일 " + ", ".join(v["name"] for v in vids) + "). 화면에 바로 볼 수 있게 붙어 있습니다." + "".join("\n" + n for n in notes)
        return {"ok": True, "text": text, "summary": head, "plain": head, "sc": dict(good[0]["sc"], videos=vids, notes=notes, raw="\n".join(g["sc"].get("raw") or "" for g in bad)), "err": None, "stopped": False, "seconds": secs}

    def one(self, row, args, job, stop, progress) -> dict:
        """영상 한 편. 영상마다 도구 프로세스를 따로 띄워 둘을 부탁하셔도 서로 막지 않는다(차례는 ComfyUI 줄이 정한다). job = 이어 볼 엔진 작업."""
        app = self.app
        res = {"ok": False, "text": "", "summary": "", "plain": None, "sc": {}, "err": None, "stopped": False}
        call = {k: args.get(k) for k in ("mode", "ratio", "seconds", "prompt", "loras", "lora_force", "finish", "seed", "video") if args.get(k) is not None}
        if args.get("image"):
            call["_image"] = self.real_image(row["conv_id"], args["image"]) or "?"
        if args.get("video"):
            call["_meta"] = args.get("meta") or {}
        call.update({"_" + k: args[k] for k in ("pick", "prev", "drop", "only") if args.get(k)})
        if job:
            call["_job"] = job
            self.jobs.add(row["id"])
            progress({"progress": 0, "total": None, "message": "뽑던 영상을 찾아 이어 보는 중"})
            if not self.engine_open(stop) and not stop.is_set():
                return self.lost()
        else:
            def waiting(sec):
                progress({"progress": 0, "total": None, "message": app.engines.wait_text(sec)})
                return stop.is_set()
            eng = app.engines.ensure_comfy(need_gguf=False, attempts=1, on_wait=waiting)
            if not eng["ok"] and not stop.is_set():
                return dict(res, text=app.engines.failure_reason(eng), summary=app.engines.failure_reason(eng), err="engine", sc={"raw": "\n".join(eng["tried"][-2:])})
        key = f"builtin:{FN}:{row['id']}"
        try:
            if stop.is_set() and not job:
                raise InterruptedError()
            cmd, a = app.hub.builtin_command(FN)
            r = app.hub.client(key, cmd, a).call(FN, call, 7 * 86400.0, stop, progress=progress, cancel_grace=20)
            sc = r.get("structuredContent") if isinstance(r.get("structuredContent"), dict) else {}
            app.slots.fell("video", sc)
            text = "\n".join(str(x.get("text") or "") for x in (r.get("content") or []) if isinstance(x, dict)).strip()
            res.update(ok=not r.get("isError"), text=text or "(빈 결과)", sc=sc, summary=str(sc.get("summary") or "")[:60], plain=sc.get("plain"), err="tool_error" if r.get("isError") else None)
        except Exception as e:  # noqa
            res.update(err=type(e).__name__, text="영상 도구가 끝까지 대답하지 않았습니다. 다시 말씀해 주시면 처음부터 만듭니다.", summary="영상 도구가 멈춤")
        finally:
            with app.hub.clock:
                c = app.hub.clients.pop(key, None)
            if c:
                c.kill()
        if self.closing:                   # 앱이 꺼지는 중 — 카드를 그대로 두고 프로세스와 함께 끝난다
            threading.Event().wait()
        if stop.is_set() and not res["ok"]:
            res.update(stopped=True, summary="중단함", text="멈췄습니다. 이 컷은 다 나오기 전이라 저장하지 않았습니다. 먼저 나온 컷은 그대로 있습니다."
                       if app.cuts.is_job(row["task_id"]) else "중단했습니다. 저장된 영상은 없습니다. 다시 말씀하시면 처음부터 만듭니다.")
        return res
