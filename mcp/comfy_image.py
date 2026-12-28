#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 서버 comfy_image — 메인 PC ComfyUI 로 그림 1장(만들기만, 지우기·고치기 없음).

사용: python comfy_image.py --comfy-url http://127.0.0.1:8188 --workflow <API 형식 워크플로 JSON>
                          --out-dir "C:\\VTM\\chaseonu\\그림" [--placeholder {{PROMPT}}] [--timeout 25]

- 이 도구만 설정된 ComfyUI 주소(기본 127.0.0.1:8188) 하나와 이야기한다. 모델이 주소를 고를 수 없다.
- /prompt → /history/<id> → /view 순서. 워크플로의 글 칸 안 자리 표시자({{PROMPT}})를 그림 설명으로 바꾸고,
  값이 통째로 {{SEED}} 인 칸은 무작위 숫자로 바꾼다.
- ComfyUI 가 준 파일 이름·하위 폴더에 ..·절대 경로·구분자·드라이브 표기가 있으면 거부.
- 저장은 그림 폴더 안, 서버가 정한 이름(cs_날짜_시각_무작위.확장자)으로만. 이미 있는 파일은 덮어쓰지 않는다.
- 7판 그림 실사 기본값:
  · 사람이 나오는 그림이면 ComfyUI 실제 모델 목록(GET /models/<폴더>, 안 되면 --comfy-dir\\models\\<폴더> 파일 목록)에서
    Flux 2 Dev 계열 파일(이름에 flux 2 dev)을 찾는다. 있으면 Flux 2 Dev 흐름 틀(comfy_workflow.flux2_dev*.json)에 실제 파일
    이름을 넣어 그린다(짐작한 이름 안 씀). 없으면 지금 흐름(실사 워크플로·기본 워크플로) 그대로.
  · 11판: 화면 비율 6종·LoRA 여러 개·글 칸·시드는 흐름 파일이 무엇이든 image_flow.py 가 맞춘다. LoRA 가 어느 모델용인지는 lora_info.py.
  · 사람 그림 프롬프트에는 「VTM 연기·실사감 공법 2절」 피부 6항목을 영어로 붙이고 8K·perfect skin·flawless 류를 지운다.
    전신·먼 샷이면 모공 같은 세부 문구는 뺀다. 사람이 없는 그림(풍경·제품)에는 붙이지 않는다.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import secrets
import sys
import time
import urllib.parse
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mcp_base as base  # noqa: E402

MAX_IMAGE_BYTES = 30 * 1024 * 1024
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------- 7판 사람 그림 프롬프트(피부 6항목 공법) ----------
# 7판 r2: 사람 그림인지는 **모델이 채우는 칸 subject**(person·product·landscape·other)로
#  정한다. 칸이 비었을 때(서버가 그림을 부르는 길 등)만 보수적으로 — 다른 뜻이 없는 분명한 사람 낱말이 낱말 단위로 있을 때만 person.
#  「모델」「기사」「player」「family」「knight」「runner」처럼 다른 뜻이 흔한 말은 사람으로 보지 않는다(칸으로 정함).
SUBJECTS = ("person", "product", "landscape", "other")
PERSON_EN = re.compile(
    r"(?i)\b(woman|women|man|men|girl|girls|boy|boys|person|people|portrait|portraits|lady|ladies|child|children|kid|kids|"
    r"baby|bride|groom|selfie|headshot|mother|father|daughter|son|wife|husband|girlfriend|boyfriend|soldier|soldiers|"
    r"student|students|teacher|actor|actress|singer|dancer|grandmother|grandfather|couple|teenager|female|male|she|her|he|his)\b")
_KO_JOSA = r"(?:이|가|은|는|을|를|와|과|의|도|랑|이랑|에게|한테|께서|들|들이|들은|들의|들과|처럼|만)?"
# 붙은 말까지 사람인 뿌리(여자친구·남자아이·여성복은 아래 _KO_NOT) / 낱말 그대로(+조사)만 사람인 말
_KO_ROOT = re.compile(r"^(여자|남자|여성|남성|소녀|소년)")
_KO_WORD = re.compile(r"^(?:사람|사람들|인물|여인|아기|아이|아이들|아이돌|배우|가수|신부|신랑|할머니|할아버지|엄마|아빠|어머니|아버지|"
                      r"딸|아들|군인|학생|학생들|셀카|얼굴|초상)" + _KO_JOSA + r"$")
_KO_NOT = re.compile(r"^(배우(는|고|며|면|러)|여성복|남성복|여성용|남성용|여자화장실|남자화장실)")


def is_person(prompt: str, subject: str | None = None) -> bool:
    s = str(subject or "").strip().lower()
    if s in SUBJECTS:
        return s == "person"
    t = prompt or ""
    if PERSON_EN.search(t):
        return True
    for w in re.split(r"[\s,.;:!?()\[\]「」『』\"'·/]+", t):
        if w and not _KO_NOT.match(w) and (_KO_ROOT.match(w) or _KO_WORD.match(w)):
            return True
    return False


FAR_RX = re.compile(r"(?i)\b(full[- ]?body|full[- ]?length|full shot|wide shot|long shot|extreme long shot|establishing shot|"
                    r"from (a|the) distance|from afar|far away|distant)\b|전신|멀리서|먼 샷|원경")
# 「제일 먼저 지우는 말」 — 완벽하다고 쓰는 순간 마네킹이 된다
STRIP_RX = re.compile(r"(?i)(,\s*)?\b(?:8k(?:\s*(?:uhd|resolution|ultra[- ]?hd))?|uhd|ultra[- ]high[- ]?(?:res(?:olution)?|definition)|"
                      r"perfect(?:ly)?\s+(?:smooth\s+)?skin|flawless(?:\s+skin)?|cinematic\s+skin|porcelain\s+skin|"
                      r"airbrushed(?:\s+skin)?|4k(?:\s*uhd)?|smooth\s+skin|hyper[- ]?realistic|ultra[- ]?realistic)\b|(,\s*)?(?:8K\s*)?초고화질|(,\s*)?영화\s*같은\s*피부|(,\s*)?완벽한\s*피부")
SKIN_STATE = (
    (re.compile(r"(?i)work ?out|exercis|gym|sweat|running|운동|땀"), "skin just after a workout"),
    (re.compile(r"(?i)dust|dirt|scratch|scrape|wound|battle|먼지|상처|흙"), "skin with a little dust and small scrapes"),
)
# :07: 부위별 피부 글은 얼굴 클로즈업을 말씀하셨을 때만. 그 밖에는 짧은 판 — 얼굴 이야기가 길면 그림이 얼굴로 당겨진다.
#  홍조·광택처럼 얼굴에만 걸리는 말도 짧은 판에서는 뺀다(얼굴만 색이 달라지지 않게)
SKIN_CLOSE = ("{state} as the only skin condition, in one even tone from the face to the ears and neck. "
              "Texture by area: fine pores on the forehead, slightly more visible pores on the wings of the nose, "
              "thin fine lines instead of pores under the eyes, lips with vertical lines, a little moist in the center "
              "and slightly dry at the edges. "
              "Restrained imperfections: a light flush and faint blemishes left on purpose. "
              "Shine only in a few places — the bridge of the nose, the tops of the cheekbones, the center of the lower lip — "
              "a trace the light leaves on the curve of the bones, not applied oil. "
              "The skin changes with the light and the expression. "
              "Keep the same skin consistent if the scene continues.")
SKIN_SHORT = ("{state} as the only skin condition, in one even tone on the face, ears, neck and hands. "
              "Keep the same skin consistent if the scene continues.")
import shot  # noqa: E402
from shot import SHOTS, SHOT_PLAIN, _CLOSE_WORDS, ratio_of, shot_of  # noqa: E402,F401  구도


def build_prompt(prompt: str, subject: str | None = None, face: str = "", say: str = "", nth: int = 0, keep: str = "", more: bool = False) -> tuple:
    """(최종 프롬프트, 사람 그림인지, 먼 샷인지). 사람이 아니면 원문 그대로. subject 가 있으면 그 값이 먼저. say = 사용자 말씀(구도를 여기서 먼저 본다).
    차례: 구도 → 그림 설명 → 얼굴 뽑기 문장 → 피부. 구도가 맨 앞이라야 얼굴 글에 끌려가지 않는다.
    keep = 앞에서 말씀하신 구도(이번 말씀에 새 구도가 없을 때만 이어 간다) · more = 전신이 덜 들어와 한 번 더 그리는 그림."""
    if not is_person(prompt, subject):
        return prompt, False, False
    far = bool(FAR_RX.search(prompt) or FAR_RX.search(say or ""))
    far = far or any(k in ("full", "wide") for k, _x in shot.kept(say or "", keep))
    line, close, drop = shot_of(prompt, say or "", nth, keep)
    if more and line:
        line += ". " + shot.MORE_FULL
    clean = shot.tidy(prompt, say or "", nth, keep)
    clean = STRIP_RX.sub("", _CLOSE_WORDS.sub(" ", clean) if drop else clean)
    clean = re.sub(r"\s*,\s*(,\s*)+", ", ", clean)
    clean = re.sub(r"\s{2,}", " ", clean).strip(" ,.") or "a person"
    state = next((txt for rx, txt in SKIN_STATE if rx.search(prompt)), "natural matte skin")
    skin = (SKIN_CLOSE if close else SKIN_SHORT).format(state=state[0].upper() + state[1:])
    return ((line + ". " if line else "") + clean + ". " + (face + " " if face else "") + skin).strip(), True, far


def nth_of(args) -> int:
    """이번 말씀에서 이미 나온 그림 수(앱만 넣는 칸) — 장마다 구도가 다른 말씀에서 이 그림이 몇 번째인지."""
    n = args.get("_nth")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0


def keep_of(args) -> str:
    """앞에서 말씀하신 구도 이름(앱만 넣는 칸)."""
    k = args.get("_keep")
    return k if isinstance(k, str) and k in shot.FRAMES else ""


def shape_for(args, prompt, person, count=1) -> str:
    """그릴 가로세로. 말씀이 전신이면 두뇌가 적은 3:4 · 1:1 보다 9:16 이 먼저, 사용자이 비율을 말씀하셨으면(또는 여러 컷 카드에 적힌 모양이면) 그것이 더 먼저."""
    a, say = image_flow.norm_ratio(args.get("aspect_ratio")), str(args.get("_say") or "")
    fit = ratio_of(say, prompt, nth_of(args), count, keep_of(args)) if person else ""
    if fit == "9:16" and not args.get("_final") and not (args.get("_keep_ratio") and a):
        return image_flow.told(say, a) or image_flow.norm_ratio(args.get("_ratio")) or fit
    return a or fit or ("3:4" if person else "1:1")


ratio_for = shape_for      # 55a판에서 쓰던 이름


def face_line(f, raw, prompt, say, nth=0, keep="") -> str:
    """얼굴 뽑기 문장 — 얼굴 클로즈업이 아니면 짧게."""
    if not f:
        return ""
    line, close, _d = shot_of(prompt, say or "", nth, keep)
    if line.startswith("Two-shot"):      # 두 사람인데 한 사람 얼굴만 자세히 적으면 그 사람으로 쏠린다
        return ""
    male = face_lottery.is_male(raw)
    if line.startswith("Seen from behind"):      # 뒷모습 — 눈코를 적으면 얼굴이 돌아 나온다. 머리 모양만
        return f"A Korean {'man' if male else 'woman'}" + (f" with {f['hair']}" if f.get("hair") else "") + ", the face not visible. "
    return face_lottery.sentence(f, male, short=not close)


from flux2_pick import FLUX2_RX, TE_RX, VAE_RX, pick_unet, pick_text_encoder, pick_vae, pick_gguf, pick_lora  # noqa: E402
import face_lottery  # noqa: E402  8판 얼굴 뽑기 표
import model_try  # noqa: E402
import image_flow  # noqa: E402  11판 비율·LoRA·글 칸·시드
import child_mark  # noqa: E402  결정 35
import lora_info  # noqa: E402  11판 LoRA 기반 모델
import whole_body  # noqa: E402  56판 전신이 다 들어왔나 재기
import model_slot  # noqa: E402  결정 46 그림 모델 칸


def safe_comfy_name(s, allow_empty=False) -> bool:
    if not isinstance(s, str):
        return False
    if s == "":
        return allow_empty
    if len(s) > 200 or "\x00" in s:
        return False
    if "/" in s or "\\" in s or ":" in s or ".." in s:
        return False
    if s.startswith(("~",)) or os.path.isabs(s):
        return False
    return True


def sniff_ext(data: bytes):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def fill(obj, prompt: str, placeholder: str, seed=None):
    if isinstance(obj, dict):
        return {k: fill(v, prompt, placeholder, seed) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, prompt, placeholder, seed) for v in obj]
    if isinstance(obj, str):
        if obj == "{{SEED}}":
            return seed if seed is not None else secrets.randbelow(2 ** 31)
        return obj.replace(placeholder, prompt)
    return obj


def _next_id(wf, add=0):
    ids = [int(k) for k in wf if str(k).isdigit()]
    return str((max(ids) if ids else 0) + 1 + add)


MAX_LORAS = 3
CKPT_FAMS = ("SDXL 계열", "SD 1.5", "SD 2")      # 한 파일 본체 + 기본 흐름만으로 그릴 수 있는 계열


def josa(word: str) -> str:
    """이름 뒤 「은/는」 — 한글로 끝나지 않으면 「은(는)」 대신 「는」."""
    c = str(word)[-1:]
    return "은" if "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else "는"


def lora_wants(v) -> list:
    """모델이 준 loras 칸 → [(이름, 세기)]. 글 하나·글 목록·{name, strength} 목록 모두 받는다."""
    out = []
    for it in ([v] if isinstance(v, (str, dict)) else v if isinstance(v, list) else []):
        it = it if isinstance(it, dict) else {"name": it}
        name = str(it.get("name") or it.get("lora_name") or "").strip()[:200]
        if not name or name.lower() in [n.lower() for n, _s in out]:
            continue
        try:
            st = float(it.get("strength") if it.get("strength") is not None else 0.8)
            st = max(-100.0, min(100.0, st)) if st == st else 0.8          # LoraLoaderModelOnly 가 받는 범위
        except (TypeError, ValueError):
            st = 0.8
        out.append((name, st))
    return out


DETAILER_BASE = {"guide_size": 512, "guide_size_for": True, "max_size": 1024, "steps": 20, "cfg": 1.0, "sampler_name": "euler",
                 "scheduler": "simple", "feather": 5, "noise_mask": True, "force_inpaint": True, "bbox_threshold": 0.5,
                 "bbox_dilation": 10, "bbox_crop_factor": 3.0, "sam_detection_hint": "center-1", "sam_dilation": 0,
                 "sam_threshold": 0.93, "sam_bbox_expansion": 0, "sam_mask_hint_threshold": 0.7,
                 "sam_mask_hint_use_negative": "False", "drop_size": 10, "wildcard": "", "cycle": 1, "inpaint_model": False,
                 "noise_mask_feather": 20, "tiled_encode": False, "tiled_decode": False}


# 얼굴 다듬기: 이미 512 보다 크게 나온 얼굴은 건드리지 않고(force_inpaint 끔), 손대는 자리의 가장자리를 넓게 풀어 귀·목과 색이 이어지게
FACE_SOFT = {"force_inpaint": False, "feather": 24, "noise_mask_feather": 48, "bbox_dilation": 24}


def add_detailers(wf, face_det, hand_det, seed):
    """8판: 그린 뒤 얼굴만 찾아 한 번 더 다듬기(원 얼굴 유지 — 낮은 강도 0.35) + 손 찾아 다시 그리기(0.45).
    Impact Pack FaceDetailer + Subpack UltralyticsDetectorProvider. 돌려줌 끼운 단계 이름 목록."""
    dec = [k for k, n in wf.items() if isinstance(n, dict) and n.get("class_type") == "VAEDecode"]
    sav = [k for k, n in wf.items() if isinstance(n, dict) and n.get("class_type") == "SaveImage"]
    guider = [n for n in wf.values() if isinstance(n, dict) and n.get("class_type") == "BasicGuider"]
    clip = [k for k, n in wf.items() if isinstance(n, dict) and n.get("class_type") == "CLIPLoader"]
    vae = [k for k, n in wf.items() if isinstance(n, dict) and n.get("class_type") == "VAELoader"]
    if len(dec) != 1 or len(sav) != 1 or len(guider) != 1 or not clip or not vae:
        return []
    dec, sav = dec[0], sav[0]
    model = guider[0]["inputs"]["model"]
    pos = guider[0]["inputs"]["conditioning"]
    done, img = [], [dec, 0]
    neg = _next_id(wf)
    wf[neg] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": pos}}
    for label, det, den in (("face", face_det, 0.35), ("hand", hand_det, 0.45)):
        if not det:
            continue
        pid = _next_id(wf)
        wf[pid] = {"class_type": "UltralyticsDetectorProvider", "inputs": {"model_name": det}}
        fid = _next_id(wf)
        wf[fid] = {"class_type": "FaceDetailer", "inputs": dict(DETAILER_BASE, **(FACE_SOFT if label == "face" else {}), image=img, model=model, clip=[clip[0], 0],
                                                               vae=[vae[0], 0], positive=pos, negative=[neg, 0],
                                                               bbox_detector=[pid, 0], seed=int(seed), denoise=den)}
        img = [fid, 0]
        done.append(label)
    wf[sav]["inputs"]["images"] = img
    return done


class Comfy:
    def __init__(self, url: str, timeout: float):
        u = urllib.parse.urlsplit(url)
        self.https = u.scheme == "https"
        self.host = u.hostname or "127.0.0.1"
        self.port = u.port or (443 if self.https else 80)
        self.base = (u.path or "").rstrip("/")
        self.timeout = timeout

    def req(self, method, path, body=None):
        C = http.client.HTTPSConnection if self.https else http.client.HTTPConnection
        c = C(self.host, self.port, timeout=self.timeout)
        try:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            c.request(method, self.base + path, data, {"Content-Type": "application/json"} if data else {})
            r = c.getresponse()
            raw = r.read(MAX_IMAGE_BYTES + 1)
            return r.status, raw
        finally:
            c.close()


class Shelf:
    """ComfyUI 가 보는 모델 목록과 LoRA 알아보기·걸기 — 그림 도구와 영상 도구(comfy_video)가 같이 쓴다."""

    def __init__(self, comfy: Comfy, comfy_dir: str = ""):
        self.comfy, self.comfy_dir = comfy, comfy_dir

    def model_list(self, folder: str) -> list:
        """쓸 수 있는 모델 이름들 — 아동 표시가 든 파일은 목록에서 뺀다(결정 35, 파일은 그대로)."""
        return [n for n in self._model_list(folder) if not child_mark.marked(n, self.model_file(folder, n))]

    def banned(self, wf) -> str:
        """그림 틀이 쓰려는 모델 중 아동 표시가 든 것(엔진에 넣기 직전 마지막 확인)."""
        d = os.path.join(self.comfy_dir, "models") if self.comfy_dir else ""
        subs = [x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))] if d and os.path.isdir(d) else []
        def told(n):                                        # 추가 모델 폴더에 있어 경로를 모르면 엔진에 머리만 묻는다
            for x in ("loras", "checkpoints", "diffusion_models", "embeddings") if str(n).lower().endswith((".safetensors", ".sft")) else ():
                try:
                    st, raw = self.comfy.req("GET", f"/view_metadata/{x}?" + urllib.parse.urlencode({"filename": n}))
                    if st == 200:
                        return json.loads(raw.decode("utf-8"))
                except Exception:  # noqa
                    return None
            return None
        return child_mark.in_flow(wf, lambda n: [p for p in (self.model_file(x, n + e) for x in subs for e in ("", ".safetensors", ".pt", ".bin")) if p], told)

    def _model_list(self, folder: str) -> list:
        """ComfyUI 가 실제로 보는 모델 파일 이름들(GET /models/<폴더>). 안 되면 ComfyUI 폴더의 models\\<폴더> 파일 목록."""
        try:
            st, raw = self.comfy.req("GET", "/models/" + folder)
            if st == 200:
                o = json.loads(raw.decode("utf-8") or "[]")
                if isinstance(o, list):
                    got = [str(x) for x in o if isinstance(x, str)]
                    return got + (self._gguf(folder, got) if folder in model_slot.DIRS[:2] else [])
        except Exception:
            pass
        d = os.path.join(self.comfy_dir, "models", folder) if self.comfy_dir else ""
        out = []
        if d and os.path.isdir(d):
            for root, _dirs, files in os.walk(d):
                for f in files:
                    if f.lower().endswith((".safetensors", ".gguf", ".ckpt", ".pt", ".sft")):
                        out.append(os.path.relpath(os.path.join(root, f), d).replace(os.sep, "/"))
        return out

    def _gguf(self, folder, got) -> list:
        """결정 56: ComfyUI 는 이 목록에서 .gguf 를 빼고 말한다(folder_paths.supported_pt_extensions — 여는 부품은 따로 센다). 폴더에 있는 것을 더하지 않으면 고르신 GGUF 모델이 「폴더에 없다」 가 된다."""
        d = os.path.join(self.comfy_dir, "models", folder) if self.comfy_dir else ""
        been, out = {x.replace("\\", "/").lower() for x in got}, []
        for root, _dirs, files in os.walk(d, followlinks=True) if d and os.path.isdir(d) else []:
            for f in files:
                n = os.path.relpath(os.path.join(root, f), d)
                if f.lower().endswith(".gguf") and n.replace("\\", "/").lower() not in been:
                    out.append(n)
        return sorted(out)

    def model_file(self, folder: str, name: str) -> str:
        """목록에 있던 이름 → 이 PC 의 파일 경로(없으면 빈 글). 이름은 ComfyUI 목록에서 온 것만 넣는다."""
        parts = [x for x in re.split(r"[\\/]", str(name)) if x]
        if not self.comfy_dir or not parts or ".." in parts or ":" in name:
            return ""
        p = os.path.join(self.comfy_dir, "models", folder, *parts)
        return p if os.path.isfile(p) else ""

    def lora_look(self, name: str) -> dict:
        p, meta = self.model_file("loras", name), None
        if not p and str(name).lower().endswith(".safetensors"):      # 폴더를 모르면 ComfyUI 에 머리 정보만 묻는다
            try:
                st, raw = self.comfy.req("GET", "/view_metadata/loras?" + urllib.parse.urlencode({"filename": name}))
                meta = json.loads(raw.decode("utf-8")) if st == 200 else None
            except Exception:  # noqa
                meta = None
        return lora_info.inspect(name, p, meta if isinstance(meta, dict) else None)

    def hang_loras(self, wf, wants, force, mb, told=(), what="그림", put=None):
        """고른 LoRA 를 고르신 차례대로 건다. 돌려줌 (건 것, 안 건 것, 알릴 말 [(한 줄, 펼치면 볼 전체 이름)]).
        안 맞아도 막지 않는다 — 걸고 「맞지 않을 수 있음」 한 줄만 붙인다(결정 40). told = 「맞는지 모릅니다」 를 이미 말씀드린 이름.
        mb = 지금 흐름의 모델 갈래 · put(wf, [(이름, 세기)]) = 거는 법(비우면 image_flow.add_loras — 영상은 모델이 둘일 수 있음)."""
        on, off, notes = [], [], []
        names = [n for n in self.model_list("loras") if lora_info.safe(n)]
        hits, miss = [], []             # 못 찾은 이름은 뒤에 — 안 걸린 것(답하실 것)이 먼저 보이게
        for name, st in wants:
            hit, near = lora_info.find(names, name)
            if hit is None and lora_info.find([n for n in self._model_list("loras") if lora_info.safe(n)], name)[0]:      # 있는데 표시 때문에 뺀 것 — 「없습니다」 라고 하지 않는다
                miss.append((f"「{lora_info.label(name)}」 LoRA는 미성년으로 표시된 파일이라 쓰지 않습니다. 파일은 그대로 두었습니다.", lora_info.full(name)))
            elif hit is None:
                miss.append((f"「{lora_info.label(name)}」 LoRA는 " + ("이름이 비슷한 것이 여럿이라 고르지 못했습니다." if near else "받아 둔 목록에 없습니다."),
                              "\n".join(near) if near else lora_info.full(name)))
            elif hit not in [h for h, _s in hits]:
                p = self.model_file("loras", hit)
                bad = lora_info.broken(p) if p else ""
                if bad:
                    off.append({"name": hit, "strength": st, "base": lora_info.UNKNOWN, "fits": False, "words": []})
                    notes.append((f"「{lora_info.label(hit)}」{josa(lora_info.label(hit))} {lora_info.BROKEN_KO[bad]}.", lora_info.full(hit)))
                    continue
                hits.append((hit, st))
        for hit, st in hits:
            nm = f"「{lora_info.label(hit)}」"
            if len(on) >= MAX_LORAS:
                notes.append((f"LoRA는 한 번에 {MAX_LORAS}개까지라 {nm}{josa(lora_info.label(hit))} 빠졌습니다.", lora_info.full(hit)))
                continue
            info = self.lora_look(hit)
            ok = lora_info.fits(info["base"], mb)
            it = {"name": hit, "strength": st, "base": info["base"], "fits": ok, "words": info["words"]}
            on.append(it)
            if ok is False:                 # 결정 40 E7: 앱이 빼지 않는다 — 걸고, 사실 한 줄
                notes.append((f"{nm} LoRA를 걸었습니다. {info['base']} 모델용이라 지금 {what} 모델({mb})과는 맞지 않을 수 있습니다.", lora_info.full(hit)))
            elif ok is None and hit not in told:
                notes.append((f"{nm} LoRA를 걸었습니다. 지금 {what} 모델과 맞는지는 모릅니다.", lora_info.full(hit)))
        if on and not (put or image_flow.add_loras)(wf, [(o["name"], o["strength"]) for o in on]):
            on = []
            notes = [(f"이 {what} 흐름에서는 LoRA 걸 자리를 찾지 못해 걸지 못했습니다.", "")]
        return on, off, notes + miss


def make_handlers(comfy: Comfy, workflow: str, out_dir: str, placeholder: str, timeout: float, workflow_photo: str = "",
                  comfy_dir: str = "", lora: str = "", lora_trigger: str = "", lora_strength: float = 0.8, detailers: bool = True):
    out_real = os.path.realpath(out_dir)

    NEEDS = set()
    TOLD: dict = {}      # 깨진 모델을 말씀드린 때
    shelf = Shelf(comfy, comfy_dir)
    model_list, model_file, lora_look = shelf.model_list, shelf.model_file, shelf.lora_look

    def model_family(wf) -> tuple:
        """지금 흐름의 (그림 모델 파일 이름, 갈래). 파일 이름으로 모르면 파일 머리의 칸 이름으로."""
        nm = image_flow.model_name(wf)
        fam = lora_info.family_of_text(re.split(r"[\\/]", nm)[-1])
        if not fam and nm:
            for d in ("diffusion_models", "unet", "checkpoints"):
                p = model_file(d, nm)
                head = lora_info.read_header(p) if p else None
                if head:
                    fam = lora_info.family_of_keys(head)
                    break
        return nm, fam or lora_info.UNKNOWN

    def base_flow(photo=False):
        """기본(또는 실사) 흐름 파일 → (흐름, 이름)."""
        use_photo = photo and workflow_photo and os.path.isfile(workflow_photo)
        wf_path = workflow_photo if use_photo else workflow
        if not os.path.isfile(wf_path):
            raise base.ToolError("기본 워크플로 파일이 없습니다(설정 comfy_workflow 확인).", "워크플로 없음")
        with open(wf_path, "r", encoding="utf-8") as f:
            wf = json.load(f)
        if isinstance(wf, dict) and "prompt" in wf and isinstance(wf["prompt"], dict):
            wf = wf["prompt"]
        return wf, "photo" if use_photo else "default"

    def lora_list(args):
        """받아 둔 LoRA 와 지금 그림 모델에 맞는지(읽기만)."""
        flows = []
        mine = model_slot.find(slots(), args.get("_pick")) if args.get("_pick") else None      # 결정 46: 사용자이 고르신 모델이 있으면 그것 하나
        try:
            fw, _picked = (None, "") if mine else flux2_flow()
            if fw is not None:
                flows.append(("사람 그림", ) + model_family(fw))
        except Exception:  # noqa
            pass
        try:
            flows.append(("그림", mine["name"], mine["family"]) if mine else ("그 밖" if flows else "그림", ) + model_family(auto_flow("", "", False, False)[0]))
        except Exception:  # noqa
            pass
        NEEDS.clear()
        names = sorted(n for n in model_list("loras") if lora_info.safe(n))
        short = [re.sub(r"\.(safetensors|sft)$", "", n, flags=re.I) for n in names]
        rows = []
        cks = [n for n in model_list("checkpoints") if lora_info.safe(n)]
        ck_fams = {lora_info.inspect(n, model_file("checkpoints", n))["base"] for n in cks[:60]}
        for n in names[:40]:
            i = lora_look(n)
            bad = lora_info.broken(model_file("loras", n) or "")
            if bad:
                rows.append({"name": n, "base": lora_info.UNKNOWN, "why": "", "fits": [False], "words": [], "size": i["size"], "broken": bad, "line": f"- {short[names.index(n)]}: {lora_info.BROKEN_KO[bad]}"})
                continue
            fit = [(w, lora_info.fits(i["base"], fam)) for w, _m, fam in flows]
            nm = short[names.index(n)] if short.count(short[names.index(n)]) == 1 else n
            words = {True: "지금 그림 모델에 맞음", False: "지금 그림 모델에는 안 맞음", None: "지금 그림 모델과 맞는지는 모름"}
            how = words[fit[0][1]] if fit and len({v for _w, v in fit}) == 1 else ", ".join(f"{w}에 " + {True: "맞음", False: "안 맞음", None: "맞는지 모름"}[v] for w, v in fit) or words[None]
            if fit and all(v is False for _w, v in fit) and i["base"] in CKPT_FAMS and i["base"] in ck_fams:
                how = "쓰실 때 맞는 그림 모델로 저절로 바꿔 그림"
            for_ = "어느 모델용인지 모름" if i["base"] == lora_info.UNKNOWN else f"{i['base']} 모델용"
            rows.append({"name": n, "base": i["base"], "why": i["why"], "fits": [v for _w, v in fit], "words": i["words"], "size": i["size"],
                         "line": f"- {nm}: {for_}, {how}" + (". 그림 설명에 넣을 말: " + ", ".join(i["words"]) if i["words"] else "")})
        head = "지금 그림 모델: " + (", ".join((f"{w}은 " if len(flows) > 1 else "") + (re.sub(r"\.(safetensors|gguf|sft|ckpt)$", "", m, flags=re.I) or "이름 모름") + f" ({fam})" for w, m, fam in flows) or "모릅니다")
        body = "\n".join(r["line"] for r in rows) if rows else "- 받아 둔 LoRA 가 없습니다. comfy_setup download_model(kind=loras)로 받을 수 있습니다."
        return {"text": f"{head}\n받아 둔 LoRA {len(names)}개:\n{body}" + (f"\n…그 밖 {len(names) - 40}개" if len(names) > 40 else ""),
                "structured": {"summary": f"LoRA {len(names)}개", "loras": rows, "models": [{"for": w, "name": m, "base": fam} for w, m, fam in flows]}}

    def flow_for_loras(wants, now):
        """고르신 LoRA 가 지금 흐름(now 갈래)과 안 맞고, 같은 계열의 한 파일 본체를 받아 두었으면 그 본체 흐름. 돌려줌 (흐름, 본체 이름, 계열) 또는 (None, "", "")."""
        names = [n for n in model_list("loras") if lora_info.safe(n)]
        hits = [h for h in (lora_info.find(names, w)[0] for w, _s in wants) if h][:MAX_LORAS]
        fams = [lora_look(h)["base"] for h in hits if not lora_info.broken(model_file("loras", h) or "")]
        fam = fams[0] if fams else ""
        if fam not in CKPT_FAMS or any(f != fam for f in fams) or lora_info.fits(fam, now) is not False:
            return None, "", ""                    # 계열이 섞였거나 모르면 바꾸지 않는다(아래에서 하나씩 사실대로 적는다)
        for ck in sorted(n for n in model_list("checkpoints") if lora_info.safe(n)):
            if re.search(r"(?i)refiner|inpaint", ck):
                continue
            p = model_file("checkpoints", ck)
            head = lora_info.read_header(p) if p else None
            got = lora_info.family_of_keys(head) if head else ("" if p and lora_info.broken(p) else lora_info.family_of_text(re.split(r"[\\/]", ck)[-1]))
            if got == fam:
                return image_flow.ckpt_flow(ck, fam, placeholder), ck, fam
        return None, "", ""

    def has_node(node: str) -> bool:
        try:
            st, raw = comfy.req("GET", "/object_info/" + node)
            return st == 200 and node in json.loads(raw.decode("utf-8") or "{}")
        except Exception:  # noqa
            return False

    def flux2_flow():
        """Flux 2 Dev 흐름 (워크플로 dict, 고른 파일 이름들) 또는 (None, 이유).
        8판: Flux 2 Dev GGUF(.gguf — UnetLoaderGGUF)가 있으면 그것이 사람 사진 기본 흐름."""
        def whole(d):      # 결정 47: 깨진 파일은 고르지 않는다(고르신 것은 slot_flow 가 까닭을 말한다)
            return [n for n in model_list(d) if not lora_info.broken(model_file(d, n))]
        gg = pick_gguf(whole("diffusion_models") + whole("unet"))
        if gg and not has_node("UnetLoaderGGUF"):
            NEEDS.add("gguf_node")          # GGUF 모델은 있는데 노드가 없음 → 「사람 사진 준비」 카드(✅ 뒤 설치), 이번엔 다른 흐름
            gg = None
        dm = gg or pick_unet([n for n in whole("diffusion_models") if not str(n).lower().endswith(".gguf")])
        if gg:
            te = pick_text_encoder(model_list("text_encoders") + model_list("clip"))
            vae = pick_vae(model_list("vae"))
            if not te or not vae:
                return None, "flux2_parts_missing"
            path, fills = os.path.join(HERE, "comfy_workflow.flux2_dev_gguf.json"), {"{{UNET}}": gg, "{{CLIP}}": te, "{{VAE}}": vae}
        elif dm:
            te = pick_text_encoder(model_list("text_encoders") + model_list("clip"))
            vae = pick_vae(model_list("vae"))
            if not te or not vae:
                return None, "flux2_parts_missing"
            path, fills = os.path.join(HERE, "comfy_workflow.flux2_dev.json"), {"{{UNET}}": dm, "{{CLIP}}": te, "{{VAE}}": vae}
        else:
            ck = pick_unet(whole("checkpoints"))
            if not ck:
                return None, "no_flux2"
            path, fills = os.path.join(HERE, "comfy_workflow.flux2_dev_ckpt.json"), {"{{CKPT}}": ck}
        with open(path, "r", encoding="utf-8") as f:
            wf = {k: v for k, v in json.load(f).items() if not k.startswith("_")}   # 설명 칸(_note)은 ComfyUI 에 보내지 않음

        def put(o):
            if isinstance(o, dict):
                return {k: put(v) for k, v in o.items()}
            if isinstance(o, list):
                return [put(v) for v in o]
            if isinstance(o, str) and o in fills:
                return fills[o]
            return o
        return put(wf), fills

    # ---------- 결정 46 그림 모델 칸 ----------
    def slots() -> list:
        """폴더에 있는 그림 모델 전부(그릴 수 있는지까지)."""
        got, node = {}, {}

        def names(d):
            if d not in got:
                got[d] = model_list(d)
                if d == "checkpoints":      # 여기 둔 .gguf 는 엔진이 어느 목록에도 넣지 않는다 — 앱이 찾아 제자리에 잇는다
                    got[d] = got[d] + [n for n in shelf._gguf(d, got[d]) if not child_mark.marked(n, model_file(d, n))]
            return got[d]

        def make(e):
            if e["name"].lower().endswith(".gguf"):
                node.setdefault("ok", has_node("UnetLoaderGGUF"))
                if not node["ok"]:
                    raise model_slot.Need(model_slot.NODE_KO["UnetLoaderGGUF"], node="gguf")
            return model_slot.flow(e, names, placeholder, None, model_file)
        return model_slot.rows(names, model_file, "image", make)

    def slot_flow(e) -> tuple:
        """목록의 한 줄 → (흐름, 이름, 고른 파일). 못 짜면 Need."""
        if not e["ready"]:
            raise model_slot.Need(e["why"], [x["key"] for x in e.get("need") or []], e.get("node") or "")
        links: list = []
        wf = model_slot.flow(e, model_list, placeholder, links, model_file)
        for src, n, home in links:      # 다른 폴더에 있는 파일 — 옮기시게 하지 않고 앱이 잇는다. 표시된 파일은 model_list 에서 이미 빠졌고, 엔진에 넣기 직전에 한 번 더 본다
            q = model_slot.where(model_file, src, n)
            no = child_mark.SAY.rstrip(".") if child_mark.marked(n, q) else model_slot.lend(os.path.join(comfy_dir, "models") if comfy_dir else "", q, n, home)
            if no:
                raise model_slot.Need(f"「{model_slot.stem(n)}」 — {no}")
        wf = model_slot.exact(wf, model_list)
        fl = "slot" if not e["family"].startswith("Flux 2 Dev") else "flux2_dev_gguf" if e["name"].lower().endswith(".gguf") else "flux2_dev"
        return wf, fl, {"model": e["name"]}

    def node_info(cls):
        st, raw = comfy.req("GET", "/object_info/" + cls)
        return json.loads(raw.decode("utf-8") or "{}").get(cls) if st == 200 else None

    def cannot(e, key, why, need=(), node=""):
        """고르신 모델로 못 그렸다는 말(까닭 · 필요한 파일). 다른 모델로도 못 그렸을 때만 이 말로 끝낸다 — 그릴 수 있으면 그려 드린다."""
        name = e["label"] if e else model_slot.stem(key)
        rows = [model_slot.part_row(k) for k in need]
        more = " 받을 파일: " + ", ".join(f"{x['file']}({x['size'] / 1024 ** 3:.1f}GB)" for x in rows) + "." if rows else ""
        return base.ToolError(f"고르신 「{lora_info.label(name)}」 모델로는 지금 그릴 수 없어 그리지 못했습니다. 까닭: {why}.{more} 그렸다고 말하지 않는다. "
                             "까닭과 「받기」 · 「다른 모델로 그리기」 단추는 앱이 화면에 이미 적는다. 이 그림 이야기를 또 하지 않는다. comfy_image 를 다시 부르지 말고, 다른 부탁이 있었으면 그것만 답하고 끝낸다.",
                             "고르신 모델로 그리지 못함", {"slot_no": {"kind": "image", "key": e["key"] if e else str(key), "label": name, "why": why, "need": rows, "node": node}})

    def torn(wf) -> bool:
        """그 흐름의 그림 모델 파일이 깨져 있나(이 PC 에서 파일을 볼 수 있을 때만 안다)."""
        n = image_flow.model_name(wf)
        return bool(n) and any(lora_info.broken(model_file(d, n)) for d in model_slot.DIRS)

    def auto_flow(say, prompt, person, photo, lost=None, drop=()) -> tuple:
        """「알아서」 — 정해 둔 한 모델이 아니라 폴더에 있는 것 가운데 이 부탁에 맞는 것. 돌려줌 (흐름, 이름, 고른 파일).
        lost = 깨져 있지 않았으면 썼을 모델 이름을 담아 줄 목록 · drop = 이번 부탁에서 이미 못 그린 모델(다시 돌리지 않는다)."""
        lost, drop = [] if lost is None else lost, {str(x).lower() for x in drop}
        job, wf, picked = model_slot.job_of(say, prompt, person), None, {}
        if job == "person":                       # 사람 그림: 7·8판 그대로 Flux 2 Dev 가 있으면 그것
            try:
                wf, picked = flux2_flow()
            except Exception:  # noqa
                wf, picked = None, "flux2_error"
            every = {d: model_list(d) for d in model_slot.DIRS}
            best = pick_gguf(every["diffusion_models"] + every["unet"]) or pick_unet([n for n in every["diffusion_models"] if not str(n).lower().endswith(".gguf")]) or pick_unet(every["checkpoints"])
            if best and any(lora_info.broken(model_file(d, best)) for d in model_slot.DIRS):
                lost.append(model_slot.stem(best))
            if wf is not None and model_slot.stem(image_flow.model_name(wf)).lower() not in drop:
                return wf, "flux2_dev_gguf" if any(str(v).lower().endswith(".gguf") for v in picked.values()) else "flux2_dev", picked
        if photo and workflow_photo and os.path.isfile(workflow_photo) and job in ("person", "other"):      # 사용자 설정의 실사 흐름
            if not torn(base_flow(True)[0]):
                return base_flow(True) + (picked,)
            lost.append(model_slot.stem(image_flow.model_name(base_flow(True)[0])))
        now = ""
        try:
            now = image_flow.model_name(base_flow()[0])
        except (base.ToolError, ValueError):
            pass
        try:
            items = [x for x in slots() if x["label"].lower() not in drop]
            e = model_slot.choose(items, say, prompt, person, now)
            would = model_slot.choose([dict(x, broken=False, ready=True, torn=True) if x["broken"] else x for x in items], say, prompt, person, now)
            if would is not None and would.get("torn"):
                lost.append(would["label"])
            if e is not None and e["label"].lower() != model_slot.stem(now).lower():
                return slot_flow(e)
        except model_slot.Need:
            pass
        return base_flow(photo and not torn(base_flow(photo)[0])) + (picked,)

    def one_image(wf, prompt_text, seed):
        """워크플로 하나 → 그림 1장 저장 → 파일 이름."""
        wf = fill(json.loads(json.dumps(wf)), prompt_text, placeholder, seed)
        if shelf.banned(wf):
            raise base.ToolError(child_mark.SAY, "쓰지 않음")
        try:
            st, raw = comfy.req("POST", "/prompt", {"prompt": wf, "client_id": uuid.uuid4().hex})
        except OSError:
            raise base.ToolError("도구가 응답하지 않았습니다(ComfyUI 연결 실패 — 켜져 있는지 확인).", "도구가 응답하지 않았습니다")
        if st != 200:
            raise base.ToolError(f"ComfyUI 가 요청을 받지 않았습니다(상태 {st}).", "ComfyUI 거절")
        pid = str(json.loads(raw.decode("utf-8")).get("prompt_id") or "")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", pid):
            raise base.ToolError("ComfyUI 응답이 이상합니다.", "ComfyUI 응답 오류")
        t0 = time.time()
        img = None
        while time.time() - t0 < timeout:
            try:
                st, raw = comfy.req("GET", "/history/" + pid)
            except OSError:
                raise base.ToolError("도구가 응답하지 않았습니다(ComfyUI 연결 끊김).", "도구가 응답하지 않았습니다")
            if st == 200:
                h = json.loads(raw.decode("utf-8") or "{}").get(pid) or {}
                for node in (h.get("outputs") or {}).values():
                    for im in node.get("images") or []:
                        img = im
                        break
                    if img:
                        break
                if img:
                    break
                if (h.get("status") or {}).get("status_str") == "error":
                    raise base.ToolError("ComfyUI 에서 그림 만들기가 실패했습니다.", "그림 실패")
            time.sleep(0.5)
        if not img:
            raise base.ToolError("그림이 제시간에 나오지 않았습니다.", "시간 초과")
        fn, sub, typ = img.get("filename"), img.get("subfolder", ""), img.get("type", "output")
        if not safe_comfy_name(fn) or not safe_comfy_name(sub, allow_empty=True) or typ not in ("output", "temp"):
            raise base.ToolError("ComfyUI 가 준 파일 이름이 안전하지 않아 받지 않았습니다.", "안전하지 않은 이름")
        q = urllib.parse.urlencode({"filename": fn, "subfolder": sub, "type": typ})
        try:
            st, data = comfy.req("GET", "/view?" + q)
        except OSError:
            raise base.ToolError("도구가 응답하지 않았습니다(그림 받기 실패).", "도구가 응답하지 않았습니다")
        if st != 200 or len(data) > MAX_IMAGE_BYTES:
            raise base.ToolError("그림 파일을 받지 못했습니다.", "그림 받기 실패")
        ext = sniff_ext(data)
        if not ext:
            raise base.ToolError("받은 파일이 그림이 아닙니다.", "그림 아님")
        os.makedirs(out_real, exist_ok=True)
        name = "cs_" + time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4) + ext
        path = os.path.join(out_real, name)
        if os.path.dirname(os.path.realpath(path)) != out_real:
            raise base.ToolError("저장 위치가 그림 폴더가 아닙니다.", "저장 위치 오류")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return name, round(time.time() - t0, 1)

    def detectors():
        """얼굴·손 탐지 모델(Impact Subpack 「ultralytics_bbox」 폴더) — 노드와 모델이 다 있을 때만."""
        if not detailers:
            return None, None
        if not has_node("FaceDetailer") or not has_node("UltralyticsDetectorProvider"):
            NEEDS.add("detailers")
            return None, None
        names = [n.replace("\\", "/") for n in model_list("ultralytics_bbox")] + \
                [n.replace("\\", "/").split("bbox/", 1)[-1] for n in model_list("ultralytics") if "bbox/" in n.replace("\\", "/")]
        face = next((n for n in names if re.search(r"(?i)face.*yolo|yolo.*face", n)), None)
        hand = next((n for n in names if re.search(r"(?i)hand.*yolo|yolo.*hand", n)), None)
        if not face or not hand:
            NEEDS.add("detectors")
        return ("bbox/" + face if face else None), ("bbox/" + hand if hand else None)

    def comfy_image(args):
        NEEDS.clear()
        prompt = str(args.get("prompt") or "").strip()[:2000]
        if not prompt:
            raise base.ToolError("그림 설명이 비어 있습니다.", "설명 없음")
        if isinstance(args.get("_try_ckpt"), str):      # 13판: 막 받은 한 파일 모델을 앱이 한 번 써 볼 때만
            nm, _sec = one_image(model_try.flow(args["_try_ckpt"], prompt), prompt, 7)
            return {"text": "시험 그림 1장", "structured": {"summary": "시험 그림 1장", "images": [nm]}}
        try:
            count = max(1, min(4, int(args.get("count") or 1)))
        except (TypeError, ValueError):
            count = 1
        raw_prompt = prompt
        final = [str(x) for x in args.get("_final") or []][:4]      # 결정 13: 카드에 보인 글 그대로(앱만 넣는 칸) — 아무것도 더하거나 새로 뽑지 않는다
        if final:
            count = len(final)
        # 7판: 사람 그림이면 피부 6항목 공법을 붙이고(8K·flawless 류 지움), Flux 2 Dev 가 있으면 그 흐름으로
        # 8판: 「아이돌급·큰 눈·작은 얼굴·완벽한 피부」 같은 흔한 말은 지운다(사람 그림만)
        person0 = is_person(prompt, args.get("subject"))
        if person0:
            prompt = face_lottery.strip_banned(prompt) or prompt
        person, far = build_prompt(prompt, args.get("subject"), say=str(args.get("_say") or ""), keep=keep_of(args))[1:]
        nth0 = nth_of(args)
        if args.get("_compose"):                              # 결정 13: 엔진에 아무것도 묻지 않고, 보낼 글을 끝까지 지어 돌려준다
            fs = face_lottery.draw(face_lottery.strip_banned(raw_prompt), count) if person else [None] * count
            return {"text": "보낼 글", "structured": {"prompts": [build_prompt(prompt, args.get("subject"), face_line(f, raw_prompt, prompt, args.get("_say"), nth0 + i, keep_of(args)), str(args.get("_say") or ""), nth0 + i, keep_of(args))[0] for i, f in enumerate(fs)],
                                                   "ratio": shape_for(args, prompt, person, count)}}
        # 고르신 모델 → 못 그리면 멈추지 않고 앞에 쓰던 모델 → 「알아서」. 무엇으로 왜 그렸는지 그림 아래 한 줄로 적는다. 「다른 모델로 그리지 마」 라고 하셨을 때(_only)만 까닭을 말하고 끝낸다
        say, lost, key = str(args.get("_say") or ""), [], args.get("_pick")
        e, held = model_slot.find(slots(), key) if key and not args.get("_ckpt") else "", None
        try:
            if key and e is None:
                marked = any(child_mark.marked(key) or os.path.basename(str(key)) in [os.path.basename(x.replace("\\", "/")) for x in shelf._model_list(d)] for d in model_slot.DIRS)
                raise model_slot.Need(child_mark.SAY.rstrip(".") if marked else "폴더에 그 파일이 없습니다")
        except model_slot.Need as x:
            held = cannot(None, key, str(x), x.lack, x.node)
        if key and args.get("_ckpt"):      # 나란히 보기: 견줄 모델은 _ckpt 가 정한다. 고르신 것의 흐름을 쓸 수 있으면 그 흐름에 끼운다
            e = model_slot.find(slots(), key)
            if e is not None and e["ready"]:
                return paint(args, *slot_flow(e), e, prompt, raw_prompt, final, count, person, far, lost=lost)
        elif key and held is None:
            try:
                wf, flow, picked = slot_flow(e)
                no = model_slot.refused(wf, node_info)
                if no:
                    raise no
            except model_slot.Need as x:
                held = cannot(e, key, str(x), x.lack, x.node)
            except (OSError, ValueError, http.client.HTTPException):
                pass                                   # 엔진이 대답하지 않는다 — 아래에서 앞 판과 같은 말로
            try:
                if held is None:
                    return paint(args, wf, flow, picked, e, prompt, raw_prompt, final, count, person, far, lost=lost)
            except base.ToolError as x:
                if x.summary not in ("ComfyUI 거절", "그림 실패"):      # 연결·시간·아동 표시는 모델 탓이 아니다
                    raise
                held = cannot(e, key, "그림 엔진이 이 모델을 돌리지 못했습니다" + ("(엔진이 흐름을 받지 않음)" if x.summary == "ComfyUI 거절" else "(그리다가 실패)"))
        if held is not None:
            if args.get("_only"):
                raise held
            return instead(held, args, key, prompt, raw_prompt, final, count, person, far, say, lost)
        drop = [str(x) for x in args.get("_drop") or []]
        return by_itself(args, prompt, raw_prompt, final, count, person, far, say, lost, drop)

    def instead(held, args, key, prompt, raw_prompt, final, count, person, far, say, lost):
        """고르신 모델이 안 될 때: 앞에 쓰던 모델 → 「알아서」. 다 안 되면 고르신 모델이 안 된 까닭으로 끝낸다."""
        no = held.extra["slot_no"]
        args, drop, r = dict(args, _was=[no["label"], no["why"]]), [no["label"]], None
        p = model_slot.find(slots(), args["_prev"]) if args.get("_prev") and args["_prev"] != key else None
        if p is not None:
            try:
                wf, flow, picked = slot_flow(p)
                if not model_slot.refused(wf, node_info):
                    r = paint(args, wf, flow, picked, p, prompt, raw_prompt, final, count, person, far, lost=lost)
            except model_slot.Need:
                pass
            except base.ToolError as x:
                if x.summary not in ("ComfyUI 거절", "그림 실패"):
                    raise
            if r is None:
                drop.append(p["label"])
        if r is None:
            try:
                r = by_itself(args, prompt, raw_prompt, final, count, person, far, say, lost, drop)
            except model_slot.Need:
                raise held
            except base.ToolError as x:
                if x.summary not in ("ComfyUI 거절", "그림 실패", "워크플로 없음", "그림 모델 없음", "그릴 수 있는 다른 모델이 없음"):
                    raise
                raise held
        r["structured"]["slot_was"] = no
        return r

    def by_itself(args, prompt, raw_prompt, final, count, person, far, say, lost, drop):
        wf, flow, picked = auto_flow(say, raw_prompt, person, args.get("_photo") is True, lost, drop)
        if drop and model_slot.stem(image_flow.model_name(wf)).lower() in [x.lower() for x in drop]:
            raise base.ToolError("폴더에 그릴 수 있는 다른 그림 모델이 없어 그리지 않았습니다. 그렸다고 말하지 말고 그대로 한 줄로 말씀드린다.", "그릴 수 있는 다른 모델이 없음")
        try:
            return paint(args, wf, flow, picked, None, prompt, raw_prompt, final, count, person, far, lost=lost)
        except base.ToolError as x:
            if x.summary not in ("ComfyUI 거절", "그림 실패"):
                raise
            return other_model(x, wf, flow, say, lambda w, f, p, skip: paint(args, w, f, p, None, prompt, raw_prompt, final, count, person, far, skip, lost), args.get("_photo") is True, raw_prompt, person, drop, bool(lost))

    def other_model(first, wf, flow, say, go, photo, prompt, person, drop=(), torn_one=False):
        """「알아서」 고른 것을 엔진이 못 돌렸다 → 기본 흐름 → 폴더의 다른 모델 둘까지(결정 47: 머리는 멀쩡한데 속이 깨진 파일). 다 안 되면 처음 까닭 그대로."""
        name = model_slot.stem(image_flow.model_name(wf))
        been, last = {name.lower()} | {str(x).lower() for x in drop}, first
        for n in range(3):
            if n and last.summary != "그림 실패" and not torn_one:      # 엔진이 흐름을 받지 않은 것(함께 쓰는 파일이 없음 등)은 앞 판처럼 까닭을 그대로 말한다. 그리다 실패한 것만 다른 모델로
                break
            try:
                if not n:
                    if flow != "slot":
                        continue
                    w, f, p = base_flow(photo) + ({},)
                    torn_one = torn_one or torn(w)
                    if torn(w) or model_slot.stem(image_flow.model_name(w)).lower() in been:
                        continue
                else:
                    e = model_slot.choose([x for x in slots() if x["ready"] and x["label"].lower() not in been], say, prompt, person)
                    if e is None:
                        break
                    w, f, p = slot_flow(e)
                been.add(model_slot.stem(image_flow.model_name(w)).lower())
                return go(w, f, p, name)
            except model_slot.Need:
                continue
            except base.ToolError as x:
                if x.summary not in ("ComfyUI 거절", "그림 실패", "워크플로 없음"):
                    raise
                last = x
        raise first

    def paint(args, wf, flow, picked, slot, prompt, raw_prompt, final, count, person, far, skip="", lost=()):
        extras, notes, off = [], [], []
        if args.get("_ckpt"):      # 그림 모델 나란히 보기(앱만 넣는 칸): 같은 흐름에 한 파일 모델만 바꿔 끼운다. 끼울 자리가 없는 흐름이면 가장 짧은 흐름으로
            hit = [n for n in wf.values() if isinstance(n, dict) and n.get("class_type") == "CheckpointLoaderSimple"]
            for n in hit:
                n["inputs"]["ckpt_name"] = str(args["_ckpt"])
            if not hit:
                wf, flow = model_try.flow(str(args["_ckpt"]), placeholder), "try"
        # 11판: LoRA — 고르신 것이 있으면 어느 흐름이든 그것(최대 3), 없으면 예전대로 Flux 2 GGUF 흐름에 설정의 LoRA 하나
        wants = lora_wants(args.get("loras"))
        on = []
        if wants:
            force, now, put = args.get("lora_force") is True, model_family(wf)[1], None
            if flow == "slot" and wf["1"]["class_type"] == "CheckpointLoaderSimple":
                put = image_flow.add_loras_clip
            if slot is None and not force and not args.get("_ckpt"):      # 결정 30: LoRA 계열에 맞는 본체 흐름으로 스스로 옮긴다
                w2, ck, fam = flow_for_loras(wants, now)
                if w2:
                    wf, flow, picked, now, put = w2, "ckpt", {"checkpoint": ck}, fam, image_flow.add_loras_clip
            on, off, notes = shelf.hang_loras(wf, wants, force, now, args.get("_told") or [], put=put)
            if flow == "ckpt" and on:
                notes.insert(0, (f"이 LoRA에 맞는 그림 모델 「{lora_info.label(ck)}」로 바꿔 그렸습니다.", lora_info.full(ck)))
        elif flow == "flux2_dev_gguf" and lora:
            ln = pick_lora(model_list("loras"), lora)
            if ln and image_flow.add_loras(wf, [(ln, lora_strength)]):
                on = [{"name": ln, "strength": lora_strength}]
        if on:
            picked = dict(picked if isinstance(picked, dict) else {}, lora=", ".join(o["name"] for o in on))
            extras.append("lora")
        trigger = lora_trigger if lora and any(lora.lower() in o["name"].lower() for o in on) else ""
        # 11판: 비율 — 말이 없으면 사람 3:4 · 그 밖 1:1. 크기 칸을 못 찾으면 원래 크기로 그리고 사실대로 적는다
        ratio = shape_for(args, prompt, person, count)
        size = image_flow.set_size(wf, ratio)
        if size is None:
            notes.append((f"이 그림 흐름에서 크기 칸을 찾지 못해 {ratio} 로 바꾸지 못하고 흐름의 원래 크기로 그렸습니다.", ""))
        if not image_flow.ensure_prompt_slot(wf, placeholder):
            notes.append(("이 그림 흐름에서 글 칸을 찾지 못해 그림 설명이 들어가지 않았습니다.", ""))
        image_flow.ensure_seed_slot(wf)
        # 8판: 얼굴 뽑기 표(사람 그림) — 장마다 다른 조합 · 겹치지 않는 시드
        faces = face_lottery.draw(face_lottery.strip_banned(raw_prompt), count) if person else [None] * count
        seeds = [args["_seed"] + i for i in range(count)] if isinstance(args.get("_seed"), int) else face_lottery.unique_seeds(count)
        fd_face = fd_hand = None
        if person and flow.startswith("flux2"):
            try:
                fd_face, fd_hand = detectors()
            except Exception:  # noqa
                fd_face = fd_hand = None
        used = model_slot.stem(image_flow.model_name(wf))
        for nm_ in [str(x) for x in args.get("_drop") or []][:1]:
            notes.insert(0, (f"「{lora_info.label(nm_)}」 대신 이번 그림만 「{lora_info.label(used)}」 모델로 그렸습니다. 고르신 모델 칸은 그대로 두었습니다.", nm_ if lora_info.full(nm_) else ""))
        if args.get("_was"):
            nm_, why_ = args["_was"]
            notes.insert(0, (f"고르신 「{lora_info.label(nm_)}」 모델이 되지 않아 「{lora_info.label(used)}」 모델로 그렸습니다. 까닭: {why_}. 고르신 모델 칸은 그대로 두었습니다.", nm_ if lora_info.full(nm_) else ""))
        told = ""
        if slot is None and not args.get("_ckpt"):
            gone = next((x for x in lost if x.lower() != used.lower()), "")
            if skip and skip.lower() != used.lower():
                notes.insert(0, (f"" + (f"「{lora_info.label(gone)}」 모델은 파일이 깨져 있고 " if gone and gone.lower() != skip.lower() else "") + f"「{lora_info.label(skip)}」 모델은 그림 엔진이 돌리지 못해 「{lora_info.label(used)}」 모델로 그렸습니다.", skip if lora_info.full(skip) else ""))
            elif gone and time.time() - TOLD.get(gone, -1e9) > 12 * 3600:      # 깨지지 않았으면 이번에 썼을 모델만, 반나절에 한 번
                told = gone
                notes.insert(0, (f"「{lora_info.label(gone)}」 모델 파일이 깨져 있어 「{lora_info.label(used)}」 모델로 그렸습니다. 깨진 파일은 지우신 뒤 다시 받으시면 됩니다.", gone if lora_info.full(gone) else ""))
        names, secs, sent = [], [], []
        for i in range(count):
            face_txt = face_line(faces[i], raw_prompt, prompt, args.get("_say"), nth_of(args) + i, keep_of(args))
            p_i = build_prompt(prompt, args.get("subject"), face_txt, str(args.get("_say") or ""), nth_of(args) + i, keep_of(args), args.get("_more") is True)[0]
            if final:
                p_i, faces[i] = final[i], None
            elif trigger and trigger.lower() not in p_i.lower():
                p_i = trigger + ", " + p_i
            w_i = json.loads(json.dumps(wf))
            det = add_detailers(w_i, fd_face, fd_hand, seeds[i]) if (fd_face or fd_hand) else []
            try:
                nm, sec = one_image(w_i, p_i, seeds[i])
            except base.ToolError as x:
                if not names:
                    raise
                notes.append((f"{count}장 가운데 {len(names)}장까지 나왔습니다. 까닭: {x.summary}.", ""))      # 이미 나온 그림은 버리지 않는다
                count = len(names)
                break
            names.append(nm)
            secs.append(sec)
            sent.append({"seed": seeds[i], "face": faces[i], "detailers": det})
        if told:      # 그림이 나와 말씀드리게 된 때에만 적는다
            TOLD[told] = time.time()
        how = (f" · 모델 {used}" if used else "") + {"flux2_dev_gguf": " · Flux 2 Dev GGUF 흐름", "flux2_dev": " · Flux 2 Dev 흐름", "photo": " · 실사 흐름"}.get(flow, "")
        if size:
            how = f" · {ratio} {size[0]}×{size[1]}" + how
        if "lora" in extras:
            how += " · LoRA " + str(picked.get("lora"))
        if sent and sent[0]["detailers"]:
            how += " · 얼굴" + ("·손" if "hand" in sent[0]["detailers"] else "") + " 다시 다듬음"
        files = ", ".join(names)
        tail = (" " + " ".join(n for n, _f in notes)) if notes else ""
        return {"text": (f"그림 {count}장을 만들어 그림 폴더에 저장했습니다(파일 {files}{how}). 화면에 그림이 함께 보입니다." + tail
                         if count > 1 else
                         f"그림 1장을 만들어 그림 폴더에 저장했습니다(파일 {files}{how}). 화면에 그림이 함께 보입니다." + tail),
                "structured": {"summary": f"그림 {count}장" + (f" · {ratio}" if size else ""), "ratio": ratio if size else "", "size": list(size) if size else [],
                               "loras": on, "loras_off": off, "loras_ask": [{"name": n, "strength": v} for n, v in wants],
                               "notes": [n for n, _f in notes], "note_names": [f for _n, f in notes], "images": names, "model": image_flow.model_name(wf), "made_with": used, "slot": slot["key"] if slot else "", "slot_failed": [], "flow": flow, "person": person, "far": far,
                               "models": picked if isinstance(picked, dict) else {}, "seconds": secs,
                               "draws": sent, "needs_prep": sorted(NEEDS) if person else []}}

    def drawn(args):
        """56판: 전신을 바라신 그림이면 어느 장을 재 볼지 같이 알린다(재기는 앱이 그림을 보여 드린 뒤 따로 부른다 — _look)."""
        if isinstance(args.get("_look"), str):
            n = args["_look"]
            ok, how = whole_body.look(comfy, model_list, has_node, os.path.join(out_real, n), args.get("_adult") is not False) if safe_comfy_name(n) and os.path.isfile(os.path.join(out_real, n)) else (None, "")
            return {"text": "재 봄", "structured": {"whole": ok, "how": how}}
        say, prompt, keep = str(args.get("_say") or ""), str(args.get("prompt") or ""), keep_of(args)
        if str(args.get("subject") or "").strip().lower() in ("product", "landscape", "other") and shot.frame_in(say) == "full" and not NOT_BODY.search(say + " " + prompt) and (is_person(prompt) or is_person(say)):
            args = dict(args, subject="person")      # 「여자 전신」 인데 두뇌가 주인공 칸을 잘못 적었다
        r = comfy_image(args)
        s = r.get("structured") or {}
        if s.get("person"):
            s["stand"] = [shot.stands(prompt, say, nth_of(args) + i, keep) for i in range(len(s.get("images") or []))]
            s["adult"] = not KID.search(say + " " + prompt)
        return r

    return {"comfy_image": drawn, "lora_list": lora_list}


NOT_BODY = re.compile(r"(?i)인형|마네킹|동상|조각상|피규어|로봇|강아지|고양이|동물|\b(?:dolls?|mannequins?|statues?|figurines?|robots?|toys?|dogs?|cats?|puppy|kitten|animals?)\b")
KID = re.compile(r"(?i)아이(?!돌|폰)|아기|어린|꼬마|유아|캐릭터|만화|애니|등신|\b(?:kids?|child(?:ren)?|baby|babies|toddlers?|chibi|cartoon|anime)\b")      # 얼굴과 키의 비율이 어른과 달라 얼굴 크기로는 어림하지 않는다


TOOLS = [
    {"name": "comfy_image",
     "description": ("메인 PC 의 ComfyUI 로 그림을 만든다. prompt 에 그림 설명(영어가 잘 됨)을 넣는다. 화면 비율 말씀이 있으면 aspect_ratio 로 "
                     "(세로·쇼츠·릴스=9:16 · 가로·유튜브=16:9 · 영화=21:9 · 정사각=1:1), 말씀이 없으면 비운다(사람 3:4 · 그 밖 1:1). "
                     "구도는 말씀대로 잡히니 새 워크플로를 제안하지 않는다. 그림이 나오면 한 번만 말한다."),
     "inputSchema": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "그림 설명"},
         "subject": {"type": "string", "enum": list(SUBJECTS),
                     "description": "그림의 주인공: person(사람이 나옴) · product(제품·물건) · landscape(풍경) · other — 꼭 채운다"},
         "aspect_ratio": {"type": "string", "enum": list(image_flow.RATIOS)},
         "loras": {"type": "array", "description": "걸 LoRA(3개까지). 이름은 lora_list 에 있는 그대로", "items": {
             "type": "object", "properties": {"name": {"type": "string"}, "strength": {"type": "number", "description": "세기, 보통 0.6~1"}}}},
         "lora_force": {"type": "boolean", "description": "본부장님이 안 맞는 LoRA 를 「그래도 걸어」 하셨을 때만 true"},
         "count": {"type": "integer", "description": "장 수 1~4"}},
                     "required": ["prompt", "subject"]}},
    {"name": "lora_list",
     "description": "받아 둔 LoRA 목록과 기반 모델, 지금 그림 모델과 맞는지 본다(읽기만). 새로 받기는 comfy_setup download_model(kind=loras).",
     "inputSchema": {"type": "object", "properties": {}}},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--comfy-url", default="http://127.0.0.1:8188")
    ap.add_argument("--workflow", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--placeholder", default="{{PROMPT}}")
    ap.add_argument("--timeout", type=float, default=25)          # 그림이 나오기를 기다리는 시간
    ap.add_argument("--http-timeout", type=float, default=30)     # ComfyUI 한 번 요청 제한(바깥 도구 제한과 같게)
    ap.add_argument("--workflow-photo", default="")               # 실사 체크포인트 워크플로(설정에 있는 것만)
    ap.add_argument("--comfy-dir", default="")                    # 7판: ComfyUI 폴더(모델 목록 API 가 안 될 때 models\\ 파일 목록)
    ap.add_argument("--lora", default="")                         # 8판: 사람 그림 Flux 2 GGUF 흐름에 거는 LoRA(있을 때만)
    ap.add_argument("--lora-trigger", default="")
    ap.add_argument("--lora-strength", type=float, default=0.8)
    ap.add_argument("--detailers", default="1")                   # 8판: 얼굴·손 다시 다듬기(노드·모델이 있을 때만)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    base.serve("chaseonu-comfy-image", "2.0", TOOLS,
               make_handlers(Comfy(a.comfy_url, a.http_timeout), a.workflow, a.out_dir, a.placeholder, a.timeout,
                             a.workflow_photo, a.comfy_dir, a.lora, a.lora_trigger, a.lora_strength, a.detailers == "1"))


if __name__ == "__main__":
    main()
