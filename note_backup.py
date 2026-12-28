# -*- coding: utf-8 -*-
"""메모장·인수인계 메모 백업(㉔) — 작업용 깃허브의 비공개 저장소 하나에 하루 한 번, 그리고 새 방으로 옮길 때.

기본은 꺼짐. 사용자이 메인 PC 화면에서 저장소를 적고 켜신(처음 한 번 ✅) 그 저장소에만 올린다. 저장소를 바꾸면 다시 켜셔야 한다.
올리기 직전마다 비공개인지 깃허브에 묻고, 공개이거나 확인이 안 되면 올리지 않는다. 열쇠·비밀번호·계좌·전화번호·메일 주소처럼 보이는 줄은 빼고 몇 줄인지만 알린다.
대화 기록 원문·그림·영상·기억·성격 문장은 올리지 않는다.
"""
import hashlib
import json
import os
import re
import threading
import time

import pw_words


HOLLOW = "인수인계 메모 — 비밀번호나 로그인 이야기가 있었거나, 없었다고 확인할 수 없는 방이라 내용은 올리지 않았습니다.\n"      # 그 방 자리에 올리는 한 줄(전에 올린 것이 있으면 이 글로 덮인다)


class NoteBackup:
    def __init__(self, app, sites):
        self.app, self.sites = app, sites          # sites = work_sites 모듈
        self.lock = threading.Lock()
        self.soon = False
        self.last_try = 0.0

    def state(self) -> dict:
        try:
            o = json.loads(self.app.db.get("note_backup") or "{}")
        except ValueError:
            o = {}
        return o if isinstance(o, dict) else {}

    def _put(self, **kw) -> dict:
        o = dict(self.state(), **kw)
        self.app.db.set("note_backup", json.dumps(o, ensure_ascii=False))
        return o

    def public(self) -> dict:
        o = self.state()
        return {k: o.get(k) for k in ("on", "repo", "at", "ok", "line", "cut", "files")}

    def turn(self, on: bool, repo=None) -> dict:
        """켜기 = 그 저장소로 허락하신 것. 켤 때 비공개인지 바로 확인한다. 돌려줌 public() 또는 SiteError."""
        if not on:
            self._put(on=False)
            return self.public()
        name = self.sites.repo_of(repo)
        self.sites.github_repo(self.app.work.http("github"), name, must_private=True)
        same = name.lower() == str(self.state().get("repo") or "").lower()
        self._put(on=True, repo=name, **({} if same else {"sig": "", "at": None, "day": "", "line": "", "ok": None, "cut": 0, "files": 0}))
        self.app.log("backup_on")
        self.soon = True
        return self.public()

    def files(self) -> tuple:
        """({자리: 바이트}, 뺀 수). 비밀번호나 로그인 이야기가 없다고 증명된 방의 메모만 내용을 올리고 나머지는 통째로 뺀다(self.skipped = 그런 방 수, 뺀 수에 함께 든다). 메모장에서 비밀번호·로그인 이야기라 뺀 줄은 self.talked 에 따로 센다."""
        app, src, cut = self.app, {}, 0
        self.skipped = self.talked = 0
        src["메모장.md"] = app.memo.markdown()
        d = app.rooms.dir
        for n in sorted(os.listdir(d))[-200:] if os.path.isdir(d) else []:
            if n.endswith(".md"):
                with open(os.path.join(d, n), "r", encoding="utf-8", errors="replace") as f:
                    src["인수인계/" + n] = f.read()
        keys, out = app._saved_keys() + [v for v in getattr(app.rooms, "said_values", list)() if len(v) >= 2], {}      # 이 PC 밖으로 나가는 글: 비밀번호 이야기가 든 줄과 적으신 값이 든 줄은 줄째 뺀다
        for p, t in src.items():
            if p.startswith("인수인계/") and (pw_words.private(t) or not self.proven(p)):
                self.skipped += 1
                cut += 1
                out[p] = HOLLOW.encode("utf-8")
                continue
            rows = []
            for line in t.splitlines():
                if self.sites.private_line(line) or any(k in line for k in keys) or app.redact_text(line) != line or line.startswith("- ") and app.browser.blank(line) != line:
                    cut += 1
                    continue
                if pw_words.private(line):
                    self.talked += 1
                    continue
                rows.append(line)
            out[p] = ("\n".join(rows) + "\n").encode("utf-8")
        return out, cut

    def proven(self, name: str) -> bool:
        """이 메모가 나온 방과 그 앞 방들에 비밀번호·로그인 이야기가 없다고 지금 증명되는가. 방 번호를 못 찾거나 볼 길이 없으면 아니다."""
        m, look = re.search(r"-방(\d+)-\d+\.md$", name), getattr(self.app.rooms, "clean", None)
        try:
            return bool(m and look and look(int(m.group(1))))
        except Exception as e:  # noqa — 못 보면 증명되지 않은 것
            self.app.log("backup_look", err=type(e).__name__)
            return False

    def run(self) -> dict:
        """지금 한 번. 실패해도 기록은 이 PC 에 그대로 있다."""
        with self.lock:
            st = self.state()
            if not st.get("on") or not st.get("repo"):
                return self.public()
            now, day = int(time.time()), time.strftime("%Y-%m-%d")
            self.soon, self.last_try = False, time.time()
            try:
                files, cut = self.files()
                sig = hashlib.sha256(json.dumps({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}, sort_keys=True).encode()).hexdigest()
                tail = (f" · 열쇠·계좌·전화번호처럼 보이는 {cut - self.skipped}줄은 뺐습니다" if cut > self.skipped else "") + (f" · 비밀번호나 로그인 이야기가 든 {self.talked}줄은 뺐습니다" if self.talked else "") + (f" · 비밀번호나 로그인 이야기가 없다고 확인하지 못한 방 {self.skipped}개는 내용을 뺐습니다" if self.skipped else "")
                cut += self.talked
                if sig == st.get("sig"):
                    self._put(at=now, day=day, ok=True, line="바뀐 것이 없어 올리지 않았습니다" + tail, cut=cut, files=len(files))
                    return self.public()
                self.sites.github_put(self.app.work.http("github"), st["repo"], files, "차선우 메모 백업 " + time.strftime("%Y-%m-%d %H:%M"), must_private=True)
                self._put(at=now, day=day, ok=True, sig=sig, line=f"파일 {len(files)}개를 올렸습니다" + tail, cut=cut, files=len(files))
                self.app.log("backup", ok=1, files=len(files), cut=cut)
            except self.sites.SiteError as e:
                self._put(at=now, day=day, ok=False, line=str(e)[:200])
                self.app.log("backup", ok=0)
            except Exception as e:  # noqa
                self._put(at=now, day=day, ok=False, line="백업하다가 멈췄습니다. 메모는 이 PC 에 그대로 있습니다.")
                self.app.log("backup", ok=0, err=type(e).__name__)
            return self.public()

    def moved(self, old, new):
        self.soon = True

    def tick(self):
        st = self.state()
        if not st.get("on"):
            return
        gap = time.time() - self.last_try
        if (self.soon and gap > 5) or (st.get("day") != time.strftime("%Y-%m-%d") and gap > 3600) or (st.get("ok") is False and gap > 3600):
            self.run()
