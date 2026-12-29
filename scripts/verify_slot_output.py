"""Local integration check. Read-only unless --start or --image is specified.
Use --config PATH for app settings or --comfy-dir PATH [--port N].
--start starts the trusted local engine once only if offline, leaving it available.
python scripts/verify_slot_output.py --comfy-dir C:/path/to/ComfyUI
Append --image checkpoints/name.safetensors [--video diffusion_models/name.safetensors]
to render a new product image and optionally animate it. Only use trusted local models.
"""
import argparse
from pathlib import Path
import shutil
import urllib.parse
import http.client
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engines
import comfy_image as ci
import comfy_video as cv
import model_slot as ms


class Progress:
    cancelled = threading.Event()

    def progress(self, done, total, message, **kw):
        print(message, flush=True)


def verify(path, movie=False):
    """Decode actual frames locally. No success on an empty or corrupt output."""
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("출력 파일 없음")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
           "-map", "0:v:0", "-vf", "scale=32:32,format=gray", "-frames:v", "8" if movie else "1",
           "-f", "rawvideo", "pipe:1"]
    data = subprocess.run(cmd, capture_output=True, check=True, timeout=90).stdout
    if len(data) < (2048 if movie else 1024) or max(data) - min(data) < 3:
        raise ValueError("출력 프레임 부족 또는 단색 화면")
    if movie and all(data[i:i+1024] == data[:1024] for i in range(1024, len(data), 1024)):
        raise ValueError("첫 프레임들에 변화가 없습니다")
    print("디코딩 확인", path.name, path.stat().st_size, "bytes")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--comfy-dir", type=Path)
    src.add_argument("--config", type=Path)
    p.add_argument("--port", type=int)
    p.add_argument("--start", action="store_true")
    p.add_argument("--image")
    p.add_argument("--video")
    args = p.parse_args()
    if args.config:
        if not args.config.is_file() or args.port is not None:
            p.error("설정 파일 경로를 확인하세요. --config는 앱의 포트를 사용합니다")
        import server
        cfg = server.load_config(str(args.config.resolve()))
    else:
        port = args.port if args.port is not None else 8188
        if not 1 <= port <= 65535:
            p.error("포트 번호가 잘못됐습니다")
        cfg = dict(data_dir=str(Path.cwd()), tools=dict(comfy_dir=str(args.comfy_dir.resolve()),
                   comfy_url=f"http://127.0.0.1:{port}"))
    engine = engines.Engines(cfg)
    u = urllib.parse.urlsplit(engine.comfy_url())
    if u.scheme != "http" or u.hostname not in ("localhost", "127.0.0.1", "::1") or u.username or u.password or u.query or u.fragment:
        p.error("이 검증은 로컬 HTTP ComfyUI 주소에서만 실행합니다")
    root = cfg["tools"]["comfy_dir"]
    if not (Path(root) / "models").is_dir():
        p.error("ComfyUI의 models 상위 폴더를 확인하세요")
    if args.video and not args.image:
        p.error("영상 시험에는 첫 장을 만들 --image 옵션도 필요합니다")
    if args.image and not shutil.which("ffmpeg"):
        p.error("검증용 ffmpeg를 찾지 못했습니다. 생성하지 않았습니다")
    print("ComfyUI", root, "포트", u.port or 80, flush=True)
    if args.start:
        print("엔진 확인 중 · 꺼져 있으면 한 번만 시작합니다", flush=True)
        result = engine.ensure_comfy(attempts=1)
        if not result["ok"]:
            raise ValueError(engine.failure_reason(result))
    else:
        status = engine.comfy_status()
        if status != "ready":
            raise ValueError("ComfyUI 응답 없음 · 실행하려면 --start 옵션을 추가하세요" if status == "offline" else status)
    print("ComfyUI 상태 정상 · 출력 미확인", flush=True)
    api = ci.Comfy(engine.comfy_url(), 15)
    shelf = ci.Shelf(api, root)
    selected = {}
    for kind, key in (("image", args.image), ("video", args.video)):
        rows = ms.rows(shelf.model_list, shelf.model_file, kind)
        if not args.image:
            for row in rows:
                print(kind, row["key"], row["family"], row.get("why") or "후보 · 출력 미확인")
        if key:
            e = next((row for row in rows if row["key"] == key), None)
            if not e or not e["ready"]:
                raise ValueError(e["why"] if e else "선택한 파일이 목록에 없습니다")
            selected[kind] = e
    if not args.image:
        return
    out = Path(tempfile.mkdtemp(prefix="slot-verify-", dir=".")).resolve()
    print("시험 결과 폴더", out.name)
    run = ci.make_handlers(api, "", str(out), "{{PROMPT}}", 900, comfy_dir=root)["comfy_image"]
    r = run(dict(_pick=args.image, _only=True, subject="product", aspect_ratio="9:16",
                 prompt="Studio product photograph of a navy backpack on a pale wooden table, natural light"))["structured"]
    if r["slot"] != args.image or r["slot_failed"] or r["model"].replace(chr(92), "/").casefold() != selected["image"]["name"].replace(chr(92), "/").casefold():
        raise ValueError("다른 모델이 실행됐습니다")
    still = out / r["images"][0]
    verify(still)
    if args.video:
        e = selected["video"]
        run_video = cv.make_handlers(api, str(out), str(out), comfy_dir=root)["comfy_video"]
        r = run_video(dict(_pick=args.video, _only=True, _image=str(still), ratio="9:16", seconds=1,
                           mode="best" if e["set"] == "best" else "fast",
                           prompt="Camera moves slowly to the right, natural light."), Progress())["structured"]
        if r["slot_failed"] or r["slot_was"] or any(r["files_used"].get(k) != v for k, v in e["swap"].items()):
            raise ValueError("영상 모델이 일치하지 않습니다")
        verify(out / r["videos"][0]["name"], True)
    print("파일 검사 완료. 결과물의 구도와 화질은 직접 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except (ci.base.ToolError, ms.Need, OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError) as exc:
        sys.exit("검증 중단 · " + str(exc))
