# -*- coding: utf-8 -*-
"""차선우 크롬 프로필 자리 — 메인 PC 화면의 설정 칸에서 붙여 넣고 저장한다.

- 값은 앱 기록(data 의 settings 표)에 둔다. 새 판으로 앱 파일이나 config.json 을 바꿔 끼워도 남고, 이 값이 config.json 보다 먼저다.
- 저장하기 전에 자리만 본다(mcp/chrome_profile.py 의 규칙). 막힌 자리·없는 자리는 까닭 한 줄을 돌려주고 저장하지 않는다. 폴더 안은 읽지 않는다.
"""
from __future__ import annotations

KEY = "browser_profile_dir"
WHY = {"own": "이 자리는 크롬이 바깥 조종을 막아 둔 기본 자리라 쓸 수 없습니다. 「처음 자리로」 를 누르시고, 크롬 손이 여는 창에서 사이트마다 한 번 로그인해 주세요.",
       "missing": "이 컴퓨터에 그런 폴더가 없습니다. 차선우 크롬 창에서 「프로필 경로」 를 다시 복사해 붙여 넣어 주세요.",
       "unlike": "크롬 프로필로 보이지 않는 자리라 저장하지 않았습니다. 차선우 크롬 창에서 「프로필 경로」 줄을 다시 복사해 붙여 넣어 주세요."}


class BrowserPlace:
    def __init__(self, app, cp):
        self.app, self.cp, self.t = app, cp, app.cfg["tools"]
        self.first = self.t["browser_profile_dir"], bool(self.t.get("_browser_profile_new", True))      # config.json(또는 기본값)의 자리
        v = str(app.db.get(KEY) or "")
        if v:
            self._use(v, False)

    def _use(self, v, new):
        self.t["browser_profile_dir"], self.t["_browser_profile_new"] = v, new

    def public(self) -> dict:
        return {"path": self.t["browser_profile_dir"], "mine": bool(self.app.db.get(KEY)), "first": self.first[0]}

    def save(self, v) -> str:
        """저장. 돌려줌 = 저장하지 않은 까닭 한 줄 또는 빈 글(저장함). 빈 값이면 처음 자리로."""
        v = self.cp.clean(v)
        if v:
            root, name = self.cp.split(v)
            if len(v) > 400 or any(ord(c) < 32 for c in v) or not self.cp.absolute(root):
                return "폴더 자리로 읽히지 않습니다. C:\\ 로 시작하는 「프로필 경로」 줄을 그대로 붙여 넣어 주세요."
            why = self.cp.problem(root, name, False)
            if why:
                return WHY[why]
        if (v or self.first[0]) == self.t["browser_profile_dir"] and bool(v) == bool(self.app.db.get(KEY)):
            return ""
        self.app.db.set(KEY, v)
        self._use(*((v, False) if v else self.first))
        self.app.hub.drop_client("browser_hands")        # 열려 있던 크롬 손 창은 닫고, 다음에 여실 때 새 자리로
        self.app.log("browser_place", mine=int(bool(v)))
        return ""
