"""슬롯 미리보기와 실행에서 공통으로 쓰는 로컬 워크플로 조립기.
파일에 포함된 코드를 실행하거나 외부 워크플로를 내려받지 않는다.
"""
import http.client
import json
import os
import re

import model_slot as ms
import video_flow as vf


class Unverified(OSError):
    """엔진에 부품이 없는 경우와 부품 목록을 읽지 못한 경우를 구분한다."""


def reader(comfy):
    """한 번의 선택/실행 안에서만 캐시. 개별 API가 없으면 전체 목록으로 재확인."""
    full = None
    cache = {}

    def read(path):
        status, raw = comfy.req("GET", path)
        if status != 200:
            return {}
        try:
            result = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return result if isinstance(result, dict) else {}

    def ask(cls):
        nonlocal full
        if cls in cache:
            return cache[cls]
        if full is None:
            row = read("/object_info/" + cls).get(cls)
            if isinstance(row, dict) and isinstance(row.get("input"), dict):
                cache[cls] = row
                return row
            full = read("/object_info")
        if not any(isinstance(full.get(k), dict) and "input" in full[k]
                   for k in ("CLIPTextEncode", "KSampler", "VAEDecode")):
            raise Unverified("그림 엔진의 부품 목록을 확인하지 못했습니다")
        row = full.get(cls)
        if row is not None and (not isinstance(row, dict) or not isinstance(row.get("input"), dict)):
            raise Unverified("그림 엔진의 부품 정보가 불완전합니다")
        return row
    return ask


def preflight(wf, comfy):
    """확인되지 않은 조회는 ComfyUI의 실제 제출 검증에 맡긴다. 제출 재시도는 하지 않는다."""
    try:
        return ms.refused(wf, reader(comfy))
    except (OSError, http.client.HTTPException, ValueError):
        return None


def image(entry, names, mark, links, path_of):
    if entry.get("why"):
        raise ms.Need(entry["why"], [x["key"] for x in entry.get("need", [])], entry.get("node", ""))
    wf = ms.flow(entry, names, mark, links, path_of)
    check_links(wf)
    return wf


def video_inventory(names):
    """ComfyUI의 기존 폴더 별칭까지 미리보기와 실행에서 같은 순서로 조회."""
    out = {}
    for folder in sorted({m["folder"] for m in vf.models()["files"]}):
        out[folder] = list(names(folder))
    for target, alias in (("text_encoders", "clip"), ("diffusion_models", "unet")):
        out[target] = list(dict.fromkeys(out[target] + list(names(alias))))
    return out


def video(mode, files, prompt, ratio, seconds, seed, image_name, names):
    wf, info = vf.build(mode, files, prompt, ratio, seconds, seed, image_name)
    for node in wf.values():
        if node["class_type"] == "UNETLoader":
            name = node["inputs"]["unet_name"]
            if name.lower().endswith(".gguf"):
                node.update(class_type="UnetLoaderGGUF", inputs={"unet_name": name})
    check_links(wf)
    return ms.exact(wf, lambda folder: names(folder) or []), info


def check_links(wf):
    for node in wf.values():
        for key, value in node["inputs"].items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int) and str(value[0]) not in wf:
                raise ms.Need("워크플로 연결이 끊겼습니다 (" + node["class_type"] + ")")
            if key in ms.LOADS and (not value or str(value).startswith("{{")):
                raise ms.Need("워크플로에 연결할 파일을 찾지 못했습니다 (" + key + ")")


def failure(raw, execution=False):
    """자유 입력, 경로, 원본 프롬프트 없이 실패 단계와 노드 종류를 표시한다."""
    try:
        data = raw if isinstance(raw, dict) else json.loads(raw)
    except (TypeError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    if execution:
        messages = data.get("messages") or []
        for m in messages if isinstance(messages, list) else []:
            if isinstance(m, list) and len(m) >= 2 and m[0] == "execution_error" and isinstance(m[1], dict):
                e = m[1]
                if re.search("out of memory|OutOfMemoryError|bad allocation", str(e.get("exception_type")) + str(e.get("exception_message")), re.I):
                    return "실행 중 메모리 부족"
                return "실행 실패" + node_label(e.get("node_type"))
        return "실행 실패"
    nodes = data.get("node_errors")
    for row in nodes.values() if isinstance(nodes, dict) else []:
        if isinstance(row, dict):
            errors = row.get("errors") or []
            code = errors[0].get("type") if isinstance(errors, list) and errors and isinstance(errors[0], dict) else ""
            note = {"value_not_in_list": "파일 또는 설정값 불일치", "required_input_missing": "필수 입력 누락"}.get(code, "노드 입력 오류")
            return "접수 실패 · " + note + node_label(row.get("class_type"))
    return "접수 실패"


def node_label(value):
    return " (" + value + ")" if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value) else ""

def merge_disk(got, root):
    """ComfyUI API 경로를 우선하고, 하위 폴더의 새 파일을 추가한다."""
    if not os.path.isdir(root):
        return got
    seen = {n.replace(chr(92), "/").casefold() for n in got}
    result = list(got)
    for folder, _, files in os.walk(root):
        for file in sorted(files):
            if not ms.FILE_RX.search(file):
                continue
            name = os.path.relpath(os.path.join(folder, file), root).replace(os.sep, "/")
            if name.casefold() not in seen:
                result.append(name)
                seen.add(name.casefold())
    return result
