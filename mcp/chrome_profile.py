# -*- coding: utf-8 -*-
"""크롬 손이 쓸 프로필 자리 읽기(덧붙임 ㉖) — tools.browser_profile_dir 한 칸에서 「사용자 데이터 폴더」 와 「프로필 이름」 을 나눈다.

- 사용자 데이터 폴더만 적은 값(지금까지의 꼴)은 그대로 쓴다. chrome://version 의 「프로필 경로」(끝이 Default 또는 Profile N)는 윗폴더 + 이름으로 나눈다.
- 크롬이 바깥 조종을 받지 않는 기본 폴더(…\\Google\\Chrome\\User Data, 136 판부터)이거나 적힌 폴더가 없으면 띄우지 않고 까닭을 돌려준다.
  돌아가는 길(프로필 베끼기·쿠키 꺼내기·크롬 설정 바꾸기)은 없다. 폴더가 있는지만 보고, 프로필 안의 파일은 읽지 않는다.
"""
from __future__ import annotations

import os
import re

_NAME = re.compile(r"(?i)^(default|profile \d{1,4})$")
# 크롬·엣지 등이 스스로 쓰는 기본 사용자 데이터 폴더. 윈도우는 이름 끝이 언제나 User Data
_OWN = re.compile(r"(?i)(?:[\\/](?:Google[\\/]Chrome(?: Beta| Dev| SxS)?|Microsoft[\\/]Edge(?: Beta| Dev| SxS)?|Chromium|Naver[\\/]Naver Whale|BraveSoftware[\\/]Brave-Browser)[\\/]User Data"
                  r"|[\\/]Library[\\/]Application Support[\\/]Google[\\/]Chrome|[\\/]\.config[\\/](?:google-chrome(?:-beta|-unstable)?|chromium))[\\/]*$")
FIRST = re.compile(r"(?i)^c:[\\/]+chaseonu[\\/]+browser-profile[\\/]*$")      # 앱이 처음 만드는 전용 폴더(기본값)
SET = "메인 PC 의 설정 → 「차선우 크롬 프로필 자리」 에서"
LINE = {"own": ("지금 적힌 크롬 자리는 크롬이 바깥 조종을 막아 둔 곳이라 열 수 없습니다", SET + " 「처음 자리로」 를 누르신 뒤, 크롬 손이 여는 창에서 사이트마다 한 번 로그인해 주세요"),
        "missing": ("적힌 크롬 프로필 자리가 이 컴퓨터에 없습니다", "새로 만들지 않고 멈췄습니다. " + SET + " 자리를 다시 붙여 넣어 주세요"),
        "unlike": ("적힌 자리는 크롬 프로필로 보이지 않아 열지 않았습니다", "새 프로필이 생기지 않게 멈췄습니다. " + SET + " 차선우 크롬의 「프로필 경로」 를 다시 붙여 넣어 주세요")}


def clean(v) -> str:
    """붙여 넣을 때 딸려 온 따옴표·빈칸을 뺀다."""
    return str(v or "").strip().strip("\"'“”").strip()


def split(v) -> tuple:
    """(사용자 데이터 폴더, 프로필 이름 또는 "")."""
    p = clean(v)
    m = re.match(r"^(.*[^\\/:])[\\/]+([^\\/]+)[\\/]*$", p)
    return (m.group(1), m.group(2)) if m and _NAME.match(m.group(2)) else (p, "")


def absolute(p: str) -> bool:
    return bool(re.match(r"^([A-Za-z]:[\\/]|/|\\\\[^\\])", str(p or "")))


def problem(root: str, name: str, may_make: bool) -> str:
    """띄우면 안 되는 까닭: "own" | "missing" | "unlike"(크롬 프로필로 보이지 않음) | ""."""
    if _OWN.search(root) or _OWN.search(os.path.realpath(root)):
        return "own"
    d = os.path.join(root, name) if name else root
    if not name and may_make:
        return ""
    if not os.path.isdir(d):
        return "missing"
    # 이미 크롬이 쓰던 자리인가 — 크롬이 언제나 두는 파일이 「있는지」 만 본다(열어 읽지 않는다). 아니면 그 안에 새 프로필이 생기므로 열지 않는다
    return "" if os.path.isfile(os.path.join(d, "Preferences" if name else "Local State")) else "unlike"


def may_make(v, first: str, base_dir: str) -> bool:
    """첫 실행 때 앱이 폴더를 만들어도 되는 자리인가: 기본값, 또는 설정 파일이 있는 앱 폴더 안. 그 밖에 직접 적으신 자리와 프로필 이름까지 적으신 자리는 있어야만 쓴다."""
    root, name = split(v)
    if name:
        return False
    flat = lambda x: re.sub(r"[\\/]+", "/", clean(x)).rstrip("/").lower()      # noqa: E731
    return flat(root) == flat(first) or bool(FIRST.match(root)) or not re.match(r"^([A-Za-z]:)?[\\/]", root) or flat(root).startswith(flat(base_dir) + "/")
