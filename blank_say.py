# -*- coding: utf-8 -*-
"""결정 45: 글도 그림도 카드도 없이 끝난 답(화면의 「(빈 답)」).

같은 물음을 딱 한 번만 더 받고(생각 끔, 도구는 앞과 같게), 그래도 비면 쉬운 한 줄과 [다시 보내기] 를 남긴다.
돈 나가는 도구가 이미 돈 말씀이면 다시 받지 않는다. 기록에는 까닭 이름과 숫자만 — 대화 글은 적지 않는다.
"""
from __future__ import annotations

import json

LINE = "답이 오지 않았습니다."
DID = "시키신 일을 하다가 답이 끊겼습니다. 누르시면 처음부터 다시 합니다."      # 이미 한 일이 두 번 될 수 있음을 단추 앞에서
GOING = "하던 일을 이어서 합니다."
PHOTO = "보낸 것을 다시 봐 줘"
ANSWERS = ("hand", "model_find", "brain_table", "say_again", "video_offer", "model_offer", "browser", "task_block", "task_done")      # 글이 없어도 이것이 답이다


def shown(state, chips) -> bool:
    """사용자께 답이 될 것이 하나라도 있나."""
    return bool("".join(state["content"]).strip()) or any(c.get("type") in ANSWERS or c.get("type") == "tool_result" and c.get("images") for c in chips)


def why(state, calls) -> str:
    """방금 받은 것이 왜 비었나 — 이름만."""
    r = state.get("raw") or {}
    if calls:
        return "tool_ignored"                    # 도구를 쓸 수 없는 차례에 또 도구만 부름
    if r.get("same"):
        return "same"                            # 바로 앞 말과 같아 버림
    if r.get("end") == "length":
        return "length"
    if not r.get("end"):
        return "cut"                             # 「끝」 표시 없이 닫힘
    if r.get("text"):
        return "filtered"                        # 글은 왔는데 빈칸뿐이거나 거름에서 모두 빠짐
    return "think_only" if r.get("think") else "nothing"


def paid(app, cid, user_id) -> bool:
    """이 말씀으로 돈 나가는 도구가 이미 돌았나."""
    return bool(app.db.one("SELECT 1 FROM paid_once WHERE conv_id=? AND opened_at>=(SELECT created_at FROM messages WHERE id=?) LIMIT 1", (int(cid), int(user_id))))


def chip(app, user_id, did: bool) -> dict:
    """[다시 보내기] 가 달린 한 줄. 사진·영상만 보내신 말씀도 그대로 다시 가게 말씀 번호를 같이 둔다."""
    m = app.db.one("SELECT content, images FROM messages WHERE id=?", (int(user_id),))
    return dict({"type": "say_again", "text": DID if did else LINE, "say": m["content"] if m["content"].strip() else PHOTO, "btn": "다시 보내기"},
                **({"of": int(user_id)} if m["images"] else {}))


def files(app, cid, mid) -> list:
    """다시 보내신 말씀에 붙어 있던 사진·영상."""
    if isinstance(mid, bool) or not isinstance(mid, int):
        return []
    m = app.db.one("SELECT images FROM messages WHERE id=? AND conv_id=? AND role='user'", (mid, int(cid)))
    try:
        return json.loads(m["images"] or "[]") if m else []
    except ValueError:
        return []
