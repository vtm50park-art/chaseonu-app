# -*- coding: utf-8 -*-
"""긴 글: 10만 자 넘게 이어 쓰기 · 문맥 예산 · 끊김과 이음매 · 판 되돌리기 · 고친 곳만 · 내보내기."""
import io
import os
import re
import shutil
import tempfile
import threading
import time
import unittest
import zipfile
from xml.etree import ElementTree as ET

import test_desk_kit as kit
from desk import books, docs, export
from desk.common import Say, tokens

WHO = ("하준", "서연", "민호", "은재")
DID = ("창문을 열었다", "편지를 접었다", "강가로 걸었다", "불을 껐다", "문고리를 잡았다", "물잔을 내려놓았다", "계단을 세었다")


def line(n) -> str:
    """번호가 든 문장 하나. 번호로 빠짐과 겹침을 센다."""
    return f"{n}번째 바람이 불 때 {WHO[n % 4]}은 {DID[n % 7]}. "


class Writer:
    """이어 쓰는 가짜 두뇌: 받은 원문의 마지막 번호 다음부터 쓴다. 가끔 앞 문장을 다시 적고, 길이에 걸려 문장 가운데서 끊기고, 연결도 끊긴다."""

    def __init__(self, ctx, end_at=0):
        self.ctx, self.end_at, self.n, self.big, self.down = ctx, end_at, 0, 0, set()

    def __call__(self, ms):
        s, u = ms[0]["content"], ms[1]["content"]
        self.big = max(self.big, tokens(s) + tokens(u))
        if "간추리는" in s:
            f = re.findall(r"(\d+)번째 바람", u)
            return f"요약 {f[0]}부터 {f[-1]}까지."
        if "줄여 적는" in s:
            return "여덟 장 묶음."
        self.n += 1
        got = re.findall(r"(\d+)번째 바람이 불 때 \S+ [^.]+\. ?", u.split("[바로 앞 원문")[-1].split("\n---\n")[0]) if "[바로 앞 원문" in u else []
        k = int(got[-1]) if got else 0
        start = max(1, k - 2) if self.n % 3 == 0 and k > 3 else k + 1      # 세 번에 한 번은 앞 세 문장을 다시 적는다
        t = "".join(line(i) for i in range(start, k + 40))
        if self.n in self.down:
            return t[:len(t) // 2], "down"
        if self.n % 2:
            return t[:-9], "length"
        return t


def nums(t):
    return [int(x) for x in re.findall(r"(\d+)번째 바람", t)]


class Books(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="desk_")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def desk(self, mind):
        d = kit.make(self.dir, mind)
        self.addCleanup(d.close)
        return d

    def write(self, d, i, **b):
        d.books.write(i, b)
        self.assertTrue(d.books.wait(i, 55))
        return [x for e, x in d.out if e == "book" and x.get("state") in ("done", "fail", "stopped")][-1]

    # ---------------------------------------------------------------- 길게
    def test_100k(self):
        """열두 장, 10만 자 넘게. 번호가 하나도 빠지거나 겹치지 않고, 두뇌에 넘긴 글은 늘 기억 길이 안이다."""
        w = Writer(8192)
        w.down = {7, 31, 32}
        m = kit.FakeMind(w, ctx=8192)
        d = self.desk(m)
        k = d.books
        people = [{"name": f"인물{n}", "age": 30 + n, "about": "긴 설명 " * 60, "talk": "짧게 말한다"} for n in range(40)]
        b = k.make({"title": "바람의 책", "bible": {"people": people, "world": "섬 " * 500, "rules": ["배는 밤에 뜨지 않는다"]}, "outline": "줄거리 " * 2000, "words": 9000, "style": "짧은 문장. " * 300, "chapters": [{"title": f"{n + 1}장 바람", "plan": "장면 " * 200} for n in range(12)]})
        w0 = d.mind.asked
        for _ in range(12):
            e = self.write(d, b["id"], chapter="next")
            self.assertEqual(e["state"], "done", e)
        whole = "".join(c["text"] for c in k.chapters(b["id"]))
        self.assertGreater(len(whole), 100_000)
        got = nums(whole)
        self.assertEqual(got, list(range(1, len(got) + 1)))
        for x in re.findall(r"\d+번째 바람[^\n]*?\. ?", whole)[:50]:
            self.assertIn(x.strip(), line(nums(x)[0]))
        self.assertTrue(all(tokens(q[0]["content"]) + tokens(q[1]["content"]) + n <= 8192 * 0.97 for q, n in w0), max(tokens(q[0]["content"]) + tokens(q[1]["content"]) + n for q, n in w0))
        g = k.get(b["id"])
        self.assertTrue(all(c["state"] == "done" and c["sum"] for c in g["chapters"]))
        last = [q[1]["content"] for q, _n in w0 if "작가" in q[0]["content"]][-1]
        self.assertTrue("[지난 장]" in last and "11장" in last and "배는 밤에 뜨지 않는다" in last)

    def test_far(self):
        """예순 장짜리: 가까운 장은 온전한 요약, 먼 장은 여덟 장씩 묶은 요약. 몫을 넘지 않는다."""
        m = kit.FakeMind(lambda ms: "묶음 요약이다. " * 20 if "줄여 적는" in ms[0]["content"] else "장 요약이다. " * 40)
        d = self.desk(m)
        k = d.books
        b = k.make({"title": "예순 장", "chapters": [f"장{n}" for n in range(60)]})
        for c in b["chapters"]:
            d.db.x("UPDATE chapters SET text='글', state='done' WHERE id=?", (c["id"],))
        t = {"book": b["id"], "chapter": None, "part": "body", "stop": threading.Event(), "note": ""}
        k._sums(t, k.row(b["id"]), 60)
        n = len(m.asked)
        k._sums(t, k.row(b["id"]), 60)
        self.assertEqual((n, len(m.asked)), (67, 67))      # 장 60 + 묶음 7, 두 번째는 다시 묻지 않는다
        x = k._past(k.row(b["id"]), k.chapters(b["id"]), 3000)
        self.assertLess(tokens(x), 3000)
        self.assertTrue(x.startswith("1~8장: ") and "60장 장59" in x and x.index("33~40장") < x.index("60장"))

    def test_names_first(self):
        """설정집이 길어도 이번 글에 나온 인물이 먼저 실린다."""
        bible = {"people": [{"name": f"인물{n}", "about": "설명 " * 40} for n in range(80)] + [{"name": "해원", "about": "왼손잡이"}]}
        t = books.bible_text(bible, "해원은 웃었다", 600)
        self.assertTrue(t.split("\n")[1].startswith("- 해원 · 왼손잡이"))
        self.assertLess(tokens(t), 600)

    # ---------------------------------------------------------------- 끊김 · 이음매
    def test_stop_and_go(self):
        """멈춰도 쓴 데까지 남고, 이어 쓰면 이음매에 겹침과 빠짐이 없다. 껐다 켜도 같다."""
        w = Writer(8192)
        m = kit.FakeMind(ctx=8192)
        d = self.desk(m)
        b = d.books.make({"title": "멈춤", "words": 6000})

        def slow(ms):
            r = w(ms)
            if "작가" not in ms[0]["content"]:
                return r
            t = r[0] if isinstance(r, tuple) else r
            return Slow(t)
        m.talk = slow
        d.books.write(b["id"], {})
        end = time.time() + 10
        while time.time() < end and d.books.get(b["id"])["chapters"][0]["words"] < 500:
            time.sleep(0.02)
        d.books.stop(b["id"])
        self.assertTrue(d.books.wait(b["id"], 10))
        c = d.books.get(b["id"])["chapters"][0]
        t = d.books.read(b["id"], c["id"])["text"]
        self.assertTrue(c["state"] == "stopped" and len(t) >= 500 and line(1000)[:0] == "")
        self.assertEqual(nums(t), list(range(1, len(nums(t)) + 1)))
        d.db.x("UPDATE chapters SET state='run'")      # 쓰다가 집이 꺼진 것처럼
        d.close()
        d = self.desk(m)
        self.assertEqual(d.books.get(b["id"])["chapters"][0]["state"], "stopped")
        m.talk = w
        self.assertEqual(self.write(d, b["id"])["state"], "done")
        t = d.books.read(b["id"], c["id"])["text"]
        n = nums(t)
        self.assertEqual(n, list(range(1, len(n) + 1)))
        self.assertGreater(len(t), 5000)

    def test_seam(self):
        ov, tail = books.overlap, "그는 문을 열었다. 바람이 들어왔다. 서연이 고개를 들었다."
        self.assertEqual(ov(tail, "서연이 고개를 들었다. 그리고 웃었다."), " 그리고 웃었다.")
        self.assertEqual(ov(tail, "바람이  들어왔다.\n서연이 고개를 들었다. 그리고"), " 그리고")
        self.assertEqual(ov(tail, "서연이 천천히 고개를 들었다. 그리고 웃었다.").strip(), "그리고 웃었다.")
        self.assertEqual(ov(tail, "창밖은 어두웠다."), "창밖은 어두웠다.")
        j = books.Joint(tail)
        self.assertEqual(j.feed("(이어서)\n창밖은") + j.rest(), " 창밖은")
        self.assertEqual(books.Joint("그가 걸", False).feed("어왔다." + "가" * 500)[:4], "어왔다.")
        self.assertEqual(books.joint("“가자.”", "“어디로?”"), "\n\n“어디로?”")
        self.assertEqual(books.whole("끝났다. 그런데 그는"), "끝났다.")
        self.assertEqual(books.unloop("시작. " + "또 그랬다. " * 13).count("또 그랬다"), 1)
        self.assertEqual(books.tail_overlap("새 글이다. 뒤의 문장이다.", "뒤의 문장이다. 계속"), len("뒤의 문장이다."))

    def test_end_mark(self):
        """<끝> 은 본문에 남지 않고 거기서 장이 닫힌다."""
        m = kit.FakeMind(lambda ms: line(1) * 60 + "<끝> 여기까지입니다." if "작가" in ms[0]["content"] else "요약")
        d = self.desk(m)
        b = d.books.make({"title": "끝", "words": 1500})
        self.assertEqual(self.write(d, b["id"])["state"], "done")
        t = d.books.read(b["id"], d.books.get(b["id"])["chapters"][0]["id"])["text"]
        self.assertNotRegex(t, "끝|여기까지")
        self.assertNotRegex("".join(x.get("delta") or "" for e, x in d.out if e == "book"), "<|끝")

    def test_down_for_good(self):
        """엔진이 내내 꺼져 있으면 쓴 데까지 남기고 무엇을 하면 되는지 한 줄."""
        n = [0]

        def talk(ms):
            n[0] += 1
            return (line(1) + line(2) + "세 번째 문장은 반", "down") if n[0] == 1 else ("", "down")
        d = self.desk(kit.FakeMind(talk))
        b = d.books.make({"title": "끊김"})
        e = self.write(d, b["id"])
        self.assertEqual(e["state"], "fail")
        self.assertIn("다시 누르면 이어 씁니다", e["text"])
        c = d.books.get(b["id"])["chapters"][0]
        self.assertEqual(d.books.read(b["id"], c["id"])["text"], (line(1) + line(2)).strip())

    # ---------------------------------------------------------------- 판
    def test_versions(self):
        m = kit.FakeMind(lambda ms: "새로 쓴 글이다. " * 100 if "작가" in ms[0]["content"] else "요약")
        d = self.desk(m)
        k = d.books
        b = k.make({"title": "판", "chapters": [{"title": "하나"}], "words": 1000})
        c = b["chapters"][0]["id"]
        k.put(b["id"], c, {"text": "처음 글"})
        k.put(b["id"], c, {"text": "둘째 글"})
        k.put(b["id"], c, {"text": "셋째 글"})      # 이어 고친 것은 한 판
        self.assertEqual([v["head"] for v in k.versions(b["id"], c)], ["처음 글"])
        self.write(d, b["id"], chapter=c, part="again")
        vs = k.versions(b["id"], c)
        self.assertEqual([v["head"] for v in vs], ["셋째 글", "처음 글"])
        self.assertIn("새로 쓴", k.read(b["id"], c)["text"])
        self.assertEqual(k.back(b["id"], c, vs[1]["id"])["text"], "처음 글")
        self.assertIn("새로 쓴", k.versions(b["id"], c)[0]["head"])      # 되돌리기 전 글도 남는다

    def test_fix_only(self):
        a, x, z = "앞 문단은 그대로 남는다.\n\n", "여기는 어색한 문장 이다.", "\n\n뒤 문단도 그대로 남는다."
        d = self.desk(kit.FakeMind(lambda ms: "앞 문단은 그대로 남는다. 여기는 매끄러운 문장이다. 뒤 문단도 그대로 남는다."))
        b = d.books.make({"title": "고침", "chapters": [{"title": "하나"}]})
        c = b["chapters"][0]["id"]
        d.books.put(b["id"], c, {"text": a + x + z})
        e = self.write(d, b["id"], chapter=c, part="fix", ask="매끄럽게", **{"from": len(a), "to": len(a + x)})
        self.assertEqual(d.books.read(b["id"], c)["text"], a + "여기는 매끄러운 문장이다." + z)
        self.assertEqual(e["fixed"]["text"], "여기는 매끄러운 문장이다.")

    def test_frame(self):
        """설정집 · 줄거리 · 장면표 · 앞뒤 맞춤 · 컷 표."""
        def talk(ms):
            s = ms[0]["content"]
            if "설정집을 짓는" in s:
                return '```json\n{"people":[{"name":"해원","age":"31","about":"등대지기","talk":"존댓말"}],"world":"남쪽 섬","threads":[{"text":"꺼진 등대","open":true}]}\n```'
            if "뼈대" in s:
                return '{"outline":"등대가 꺼지고 다시 켜진다.","chapters":[{"title":"꺼진 밤","plan":"등대가 꺼진다"},{"title":"찾는 사람","plan":"배가 온다"}]}'
            if "장면표를 짜는" in s:
                return "1. 등대 밤 — 해원이 불을 켜려 한다"
            if "편집자" in s:
                return '[{"where":"해원이 스무 살","why":"설정집에는 서른한 살","how":"나이를 고친다"}]'
            if "감독" in s:
                return '[{"sec":4,"shot":"전신","camera":"다가감","light":"달빛","color":"푸른색","what":"해원이 계단을 오른다","say":"","prompt":"a woman climbing lighthouse stairs"},{"sec":"x","what":"등대","prompt":"lighthouse"}]'
            return "요약"
        d = self.desk(kit.FakeMind(talk))
        k = d.books
        b = k.make({"title": "등대", "bible": {"rules": ["비가 오면 배가 뜨지 않는다"]}})
        for p in ("bible", "outline"):
            self.assertEqual(self.write(d, b["id"], part=p)["state"], "done")
        g = k.get(b["id"])
        self.assertEqual((g["bible"]["people"][0]["name"], g["bible"]["rules"], [c["title"] for c in g["chapters"]]), ("해원", ["비가 오면 배가 뜨지 않는다"], ["꺼진 밤", "찾는 사람"]))
        c = g["chapters"][0]["id"]
        self.write(d, b["id"], part="plan", chapter=c)
        self.assertIn("해원이 불을", k.read(b["id"], c)["plan"])
        k.put(b["id"], c, {"text": "해원이 스무 살 되던 해였다. " + "그는 천천히 고개를 들었다. " * 9})
        e = self.write(d, b["id"], part="check")
        self.assertEqual((e["found"][0]["from"], e["repeats"][0]["text"]), (0, "그는 천천히 고개를"))
        self.assertEqual(k.checked(b["id"])["found"], e["found"])
        r = k.cuts(b["id"], c)["cuts"]
        self.assertEqual(([x["n"] for x in r], r[1]["start"], r[0]["prompt"]), ([1, 2], 4.0, "a woman climbing lighthouse stairs"))

    def test_edit_while_writing(self):
        gate = threading.Event()

        def talk(ms):
            gate.wait(10)
            return line(1) * 80
        d = self.desk(kit.FakeMind(talk))
        b = d.books.make({"title": "함께", "words": 1000})
        c = d.books.write(b["id"], {})["chapter"]
        for f in (lambda: d.books.put(b["id"], c, {"text": "손"}), lambda: d.books.write(b["id"], {})):
            with self.assertRaises(Say):
                f()
        d.books.put(b["id"], c, {"title": "제목은 된다"})
        gate.set()
        self.assertTrue(d.books.wait(b["id"], 20))
        self.assertEqual(d.books.read(b["id"], c)["title"], "제목은 된다")

    def test_order(self):
        d = self.desk(kit.FakeMind())
        b = d.books.make({"title": "차례", "chapters": ["가", "나", "다"]})
        a = [c["id"] for c in b["chapters"]]
        b = d.books.patch(b["id"], {"chapters": [{"id": a[2]}, {"title": "새 장"}, {"id": a[0], "title": "가2"}]})
        self.assertEqual([c["title"] for c in b["chapters"]], ["다", "새 장", "가2", "나"])
        self.assertTrue(d.books.drop(b["id"]) and d.books.list() == [] and d.books.restore(b["id"]) and len(d.books.list()) == 1)

    # ---------------------------------------------------------------- 내보내기
    def test_export(self):
        d = self.desk(kit.FakeMind())
        b = d.books.make({"title": "별 & <달>", "chapters": ["첫 장", "둘째 장"]})
        for n, c in enumerate(b["chapters"]):
            d.books.put(b["id"], c["id"], {"text": f"{n + 1}장의 글 & “따옴표”.\n\n둘째 문단 <꺾쇠>.\x07"})
        p = {}
        for f in ("docx", "epub", "txt"):
            r = d.books.export(b["id"], f)
            p[f] = d.files.get(r["file"]["id"])["path"]
            self.assertTrue(r["file"]["url"].startswith("/media/"))
        t = "\n".join(x["text"] for x in docs.open_doc(p["docx"])["pages"])
        self.assertTrue("# 첫 장" in t and "2장의 글 & “따옴표”." in t and "둘째 문단 <꺾쇠>." in t)
        with zipfile.ZipFile(p["epub"]) as z:
            self.assertEqual((z.infolist()[0].filename, z.infolist()[0].compress_type), ("mimetype", 0))
            for n in z.namelist():
                if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
                    ET.parse(io.BytesIO(z.read(n)))
        with open(p["txt"], encoding="utf-8-sig") as f:
            self.assertIn("둘째 장\n\n2장의 글", f.read())
        with self.assertRaises(Say):
            d.books.export(b["id"], "hwp")
        self.assertEqual(d.archive.find("별 달", "doc")["items"][0]["title"], "별 & <달>")

    @unittest.skipUnless(export.chrome() and kit.PDF, "크롬이나 pypdfium2 가 없음")
    def test_pdf(self):
        d = self.desk(kit.FakeMind())
        b = d.books.make({"title": "인쇄", "chapters": ["첫 장", "둘째 장"]})
        for c in b["chapters"]:
            d.books.put(b["id"], c["id"], {"text": "한 문단이다. " * 400})
        r = d.books.export(b["id"], "pdf")
        x = docs.open_doc(d.files.get(r["file"]["id"])["path"])
        self.assertGreater(len(x["pages"]), 4)
        self.assertRegex(re.sub(r"\s", "", x["pages"][1]["text"]), "첫장한문단이다")


class Slow(list):
    """한 토막씩 천천히 나오는 글."""

    def __init__(self, t):
        super().__init__([t[i:i + 20] for i in range(0, len(t), 20)])

    def __iter__(self):
        for x in super().__iter__():
            time.sleep(0.01)
            yield x


if __name__ == "__main__":
    unittest.main()
