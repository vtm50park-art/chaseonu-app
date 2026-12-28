# -*- coding: utf-8 -*-
"""영상 카드의 사실 표시(⑳) — 끊긴 뒤 이어 본 것인지 처음부터인지 · 같은 장면으로 잰 빠른 시험용/화질용 시간.

숫자는 이 PC 에서 「나란히」 로 실제로 뽑아 잰 것만 적는다(같은 그림·같은 글·같은 시드·같은 길이). 잰 적이 없으면 아무 숫자도 적지 않는다.
이 그림 엔진(ComfyUI)은 끊긴 단계부터 이어 뽑는 기능이 없다. 앱만 껐다 켜진 것이면 엔진이 계속 뽑고 있으므로 이어서 받는다.
"""
import json
import os
import time

import boss_notes

GOING = "앱이 다시 켜져, 엔진이 뽑던 영상을 이어서 보는 중입니다"
KEPT = "앱이 껐다 켜졌지만 엔진이 계속 뽑고 있어 이어서 받았습니다"
AGAIN = "엔진 쪽에서 끊겨 이어 뽑을 수 없습니다 · 다시 만들면 처음부터입니다"


def path(app) -> str:
    return os.path.join(os.path.abspath(app.cfg["data_dir"]), boss_notes.DIR, "영상시간.json")


def took(sec) -> str:
    s = int(round(float(sec)))
    return f"{s}초" if s < 60 else f"{s // 60}분 {s % 60}초" if s < 3600 else f"{s // 3600}시간 {s % 3600 // 60}분"


def _row(app, hid, name, text):
    r = app.db.one("SELECT plan FROM hand_actions WHERE id=?", (hid,))
    try:
        plan = json.loads(r["plan"] or "{}")
    except (TypeError, ValueError):
        return
    rows = [x for x in plan.get("rows") or [] if x[0] != name]
    plan["rows"] = rows + ([[name, text]] if text else [])
    app.db.x("UPDATE hand_actions SET plan=? WHERE id=?", (json.dumps(plan, ensure_ascii=False), hid))


def line(e: dict) -> str:
    """잰 기록 하나 → 카드에 적을 한 줄."""
    f, b = e.get("빠른 시험용") or {}, e.get("화질용") or {}
    if not f.get("초") or not b.get("초"):
        return ""
    st = lambda x: f"({x['단계']}단계)" if x.get("단계") else ""  # noqa: E731
    x = float(b["초"]) / float(f["초"])
    return f"빠른 시험용 {took(f['초'])}{st(f)} · 화질용 {took(b['초'])}{st(b)}" + (f" · 빠른 쪽이 {x:.1f}배 빠름" if x > 1 else "")


def known(app, ratio, seconds) -> str:
    """같은 비율·같은 길이로 전에 재 둔 것이 있으면 한 줄(없으면 빈 글)."""
    o = boss_notes.read_json(path(app))
    e = (o if isinstance(o, dict) else {}).get(f"{ratio} {float(seconds):g}초")
    t = line(e) if isinstance(e, dict) else ""
    return f"{t} ({time.strftime('%m/%d', time.localtime(e.get('때') or 0))} 이 PC 에서 잼)" if t else ""


def begin(app, row, back: bool):
    if back:
        _row(app, row["id"], "이어 보기", GOING)


def after(app, row, args: dict, res: dict, back: bool) -> dict:
    """영상 카드가 끝남 → 사실 줄을 카드에 붙이고, 나란히 둘 다 나왔으면 걸린 시간을 적어 둔다."""
    try:
        if not back:
            learn(app, args, res)
        if back:
            _row(app, row["id"], "이어 보기", KEPT if res["ok"] else AGAIN if "이어 찾지 못했습니다" in str(res.get("text")) else "")
        vs = (res.get("sc") or {}).get("videos") or []
        if args.get("modes") and res["ok"] and not back and len(vs) == 2 and all(v.get("took") for v in vs):
            steps = (json.loads(app.db.one("SELECT plan FROM hand_actions WHERE id=?", (row["id"],))["plan"] or "{}") or {}).get("steps") or {}
            e = {str(v.get("label")): {"초": round(float(v["took"]), 1), "단계": steps.get(str(v.get("label")))} for v in vs}
            t = line(e)
            if t:
                o = boss_notes.read_json(path(app))
                o = o if isinstance(o, dict) else {}
                o[f"{args.get('ratio')} {float(args.get('seconds') or 0):g}초"] = dict(e, 때=int(time.time()))
                boss_notes.write_json(path(app), o)
                _row(app, row["id"], "같은 장면 시간", t)
                res = dict(res, text=res["text"] + f"\n같은 장면으로 잰 시간: {t}. 모델 읽는 시간까지 든 값이라 먼저 뽑은 쪽이 조금 길 수 있습니다.")
    except Exception as e:  # noqa — 표시를 못 붙여도 영상은 그대로 나간다
        app.log("video_speed_error", err=type(e).__name__)
    return res


# ---------------- 17판: 컷 하나에 걸린 시간(여러 컷 영상의 시작 카드에 「약 ○분」) ----------------
def _cuts_path(app) -> str:
    return os.path.join(os.path.abspath(app.cfg["data_dir"]), "컷시간.json")


def learn(app, args: dict, res: dict):
    """한 편이 끝날 때마다 이 PC 의 엔진에서 실제로 걸린 초를 적는다(종류·길이마다 마지막 다섯 번)."""
    vs = (res.get("sc") or {}).get("videos") or []
    if not res.get("ok") or args.get("modes") or args.get("video") or args.get("finish") or not vs or not vs[-1].get("took") or not args.get("seconds"):
        return
    o = boss_notes.read_json(_cuts_path(app))
    o = o if isinstance(o, dict) else {}
    k = f"{args.get('mode')} {float(args['seconds']):g}"
    o[k] = (o.get(k) or [])[-4:] + [round(float(vs[-1]["took"]), 1)]
    boss_notes.write_json(_cuts_path(app), o)


def guess(app, mode: str, seconds: float) -> float:
    """그 길이의 컷 하나에 걸릴 초 — 이 PC 에서 잰 것이 있을 때만(가장 가까운 길이에서 길이만큼 늘려 어림). 없으면 0."""
    o = boss_notes.read_json(_cuts_path(app))
    got = []
    for k, v in (o if isinstance(o, dict) else {}).items():
        m, _, s = k.partition(" ")
        try:
            if m == mode and v and float(s) > 0:
                got.append((abs(float(s) - seconds), float(s), sorted(float(x) for x in v)[len(v) // 2]))
        except (TypeError, ValueError):
            continue
    if not got:
        return 0.0
    _d, s, t = min(got)
    return t * seconds / s
