# -*- coding: utf-8 -*-
"""56판 — 기록 줄에 시각을 적을지. 사용자이 언제 쓰셨는지 기록으로 알 수 없게 한다.

- 시각을 적는 것: 앱 켜짐(start) · 꺼짐(stop) · 오류 줄뿐. 고치는 데 필요하다.
- 나머지는 모두 시각 자리에 「-」. 말씀하실 때 생기는 줄만 골라 빼면, 새로 생긴 줄 하나를 빠뜨려도 같은 것을 알 수 있으므로 거꾸로 「적을 것」 을 정해 둔다.
- 시각 없는 줄의 값에 든 때(그림 이름의 20261228_101530, 지금과 가까운 초 단위 숫자)도 가린다. 다른 숫자 칸은 그대로 둔다.
"""
from __future__ import annotations

import re
import time

OFF = "-"
_KEEP = {"start", "stop", "connector_dead", "connector_rejected", "bridge_net", "hand_unknown_commit"}
_BAD = re.compile(r"_(?:error|failed|broken|warn)$")
_OK0 = {"engine_start", "config_save", "backup"}      # 이 줄들은 ok=0 이면 오류다
_NEVER = {"req", "tool", "hand", "bridge_call"}       # 말씀·손 작업마다 생긴다 — 실패했어도 시각은 적지 않는다(실패한 요청은 req_error 줄이 따로)
_STAMP = re.compile(r"(?<!\d)20\d{6}[-_T]?\d{4,6}(?!\d)|(?<!\d)20\d\d-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?\S*)?")
_EPOCH = re.compile(r"(?<![\d.])\d{10}(?:\d{3})?(?![\d.])")


def timed(event: str, fields: dict) -> bool:
    if event in _NEVER:
        return False
    return event in _KEEP or bool(_BAD.search(event)) or bool(fields.get("err")) or event in _OK0 and str(fields.get("ok")) in ("0", "False")


def hide(t: str) -> str:
    """값에 든 날짜·시각을 가린다."""
    def ep(m):
        n = int(m.group(0)[:10])
        return "{때}" if abs(n - time.time()) < 400 * 86400 else m.group(0)
    return _EPOCH.sub(ep, _STAMP.sub("{때}", t))


def head(event: str, fields: dict, fmt: str = "%Y-%m-%dT%H:%M:%S%z") -> tuple:
    """(시각 자리에 적을 것, 값을 가리는 함수)."""
    return (time.strftime(fmt), str) if timed(event, fields) else (OFF, hide)
