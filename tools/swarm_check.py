#!/usr/bin/env python3
"""Runs the build-swarm slice end to end and checks the ten conditions in docs/orchestrator-design.md.

    python3 tools/swarm_check.py ./orchex [--slow]

It uses its own ORCHEX_HOME, a throwaway git project and a stand-in `claude`, so it costs nothing and
never touches your Orchex. --slow adds the time limit, which takes over a minute.
"""
import json, os, shutil, signal, socket, struct, subprocess, sys, tempfile, time
from pathlib import Path

STANDIN = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys, time
from pathlib import Path
brief = sys.argv[sys.argv.index("-p") + 1]
node = re.search(r'Your task is "([^"]+)"', brief).group(1)
ctl = Path(os.environ["STANDIN"])
how = json.loads((ctl / "how.json").read_text()).get(node, {})
def note(what):
    with open(ctl / "seen.jsonl", "a") as f:
        f.write(json.dumps({"what": what, "node": node, "t": time.time(), "cwd": os.getcwd(), "pid": os.getpid(), "args": sys.argv[1:], "head": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()}) + "\n")
note("start")
time.sleep(how.get("sleep", 0.3))
calc = Path("calc.py")
if how.get("deny"):
    print(json.dumps({"is_error": False, "result": "I could not run that.", "total_cost_usd": 0.001, "permission_denials": [{"tool_name": "Bash"}]})); sys.exit()
if how.get("leave"): subprocess.Popen(["sleep", "300"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if not how.get("idle"):
    if node == "left": calc.write_text(calc.read_text() + "def add(a, b): return a + b\n")
    if node == "right": calc.write_text(calc.read_text() + "def mul(a, b): return a * b\n")
    if node == "join":
        other = re.search(r"NOT in your copy. See it with: git show (\w+)", brief).group(1)
        theirs = subprocess.check_output(["git", "show", other + ":calc.py"], text=True)
        calc.write_text(calc.read_text() + "".join(l for l in theirs.splitlines(True) if l.startswith("def mul")))
if how.get("half"):
    # Work in progress, with git's own state as an interruption may leave it, which then goes on for ever.
    Path("half.txt").write_text(f"half of {node}\n"); calc.write_text("def broken(:\n")
    lock = Path(subprocess.check_output(["git", "rev-parse", "--git-path", "index.lock"], text=True).strip()); lock.write_text("")
    if how["half"] == "nogit": Path(".git").write_text("gitdir: /nowhere\n")
    if how["half"] == "inner": subprocess.run("mkdir in && cd in && git init -q && echo x > x && git add x && git -c user.name=t -c user.email=t@l commit -qm x", shell=True)
    note("half"); time.sleep(300)
note("end")
print(json.dumps({"is_error": False, "result": f"{node} is done.", "total_cost_usd": 0.002, "permission_denials": [], "usage": {}}))
'''
BOTH = 'python3 -c "import calc; assert calc.add(2, 3) == 5 and calc.mul(2, 3) == 6"'
SPAWN, CALL, ATTACH, STATE, OUTPUT, SPAWNED, RESULT = 3, 11, 9, 64, 66, 67, 69
orchex = os.path.abspath(sys.argv[1])
top = Path(tempfile.mkdtemp(prefix="oxs", dir="/tmp")).resolve()
home, repo, ctl, bindir = (top / n for n in ("home", "demo", "ctl", "bin"))
env = {k: v for k, v in os.environ.items() if not k.startswith(("ORCHEX_", "TMUX", "CLAUDE"))}
env.update(ORCHEX_HOME=str(home), STANDIN=str(ctl), PATH=f"{bindir}:{env['PATH']}", PYTHONDONTWRITEBYTECODE="1")
failed = []
daemon = None


def ok(what, good, more=""):
    print(f"  {'ok  ' if good else 'FAIL'} {what}" + (f"\n       {more}" if more and not good else ""), flush=True)
    if not good: failed.append(what)


def git(*a): return subprocess.run(["git", *a], cwd=repo, env=env, capture_output=True, text=True)


def frame(kind, sid, data=b""): return struct.pack("<IBI", len(data) + 5, kind, sid) + data


def frames(s, until, wait=10):
    rx, out, end = b"", [], time.time() + wait
    while time.time() < end:
        s.settimeout(max(0.01, end - time.time()))
        try: got = s.recv(65536)
        except TimeoutError: break
        if not got: break
        rx += got
        while len(rx) >= 4 and len(rx) >= 4 + struct.unpack("<I", rx[:4])[0]:
            n = 4 + struct.unpack("<I", rx[:4])[0]
            out.append((rx[4], struct.unpack("<I", rx[5:9])[0], rx[9:n])); rx = rx[n:]
            if out[-1][0] == until: return out
    return out


def connect():
    s = socket.socket(socket.AF_UNIX); s.connect(str(home / "daemon.sock")); return s


def call(sid, op, **args):
    with connect() as s:
        s.sendall(frame(CALL, sid, json.dumps({"op": op, **args}).encode()))
        kind, good, text = frames(s, RESULT)[-1]
        return bool(good), text.decode()


def up():
    global daemon
    daemon = subprocess.Popen([orchex, "daemon"], env=env, cwd="/", stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(200):
        try: connect().close(); return
        except OSError: time.sleep(0.02)
    sys.exit("the daemon did not start")


def crash(): daemon.kill(); daemon.wait()


def conductor():
    """Starts the main chat, with a stand-in for Pi, and answers its session number."""
    with connect() as s:
        s.sendall(frame(SPAWN, 0, json.dumps({"project": 0, "kind": "conductor", "rows": 24, "cols": 80}).encode()))
        return frames(s, SPAWNED)[-1][1]


def reports(sid): return call(sid, "take_reports")[1]


def start(how={}, slots=2, budget=1.0, cap=0.1, checks=True, minutes=5):
    (ctl / "how.json").write_text(json.dumps(how)); (ctl / "seen.jsonl").write_text("")
    spec = {"name": "Add and multiply", "budget": budget, "per_attempt": cap, "slots": slots, "minutes": minutes, "nodes": [
        {"key": "left", "brief": "Add add().", "check": 'python3 -c "import calc; calc.add"' if checks else ""},
        {"key": "right", "brief": "Add mul().", "check": 'python3 -c "import calc; calc.mul"' if checks else ""},
        {"key": "join", "brief": "Have both.", "base": "left", "read": ["right"], "check": BOTH if checks else ""}]}
    (top / "swarm.json").write_text(json.dumps(spec))
    r = subprocess.run([orchex, "swarm", "run", str(top / "swarm.json")], cwd=repo, env=env, capture_output=True, text=True)
    if r.returncode: sys.exit(f"swarm run failed: {r.stderr}")
    return r.stdout.split()[1].rstrip(":")


def log(i):
    text = (home / "swarms" / i / "log.jsonl").read_text()
    return [{"node": "", **json.loads(l)} for l in text.splitlines(True) if l.endswith("\n")]


def seen(): return [json.loads(l) for l in (ctl / "seen.jsonl").read_text().splitlines()]


def until(what, test, wait=30):
    end = time.time() + wait
    while time.time() < end:
        try:
            if test(): return True
        except (OSError, ValueError): pass
        time.sleep(0.03)
    ok(f"waiting: {what}", False); return False


def ended(i, wait=30): return until(f"{i} ends", lambda: any(e["ev"] == "ended" for e in log(i)), wait)


def of(i, ev, node=None): return [e for e in log(i) if e["ev"] == ev and (node is None or e["node"] == node)]


def leftovers(): return [str(p) for p in (home / "worktrees").glob("*/*")] if (home / "worktrees").exists() else []


def alive(pid):
    try: os.kill(pid, 0); return True
    except OSError: return False


def main():
    for d in (home, repo, ctl, bindir): d.mkdir()
    (bindir / "claude").write_text(STANDIN); (bindir / "pi").write_text("#!/bin/sh\nexec sleep 100000\n")
    for p in bindir.iterdir(): p.chmod(0o755)
    (home / "projects").write_text(f"{repo}\n")
    (repo / "calc.py").write_text("# calc\n")
    git("init", "-qb", "main"); git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "first")
    (repo / "mine.txt").write_text("not committed\n")
    first = git("rev-parse", "HEAD").stdout.strip()
    folder = lambda: ({p.name: p.read_text() for p in repo.iterdir() if p.is_file()}, git("status", "--porcelain").stdout, git("rev-parse", "HEAD").stdout, git("branch", "-a").stdout, git("stash", "list").stdout)
    before = folder()
    up(); main_chat = conductor()

    print("A normal run (1, 2, 3, 7)")
    ui = connect(); ui.sendall(frame(ATTACH, 0))
    a = start(); ended(a)
    t = {(s["node"], s["what"]): s for s in seen()}
    order = [(e["ev"], e["node"]) for e in log(a)]
    ok("1  join starts only after left and right are sealed", order.index(("started", "join")) > max(order.index(("done", "left")), order.index(("done", "right")))
       and t["join", "start"]["t"] > max(t["left", "end"]["t"], t["right", "end"]["t"]), order)
    ok("1  left and right did run at the same time", t["left", "start"]["t"] < t["right", "end"]["t"] and t["right", "start"]["t"] < t["left", "end"]["t"])
    ok("2  three separate worktrees", len({t[n, "start"]["cwd"] for n in ("left", "right", "join")}) == 3 and all(t[n, "start"]["cwd"].startswith(str(home)) for n in ("left", "right", "join")))
    ok("2  the project's folder, branch, status and stash are unchanged", folder() == before)
    made = {n: of(a, "done", n)[0]["commit"] for n in ("left", "right", "join")}
    ok("3  join's commit descends from left's", git("merge-base", "--is-ancestor", made["left"], made["join"]).returncode == 0)
    out = top / "out"; out.mkdir(); (out / "calc.py").write_text(git("show", made["join"] + ":calc.py").stdout)
    ok("3  join's commit has both functions", subprocess.run(["sh", "-c", BOTH], cwd=out, env=env).returncode == 0)
    s = {n: of(a, "started", n)[0] for n in ("left", "right", "join")}
    ok("7  the log has the commit each attempt started from", s["left"]["commit"] == s["right"]["commit"] == first and s["join"]["commit"] == made["left"])
    ok("7  and that is where its worktree really stood", all(t[n, "start"]["head"] == s[n]["commit"] for n in s))
    ok("7  the log has the commits join was given", {g["node"]: g["commit"] for g in s["join"]["given"]} == {"left": made["left"], "right": made["right"]})
    fs = frames(ui, None, 0.5); ui.close()
    sids = {e["session"] for e in of(a, "started")}
    ok("   nodes never show in an open window", not any(k == OUTPUT and i in sids for k, i, _ in fs) and not any(x["id"] in sids for k, _, d in fs if k == STATE for x in json.loads(d)["sessions"]))
    got = reports(main_chat)
    ok("   one report", got.count("The swarm") == 1 and "3 of 3" in got, got)
    ok("   and only once", reports(main_chat) == "")

    print("A failing node (4)")
    b = start({"right": {"idle": True}}); ended(b); got = reports(main_chat)
    ok("4  join is skipped and never ran", of(b, "skipped", "join") and not of(b, "started", "join") and not any(x["node"] == "join" for x in seen()))
    ok("4  the single report says why", got.count("The swarm") == 1 and "join: skipped" in got and "right was failed: Its check failed" in got, got)

    print("Slots and budget (5)")
    c = start(slots=1); ended(c); reports(main_chat)
    spans = sorted((x["t"], 1 if x["what"] == "start" else -1) for x in seen()); n = most = 0
    for _, d in spans: n += d; most = max(most, n)
    ok("5  with one slot they run one at a time", most == 1 and len(spans) == 6)
    d = start(budget=0.05, cap=0.1); ended(d); got = reports(main_chat)
    ok("5  without budget for a full cap nothing starts", not of(d, "started") and seen() == [] and "budget" in got, got)

    print("Refused permission (8)")
    e = start({"left": {"deny": True}}, checks=False); ended(e); got = reports(main_chat)
    ok("8  a refusal without a check is a failure", of(e, "failed", "left") and "refused permission" in of(e, "failed", "left")[0]["text"], got)

    print("The daemon is killed twice, with kill -9 (6)")
    f = start({"left": {"sleep": 3}, "join": {"sleep": 3}})
    until("right is done", lambda: of(f, "done", "right"))
    until("left is running", lambda: of(f, "running", "left"))
    pid = next(x["pid"] for x in seen() if x["node"] == "left")
    crash(); time.sleep(0.5)
    ok("6  its agent does not go on without it", not alive(pid))
    ok("6  left was not done when it was killed", not of(f, "done", "left"))
    with open(home / "swarms" / f / "log.jsonl", "a") as x: x.write('{"ev":"done","node":"le')
    (ctl / "how.json").write_text(json.dumps({"join": {"sleep": 3}}))
    up()
    until("join is running", lambda: of(f, "running", "join"))
    ok("6  left started again from the same commit", [x["commit"] for x in of(f, "started", "left")] == [first, first] and len(of(f, "cut", "left")) == 1)
    crash(); (ctl / "how.json").write_text("{}"); up(); ended(f)
    ok("6  the swarm still finished", all(of(f, "done", n) for n in ("left", "right", "join")))
    ok("6  sealed nodes did not run again", len(of(f, "started", "right")) == 1 and len(of(f, "started", "left")) == 2 and len(of(f, "started", "join")) == 2)
    print("     the log: " + ", ".join(f"{x['ev']} {x['node']}".strip() for x in log(f)))

    print("Ids and reports after a restart (9)")
    used = {main_chat} | {x["session"] for i in (a, b, c, d, e, f) for x in of(i, "started")} | {int(i[1:]) for i in (a, b, c, d, e, f)}
    crash(); up(); main_chat = conductor()
    ok("9  a new session's number was never used before", main_chat > max(used), (main_chat, used))
    got = reports(main_chat)
    ok("9  the report nobody had taken is still delivered", got.count("The swarm") == 1 and f"({f})" in got and "3 of 3" in got, got)
    old = main_chat; crash(); up(); main_chat = conductor()
    ok("9  nor is an ordinary session's, which no swarm's log mentions", main_chat > old, (main_chat, old))
    ok("9  and is not delivered again once taken", reports(main_chat) == "")
    g = start(); ended(g); reports(main_chat)
    ok("9  a new swarm's id was never used before", int(g[1:]) > max(used))

    print("Cancelling")
    h = start({"left": {"sleep": 60}, "right": {"sleep": 60}}); until("both run", lambda: len(seen()) == 2)
    pids = [x["pid"] for x in seen()]
    r = subprocess.run([orchex, "swarm", "cancel", h], env=env, capture_output=True, text=True); ended(h, 5)
    ok("   a cancelled swarm ends at once and its agents stop", r.returncode == 0 and "was cancelled" in reports(main_chat) and until("agents stop", lambda: not any(map(alive, pids)), 3))

    print("What an interrupted attempt had is kept")
    half = lambda n: lambda: sum(x["what"] == "half" for x in seen()) == n
    k = start({"left": {"half": "lock"}, "right": {"half": "nogit"}}); until("both are half done", half(2))
    subprocess.run([orchex, "swarm", "cancel", k], env=env, capture_output=True); ended(k, 10); got = reports(main_chat)
    saved = {e["node"]: e.get("commit", "") for e in of(k, "kept")}
    ok("   cancelled: each one's work is a commit, in spite of a stale lock or broken git data", all(git("show", f"{saved.get(n)}:half.txt").stdout == f"half of {n}\n" for n in ("left", "right")), log(k))
    ok("   labelled as interrupted, on top of what it started from", "left, attempt 1, interrupted" in git("log", "-1", "--format=%s", saved["left"]).stdout and git("rev-parse", saved["left"] + "^").stdout.strip() == first)
    ok("   the one report says which commits", all(c in got for c in saved.values()) and "was interrupted" in got, got)
    ok("   and so does swarm show", saved["left"] in subprocess.run([orchex, "swarm", "show", k], env=env, capture_output=True, text=True).stdout)
    ok("   with a ref, so git keeps them", git("rev-parse", f"refs/orchex/{k}/left/1").stdout.strip() == saved["left"])
    k = start({"left": {"half": "lock"}}); until("left is half done", half(1)); crash(); (ctl / "how.json").write_text("{}"); up(); ended(k); main_chat = conductor(); got = reports(main_chat)
    saved = {e["node"]: e.get("commit", "") for e in of(k, "kept")}
    ok("   the daemon is killed: the half is kept, and the new attempt starts clean and finishes", git("show", f"{saved.get('left')}:half.txt").stdout and "3 of 3" in got and saved["left"] in got and "broken" not in git("show", of(k, "done", "left")[0]["commit"] + ":calc.py").stdout, got)
    k = start({"left": {"half": "lock"}}); until("left is half done", half(1)); pid = next(x["pid"] for x in seen() if x["what"] == "half")
    os.kill(int(subprocess.check_output(["ps", "-o", "ppid=", "-p", str(pid)])), signal.SIGKILL); ended(k, 10); reports(main_chat)
    ok("   the wrapper crashes: kept too", [git("show", f"{e.get('commit')}:half.txt").stdout for e in of(k, "kept")] == ["half of left\n"], log(k))
    k = start({"left": {"half": "inner"}}); until("left is half done", half(1)); subprocess.run([orchex, "swarm", "cancel", k], env=env, capture_output=True); ended(k, 10); got = reports(main_chat)
    held = home / "worktrees" / k / "left-1"
    ok("   what can't be committed whole stays in its folder, and the report says where", (held / "in/x").exists() and str(held) in got and "could not be committed" in got, got)
    subprocess.run(["git", "worktree", "remove", "--force", "--force", str(held)], cwd=repo, env=env, capture_output=True)

    print("The setup command")
    (home / "config").write_text("project.demo.setup = cp \"$ORCHEX_PROJECT/mine.txt\" got.txt\n"); k = start(); ended(k); reports(main_chat)
    ok("   runs in each attempt's worktree first", git("show", of(k, "done", "left")[0]["commit"] + ":got.txt").stdout == "not committed\n", log(k))
    (home / "config").write_text("project.demo.setup = echo no luck; exit 3\n"); k = start(); ended(k); got = reports(main_chat)
    ok("   and when it fails no agent is paid for", "setup command failed" in got and "code 3" in got and seen() == [], got)
    (home / "config").write_text("")

    if "--slow" in sys.argv:
        print("The time limit")
        i = start({"left": {"half": "lock"}, "right": {"leave": True}}, minutes=1); ended(i, 90)
        ok("   a run past its minutes is stopped", "after 1 minutes" in of(i, "failed", "left")[0]["text"])
        ok("   and what it had is kept", [git("show", f"{e.get('commit')}:half.txt").stdout for e in of(i, "kept", "left")] == ["half of left\n"], log(i))
        ok("   something an agent left running does not hold the swarm up", bool(of(i, "done", "right")))

    print("Afterwards (10)")
    ok("10 the worktrees are gone", until("worktrees go", lambda: not leftovers(), 5) and len(git("worktree", "list").stdout.splitlines()) == 1, leftovers())
    swarms = [x.name for x in (home / "swarms").iterdir()]
    arts = [x["commit"] for i in swarms for x in of(i, "done")]
    ok(f"10 all {len(arts)} artifacts are readable, even after git gc", git("gc", "-q", "--prune=now").returncode == 0 and all(git("show", "--stat", c).returncode == 0 for c in arts))
    ok("   the project's folder is still unchanged", folder() == before)
    print("\n" + subprocess.run([orchex, "swarm", "show", f], env=env, capture_output=True, text=True).stdout)


try: main()
finally:
    if daemon and daemon.poll() is None: subprocess.run([orchex, "stop"], env=env, capture_output=True)
    if failed: print(f"\n{len(failed)} failed; everything is in {top}")
    else: shutil.rmtree(top, ignore_errors=True)
print("FAILED" if failed else "All of it holds."); sys.exit(bool(failed))
