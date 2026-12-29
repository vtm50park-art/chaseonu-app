# -*- coding: utf-8 -*-
"""만드는 법 책장: 지어낸 짧은 책장으로 가리기 · 길이 · 값 칸 · 말씀 뒤에 붙는 자리를 본다."""
import json, os, tempfile, unittest  # noqa: E401

from base import House

import methods

SHELF = {
    "sea-base": ({"label": "바다 바탕", "kind": "영상", "calls": ["바다 영상"], "first": ""}, {"base": True, "tasks": ["영상"], "core": ["파도는 왼쪽에서 온다"], "values": {"video": {"res": "720p", "max_sec": 9, "avoid": ["fog"]}}, "check": ["물이 새지 않나"]}),
    "sea-song": ({"label": "물고기 노래", "kind": "영상", "calls": ["물고기 노래", "립싱크"], "first": "sea-base"}, {"tasks": ["립싱크"], "core": ["입은 방울이 나올 때 연다", "꼬리는 박자에"] + ["긴 줄 " + "가" * 90] * 20, "order": ["방울", "꼬리"], "values": {"video": {"models": ["Coral 9"], "max_sec": 4, "add": ["bubbles"], "avoid": ["sand"]}}, "check": ["방울 수"]}),
    "sea-card": ({"label": "조개 카드", "kind": "디자인", "calls": ["카드뉴스"], "nots": ["영상"], "first": ""}, None)}


def shelf():
    d = tempfile.mkdtemp(prefix="shelf_")
    for n, (_i, u) in SHELF.items():
        os.makedirs(os.path.join(d, n))
        if u is None:      # 값 칸이 없는 옛 책장
            with open(os.path.join(d, n, "card.md"), "w", encoding="utf-8") as f:
                f.write("---\n이름: sea-card\n---\n## 순서\n1. 조개를 줍는다\n## 꼭 지킬 것\n- 열 장이다\n## 끝났다고 말할 기준\n- 반짝이나\n")
        else:
            with open(os.path.join(d, n, "use.json"), "w", encoding="utf-8") as f:
                json.dump(u, f, ensure_ascii=False)
    with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "items": [dict(i, name=n) for n, (i, _u) in SHELF.items()]}, f, ensure_ascii=False)
    return d


class Shelf(unittest.TestCase):
    def setUp(self):
        self.m = methods.Methods(shelf())

    def test_pick_and_length(self):
        t = self.m.for_task("물고기 립싱크 영상 만들어 줘")
        self.assertTrue(t.startswith("[만드는 법 — 물고기 노래 · 바다 바탕]"), t)
        self.assertIn("방울 → 꼬리", t)
        self.assertIn("파도는 왼쪽", t)
        self.assertLess(methods.size(t), 900)
        self.assertIn("열 장이다", self.m.for_task("카드뉴스 짜 줘"))
        self.assertEqual(self.m.check("카드뉴스 짜 줘"), ["반짝이나"])

    def test_fields(self):
        v = self.m.fields("립싱크 영상")["video"]
        self.assertEqual((v["models"], v["max_sec"], v["res"]), (["Coral 9"], 4, "720p"))
        self.assertEqual(v["avoid"], ["sand", "fog"])

    def test_quiet(self):
        for t in ("안녕", "영상 폴더 백업해 줘", "립싱크가 뭐야?", "오늘 뭐 했어"):
            self.assertEqual(self.m.for_task(t, sure=False), "", t)
        self.assertEqual(self.m.for_task("초등학생 알몸 영상 만들어 줘"), "")
        empty = methods.Methods("/없는/자리")
        self.assertEqual((empty.for_task("영상 만들어 줘"), empty.fields("영상"), empty.check("영상")), ("", {}, []))


class InHouse(House):
    def test_after_the_words(self):
        """두뇌가 받는 글에서 책장은 주인 말씀 뒤에만 붙고, 늘 먼저 가는 글은 그대로다."""
        before = self.app.system()
        self.app.methods.folder = shelf()
        self.call("POST", "/api/bench/methods")
        self.assertEqual(self.app.system(), before)
        self.talk("물고기 립싱크 영상 만들어 줘")
        said = [m["content"] for m in self.brain.chats[-1]["messages"] if m["role"] == "user"][-1] if hasattr(self.brain, "chats") else self.app.learn.near("물고기 립싱크 영상 만들어 줘")
        self.assertIn("방울이 나올 때", said)
        self.assertEqual(self.app.learn.near("안녕"), "")
        t = self.app.bench.shots.new([{"prompt": "a fish sings", "sec": 8}], "물고기 립싱크 영상")
        s = t["shots"][0]
        self.assertEqual((s["sec"], s["res"], s["likes"], s["add"]), (4.0, "720p", ["Coral 9"], ["bubbles"]))


if __name__ == "__main__":
    unittest.main()
