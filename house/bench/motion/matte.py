# -*- coding: utf-8 -*-
"""사람만 오려 내기(글자가 사람 뒤로 들어가게). numpy 와 onnxruntime 이 있는 파이썬으로 따로 돈다: python matte.py 모델.onnx 너비 높이 < rgb24 > rgba

모델은 두 가지 꼴을 스스로 알아본다: 앞 장을 기억하는 것(RVM: src, r1i~r4i, downsample_ratio) · 한 장씩 보는 것(MODNet 따위: 그림 하나 → 사람 자리 하나).
"""
import sys


def main():
    import numpy as np
    import onnxruntime as ort
    path, w, h = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    have = ort.get_available_providers()
    s = ort.InferenceSession(path, providers=[p for p in ("DmlExecutionProvider", "ROCMExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider") if p in have])
    ins = {i.name: i for i in s.get_inputs()}
    rvm, first = "r1i" in ins, s.get_inputs()[0]
    kind = np.float16 if "float16" in first.type else np.float32
    rec = [np.zeros((1, 1, 1, 1), kind)] * 4
    k = 512 / min(w, h)
    sh = first.shape
    fw, fh = (sh[3] if isinstance(sh[3], int) else max(32, round(w * k / 32) * 32)), (sh[2] if isinstance(sh[2], int) else max(32, round(h * k / 32) * 32))

    def size(a, ow, oh):      # 부드럽게 크기 바꾸기(두 방향)
        y, x = np.linspace(0, a.shape[0] - 1, oh), np.linspace(0, a.shape[1] - 1, ow)
        y0, x0 = np.floor(y).astype(int), np.floor(x).astype(int)
        y1, x1 = np.minimum(y0 + 1, a.shape[0] - 1), np.minimum(x0 + 1, a.shape[1] - 1)
        fy, fx = (y - y0).astype(np.float32), (x - x0).astype(np.float32)
        if a.ndim == 3:
            fy, fx = fy[:, None, None], fx[None, :, None]
        else:
            fy, fx = fy[:, None], fx[None, :]
        return (a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx) * (1 - fy) + (a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx) * fy
    i, o, n = sys.stdin.buffer, sys.stdout.buffer, w * h * 3
    while True:
        b = i.read(n)
        if len(b) < n:
            return
        im = np.frombuffer(b, np.uint8).reshape(h, w, 3)
        if rvm:
            x = (im.astype(kind) / 255).transpose(2, 0, 1)[None]
            out = s.run(None, {"src": x, **{f"r{j + 1}i": r for j, r in enumerate(rec)}, "downsample_ratio": np.array([min(1.0, 512 / max(w, h))], np.float32)})
            al, rec = out[1][0, 0].astype(np.float32), out[2:6]
        else:
            x = (size(im.astype(np.float32), fw, fh) / 127.5 - 1).astype(kind).transpose(2, 0, 1)[None]
            al = size(np.squeeze(s.run(None, {first.name: x})[0]).astype(np.float32), w, h)
        a = (np.clip(al, 0, 1) * 255 + 0.5).astype(np.uint8)
        o.write(np.dstack([im, a]).tobytes())


if __name__ == "__main__":
    main()
