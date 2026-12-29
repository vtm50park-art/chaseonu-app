# -*- coding: utf-8 -*-
"""집에 붙이는 자리(CONTRACT.md 「방 붙이기」)."""
from __future__ import annotations

import studio


def attach(app) -> dict:
    s = studio.of(app)

    def web(_web, how, rest, query, body):
        return studio.routes(how, "/".join(rest), body, app, query)

    def tools(add, _obj):
        for name, t in studio.tools(app).items():
            add(name, t["label"], t["desc"], t["schema"], t["run"], group="studio")
    return {"routes": {"studio": web}, "tools": tools, "close": s.close}
