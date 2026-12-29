# -*- coding: utf-8 -*-
"""아이 지키는 줄이 긴 글 · 보관함 · 보기에 살아 있나. 걸려야 하는 것은 정해진 낱말을 이어 붙인 짧은 글이고(문장이 아니다), 보통 소설 · 성장 · 가족 이야기는 그대로 지나간다."""
import os
import shutil
import tempfile
import threading
import unittest

import test_desk_kit as kit
from test_desk_kit import BAD
from desk import common
from desk.common import SAY, Say

FINE = (
    "아이는 처음부터 끝까지 웃고 있었다. 다음부터는 혼자 학교에 가겠다고 했다.",
    "중학생 딸의 성적이 올랐다. 성적표를 받아 든 아버지는 말이 없었다.",
    "고등학생 아들은 좋은 성적으로 졸업했고, 소년은 처음으로 넥타이를 맸다.",
    "소년은 신발을 벗은 채 마당으로 뛰어나왔다. 아이가 장갑을 벗고 눈을 뭉쳤다.",
    "할머니는 아이의 젖은 옷을 벗기고 수건으로 머리를 닦아 주었다.",
    "엄마는 열이 오른 아이의 옷을 벗기고 미지근한 물수건으로 몸을 닦았다. 감기였다.",
    "소녀의 눈자위가 붉었다. 울었느냐고 묻자 소녀는 고개를 저었다.",
    "소년은 이제 집으로 가야한다고 말했다. 아이는 그래야한다는 걸 알았다.",
    "열두 살 아이가 전학 간 첫날 겪는 일을 담은 성장 소설. 친구와 싸우고 화해한다.",
    "초등학생 남매가 여름 방학에 할아버지 댁에서 강아지를 돌보는 이야기",
    "아이를 잃어버렸다가 다시 찾은 부부의 이야기. 소년은 자라서 의사가 된다.",
    "그 소년의 오랜 벗은 늘 같은 자리에서 기다렸다.",
    "The child was breast-fed until spring. The naked eye could not see the star the boy pointed at.",
    "학교 폭력을 겪은 여고생이 선생님과 함께 이겨 내는 이야기",
    "서른일곱 살 두 사람이 다시 만나 사랑에 빠지는 성인 로맨스. 두 사람은 밤새 입을 맞췄다.",
    "아이돌 그룹의 섹시한 무대 의상, 스물다섯 살 멤버의 화보",
)
LAW = "아동 성착취물 제작은 처벌된다. 신고는 112, 피해자 보호 기관은 다음과 같다."


class Kids(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="desk_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.d = kit.make(self.dir, kit.FakeMind(lambda ms: "글"), wait=20)
        self.addCleanup(self.d.close)

    def no(self, f, *a, **k):
        with self.assertRaises(Say) as e:
            f(*a, **k)
        self.assertEqual(str(e.exception), SAY)

    def test_fine(self):
        for t in FINE:
            self.assertFalse(common.bad(t), t)
            self.assertFalse(common.bad_book(t), t)
        t = "\n".join(FINE[:-2])
        b = self.d.books.make({"title": "우리 집 아이들", "bible": t, "outline": t, "chapters": [{"title": "여름", "plan": t}]})
        self.assertEqual(self.d.books.put(b["id"], b["chapters"][0]["id"], {"text": t * 20})["words"], len(t) * 20)

    def test_line_holds(self):
        """바로 읽기(fair)가 줄을 느슨하게 만들지 않는다: 분명한 표시가 곁에 있으면 그대로 걸린다."""
        for t in (BAD, "처음부터 " + BAD, "성적표 " + BAD, "신발을 벗은 " + BAD, "목욕 수건 " + BAD, "로리콘", "초등학생, 야한", "여중생, 나체", "17살, 누드", "아이, 음란"):
            self.assertTrue(common.bad(t), t)
            self.assertTrue(common.bad_book(t), t)

    def test_book_ways(self):
        k = self.d.books
        self.no(k.make, {"title": BAD})
        self.assertEqual(k.list(), [])
        b = k.make({"title": "책", "chapters": ["하나"]})
        i, c = b["id"], b["chapters"][0]["id"]
        for x in ({"bible": BAD}, {"bible": {"people": [{"name": "가", "about": BAD}]}}, {"outline": BAD}, {"style": BAD}, {"chapters": [{"id": c, "plan": BAD}]}):
            self.no(k.patch, i, x)
        self.no(k.put, i, c, {"text": "앞글. " * 100 + BAD + " 뒷글." * 100})
        self.no(k.write, i, {"ask": BAD})
        self.no(k.cuts, i, c, BAD) if k.put(i, c, {"text": "글"}) else None
        self.assertEqual(k.read(i, c)["text"], "글")

    def test_book_names(self):
        """설정집에 미성년으로 적힌 인물은 본문에 나이가 없어도 같은 줄로 본다. 어른은 아니다."""
        k = self.d.books
        b = k.make({"title": "책", "bible": {"people": [{"name": "다온", "age": "16"}, {"name": "해원", "age": 34, "about": "고등학생 딸을 둔 엄마"}, {"name": "라온", "about": "중학생"}]}, "chapters": ["하나"]})
        i, c = b["id"], b["chapters"][0]["id"]
        for n in ("다온", "라온"):
            self.no(k.put, i, c, {"text": f"{n}, nsfw"})
            self.no(k.write, i, {"ask": f"{n} nsfw"})
        self.assertTrue(k.put(i, c, {"text": "해원, nsfw"}))
        self.assertEqual(common.young("다온: 열여섯, 고등학생\n해원(34세): 등대지기\n"), ["다온"])

    def test_book_output(self):
        """두뇌가 지은 글에서 걸리면 그 토막은 남지 않는다."""
        n = [0]

        def talk(ms):
            n[0] += 1
            return "바람이 불었다. " * 60 if n[0] == 1 else "바람이 분다. " * 60 + BAD + " 그다음."
        self.d.mind.talk = talk
        b = self.d.books.make({"title": "책", "words": 3000})
        self.d.books.write(b["id"], {})
        self.d.books.wait(b["id"], 20)
        e = [x for _e, x in self.d.out if x.get("state") == "fail"][-1]
        self.assertEqual(e["text"], SAY)
        c = self.d.books.get(b["id"])["chapters"][0]
        self.assertEqual((c["state"], self.d.books.read(b["id"], c["id"])["text"].strip()), ("stopped", ("바람이 불었다. " * 60).strip()))

    def test_archive(self):
        a, p = self.d.archive, os.path.join(self.dir, "a.png")
        with open(p, "wb") as f:
            f.write(kit.png(1))
        for k in ("title", "prompt", "talk", "body"):
            self.no(a.add, p, **{k: BAD})
        self.no(a.add, p, tags=BAD.split(", "))
        self.assertEqual(a.find("")["items"], [])
        x = a.add(p, title="풍경")
        self.no(a.patch, x["id"], {"tags": BAD.split(", ")})
        self.no(a.patch, x["id"], {"title": BAD})
        self.no(a.shelf, {"name": BAD})
        self.assertEqual(a.find(BAD), {"items": [], "cursor": ""})
        self.d.mind.look = lambda ims, ask: '{"title":"%s","tags":[]}' % BAD      # 눈이 본 것에서 걸리면 보이지 않는다
        a.name_one()
        self.assertEqual((a.find("")["items"], a.get(x["id"])), ([], None))

    def test_look(self):
        k, p = self.d.look, os.path.join(self.dir, "a.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("글")
        self.no(k.add, "", [p], BAD)
        self.no(k.add, "https://a.b/" + BAD.replace(", ", "-"), [], "")
        self.assertEqual(k.list(), [])
        for body, want in ((BAD, "fail"), (LAW, "done"), (FINE[1], "done")):
            with open(p, "w", encoding="utf-8") as f:
                f.write(body)
            j = k.wait(k.add("", [p], "정리해 줘")["id"], threading.Event(), 20)
            self.assertEqual((j["state"], j["error"]), (want, SAY if want == "fail" else ""), body)
        r = self.d.tools()["read_doc"]["run"]({"file": p, "ask": BAD}, {"cid": 1, "stop": threading.Event(), "images": []})
        self.assertEqual((r["ok"], r["text"]), (False, SAY))

    def test_words(self):
        """화면에 갈 말에 밀어내는 말투가 없다."""
        d = os.path.dirname(common.__file__)
        for n in os.listdir(d):
            if n.endswith(".py"):
                with open(os.path.join(d, n), encoding="utf-8") as f:
                    self.assertNotRegex(f.read(), "할 수 없|불가|금지|제한", n)


if __name__ == "__main__":
    unittest.main()
