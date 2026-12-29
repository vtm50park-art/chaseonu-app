# -*- coding: utf-8 -*-
"""받아쓰기 자식 프로그램(faster-whisper · MIT). python hear_child.py <소리 파일> <모델> <모델 폴더> [말]
한 토막마다 한 줄 JSON {at, to, text}. 첫 줄은 {sec, lang}. 그래픽 카드 없이 CPU(int8)로 돈다.
"""
import json
import os
import sys
import wave


def put(o):
    sys.stdout.buffer.write((json.dumps(o, ensure_ascii=False) + "\n").encode("utf-8", "replace"))
    sys.stdout.buffer.flush()


def main():
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        put({"error": "none"})
        return
    path, model, folder, lang = sys.argv[1], sys.argv[2], sys.argv[3], (sys.argv[4:] or [""])[0]
    try:
        m = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=max(2, (os.cpu_count() or 4) // 2), download_root=folder)
    except Exception as e:  # noqa — 모델을 아직 못 받음(인터넷 · 자리)
        put({"error": "model", "why": type(e).__name__})
        return
    with wave.open(path) as w:      # 16kHz · 한 줄 · 16비트로 이미 바꿔 둔 소리. 소리 여는 꾸러미(PyAV)의 판이 달라도 된다
        sound = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    segs, info = m.transcribe(sound, language=lang or None, vad_filter=True, beam_size=5, condition_on_previous_text=False)
    put({"sec": info.duration, "lang": info.language})
    for s in segs:
        put({"at": round(s.start, 2), "to": round(s.end, 2), "text": s.text.strip()})


if __name__ == "__main__":
    main()
