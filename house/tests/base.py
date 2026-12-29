# -*- coding: utf-8 -*-
"""시험 공통: 빈 폴더에 집 한 채를 켜고, 화면처럼 HTTP 로만 말을 건다."""
from __future__ import annotations

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.dirname(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)
import app as ap  # noqa: E402
import conf  # noqa: E402
import fakes  # noqa: E402


class House(unittest.TestCase):
    """켜진 집 한 채. tools = 켜 둘 도구 묶음(나머지는 꺼서 빨리 켠다)."""

    tools: tuple = ()
    sites = comfy = False

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="house_")
        d = lambda *x: os.path.join(cls.dir, *x)      # noqa: E731
        cls.d = staticmethod(d)
        cls.brain = fakes.Ollama()
        cls.eng = fakes.Comfy(cls.names) if cls.comfy else None
        cls.net = fakes.Sites() if cls.sites else None
        every = ["web_search", "files_read", "pc_hands", "comfy_image", "comfy_video", "comfy_hands", "model_hands", "media_edit", "browser_hands", "memory_shelf", "method_shelf", "my_tools", "google", "kling", "topview", "elevenlabs", "dropshot"]
        cfg = {"port": 0, "data_dir": d("data"), "log_file": d("house.log"), "ollama_url": cls.brain.url, "model": "brain-a:latest", "brain_pair": ["brain-a:latest", "brain-b:latest"], "start_engines": False, "off": [x for x in every if x not in cls.tools],
               "store": {"parallel": 3, "memory_gb": 128, "hf_base": cls.net.url if cls.net else "https://huggingface.co", "civitai_base": cls.net.other.url if cls.net else "https://civitai.com", "allow_http": [cls.net.url, cls.net.other.url, cls.net.cdn.url] if cls.net else [], "need_sec": 0.3},
               "tools": {"files_dir": d("자료"), "images_dir": d("그림"), "videos_dir": d("영상"), "comfy_url": cls.eng.url if cls.eng else "http://127.0.0.1:9", "comfy_workflow": d("wf.json"), "pc_work_dir": d("손"), "pc_shell": ["/bin/bash", "-c", "{{COMMAND}}"] if os.name != "nt" else [],
                         "comfy_dir": d("comfy"), "comfy_workflows_dir": d("틀"), "comfy_edit_workflow": d("틀", "edit.json"), "comfy_install_root": d("inst"), "browser_profile_dir": d("bp"), "browser_shots_dir": d("bs"), "browser_download_dir": d("bd"),
                         "download_retry_wait_sec": 0.05, "disk_margin_gb": 0.01},
               "connectors": {"elevenlabs": {"audio_dir": d("소리")}}, "google": {"upload_dirs": [d("자료")]}, "media_edit": {"out_dir": d("편집"), "allow_dirs": [cls.dir]}}
        with open(d("config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False)
        cls.up()
        cls.cookie = ""
        cls.call("POST", "/api/setup", {"password": "열쇠말 1234"})

    @classmethod
    def names(cls, folder):
        r = os.path.join(cls.dir, "comfy", "models", folder)
        return sorted(os.listdir(r)) if os.path.isdir(r) else []

    @classmethod
    def up(cls):
        cls.app, cls.srv = ap.serve(conf.load(cls.d("config.json")))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        cls.app.start()

    @classmethod
    def down(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.app.close()

    @classmethod
    def tearDownClass(cls):
        cls.down()
        for x in (cls.brain, cls.eng, cls.net):
            if x:
                x.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    @classmethod
    def raw(cls, how, path, body=None, head=None):
        c = http.client.HTTPConnection("127.0.0.1", cls.port, timeout=60)
        h = {"Cookie": cls.cookie} if cls.cookie else {}
        if how != "GET":
            h["X-House"] = "1"
        h.update(head or {})
        b = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        c.request(how, path, b, {k: v for k, v in h.items() if v is not None})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    @classmethod
    def call(cls, how, path, body=None, want=200):
        r, data = cls.raw(how, path, body)
        k = r.getheader("Set-Cookie")
        if k:
            cls.cookie = k.split(";")[0]
        assert want is None or r.status == want, (how, path, r.status, data[:300].decode("utf-8", "replace"))
        return json.loads(data or b"{}")

    @staticmethod
    def until(fn, sec=20, step=0.02):
        end = time.time() + sec
        while time.time() < end:
            v = fn()
            if v:
                return v
            time.sleep(step)
        raise AssertionError("기다려도 오지 않음")

    def talk(self, text, cid=None, files=(), wait=True):
        cid = cid or self.call("POST", "/api/convs", {})["id"]
        self.call("POST", f"/api/convs/{cid}/send", {"text": text, "files": list(files)})
        if wait:
            self.until(lambda: not self.call("GET", f"/api/convs/{cid}")["busy"], 60)
        return self.call("GET", f"/api/convs/{cid}") if wait else cid

    @staticmethod
    def said(body):
        """가짜 두뇌가 받은 것: 마지막 주인 말씀 / 이번 말씀 뒤에 온 도구 결과들."""
        ms = body["messages"]
        i = max(k for k, m in enumerate(ms) if m["role"] == "user")
        return ms[i]["content"], [m for m in ms[i + 1:] if m["role"] == "tool"]
