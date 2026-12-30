# -*- coding: utf-8 -*-
"""집에 붙이는 자리. 영상 보기 · 두뇌에게 묻기는 책상(desk)의 것을 그대로 쓰므로 책상 방이 있어야 켜진다."""
from __future__ import annotations

import os
import threading

import toolbox

from . import Follow

toolbox.LABELS.setdefault("follow", "보고 따라 하기")
toolbox.WHAT.setdefault("follow", "화면 녹화를 보고 순서를 익혀 크롬에서 따라 하기")


def attach(app) -> dict:
    f = app.follow = Follow(app.learn, app.browser, app.desk, app.files, app.db, app.log, os.path.join(app.cfg["data_dir"], "follow"))
    late = threading.Timer(1.5, f.start)      # 집이 다 켜진 뒤 보다 만 녹화를 잇는다
    late.daemon = True
    late.start()

    def close():
        late.cancel()
        f.close()
    return {"tools": f.tools, "close": close}
