# -*- coding: utf-8 -*-
"""51판 — 두뇌의 눈: 크롬 화면 그림을 지금 두뇌가 볼 수 있는지 먼저 재고, 볼 수 있으면 다음 물음에 붙인다.

- 재는 법: 앱이 지어낸 그림(흰 바탕에 빨간 네모 하나, 자리는 그때그때 무작위) 두 장을 보여 주고 네모 가운데 자리를 묻는다. 맞히면 본다.
  모델마다 자리를 「그림의 점」 으로 말하기도, 「0~1000 비율」 로 말하기도 해서 어느 쪽인지도 이때 정한다. 두뇌가 바뀌면 다시 잰다.
- 그림은 기억 안에만 있다(디스크·대화 DB·기록에 쓰지 않는다). 이 PC(또는 집 안 주소)의 올라마로만 보낸다.
  두뇌가 바깥에서 도는 것(클라우드 모델)이면 그림을 보내지 않는다(잠금 CS-PRIV-01).
- 못 보면 못 본다고 두뇌에게 알리고, 이 PC 에 이미 있는 것 중 그림을 보는 두뇌 이름을 같이 준다. 내려받지도, 스스로 바꾸지도 않는다.
"""
from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import re
import secrets
import struct
import threading
import time
import zlib

KEY = "screen_eye"
SIDE = (1280, 720)
NEAR = 45                    # 이만큼(점) 안이면 맞힌 것
PIC_EST = 1300               # 1280×720 그림 한 장의 어림 토큰
REDO = 6 * 3600              # 못 본다·자리를 틀린다고 나온 것을 다시 재기까지(초)
AGAIN = 600                  # 대답을 못 들었을 때 다시 재기까지(초)
MARK_RX = re.compile(r"\[화면 그림 (e[0-9a-f]{12})\]")
ASK = "그림에 빨간 네모가 하나 있다. 그 네모 한가운데의 자리를 {\"x\": 숫자, \"y\": 숫자} 꼴로만 답하라. 그림은 가로 %d점, 세로 %d점이고 왼쪽 위가 0,0 이다. 그림이 안 보이면 {\"x\": -1, \"y\": -1}."


def test_png(x: int, y: int, half: int = 26) -> bytes:
    w, h = SIDE
    white, red = b"\xff\xff\xff", b"\xe0\x10\x10"
    plain = b"\0" + white * w
    band = b"\0" + white * (x - half) + red * (2 * half) + white * (w - x - half)
    raw = b"".join(band if abs(r - y) < half else plain for r in range(h))

    def part(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw, 6)) + part(b"IEND", b"")


def read_xy(t: str):
    """답에서 자리 하나. {"x":..,"y":..} · (x, y) · [x, y] 를 읽는다."""
    t = re.sub(r"<think>.*?</think>", "", str(t or ""), flags=re.S)
    n = r"(-?\d+(?:\.\d+)?)"
    m = re.search(r"[\"']?x[\"']?\s*[:=]\s*" + n + r"\D{1,12}?[\"']?y[\"']?\s*[:=]\s*" + n, t, re.I) or re.search(r"[\[(]\s*" + n + r"\s*,\s*" + n + r"\s*[\])]", t)
    return (float(m.group(1)), float(m.group(2))) if m else None


def judge(pairs: list) -> str:
    """[(정답, 답)] → "px" | "1000" | "off"(답은 하는데 자리가 틀림) | ""(못 봄). 빈 답·끊긴 답은 여기 오지 않는다(모름)."""
    w, h = SIDE
    if any(a is None or a[0] < 0 for _t, a in pairs):
        return ""
    near = lambda p, a: abs(p[0] - a[0]) <= NEAR and abs(p[1] - a[1]) <= NEAR      # noqa: E731
    if all(near(t, a) for t, a in pairs):
        return "px"
    if all(near(t, (a[0] * w / 1000, a[1] * h / 1000)) for t, a in pairs):
        return "1000"
    return "off"


def near_home(host: str) -> bool:
    h = str(host or "").strip("[]").lower()
    if h == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


class ScreenEye:
    def __init__(self, app, now):
        self.app, self.now = app, now
        self.lock = threading.Lock()
        self.pics: dict = {}            # 그림 번호 → b64 (기억 안에만, 셋까지)
        self.missed = {}                # 모델 → 대답을 못 들은 때
        self.told: set = set()          # 못 본다고 이미 알린 (대화, 모델)
        self._others = (0.0, "", [])

    # ---------------- 재기 ----------------
    def _post(self, path, body, timeout):
        c = self.app.upstream_conn()
        c.timeout = timeout
        try:
            c.request("POST" if body is not None else "GET", self.app.up_base + path, json.dumps(body).encode("utf-8") if body is not None else None, {"Content-Type": "application/json"})
            r = c.getresponse()
            data = r.read(8 * 1024 * 1024)
            return json.loads(data.decode("utf-8")) if r.status == 200 else None
        except (OSError, http.client.HTTPException, ValueError):
            return None
        finally:
            c.close()

    def _saved(self) -> dict:
        try:
            d = json.loads(self.app.db.get(KEY) or "{}")
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def state(self) -> dict:
        """{"see": bool, "unit": "px"|"1000"|"", "why": ""|"blind"|"far"|"unknown"}. 처음 한 번만 재고 모델 이름마다 기억한다."""
        model = str(self.app.cfg["model"])
        with self.lock:
            if not near_home(self.app.up_host):
                return {"see": False, "unit": "", "why": "far"}
            old = self._saved()
            if old.get("model") == model and (old.get("why") == "" and old.get("unit") != "off" or 0 <= self.now() - float(old.get("at") or 0) < REDO):      # 잘 본다는 것은 두고, 못 본다·틀린다는 것은 때가 지나면 다시 잰다
                return {k: old.get(k) for k in ("see", "unit", "why")}
            if time.time() - self.missed.get(model, 0) < AGAIN:
                return {"see": False, "unit": "", "why": "unknown"}
            st = self._measure(model)
            if st["why"] == "unknown":
                self.missed[model] = time.time()
            else:
                self.app.db.set(KEY, json.dumps(dict(st, model=model, at=self.now()), ensure_ascii=False))
            self.app.log("screen_eye", see=int(st["see"]), unit=st["unit"] or "-", why=st["why"] or "-")
            return st

    def _measure(self, model) -> dict:
        no = {"see": False, "unit": ""}
        d = self._post("/api/show", {"model": model, "name": model}, 5)
        if not isinstance(d, dict) or not isinstance(d.get("capabilities"), list):
            return dict(no, why="unknown")
        if d.get("remote_host") or d.get("remote_model"):
            return dict(no, why="far")
        if "vision" not in d["capabilities"]:
            return dict(no, why="blind")
        w, h = SIDE
        pairs = []
        for k in range(2):
            t = (80 + secrets.randbelow(300) + k * 700, 80 + secrets.randbelow(200) + (1 - k) * 330)
            # 실제로 붙일 때와 같은 꼴(도구 결과에 붙인 그림)로 잰다
            msgs = [{"role": "user", "content": "크롬 화면을 봐 줘."}, {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "browser_look", "arguments": {}}}]},
                    {"role": "tool", "tool_name": "browser_look", "content": ASK % (w, h), "images": [base64.b64encode(test_png(*t)).decode("ascii")]}]
            r = self._post("/api/chat", {"model": model, "messages": msgs, "stream": False, "think": False, "options": dict(self.app.gen_options(False), temperature=0, num_predict=400)}, 45)
            if not isinstance(r, dict) or not isinstance(r.get("message"), dict):
                return dict(no, why="unknown")
            said = str(r["message"].get("content") or "").strip()
            if not said or r.get("done_reason") == "length" and read_xy(said) is None:      # 빈 답·끊긴 답은 못 본 것이 아니라 모르는 것
                return dict(no, why="unknown")
            pairs.append((t, read_xy(said)))
        unit = judge(pairs)
        return {"see": bool(unit), "unit": unit, "why": "" if unit else "blind"}

    # ---------------- 붙이기 ----------------
    def ask_args(self, stop=None) -> dict:
        """재는 동안(두뇌마다 처음 한 번) 「그만」 하시면 바로 놓는다."""
        got: list = []
        th = threading.Thread(target=lambda: got.append(self.state()), daemon=True)
        th.start()
        while th.is_alive() and not (stop is not None and stop.is_set()):
            th.join(0.1)
        st = got[0] if got else {"see": False, "unit": ""}
        return {"_eye": True, "_unit": "1000" if st["unit"] == "1000" else "px"} if st["see"] else {}

    def take(self, sc: dict):
        """도구가 준 그림을 기억 안으로 옮기고 결과에서는 뺀다(기록·DB 로 새지 않게)."""
        e = sc.pop("eye", None)
        if not isinstance(e, dict) or not e.get("b64"):
            return
        k = "e" + secrets.token_hex(6)
        with self.lock:
            self.pics[k] = e["b64"]
            while len(self.pics) > 3:
                self.pics.pop(next(iter(self.pics)))
        sc["eye_id"], sc["eye_wh"] = k, [e.get("w"), e.get("h")]

    def line(self, cid, sc: dict) -> str:
        """그 화면 결과 맨 앞에 붙일 한 줄."""
        k = sc.get("eye_id")
        st = self._saved()
        if k:
            how = "자리(x·y)는 가로 0~1000, 세로 0~1000 비율로 적는다" if st.get("unit") == "1000" else "자리(x·y)는 가로 %s × 세로 %s 점인 이 그림의 점으로 적는다" % tuple(sc.get("eye_wh") or ("?", "?"))
            return f"[화면 그림 {k}] 지금 크롬 화면의 그림이 붙어 있다. {how}." + (" 재 보니 자리를 자주 틀린다 — 번호로 되는 것은 번호로 하고, 한 뒤에는 꼭 그림으로 확인한다." if st.get("unit") == "off" else "") + "\n"
        return ""

    def blind_line(self, cid) -> str:
        """그림을 못 보는 두뇌에게 대화마다 한 번."""
        model, st = str(self.app.cfg["model"]), self.state()
        if st["see"] or (int(cid), model, st["why"]) in self.told:
            return ""
        self.told.add((int(cid), model, st["why"]))
        if st["why"] == "unknown":
            return "(화면 그림을 볼 수 있는지 아직 확인하지 못했다. 지금은 번호 목록과 「그림판」 자리 줄로만 하고, 그림을 봤다고 말하지 않는다.)\n"
        if st["why"] == "far":
            return "(지금 두뇌는 이 PC 밖에서 돌아 화면 그림을 보내지 않았다. 번호 목록과 「그림판」 자리 줄로만 한다. 그림을 봤다고 말하지 않는다.)\n"
        o = self.others()
        return ("(지금 두뇌는 그림을 보지 못한다. 번호 목록과 「그림판」 자리 줄로만 하고, 그림을 봤다고 말하지 않는다. 눈으로 봐야 하는 일이면 본부장님께 그대로 말씀드린다: "
                + (f"「지금 두뇌는 그림을 못 봅니다. 이 PC 에 있는 {' · '.join(o)} 로 바꾸시면 볼 수 있습니다」" if o else "「지금 두뇌는 그림을 못 보고, 이 PC 에 그림을 보는 두뇌가 없습니다」") + ")\n")

    def others(self) -> list:
        """이 PC 에 이미 있는, 그림을 본다고 적힌 두뇌(셋까지). 이름만 읽고 켜지 않는다."""
        model = str(self.app.cfg["model"])
        if time.time() - self._others[0] < 600 and self._others[1] == model:
            return self._others[2]
        d, out, end = self._post("/api/tags", None, 5) or {}, [], time.time() + 8
        for m in (d.get("models") or [])[:40]:
            n = str((m or {}).get("name") or "")
            if not n or n == model or time.time() > end or len(out) >= 3:
                continue
            s = self._post("/api/show", {"model": n, "name": n}, 2) or {}
            if "vision" in (s.get("capabilities") or []) and "completion" in s["capabilities"] and not s.get("remote_host") and not s.get("remote_model"):
                out.append(n)
        self._others = (time.time(), model, out)
        return out

    def weight(self, messages) -> int:
        return PIC_EST if any(MARK_RX.search(m.get("content") or "") for m in messages or [] if m.get("role") == "tool") else 0

    def put(self, messages: list) -> list:
        """올라마로 보내기 바로 전: 가장 새 화면 그림 한 장만, 그 화면 글에 붙인다. 그림이 이미 없으면 줄을 지운다."""
        out, done = list(messages), False
        for i in range(len(out) - 1, -1, -1):
            m = out[i]
            c = m.get("content")
            x = MARK_RX.search(c) if m.get("role") in ("tool", "assistant") and isinstance(c, str) else None
            if not x:
                continue
            b = self.pics.get(x.group(1)) if not done and m["role"] == "tool" else None
            if b:
                out[i], done = dict(m, content=c.replace(x.group(0), "[화면 그림]"), images=[b]), True
            else:
                out[i] = dict(m, content=re.sub(re.escape(x.group(0)) + r"[^\n]*\n?", "", c))
        return out
