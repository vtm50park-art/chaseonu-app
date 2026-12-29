# -*- coding: utf-8 -*-
"""처음 깔기(윈도우) — 글자 꼴 · 문법 · 다시 돌렸을 때 이어지기. pwsh 와 git 이 있으면 실제로 돌려 본다."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HOUSE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PWSH = shutil.which("pwsh")
ENV = dict(os.environ, DOTNET_SYSTEM_GLOBALIZATION_INVARIANT="1")


def raw(name):
    with open(os.path.join(HOUSE, name), "rb") as f:
        return f.read()


def ps(code):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.ps1")
        with open(p, "w", encoding="utf-8-sig") as f:
            f.write(code)
        return subprocess.run([PWSH, "-NoProfile", "-File", p], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=50, env=ENV).stdout


class Setup(unittest.TestCase):
    def test_letters(self):
        """PowerShell 5.1: 한글이 든 파일은 BOM 이 있어야 읽히고, irm | iex 로 읽는 파일은 영어 글자만이어야 한다."""
        for n in ("setup.ps1", "start.ps1"):
            self.assertTrue(raw(n).startswith(b"\xef\xbb\xbf"), n)
        self.assertTrue(raw("get.ps1").isascii())
        json.loads(raw("config.example.json").decode("utf-8"))

    def test_holes(self):
        """setup.ps1 이 글자를 찾아 채우는 칸이 설정 견본에 그대로 있다."""
        t = raw("config.example.json").decode("utf-8")
        for w in ('"python": ""', '"memory_gb": 0,', "C:/chaseonu-house"):
            self.assertIn(w, t)
        self.assertEqual(t.count('"python": ""'), 1)

    def test_wait_and_stop(self):
        s = raw("setup.ps1").decode("utf-8-sig")
        self.assertIsNone(re.search(r"^[^#\n]*Start-Process[^\n]* -Wait\b", s, re.M), "올라마가 켜져 있는 동안 끝나지 않는다")
        self.assertIsNone(re.search(r"Register-ScheduledTask(?![^\n]*-ErrorAction Stop)", s), "막혀도 됨으로 적힌다")

    @unittest.skipUnless(PWSH, "pwsh 가 없는 PC")
    def test_parse(self):
        for n in ("get.ps1", "setup.ps1", "start.ps1"):
            out = ps("$t=$null;$e=$null;[void][Management.Automation.Language.Parser]::ParseFile('%s',[ref]$t,[ref]$e);'n=' + $e.Count;$e" % os.path.join(HOUSE, n))
            self.assertIn("n=0", out, out)

    @unittest.skipUnless(PWSH and shutil.which("git"), "pwsh 나 git 이 없는 PC")
    def test_get_again(self):
        """처음 · 다시 · 받다 끊긴 뒤, 셋 다 새 코드로 끝난다."""
        with tempfile.TemporaryDirectory() as d:
            src, app = os.path.join(d, "src"), os.path.join(d, "집", "app")
            os.makedirs(os.path.join(src, "house"))

            def git(*a):
                subprocess.run(["git", "-C", src, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)

            def put(v):
                with open(os.path.join(src, "house", "setup.ps1"), "w", encoding="ascii") as f:
                    f.write(v)
                git("add", ".")
                git("commit", "-m", v)
            code = raw("get.ps1").decode("ascii")
            for a, b in (("https://github.com/vtm50park-art/chaseonu-app.git", "file://" + src.replace("\\", "/")), ("C:\\chaseonu-house\\app", app), ("house\\setup.ps1", "house/setup.ps1"),
                         (".git\\HEAD", ".git/HEAD"), (".git\\index", ".git/index")):
                self.assertIn(a, code)
                code = code.replace(a, b)
            code = re.sub(r"(?m)^& powershell\.exe .*$", "", code)

            def now():
                out = ps(code)
                with open(os.path.join(app, "house", "setup.ps1"), encoding="ascii") as f:
                    return f.read(), out
            git("init", "-b", "new-house")
            put("one")
            self.assertEqual(now()[0], "one")
            put("two")
            got, out = now()
            self.assertEqual(got, "two", out)
            shutil.rmtree(app)
            os.makedirs(os.path.join(app, "house"))
            subprocess.run(["git", "init", "-q", app], check=True, stderr=subprocess.PIPE, env=ENV)
            with open(os.path.join(app, "house", "setup.ps1"), "w", encoding="ascii") as f:
                f.write("half")
            got, out = now()
            self.assertEqual(got, "two", out)


if __name__ == "__main__":
    unittest.main()
