"""Local integration check. Does not read the app's config, history, or credentials.
python scripts/verify_slot_output.py --comfy-dir C:/path/to/ComfyUI
Append --image checkpoints/name.safetensors [--video diffusion_models/name.safetensors]
to render a new product image and optionally animate it. Only use trusted local models.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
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
    p.add_argument("--comfy-dir", required=True, type=Path)
    p.add_argument("--image")
    p.add_argument("--video")
    args = p.parse_args()
    if not (args.comfy_dir / "models").is_dir():
        p.error("ComfyUI의 models 상위 폴더를 지정하세요")
    if args.video and not args.image:
        p.error("영상 시험에는 첫 장을 만들 --image 옵션도 필요합니다")
    api = ci.Comfy("http://127.0.0.1:8188", 15)
    if api.req("GET", "/system_stats")[0] != 200:
        raise ValueError("로컬 ComfyUI에 연결할 수 없습니다")
    root = str(args.comfy_dir.resolve())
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
    if not shutil.which("ffmpeg"):
        p.error("검증용 ffmpeg를 찾지 못했습니다. 생성하지 않았습니다")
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
    except (ci.base.ToolError, ms.Need, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit("검증 중단 · " + str(exc))
