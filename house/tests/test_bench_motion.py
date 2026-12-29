# -*- coding: utf-8 -*-
"""움직이는 글자: 켜진 집에서 놓고 → 색을 바꾸고 → 컷 위에 겹쳐 내보내고 → 장면을 눈 대신 수로 본다. 크롬(또는 엣지)이 있어야 돈다."""
import json, shutil, unittest  # noqa: E401

from base import House
from test_bench_house import FF, look, mk

from bench.motion import film

try:
    CHROME = film.chrome({})
except Exception:  # noqa
    CHROME = ""


@unittest.skipUnless(FF and CHROME, "ffmpeg 와 크롬이 있어야 한다")
class Moving(House):
    def do(self, i, **op):
        return self.call("POST", f"/api/bench/{i}/do", op)

    def over(self, d):
        return next(t for t in d["tracks"] if t["kind"] == "overlay")["clips"]

    def test_1_place_edit_export(self):
        b, ff = self.app.bench, self.app.bench.ff
        v = mk(self.d("바탕.mp4"), "-f", "lavfi", "-i", "color=c=0x203040:s=720x1280:r=30:d=3", "-pix_fmt", "yuv420p")
        i = self.call("POST", "/api/bench", {"name": "글자"})["id"]
        self.do(i, op="add", path=v)
        r = self.do(i, op="motion", scene="kinetic", values={"text": "오늘 문 엽니다", "color": "금색"}, at=0.5, sec=2)
        c = self.over(r["doc"])[0]
        self.assertEqual((c["from"]["tool"], c["from"]["values"]["color"], c["at"]), ("motion", "#F2C14E", 0.5))
        self.assertTrue(c["url"].endswith(".webm") and c["thumb"].endswith(".png"), c)
        raw = ff.raw(["-i", c["path"], "-frames:v", "1", "-vf", "select='eq(n,45)'", "-f", "rawvideo", "-pix_fmt", "rgba", "-"])
        al = raw[3::4]
        self.assertTrue(0.01 < sum(x > 200 for x in al) / len(al) < 0.7, "바탕은 비고 글자만 있다")
        r2 = self.do(i, op="motion", clip=c["id"], values={"color": "#00FF00"})
        c2 = self.over(r2["doc"])[0]
        self.assertEqual((c2["id"], c2["from"]["values"]["text"], c2["from"]["values"]["color"]), (c["id"], "오늘 문 엽니다", "#00FF00"))
        self.assertNotEqual(c2["path"], c["path"])
        j = self.call("POST", f"/api/bench/{i}/export", {"preset": "정사각"})["job"]
        j = self.until(lambda: next((x for x in self.call("GET", f"/api/bench/{i}/jobs") if x["id"] == j["id"] and x["state"] in ("done", "fail")), None), 100)
        self.assertEqual(j["state"], "done", j)
        o = look(j["path"])["streams"][0]
        self.assertEqual((o["width"], o["height"], int(o["nb_frames"])), (1440, 1440, 90))
        px = lambda t: ff.raw(["-ss", str(t), "-i", j["path"], "-frames:v", "1", "-vf", "scale=360:360", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])      # noqa: E731
        green = lambda p: sum(p[k + 1] > 170 and p[k] < 110 and p[k + 2] < 110 for k in range(0, len(p), 3))      # noqa: E731
        white = lambda p: sum(min(p[k:k + 3]) > 200 for k in range(0, len(p), 3))      # noqa: E731
        self.assertEqual((green(px(0.2)), white(px(0.2))), (0, 0), "나오기 전에는 아무것도 없다")
        self.assertGreater(green(px(1.5)) + white(px(1.5)), 400)
        self.assertTrue(b.render)

    def test_2_scenes_and_play(self):
        ss = self.call("GET", "/api/bench/motion")["scenes"]
        self.assertGreaterEqual(len(ss), 12)
        self.assertTrue(all(s["fields"] and s["play"] and s["len"] > 0 for s in ss))
        r, data = self.raw("GET", ss[0]["play"] + "?v=" + "%7B%22text%22%3A%22hi%22%7D&w=1440&h=2560")
        self.assertEqual(r.status, 200)
        self.assertIn("connect-src 'none'", r.getheader("Content-Security-Policy"))
        self.assertNotIn(b"http://", data.replace(b"http://www.w3.org", b""))
        r, data = self.raw("GET", ss[0]["play"] + "?v=" + "%7B%22text%22%3A%22%EC%B4%88%EB%93%B1%ED%95%99%EC%83%9D%20%EC%95%8C%EB%AA%B8%22%7D")
        self.assertIn("그런 건 안 보입니다", data.decode())

    def test_3_new_scene(self):
        code = "(root,p,K)=>{const d=document.createElement('div');d.textContent=p.text;d.style.fontSize='80px';root.append(d);return (t,v,sec)=>{d.style.transform=`translateY(${K.clamp(1-t*2)*200}px)`}}"
        r = self.call("POST", "/api/bench/motion", {"id": "my_drop", "name": "내려앉기", "sec": 1, "p": {"text": "안녕"}, "code": code})
        self.assertTrue(r["ok"], r)
        s = next(x for x in self.call("GET", "/api/bench/motion")["scenes"] if x["id"] == "my_drop")
        self.assertTrue(s["preview"].startswith("/media/") and s["live"] is False)
        bad = self.call("POST", "/api/bench/motion", {"id": "my_bad", "name": "잘못", "sec": 1, "code": "(root,p,K)=>{ throw new Error('x') } // 채우는 글"}, None)
        self.assertFalse(bad.get("ok"), json.dumps(bad, ensure_ascii=False))
        self.assertNotIn("my_bad", [x["id"] for x in self.call("GET", "/api/bench/motion")["scenes"]])


if __name__ == "__main__":
    assert shutil
    unittest.main()
