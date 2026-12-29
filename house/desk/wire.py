# -*- coding: utf-8 -*-
"""집에 붙이는 자리. app.py 가 attach(app) 을 부르고 {routes, tools, close} 를 받아 간다(CONTRACT.md 「방 붙이기」). 설정과 화면에서 쓰는 법은 WIRE.md."""
from __future__ import annotations

import os
import threading

import toolbox

from . import Desk, watch
from .mind import Mind

toolbox.LABELS.setdefault("desk", "책상")
toolbox.WHAT.setdefault("desk", "링크·영상 보기, PDF·문서 읽기, 보관함 찾기, 긴 글 쓰기")


def attach(app) -> dict:
    """app 의 나머지 부품(두뇌 · 도구 상자)은 이 뒤에 만들어지므로 부를 때 찾는다."""
    cfg, t = app.cfg, app.cfg["tools"]
    c, data = cfg.get("desk") or {}, cfg["data_dir"]
    root = c.get("archive_dir") or os.path.join(os.path.dirname(os.path.abspath(data)), "보관함")
    d = None
    mind = Mind(cfg["ollama_url"], lambda: app.slots.now()["brain"], lambda: app.slots.now()["eye"] or "", lambda m: bool(app.eng.can(m, "vision")), cfg["num_ctx"], cfg.get("generation"),
                lambda: d.busy(app.live), lambda: app.warm(), app.eng.start_ollama, app.log, cfg.get("keep_alive", -1))
    d = Desk(data, root, mind, app.files, lambda ev, v: app.bus.emit("all", ev, v), app.log, ffmpeg=(cfg.get("media_edit") or {}).get("ffmpeg") or "", house=app.db, python=t.get("python") or "",
             whisper=c.get("whisper") or "", whisper_model=c.get("whisper_model") or "", hear_model=c.get("hear_model") or "large-v3-turbo", ytdlp=c.get("ytdlp") or "",
             chrome=watch.chrome_way(app.browser.run) if hasattr(app, "browser") else None, chrome_exe=t.get("browser_executable") or "",
             skip=[t["browser_shots_dir"], os.path.join(data, "thumbs"), os.path.join(data, "small")], idle=float(c.get("idle_sec") or 20), wake=app.eng.start_ollama)
    app.desk, d.archive.inner = d, app.files.inner
    late = threading.Timer(1.0, d.start)      # 집이 다 켜진 뒤부터 뒷일을 한다
    late.daemon = True
    late.start()

    def way(name):
        return lambda web, how, rest, q, body: d.routes(how, [name, *rest], q, lambda: body)

    def tools(add, _obj):
        for n, x in d.tools().items():
            add(n, x["label"], x["desc"], x["schema"], x["run"], group="desk")

    def close():
        late.cancel()
        d.close()
    return {"routes": {n: way(n) for n in ("archive", "shelves", "books", "look", "see")}, "tools": tools, "close": close}
