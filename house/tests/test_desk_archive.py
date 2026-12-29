# -*- coding: utf-8 -*-
"""보관함: 자리 찾기 · 같은 파일 한 번 · 이름표 · 말로 찾기 · 1만 개 빠르기 · 휴지통 · 책꽂이."""
import json
import os
import shutil
import tempfile
import time
import unittest

import test_desk_kit as kit
from desk import archive
from desk.common import Say, grams, js


class Archive(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="desk_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def desk(self, mind=None):
        d = kit.make(self.dir, mind or kit.FakeMind())
        self.addCleanup(d.close)
        return d

    def pic(self, n):
        p = os.path.join(self.dir, f"원본{n}.png")
        with open(p, "wb") as f:
            f.write(kit.png(n))
        return p

    def test_place(self):
        d = self.desk()
        a = d.archive
        at = time.mktime((2026, 12, 3, 9, 0, 0, 0, 0, -1))
        x = a.add(self.pic(1), title="빨간 드레스: 런웨이?", tool="그림", prompt="red dress runway", at=at)
        p = a.get(x["id"])["path"]
        self.assertEqual(os.path.relpath(p, d.root).replace("\\", "/"), "사진/2026-12/2026-12-03_빨간_드레스_런웨이_1.png")
        self.assertTrue(os.path.samefile(p, os.path.join(self.dir, "원본1.png")))      # 자리를 두 번 쓰지 않는다
        shutil.copy(self.pic(1), os.path.join(self.dir, "베낀 것.png"))
        y = a.add(os.path.join(self.dir, "베낀 것.png"), tags=["무대"])
        self.assertEqual((y["id"], y["tags"]), (x["id"], ["무대"]))
        self.assertEqual(sum(len(f) for _r, _d, f in os.walk(d.root)), 1)
        z = a.add(self.pic(2), title="사진", origin="got", at=at)
        self.assertIn(os.path.join("받은 것", "2026-12"), a.get(z["id"])["path"])

    def test_naming(self):
        """한가할 때 보는 눈이 제목 · 이름표를 붙이고 파일 이름도 따라간다. 손으로 고친 제목은 그대로다."""
        m = kit.FakeMind(look=lambda ims, ask: '{"title":"밤 골목의 우산","line":"비 오는 골목에 우산 쓴 사람","tags":["비","우산","네온"],"who":["해원"],"scene":"밤 골목"}')
        d = self.desk(m)
        a = d.archive
        x, y = a.add(self.pic(3), prompt="alley"), a.add(self.pic(4), prompt="alley 2")
        a.patch(y["id"], {"title": "내가 붙인 제목"})
        self.assertTrue(a.name_one() and a.name_one())
        self.assertFalse(a.name_one())
        g = a.get(x["id"])
        self.assertEqual((g["title"], g["line"], g["tags"], g["named"]), ("밤 골목의 우산", "비 오는 골목에 우산 쓴 사람", ["비", "우산", "네온"], True))
        self.assertTrue("밤_골목의_우산" in g["path"] and os.path.isfile(g["path"]))
        self.assertEqual(a.get(y["id"])["title"], "내가 붙인 제목")
        s = {(x["kind"], x["name"]): x["count"] for x in a.shelves()}
        self.assertEqual(s, {("who", "해원"): 2, ("scene", "밤 골목"): 2})
        self.assertEqual({r["id"] for r in a.find("비 오는 골목 우산 사진")["items"]}, {x["id"], y["id"]})

    def test_words(self):
        now = time.mktime((2026, 12, 29, 15, 0, 0, 0, 0, -1))      # 화요일
        day = lambda y, m, d: time.mktime((y, m, d, 0, 0, 0, 0, 0, -1))      # noqa: E731
        h = archive.hear("지난주에 만든 빨간 드레스 런웨이 영상 찾아 줘", now)
        self.assertEqual((h["rest"], h["kinds"], h["span"]), ("빨간 드레스 런웨이", ["video"], [day(2026, 12, 21), day(2026, 12, 28)]))
        h = archive.hear("어제 받은 계약서 문서 어디 있어?", now)
        self.assertEqual((h["kinds"], h["got"], h["span"]), (["doc"], True, [day(2026, 12, 28), day(2026, 12, 29)]))
        self.assertIn("계약서", h["rest"])
        self.assertEqual(archive.hear("11월에 그린 고양이 그림 보여 줘", now)["span"], [day(2026, 11, 1), day(2026, 12, 1)])
        self.assertEqual(archive.hear("12월 3일 사진", now)["span"], [day(2026, 12, 3), day(2026, 12, 4)])
        self.assertEqual(archive.hear("3일 전 음악", now)["span"], [day(2026, 12, 26), day(2026, 12, 27)])
        self.assertEqual(archive.hear("비 오는 거리의 사람", now)["rest"], "비 오는 거리 사람")
        self.assertEqual(archive.hear("그림자 놀이", now)["kinds"], [])      # 「그림」 이 아니다
        self.assertEqual(archive.days("2026-12", now), [day(2026, 12, 1), day(2027, 1, 1)])

    def test_find_10000(self):
        """1만 개에서 말로 찾기: 맞는 것이 맨 앞, 0.2초 안쪽(넉넉히 1초)."""
        d = self.desk()
        a, color, cloth, place, kinds = d.archive, ("빨간", "파란", "하얀", "검은", "노란"), ("드레스", "코트", "셔츠", "치마"), ("런웨이", "골목", "바다", "카페", "숲"), ("image", "video", "audio", "text", "doc")
        now, rows = int(time.time()), []
        for n in range(1, 10001):
            t = f"{color[n % 5]} {cloth[n % 4]} {place[n % 7 % 5]}"
            rows.append(("INSERT INTO items(id,sha,path,kind,title,tags,prompt,named,at) VALUES(?,?,?,?,?,?,?,1,?)", (n, str(n), f"/없음/{n}.png", kinds[n % 3], t, js([color[n % 5]]), f"프롬프트 {n} photo of {place[n % 5]} " * 4, now - n * 600)))
            rows.append(("INSERT INTO item_words(rowid,title,tags,body) VALUES(?,?,?,?)", (n, " ".join(grams(t)), " ".join(grams(color[n % 5])), " ".join(grams(f"프롬프트 {n} photo of {place[n % 5]} " * 4)))))
        rows.append(("INSERT INTO items(id,sha,path,kind,title,tags,named,at) VALUES(20000,'z','/없음/z.mp4','video','은색 우주복 런웨이','[\"은색\"]',1,?)", (now - 8 * 86400,)))
        rows.append(("INSERT INTO item_words(rowid,title,tags,body) VALUES(20000,?,?,'')", (" ".join(grams("은색 우주복 런웨이")), " ".join(grams("은색")))))
        d.db.many(rows)
        slow = 0
        for q, want in (("빨간 드레스 런웨이 영상 찾아 줘", "빨간 드레스 런웨이"), ("은색 우주복 입은 영상", "은색 우주복 런웨이"), ("검은 코트 골목 사진", "검은 코트 골목")):
            t0 = time.perf_counter()
            r = a.find(q)["items"]
            slow = max(slow, time.perf_counter() - t0)
            self.assertTrue(r and set(want.split()) <= set(r[0]["title"].split()), (q, r[:2]))
            self.assertEqual({x["kind"] for x in r}, {"video" if "영상" in q else "image"})
        self.assertEqual(len(a.find("은색 우주복")["items"]), 1)
        t0 = time.perf_counter()
        one, two = a.find("", "image"), None
        two = a.find("", "image", cursor=one["cursor"])
        slow = max(slow, (time.perf_counter() - t0) / 2)
        self.assertTrue(len(one["items"]) == 40 and not {x["id"] for x in one["items"]} & {x["id"] for x in two["items"]})
        self.assertLess(slow, 1.0)
        self.assertEqual(a.find("도무지 없는 낱말")["items"], [])

    def test_meaning(self):
        """뜻 모델이 있으면 글자가 달라도 찾는다. 없으면 그냥 된다."""
        m = kit.FakeMind()
        near = {"강아지": [1, 0.1, 0], "개": [0.95, 0.2, 0], "자동차": [0, 0, 1]}
        m.vecs = lambda t: next((v for k, v in near.items() if k in t), [0, 1, 0])
        d = self.desk(m)
        x = d.archive.add(self.pic(1), title="강아지 산책")
        d.archive.add(self.pic(2), title="자동차 경주")
        self.assertEqual(d.archive.find("개 노는 모습")["items"], [])
        m.model = "embed"
        for _ in range(3):
            d.archive.name_one()
        self.assertEqual([r["id"] for r in d.archive.find("개 노는 모습")["items"]], [x["id"]])

    def test_trash(self):
        d = self.desk()
        a = d.archive
        x = a.add(self.pic(1), title="버릴 것")
        p = a.get(x["id"])["path"]
        self.assertTrue(a.trash(x["id"]))
        self.assertEqual((a.find("버릴")["items"], len(a.find("", gone=True)["items"]), os.path.exists(p)), ([], 1, False))
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "원본1.png")))
        self.assertTrue(a.trash(x["id"], True))
        self.assertTrue(os.path.exists(a.get(x["id"])["path"]) and a.find("버릴")["items"])
        self.assertFalse(a.trash(x["id"], True))

    def test_shelf(self):
        d = self.desk()
        a = d.archive
        ids = [a.add(self.pic(n), title=f"컷 {n}")["id"] for n in range(1, 4)]
        s = a.shelf({"name": "봄 화보", "items": ids[:2]})["id"]
        self.assertEqual([(x["name"], x["count"]) for x in a.shelves()], [("봄 화보", 2)])
        a.shelf({"id": s, "add": [ids[2]], "drop": [ids[0]], "name": "여름 화보"})
        self.assertEqual({x["id"] for x in a.find(shelf=str(s))["items"]}, set(ids[1:]))
        self.assertEqual({x["id"] for x in a.find("여름 화보")["items"]}, set(ids[1:]))      # 책꽂이 이름으로도 찾힌다
        self.assertEqual(a.get(ids[1])["shelves"][0]["name"], "여름 화보")
        a.shelf({"id": s, "off": True})
        self.assertEqual(a.shelves(), [])

    def test_told(self):
        d = self.desk()
        p = kit.pdf(os.path.join(self.dir, "계약.pdf"), ["글"])
        x = d.archive.add(p, origin="got")
        d.archive.told(p, "보증금 이야기가 든 임대차 계약")
        self.assertEqual([r["id"] for r in d.archive.find("임대차 보증금")["items"]], [x["id"]])
        with self.assertRaises(Say):
            d.archive.add(os.path.join(self.dir, "없음.png"))
        json.dumps(d.archive.get(x["id"]))


if __name__ == "__main__":
    unittest.main()
