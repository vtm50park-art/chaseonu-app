"""Windows, existing installation only. Verified local backup + selective chat rollback."""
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


def owner(pid, port, app, cfg, exe, stop=False, parent=0):
    # Never stop by process name alone. Verify PID, listener, executable and exact arguments.
    ps = r"""
$ErrorActionPreference='Stop'
$id0=[int]$env:CHAT_TARGET
$p=Get-Process -Id $id0
$null=$p.Handle
$w=Get-CimInstance Win32_Process -Filter "ProcessId=$id0"
$cmd=$w.CommandLine.Replace('"','').Replace('/','\')
if([int]$env:CHAT_PARENT -and $id0 -ne [int]$env:CHAT_PARENT -and $w.ParentProcessId -ne [int]$env:CHAT_PARENT){exit 5}
if($w.ExecutablePath -notin @($env:CHAT_EXE,$env:CHAT_BASE) -or
   $cmd -notmatch ('(?i)(?:^|\s)'+[regex]::Escape($env:CHAT_SERVER)+'(?:\s|$)') -or
   $cmd -notmatch ('(?i)--config(?:=|\s+)'+[regex]::Escape($env:CHAT_CFG)+'(?:\s|$)')){exit 2}
if(-not (Get-NetTCPConnection -State Listen -LocalPort ([int]$env:CHAT_PORT) -OwningProcess $id0)){exit 3}
if($env:CHAT_STOP -eq 'yes'){ $p.Kill(); if(-not $p.WaitForExit(15000)){exit 4} }
"""
    env = dict(os.environ, CHAT_TARGET=str(pid), CHAT_PORT=str(port), CHAT_SERVER=str(app/"server.py"),
               CHAT_CFG=str(cfg), CHAT_EXE=str(exe), CHAT_PARENT=str(parent),
               CHAT_BASE=str(getattr(sys,"_base_executable",sys.executable)), CHAT_STOP="yes" if stop else "no")
    cmd = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    r = subprocess.run([str(cmd), "-NoProfile", "-NonInteractive", "-Command", ps], env=env, capture_output=True, timeout=40)
    check(not r.returncode, {2:"서버 실행 경로 또는 설정 인자가 다릅니다", 3:"포트 소유자가 다릅니다",
          4:"서버 종료 시간 초과", 5:"새 서버의 프로세스 관계가 다릅니다"}.get(r.returncode, "서버 식별 실패 또는 권한 부족"))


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


def preflight(app, target):
    check((app/"full_look.py").is_file() and (app/"slot_pick.py").is_file(), "설치본의 모델 모듈이 복원 대상과 다릅니다")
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


def main(root, archive):
    app = root/"app"
    cfg = app/"data/config.json"
    check(cfg.is_file(), "실제 설정 파일 없음")
    conf = read(cfg)
    data = (cfg.parent/conf.get("data_dir","./data")).resolve()
    check(data.is_relative_to(root), "데이터 경로가 백업 범위 밖입니다")
    db = data/"chaseonu.db"
    state = data/"self/app.json"
    record = read(state)
    check(Path(record["app_dir"]).resolve()==app and Path(record["config"]).resolve()==cfg, "실행 기록 불일치")
    pid, port, exe = int(record["pid"]), int(record["port"]), Path(record["python"])
    check(exe.is_file() and exe.name.lower() in ("python.exe","pythonw.exe"), "파이썬 경로 확인 필요")
    for opt in ("browser_profile_dir", "browser_link_dir"):
        value = (conf.get("tools") or {}).get(opt)
        if value:
            loc = (cfg.parent / value).resolve()
            check(not loc.exists() or loc.is_relative_to(root), "크롬 연결 폴더가 백업 범위 밖입니다")
    check(port==int(conf.get("port",8090)) and health(port), "기존 앱 응답을 확인하지 못했습니다")
    owner(pid, port, app, cfg, exe)
    print(f"실행 기록과 포트 소유자 일치 · PID {pid} · 포트 {port}", flush=True)
    before = database(db)
    target = payload(archive)
    old = preflight(app, target)
    if old == target:
        print("이미 복원 대상 버전입니다. 변경하지 않았습니다.")
        return
    dest = Path(os.environ["LOCALAPPDATA"])/"ChaseonuBackups"/datetime.now().strftime("%Y%m%d-%H%M%S")
    check(not dest.resolve().is_relative_to(root), "백업 위치 중복")
    dest.mkdir(parents=True)
    backup = dest/"original"
    print("백업 위치", dest, flush=True)
    files, dirs = inventory(root)
    total = sum(n for n,_ in files.values())
    check(shutil.disk_usage(dest).free > total + 2*1024**3, "백업 공간 부족. 앱은 변경하지 않았습니다")
    print(f"백업할 파일 {len(files)}개 · {total/1024**3:.1f} GB",flush=True)
    for rel in dirs:
        (backup/rel).mkdir(parents=True, exist_ok=True)
    copied, done = {}, 0
    for rel, meta in files.items():
        if (root/rel).is_relative_to(data) or rel.parts[0].lower()=="logs":
            continue
        copy_checked(root/rel,backup/rel)
        copied[rel] = meta
        done += meta[0]
        if len(copied)%1000==0 or meta[0]>1024**3:
            print(f"복사·검증 {done/1024**3:.1f} GB", flush=True)
    check(database(db)==before and health(port), "대화가 바뀌었거나 앱이 응답하지 않습니다")
    check(all((app/k).read_bytes()==v for k,v in old.items()), "작업 중 코드가 바뀌었습니다")
    check(not (data/"self/restart.json").exists() or (read(data/"self/restart.json") or {}).get("phase") not in ("waiting","swapping","switching","watching"), "이미 업데이트가 진행 중입니다")
    print("차선우 서버만 잠시 중지하고 데이터 백업을 마칩니다", flush=True)
    owner(pid, port, app, cfg, exe, True)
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

    try:
        check(not health(port), "서버가 자동 재시작됐습니다")
        final, dirs = inventory(root)
        for rel in dirs:
            (backup/rel).mkdir(parents=True,exist_ok=True)
        for rel, meta in final.items():
            if copied.get(rel)!=meta:
                copy_checked(root/rel,backup/rel)
        check(inventory(root)[0]==final, "백업 도중 변경된 파일이 있습니다")
        with tempfile.TemporaryDirectory(dir=dest) as scratch:
            for suffix in ("", "-wal", "-journal"):
                src = Path(str(backup/db.relative_to(root)) + suffix)
                if src.exists():
                    shutil.copy2(src, Path(scratch) / src.name)
            check(database(Path(scratch)/db.name)==before, "대화 DB 백업 불일치")
        check(not health(port) and read(cfg)==conf, "실행 중인 서버 또는 설정 변경 감지")
        check(all((backup/"app"/k).read_bytes()==v for k,v in old.items()), "코드 백업 불일치")
        (dest/"verified.txt").write_text("Backup verified: "+str(len(final)),encoding="utf8")
        print("백업 검증 완료. 대화와 화면 코드만 복원합니다",flush=True)
        for k,v in target.items():
            if old[k]!=v:
                changed.append(k)
                replace(app/k,v)
        child = launch()
        check(ready(child), "복원본 시작 검사 실패")
        check(all(a>=b for a,b in zip(database(db),before)), "대화 수 확인 필요")
        print("복원 성공 · 기존 DB 확인 · 창을 새로고침하세요", flush=True)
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
        main(Path(sys.argv[1]).resolve(),sys.argv[2])
    except Exception as exc:
        print("중단",str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,
              getattr(exc,"winerror",""),flush=True)
        sys.exit(1)
