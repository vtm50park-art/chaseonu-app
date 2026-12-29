# -*- coding: utf-8 -*-
"""말씀 → 두뇌 → 도구 → 답."""
import json
import os
import http.client
import threading
import time
import unittest

import base
import brain as br


class Talk(base.House):
    tools = ("pc_hands", "files_read")

    def test_plain(self):
        self.brain.plan = lambda b: [{"think": "음"}, "반갑", "습니다"]
        c = self.talk("안녕")
        m = c["messages"][-1]
        self.assertEqual((m["role"], m["text"], m["think"], m["status"]), ("assistant", "반갑습니다", "음", "done"))
        self.assertEqual(c["title"], "안녕")

    def test_real_tools(self):
        """진짜 pc_run(리눅스 셸)과 read_file 을 한 번에 둘 부르고, 결과를 보고 답한다."""
        p = os.path.join(self.dir, "자료", "메모.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("사과는 세 개")

        def plan(b):
            _t, res = self.said(b)
            if not res:
                return ["볼게요.", {"call": ("pc_run", {"command": "echo 손-$((20+3))"})}, {"call": ("read_file", {"path": p})}]
            return ["답: " + " / ".join("23" if "손-23" in r["content"] else "세 개" if "사과는 세 개" in r["content"] else "?" for r in res)]
        self.brain.plan = plan
        m = self.talk("해 줘")["messages"][-1]
        self.assertEqual(m["text"], "볼게요.\n\n답: 23 / 세 개")
        self.assertEqual([(t["name"], t["state"]) for t in m["tools"]], [("pc_run", "done"), ("read_file", "done")])
        self.assertEqual(m["tools"][0]["at"], len("볼게요."))

    def test_many_turns(self):
        """횟수 제한 없음: 서른 번 이어 불러도 끝까지 간다."""
        def plan(b):
            n = sum(m["role"] == "tool" for m in b["messages"][1:])
            return [{"call": ("pc_run", {"command": f"echo {n}"})}] if n < 30 else ["서른 번 했습니다"]
        self.brain.plan = plan
        m = self.talk("계속")["messages"][-1]
        self.assertEqual((m["text"], len(m["tools"])), ("서른 번 했습니다", 30))

    def test_more_tools(self):
        """처음에 안 실은 도구는 open_tools 로 읽고 use_tool 로 부른다. 도구 목록은 끝까지 같다."""
        def plan(b):
            _t, res = self.said(b)
            return [{"call": ("open_tools", {"group": "home"})}] if not res else [{"call": ("use_tool", {"name": "learn_list", "args": {}})}] if len(res) == 1 else ["됨" if "아직 배운 것이 없습니다" in res[1]["content"] or "번 [" in res[1]["content"] else "안 됨"]
        self.brain.plan = plan
        n = len(self.brain.asked)
        self.assertEqual(self.talk("열어 봐")["messages"][-1]["text"], "됨")
        self.assertEqual(len({json.dumps(b["tools"]) for b in self.brain.asked[n:]}), 1)

    def test_spilled_calls(self):
        """글로 흘린 도구 부르기 세 꼴."""
        for raw in ('<tool_call>\n{"name": "pc_run", "arguments": {"command": "echo hi"}}\n</tool_call>', '{"name": "pc_run", "arguments": {"command": "echo hi"}}',
                    "<tool_call><function=pc_run><parameter=command>\necho hi\n</parameter></function></tool_call>"):
            with self.subTest(raw[:20]):
                self.brain.plan = lambda b: [raw[i:i + 5] for i in range(0, len(raw), 5)] if not self.said(b)[1] else ["끝"]
                m = self.talk("해")["messages"][-1]
                self.assertEqual((m["text"], m["tools"][0]["name"]), ("끝", "pc_run"))

    def test_not_a_call(self):
        """JSON 을 보여 주는 보통 답은 그대로 나온다."""
        raw = '설정은 이렇습니다: {"name": "값"} 끝. <b>굵게</b> 1 < 2'
        self.brain.plan = lambda b: list(raw)
        self.assertEqual(self.talk("보여 줘")["messages"][-1]["text"], raw)

    def test_drop_once(self):
        """두뇌가 끊기면 한 번 다시 이어 뒤를 잇는다."""
        left = [1]

        def plan(b):
            if left:
                left.pop()
                return ["앞부분 ", "!끊김"]
            return ["뒷부분"]
        self.brain.plan = plan
        m = self.talk("길게")["messages"][-1]
        self.assertEqual((m["text"], m["status"]), ("앞부분 뒷부분", "done"))

    def test_drop_twice(self):
        self.brain.plan = lambda b: ["!끊김"]
        m = self.talk("길게")["messages"][-1]
        self.assertEqual(m["status"], "error")
        self.assertIn("올라마를 켜신 뒤", m["error"])

    def test_empty_then_answer(self):
        left = [1]
        self.brain.plan = lambda b: [] if left and left.pop() else ["여기 있습니다"]
        self.assertEqual(self.talk("응?")["messages"][-1]["text"], "여기 있습니다")

    def test_runaway(self):
        """똑같은 토막이 12번 넘게 이어지면 그 생성만 끝낸다."""
        self.brain.plan = lambda b: ["좋습니다. "] + ["다시 말씀드립니다. "] * 4000
        m = self.talk("응")["messages"][-1]
        self.assertLess(m["text"].count("다시"), 60)
        self.assertEqual(m["status"], "done")
        self.assertFalse(br.runaway("---\n" * 20 + "표") or br.runaway("ㅋ" * 40) or br.runaway("| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |\n"))

    def test_stop(self):
        self.brain.plan = lambda b: [x for i in range(200) for x in (f"{i} ", {"wait": 0.02})]
        cid = self.talk("세어 줘", wait=False)
        self.until(lambda: "3 " in self.call("GET", f"/api/convs/{cid}")["messages"][-1]["text"])
        t = time.time()
        self.call("POST", f"/api/convs/{cid}/stop", {})
        self.until(lambda: not self.call("GET", f"/api/convs/{cid}")["busy"])
        self.assertLess(time.time() - t, 1.5)
        self.assertEqual(self.call("GET", f"/api/convs/{cid}")["messages"][-1]["status"], "stopped")

    def test_stop_tool(self):
        self.brain.plan = lambda b: [{"call": ("pc_run", {"command": "sleep 60"})}]
        cid = self.talk("기다려", wait=False)
        self.until(lambda: self.call("GET", f"/api/convs/{cid}")["messages"][-1]["tools"])
        time.sleep(0.5)
        self.call("POST", f"/api/convs/{cid}/stop", {})
        self.until(lambda: not self.call("GET", f"/api/convs/{cid}")["busy"], 15)

    def test_talk_while_busy(self):
        """답하는 중에 온 말씀도 놓치지 않고 이어서 답한다. 다른 방은 기다리지 않는다."""
        self.brain.plan = lambda b: [{"wait": 0.6}, "느린 답"] if "느리게" in self.said(b)[0] else ["빠른 답"]
        a = self.talk("느리게", wait=False)
        t = time.time()
        self.assertEqual(self.talk("다른 방")["messages"][-1]["text"], "빠른 답")
        self.assertLess(time.time() - t, 0.5)
        self.call("POST", f"/api/convs/{a}/send", {"text": "하나 더", "files": []})
        self.until(lambda: not self.call("GET", f"/api/convs/{a}")["busy"])
        self.assertEqual([m["text"] for m in self.call("GET", f"/api/convs/{a}")["messages"] if m["role"] == "assistant"], ["느린 답", "빠른 답"])

    def test_same_front(self):
        """두 번째 말씀의 앞부분은 첫 번째와 글자까지 같다(앞부분 재사용)."""
        self.brain.plan = lambda b: ["네"]
        n = len(self.brain.asked)
        c = self.talk("첫째 말씀")
        self.talk("둘째 말씀", c["id"])
        a, b = self.brain.asked[n], self.brain.asked[n + 1]
        self.assertEqual(a["messages"], b["messages"][:len(a["messages"])])
        self.assertEqual(json.dumps(a["tools"]), json.dumps(b["tools"]))
        self.assertNotRegex(a["messages"][0]["content"], r"\d시 \d\d분")
        self.assertRegex(a["messages"][-1]["content"], r"\d시 \d\d분")
        self.assertEqual((a["keep_alive"], a["options"]["num_ctx"]), (-1, 32768))

    def test_fast(self):
        """이 집이 더하는 시간: 말씀 → 두뇌, 두뇌 글자 → 화면. 각각 50ms 안."""
        marks = []

        def plan(b):
            for i in range(20):
                time.sleep(0.01)
                marks.append(time.perf_counter())
                yield f"글{i} "
        self.brain.plan = plan
        give, see = [], []
        for _ in range(5):
            cid = self.call("POST", "/api/convs", {})["id"]
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
            c.request("GET", f"/api/convs/{cid}/events", headers={"Cookie": self.cookie})
            r = c.getresponse()
            marks.clear()
            got = []

            def read():
                ev = ""
                while True:
                    ln = r.readline().decode().strip()
                    if ln.startswith("event: "):
                        ev = ln[7:]
                    elif ln.startswith("data: ") and ev == "text":
                        got.extend([time.perf_counter()] * json.loads(ln[6:])["delta"].count("글"))
                    if ev == "done" or not ln and r.closed:
                        return
            t = threading.Thread(target=read)
            t.start()
            n, t0 = len(self.brain.at), time.perf_counter()
            self.call("POST", f"/api/convs/{cid}/send", {"text": "안녕", "files": []})
            t.join(10)
            give.append((self.brain.at[n] - t0) * 1000)
            see += [(b - a) * 1000 for a, b in zip(marks, got)]
            c.close()
        give.sort(), see.sort()
        print(f"\n[잰 값] 말씀 → 두뇌: 가운데 {give[2]:.1f}ms · 가장 김 {give[-1]:.1f}ms | 두뇌 글자 → 화면: 가운데 {see[len(see) // 2]:.1f}ms · 95% {see[int(len(see) * .95)]:.1f}ms · 가장 김 {see[-1]:.1f}ms ({len(see)}개)")
        self.assertLess(give[2], 50)
        self.assertLess(see[int(len(see) * .95)], 50)
        s = self.call("GET", "/api/state")["brain"]["speed"]
        self.assertEqual(s["tps"], 40.0)
        self.assertIn("first_ms", s)

    def test_rejoin(self):
        """끊겼다 다시 붙으면 빠진 조각부터 이어진다. 여러 창이 같은 것을 본다."""
        self.brain.plan = lambda b: ["가", "나", "다"]
        c = self.talk("하나")
        evs = self.app.bus.wait(c["id"], 0, 0)
        k = next(i for i, e, d in evs if e == "text" and "나" in d)
        for head, path in (({"Last-Event-ID": str(k)}, ""), ({}, f"?after={k}")):
            h = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            h.request("GET", f"/api/convs/{c['id']}/events{path}", headers={"Cookie": self.cookie, **head})
            r, txt = h.getresponse(), ""
            while "event: done" not in txt:
                txt += r.readline().decode()
            self.assertIn('"다"', txt)
            self.assertNotIn('"나"', txt)
            h.close()

    def test_long_talk_fits(self):
        """아주 긴 도구 결과가 쌓여도 문맥 안에 들어가고, 말씀과 마지막 결과는 남는다."""
        left = list(range(12))

        def plan(b):
            return [{"call": ("pc_run", {"command": f"python3 -c \"print('줄{left.pop()} ' * 3000)\""})}] if left else ["끝"]
        self.brain.plan = plan
        old, self.app.cfg["num_ctx"] = self.app.cfg["num_ctx"], 8192
        try:
            c = self.talk("길게 쌓아 줘")
        finally:
            self.app.cfg["num_ctx"] = old
        b = self.brain.asked[-1]
        self.assertEqual(c["messages"][-1]["text"], "끝")
        self.assertLess(sum(map(br.size, b["messages"])), 8192)
        self.assertIn("길게 쌓아 줘", "".join(m["content"] for m in b["messages"] if m["role"] == "user"))
        self.assertEqual(b["messages"][-1]["role"], "tool")

    def test_photo(self):
        png = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
        r, d = self.raw("POST", "/api/files", png, {"X-Name": "%EC%82%AC%EC%A7%84.png"})
        f = json.loads(d)
        self.assertEqual((f["name"], f["kind"]), ("사진.png", "image"))
        self.brain.plan = lambda b: ["사진 받음" if b["messages"][-1].get("images") else "없음"]
        c = self.talk("이거 봐", files=[f["id"]])
        self.assertEqual(c["messages"][-1]["text"], "사진 받음")
        self.brain.caps = ["completion", "tools"]
        self.app.eng.caps.clear()
        try:
            self.assertEqual(self.talk("이거 봐", files=[f["id"]])["messages"][-1]["text"], "없음")
        finally:
            self.brain.caps = ["completion", "tools", "vision"]
            self.app.eng.caps.clear()


if __name__ == "__main__":
    unittest.main()
