"""Windows, existing installation only. Verified local backup + selective chat rollback."""
import ast
import os, sys, time, http.client, hashlib, json, shutil, sqlite3, tempfile, subprocess, zipfile
from pathlib import Path
from contextlib import closing
from datetime import datetime
from importlib.util import spec_from_file_location, module_from_spec

FILES = {
    "finish_loop.py": "1ed5bedcb2fcf76bf9b91fb68fdde5cd6cbf72318e575e524cadd4b88eb03b53",
    "say_truth.py": "23d3513fe48fa3850017ba0033fc2f309806625286bd24e69ef160b72c2ed117",
    "no_cards.py": "3d225b9127df5d3cafc517e6750edaaae956b55b604cc1901d8f9585ad023ddc",
    "boss_notes.py": "42b5efa0e3994e401e7985754da76293e4299c038fa497e063f303c356f343a6",
    "context_trim.py": "5e6fb9a5127132374cf523aeeaa2d320edaa047c0346f46d825d88c598b95409",
    "server.py": "a3eab244cf86c9be2f268a10ffc2992ae5004f041aeabd7dd804505a8df1cbdf",
    "part_say.py": "f50021db8762142ec9531acd9f8768055642831ca53aaf3df2fc2882a7b8ddb9",
    "echo_say.py": "f0e400898fb9bd282b946cbd792b0a77ea5495bd37275611fe6b59ef8103b914",
    "static/app.js": "09902a023f1a55bc4827b22b5b078f6ae4dd06b36dad1b3f65ee1d869c6c6477",
    "static/app.css": "ad4abb8c22413ee18fe906101a4de63e04507a92a371a1480549885aa5f7186c"
}


def check(test, message):
    if not test:
        raise RuntimeError(message)


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def payload(archive):
    with zipfile.ZipFile(archive) as z:
        prefix = z.namelist()[0].split("/")[0] + "/"
        out = {}
        for name, expected in FILES.items():
            raw = z.read(prefix + name)
            check(hashlib.sha256(raw).hexdigest() == expected, "파일 검증 실패 " + name)
            if name.endswith(".py"):
                compile(raw, name, "exec")
            out[name] = raw
        return out


def health(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/api/state")
        res = conn.getresponse()
        return res.status == 200 and json.loads(res.read(65536)).get("setup_done") is True
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def database(p):
    check(p.is_file(), "기존 대화 DB를 찾지 못했습니다")
    with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        check(db.execute("pragma quick_check").fetchone()==("ok",), "대화 DB 검증 실패")
        check(not db.execute("select 1 from hand_actions where status='running' limit 1").fetchone(), "진행 중인 작업이 있습니다")
        return tuple(db.execute("select count(*) from "+n).fetchone()[0] for n in ("conversations","messages"))


def powershell(code):
    cmd = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    script = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); " + code
    proc = subprocess.run([str(cmd), "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, timeout=40)
    check(proc.returncode == 0, "Windows 프로세스와 포트 조회 실패")
    return json.loads(proc.stdout.decode("utf-8-sig"))


def winargs(text):
    import ctypes as c
    fn = c.WinDLL("shell32").CommandLineToArgvW
    fn.argtypes = [c.c_wchar_p, c.POINTER(c.c_int)]
    fn.restype = c.POINTER(c.c_wchar_p)
    n = c.c_int()
    ptr = fn(text, c.byref(n))
    check(ptr, "실행 명령을 확인할 수 없습니다")
    try:
        return ptr[:n.value]
    finally:
        c.WinDLL("kernel32").LocalFree(c.cast(ptr, c.c_void_p))


def processes():
    obj = powershell(r"""
$ports=@(Get-NetTCPConnection -State Listen | Select-Object LocalPort,OwningProcess)
$procs=@(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match 'server\.py' } |
    Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine)
$drives=@(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {$_.DeviceID})
[pscustomobject]@{procs=$procs;ports=$ports;drives=$drives} | ConvertTo-Json -Compress -Depth 4
""")
    rows = []
    for p in obj["procs"]:
        if not p.get("ExecutablePath") or not p.get("CommandLine"):
            continue
        p["args"] = winargs(p.pop("CommandLine"))
        p["ports"] = {int(r["LocalPort"]) for r in obj["ports"] if r["OwningProcess"]==p["ProcessId"]}
        rows.append(p)
    return rows, [Path(d+"/") for d in obj["drives"]]


def paths(args):
    server = next((Path(x) for x in args[1:] if Path(x).name.lower()=="server.py"), None)
    config = next((s.split("=",1)[1] for s in args if s.startswith("--config=")), None)
    if "--config" in args:
        config = args[args.index("--config")+1]
    return server, Path(config) if config else None


def matches(row, record, app, cfg):
    if row["ProcessId"] != record["pid"] or record["port"] not in row["ports"]:
        return False
    cwd = Path(record.get("cwd") or app)
    server, conf = paths(row["args"])
    exe = Path(record["python"])
    real = Path(row["ExecutablePath"])
    return bool(exe.is_file() and (real==exe or
                (real.name.lower()==exe.name.lower() and Path(row["args"][0])==exe and
                 (exe.parent.parent/"pyvenv.cfg").is_file()))
                and server and (cwd/server).resolve()==app/"server.py"
                and (conf is None or (cwd/conf).resolve()==cfg)
                and Path(record["app_dir"]).resolve()==app and Path(record["config"]).resolve()==cfg
                and Path(row["ExecutablePath"]).name.lower() in ("python.exe","pythonw.exe"))


def discover(rows, drives):
    states, configs, roots = set(), set(), set()
    for row in rows:
        server, cfg = paths(row["args"])
        if not server:
            continue
        if server.is_absolute():
            app = server.parent
            configs.add(app/"config.json")
            roots.add(app)
            roots.add(app.parent)
            if cfg:
                configs.add(app/cfg)
                configs.add(app.parent/cfg)
        if cfg and cfg.is_absolute():
            configs.add(cfg)
    for drive in drives:
        for name in ("chaseonu","VTM/chaseonu"):
            roots.add(drive/name)
    if os.getenv("CHASEONU_CONFIG"):
        configs.add(Path(os.environ["CHASEONU_CONFIG"]))
    for root in roots:
        for name in ("", "app", "data", "app/data", "config"):
            states.add(root/name/"self/app.json")
            configs.add(root/name/"config.json")
    for cfg in configs:
        try:
            if cfg.is_file():
                settings = read(cfg)
                states.add(cfg.parent/settings.get("data_dir","./data")/"self/app.json")
        except (ValueError, OSError, TypeError, AttributeError):
            continue
    good = set()
    seen = 0
    for state in states:
        try:
            if not state.is_file():
                continue
            seen += 1
            rec = read(state)
            app = Path(rec["app_dir"]).resolve()
            cfg = Path(rec["config"]).resolve()
            if not cfg.is_file() or not all((app/f).is_file() for f in ("server.py","self_update.py","slot_pick.py","mcp/child_mark.py")):
                continue
            data = (cfg.parent/read(cfg).get("data_dir","./data")).resolve()
            if (data/"self/app.json").resolve()!=state.resolve() or not (data/"chaseonu.db").is_file():
                continue
            if any(matches(r,rec,app,cfg) for r in rows) and health(rec["port"]):
                good.add((app,cfg,data))
        except (KeyError, IndexError, AttributeError, ValueError, TypeError, OSError):
            continue
    print(f"서버 후보 {len(rows)}개 · 설치 기록 {seen}개 · 실행 일치 {len(good)}개", flush=True)
    check(len(good)==1, "실행 중인 차선우를 하나로 확정하지 못했습니다. 앱을 켜고 사용 중인 계정인지 확인하세요" if not good else "활성 설치본이 여러 개입니다")
    app,cfg,data = good.pop()
    root = next((d for d in (app,*app.parents) if d.name.lower()=="chaseonu"),app)
    check(root.parent!=root and root != Path.home(), "설치 범위 확인 필요")
    print("앱",app,"\n설정",cfg,"\n데이터",data,flush=True)
    return root, app, cfg


def owner(pid, port, app, cfg, exe, stop=False, parent=0):
    import ctypes as c
    from ctypes import wintypes as w
    # Pin the exact Windows process before checking its listener, arguments and app record.
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD,w.BOOL,w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.TerminateProcess.argtypes = [w.HANDLE,w.UINT]
    kernel.WaitForSingleObject.argtypes = [w.HANDLE,w.DWORD]
    h = kernel.OpenProcess(0x100000 | (1 if stop else 0),False,pid)
    check(h,"서버 프로세스 확인 실패")
    try:
        data = (cfg.parent/read(cfg).get("data_dir","./data")).resolve()
        rec = read(data/"self/app.json")
        row = next((r for r in processes()[0] if r["ProcessId"]==pid),None)
        check(row and matches(row,rec,app,cfg) and rec["port"]==port and Path(rec["python"])==exe,
              "서버와 포트·실행 경로가 일치하지 않습니다")
        check(not parent or parent in (pid,row["ParentProcessId"]), "새 프로세스 관계 불일치")
        check(kernel.WaitForSingleObject(h,0)==258, "이미 종료된 서버입니다")
        if stop:
            check(kernel.TerminateProcess(h,1),"서버 중지 실패")
            check(kernel.WaitForSingleObject(h,15000)==0,"서버 종료 시간 초과")
    finally:
        kernel.CloseHandle(h)


def inventory(root):
    def fail(exc):
        raise exc
    files, dirs = {}, []
    for base, children, names in os.walk(root, onerror=fail):
        dirs.append(Path(base).relative_to(root))
        nameset = set(names)
        for name in children + names:
            p = Path(base)/name
            st = p.lstat()
            check(not getattr(st,"st_file_attributes",0) & 1024, "별도 백업이 필요한 연결 경로 " + str(p))
            if name in nameset:
                files[p.relative_to(root)] = (st.st_size, st.st_mtime_ns)
    return files, dirs


def copy_checked(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    check(digest(src)==digest(dst), "백업 검증 실패 " + str(src))


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    check(path.read_bytes()==data, "코드 기록 검증 실패 " + str(path))


def choose_server(app, target):
    """Match the installed model API without overwriting the local model files."""
    tree = ast.parse((app/"slot_pick.py").read_bytes())
    params = next(([a.arg for a in fn.args.args] for cls in tree.body
                  if isinstance(cls, ast.ClassDef) and cls.name=="SlotPick"
                  for fn in cls.body if isinstance(fn, ast.FunctionDef) and fn.name=="args"), [])
    modern = (app/"full_look.py").is_file()
    if params == ["self","kind","text","cid"]:
        # Reverse only the three compatibility edits. Require exact original GitHub bytes.
        source = target["server.py"].decode("utf-8")
        source = source.replace('full_look = _load_module("full_look", APP_DIR / "full_look.py")\n', '')
        source = source.replace('        self.whole = full_look.FullLook(self)\n', '')
        source = source.replace('app.slots.args("image", text)', 'app.slots.args("image", text, cid)')
        raw = source.encode("utf-8")
        check(hashlib.sha256(raw).hexdigest()=="19c5ca711e8af3dd51dae67f25c75afcab1fb58e091a5406963312f5d46c2a4d",
              "21:48 원본 서버 파일 검증 실패")
        check("app.whole." not in (app/"video_maker.py").read_text(encoding="utf-8-sig"),
              "영상 모듈과 모델 슬롯의 버전이 서로 다릅니다")
        target["server.py"] = raw
        print("기존 슬롯 확인 · 21:48 원본 서버 선택", flush=True)
    elif params == ["self","kind","text"] and modern:
        print("신형 슬롯 확인 · 21:48 호환 서버 선택", flush=True)
    else:
        raise RuntimeError(f"알 수 없는 슬롯 구성 · 인자 수 {len(params)} · full_look {modern}")


def preflight(app, target):
    choose_server(app, target)
    old = {}
    for name in target:
        p = app/name
        check(p.is_file() and p.resolve().is_relative_to(app), "앱 파일 경로 확인 필요 " + name)
        old[name] = p.read_bytes()
    spec = spec_from_file_location("restore_guard", app/"self_update.py")
    guard = module_from_spec(spec)
    spec.loader.exec_module(guard)
    blocked = guard.guard(old, target)
    check(not blocked, "보호 검사 미통과 " + str(blocked))
    return old


def same(a, b):
    return a.replace(b"\r\n",b"\n")==b.replace(b"\r\n",b"\n")


def main(root, archive, app, cfg):
    check(cfg.is_file(), "실제 설정 파일 없음")
    conf = read(cfg)
    data = (cfg.parent/conf.get("data_dir","./data")).resolve()
    extras = [data, cfg]
    check(app.is_relative_to(root), "앱 경로 확인 필요")
    db = data/"chaseonu.db"
    state = data/"self/app.json"
    record = read(state)
    check(Path(record["app_dir"]).resolve()==app and Path(record["config"]).resolve()==cfg, "실행 기록 불일치")
    pid, port, exe = int(record["pid"]), int(record["port"]), Path(record["python"])
    check(exe.is_file() and exe.name.lower() in ("python.exe","pythonw.exe"), "파이썬 경로 확인 필요")
    for opt in ("browser_profile_dir", "browser_link_dir", "comfy_dir", "images_dir", "videos_dir"):
        value = (conf.get("tools") or {}).get(opt)
        if value:
            loc = (cfg.parent / value).resolve()
            if loc.is_dir() and loc!=Path.home() and loc.parent!=loc:
                extras.append(loc)
    check(port==int(conf.get("port",8090)) and health(port), "기존 앱 응답을 확인하지 못했습니다")
    owner(pid, port, app, cfg, exe)
    print(f"실행 기록과 포트 소유자 일치 · PID {pid} · 포트 {port}", flush=True)
    before = database(db)
    target = payload(archive)
    old = preflight(app, target)
    changes = [k for k,v in target.items() if not same(old[k],v)]
    print("대화·화면 비교", len(target), "개 중 변경 대상",len(changes),"개",flush=True)
    if not changes:
        print("이미 21:48 기준과 일치합니다. 전체 백업을 만들고 코드는 그대로 둡니다",flush=True)

    dest = Path(os.environ["LOCALAPPDATA"])/"ChaseonuBackups"/datetime.now().strftime("%Y%m%d-%H%M%S")
    check(not dest.resolve().is_relative_to(root), "백업 위치 중복")
    dest.mkdir(parents=True)
    backup = dest/"original"
    print("백업 위치", dest, flush=True)
    print("전체 파일과 여유 공간 확인 중",flush=True)
    roots = {Path("."):root}
    for loc in sorted(set(extras),key=lambda d:len(d.parts)):
        if any(loc.is_relative_to(d) for d in roots.values()):
            continue
        check(loc.parent!=loc and loc!=Path.home() and not dest.is_relative_to(loc) and not root.is_relative_to(loc), "백업 범위가 겹칩니다")
        roots[Path("_separate_"+str(len(roots)))] = loc
    def scan():
        files, dirs = {}, []
        for key,source in roots.items():
            if source.is_file():
                st=source.stat()
                files[key/source.name] = (st.st_size,st.st_mtime_ns)
                continue
            group, folders = inventory(source)
            dirs.extend(key/d for d in folders)
            for rel,meta in group.items():
                check(key/rel not in files,"백업 경로 중복")
                files[key/rel] = meta
        return files, dirs
    def original(rel):
        head=Path(rel.parts[0])
        if head in roots:
            src=roots[head]
            return src if src.is_file() else src/rel.relative_to(head)
        return root/rel
    def saved(p):
        for key,src in roots.items():
            if p.is_relative_to(src):
                return backup/key/(p.name if src.is_file() else p.relative_to(src))
        raise RuntimeError("백업 위치 확인 실패")
    (dest/"locations.json").write_text(json.dumps({str(k):str(v) for k,v in roots.items()}), encoding="utf8")
    files, dirs = scan()
    total = sum(n for n,_ in files.values())
    check(shutil.disk_usage(dest).free > total + 2*1024**3, "백업 공간 부족. 앱은 변경하지 않았습니다")
    print(f"백업할 파일 {len(files)}개 · {total/1024**3:.1f} GB",flush=True)
    for rel in dirs:
        (backup/rel).mkdir(parents=True, exist_ok=True)
    copied, done = {}, 0
    for rel, meta in files.items():
        if original(rel).is_relative_to(data) or rel.parts[0].lower()=="logs":
            continue
        copy_checked(original(rel),backup/rel)
        copied[rel] = meta
        done += meta[0]
        if len(copied)%1000==0 or meta[0]>1024**3:
            print(f"복사·검증 {done/1024**3:.1f} GB", flush=True)
    check(database(db)==before and health(port), "대화가 바뀌었거나 앱이 응답하지 않습니다")
    check(all((app/k).read_bytes()==v for k,v in old.items()), "작업 중 코드가 바뀌었습니다")
    check(not (data/"self/restart.json").exists() or (read(data/"self/restart.json") or {}).get("phase") not in ("waiting","swapping","switching","watching"), "이미 업데이트가 진행 중입니다")
    print("차선우 서버만 잠시 중지하고 데이터 백업을 마칩니다", flush=True)
    changed, child = [], None

    def launch():
        with (dest/"startup.log").open("ab") as log:
            return subprocess.Popen([str(exe),"-B","-u",str(app/"server.py"),"--config",str(cfg)],
                cwd=str(app), stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW, env=dict(os.environ,PYTHONIOENCODING="utf-8"))

    def ready(proc):
        end = time.monotonic()+75
        while time.monotonic()<end and proc.poll() is None:
            if health(port):
                new_pid = int(read(state).get("pid") or 0)
                if new_pid and new_pid != pid:
                    owner(new_pid, port, app, cfg, exe, parent=proc.pid)
                    time.sleep(3)
                    return proc.poll() is None and health(port)
            time.sleep(1)
        return False

    owner(pid, port, app, cfg, exe, True)
    try:
        check(not health(port), "서버가 자동 재시작됐습니다")
        final, dirs = scan()
        for rel in dirs:
            (backup/rel).mkdir(parents=True,exist_ok=True)
        for rel, meta in final.items():
            if copied.get(rel)!=meta:
                copy_checked(original(rel),backup/rel)
        check(scan()[0]==final, "백업 도중 변경된 파일이 있습니다")
        with tempfile.TemporaryDirectory(dir=dest) as scratch:
            for suffix in ("", "-wal", "-journal"):
                src = Path(str(saved(db)) + suffix)
                if src.exists():
                    shutil.copy2(src, Path(scratch) / src.name)
            check(database(Path(scratch)/db.name)==before, "대화 DB 백업 불일치")
        check(not health(port) and read(cfg)==conf and saved(cfg).read_bytes()==cfg.read_bytes(), "실행 중인 서버 또는 설정 변경 감지")
        check(all(saved(app/k).read_bytes()==v for k,v in old.items()), "코드 백업 불일치")
        (dest/"verified.txt").write_text("Backup verified: "+str(len(final)),encoding="utf8")
        print("백업 검증 완료 · " + ("대화와 화면 복원 중" if changes else "코드 변경 없이 재시작"),flush=True)
        for k,v in target.items():
            if k in changes:
                changed.append(k)
                replace(app/k,v)
        child = launch()
        check(ready(child), "복원본 시작 검사 실패")
        check(all(a>=b for a,b in zip(database(db),before)), "대화 수 확인 필요")
        print(("복원 성공" if changes else "기존 버전 일치 · 백업 완료") + " · 기존 DB 확인 · 창을 새로고침하세요", flush=True)
    except BaseException:
        if child is not None and child.poll() is None:
            new_pid = int(read(state).get("pid") or 0)
            if new_pid and new_pid not in (pid, child.pid) and health(port):
                owner(new_pid, port, app, cfg, exe, True, parent=child.pid)
            else:
                child.terminate()
            child.wait(timeout=20)
        check(not health(port), "서버가 다시 실행되어 중단했습니다. 백업 위치를 보존하세요")
        for k in reversed(changed):
            replace(app/k,old[k])
        print("이전 앱 재시작", "정상" if ready(launch()) else "실패 · startup.log 확인 필요")
        raise


if __name__=="__main__":
    try:
        print("차선우 실행 위치 자동 확인 중", flush=True)
        root,app,cfg = discover(*processes())
        main(root,sys.argv[1],app,cfg)
    except Exception as exc:
        print("중단",str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,
              getattr(exc,"winerror",""),flush=True)
        sys.exit(1)
