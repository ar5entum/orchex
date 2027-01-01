#!/usr/bin/env python3
"""Runs sessions in worktrees end to end: starting, committing, merging, conflicts, resuming, cleaning up.

    python3 tools/tree_check.py ./orchex

It uses its own ORCHEX_HOME, throwaway git projects and a stand-in `claude` that does what a brief says
between [[ and ]], so it costs nothing and never touches your Orchex.
"""
import fcntl, json, os, pty, re, select, shutil, signal, socket, struct, subprocess, sys, tempfile, termios, threading, time
from concurrent.futures import ThreadPoolExecutor

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "./orchex")
CLAUDE = r'''#!/usr/bin/env python3
import json, os, re, select, subprocess, sys, time, tty, uuid
if "--version" in sys.argv: print("1.0.0"); sys.exit()
a = sys.argv[1:]; hooks = json.load(open(a[a.index("--settings") + 1]))["hooks"]
sid = a[a.index("--resume") + 1] if "--resume" in a else str(uuid.uuid4())
def fire(event, **more): subprocess.run(hooks[event][0]["hooks"][0]["command"], shell=True, input=json.dumps({"hook_event_name": event, **more}).encode())
def do(text):
    fire("UserPromptSubmit", prompt=text)
    d = os.path.expanduser("~/.claude/projects/" + re.sub("[^A-Za-z0-9]", "-", os.getcwd())); os.makedirs(d, exist_ok=True)
    with open(f"{d}/{sid}.jsonl", "a") as f: f.write(json.dumps({"type": "last-prompt", "lastPrompt": text}) + "\n")
    for sh in re.findall(r"\[\[(.*?)\]\]", text, re.S): subprocess.run(sh, shell=True, capture_output=True)
    m = re.search(r"files are in conflict: (.*?)\.\n", text.replace("\r", "\n"))
    for f in (m[1].split(", ") if m else []):
        lines = [l for l in open(f) if not re.match(r"<<<<<<< |=======$|>>>>>>> |\|\|\|\|\|\|\| ", l)]; open(f, "w").writelines(lines)
    fire("Stop", last_assistant_message="did it in " + os.getcwd())
tty.setraw(0); fire("SessionStart")
if a and a[-1].startswith("Task from"): do(a[-1])
got = ""
while True:
    if select.select([0], [], [], 0.4)[0]: got += os.read(0, 65536).decode()
    elif got.strip(): do(got); got = ""
'''
PI = '#!/bin/sh\n[ "$1" = --version ] && { echo 1.0.0; exit; }\necho "$ORCHEX_SESSION" > "$HOME/sid"\necho PI-READY\nexec cat\n'


class Home:
    def __init__(self, files={"app.txt": "one\ntwo\nthree\n"}, test="true", name="app", inner=""):
        self.dir = d = os.path.realpath(tempfile.mkdtemp(dir="/tmp", prefix="oxt"))
        self.repo = f"{d}/u/code/{name}"; self.app = f"{self.repo}/{inner}".rstrip("/"); self.name = os.path.basename(self.app)
        for p in (self.app, f"{d}/b", f"{d}/o/conductor"): os.makedirs(p)
        for prog, text in (("pi", PI), ("claude", CLAUDE)):
            open(f"{d}/b/{prog}", "w").write(text); os.chmod(f"{d}/b/{prog}", 0o755)
        py = os.path.dirname(os.path.realpath(shutil.which("python3")))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("ORCHEX_", "TMUX", "CLAUDE", "SSH_", "GIT_")) and k != "COLORTERM"}
        self.env.update(ORCHEX_HOME=f"{d}/o", HOME=f"{d}/u", PATH=f"{d}/b:{py}:/usr/bin:/bin", TERM="xterm-256color", SHELL="/bin/sh", ORCHEX_SPLASH="off")
        open(f"{d}/u/.gitconfig", "w").write("[user]\n\tname = Person\n\temail = person@localhost\n[commit]\n\tgpgsign = true\n")
        open(f"{d}/o/projects", "w").write(self.app + "\n")
        if test: self.config(f"project.{self.name}.test = {test}")
        for f, text in files.items(): open(f"{self.app}/{f}", "w").write(text)
        if files: self.git("init", "-qb", "main"); self.git("add", "-A"); self.git("-c", "commit.gpgsign=false", "commit", "-qm", "first")
        pid, fd = pty.fork()
        if pid == 0: os.execve(BIN, ["orchex", self.app], self.env)
        self.pid, self.fd, self.seen = pid, fd, b""; fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 130, 0, 0))
        threading.Thread(target=self.drain, daemon=True).start()
        self.wait(lambda: open(f"{d}/u/sid").read().strip()); self.wait(lambda: self.call("list_sessions")[0])
        self.out = []

    def drain(self):
        while True:
            try: self.seen += os.read(self.fd, 65536)
            except OSError: return

    def config(self, line): open(f"{self.dir}/o/config", "a").write(line + "\n")
    def git(self, *a, at=None): return subprocess.run(["git", *a], cwd=at or self.repo, env=self.env, capture_output=True, text=True).stdout.strip()
    def ok(self, what, good, seen=""): self.out.append((bool(good), what if good else f"{what}\n         {str(seen).strip()}"))

    def wait(self, test, t=10):
        end = time.time() + t
        while time.time() < end:
            try:
                x = test()
                if x: return x
            except (OSError, ValueError): pass
            time.sleep(0.05)
        return None

    def call(self, op, **more):
        s = socket.socket(socket.AF_UNIX); s.connect(f"{self.dir}/o/daemon.sock"); s.settimeout(10)
        body = json.dumps({"op": op, **more}).encode(); s.sendall(struct.pack("<IBI", len(body) + 5, 11, int(open(f"{self.dir}/u/sid").read())) + body); rx = b""
        while len(rx) < 9 or len(rx) < 4 + struct.unpack("<I", rx[:4])[0]: rx += s.recv(65536)
        s.close(); return struct.unpack("<I", rx[5:9])[0] == 1, rx[9:].decode()

    def report(self, t=12): return self.wait(lambda: self.call("take_reports")[1], t) or ""
    def start(self, title, sh, **more): return self.call("start_agent", project=self.name, title=title, text=f"Please [[{sh}]]", **more)
    def work(self, title, sh, **more): good, said = self.start(title, sh, **more); return self.report() if good else said

    def run(self, *a, **env):
        r = subprocess.run([BIN, *a], env={**self.env, **env}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=40); return r.returncode, r.stdout + r.stderr

    def tree(self, name): return f"{self.dir}/o/trees/{self.name}/{name}"
    def read(self, path): return open(path).read() if os.path.exists(path) else None
    def log(self): return [json.loads(l) for l in open(f"{self.dir}/o/trees.jsonl")]
    def sid(self, title): return int(re.search(rf"(\d+): \S.* / {title} ", self.call("list_sessions")[1])[1])
    def stop(self, title): return self.call("stop_session", session=self.sid(title))

    def close(self):
        self.run("stop")
        try: os.kill(self.pid, signal.SIGKILL)
        except OSError: pass
        os.waitpid(self.pid, 0); shutil.rmtree(self.dir, ignore_errors=True)


def merging(h):
    ok = h.ok
    h.start("Fix one", "sed -i.bak s/two/TWO/ app.txt; rm app.txt.bak; echo a > a.txt"); h.start("Fix two", "sed -i.bak s/two/2/ app.txt; rm app.txt.bak")
    both = h.report(); both += "" if "fix-two" in both and "fix-one" in both else h.report()
    ok("two sessions changed the same line at once, each in its own copy", "TWO" in h.read(h.tree("fix-one") + "/app.txt") and "2" in h.read(h.tree("fix-two") + "/app.txt"), both)
    ok("the project's folder did not change", h.read(h.app + "/app.txt") == "one\ntwo\nthree\n" and not h.git("status", "--porcelain"))
    ok("a report has the branch, what changed and how to merge", all(x in both for x in ("branch orchex/fix-one", "2 files changed", "a.txt", "ctrl+b, then :merge fix-one (over ssh or in a narrow window: ::merge fix-one)", "orchex merge fix-one")), both)
    ok("the commit is the person's, named after the session", h.git("log", "-1", "--format=%an %s", "orchex/fix-one") == "Person Fix one")
    _, said = h.call("list_sessions"); ok("the main chat knows which session has which worktree", "branch orchex/fix-one" in said, said)
    code, said = h.run("worktrees"); ok("one line each, and both fit for now", len(said.splitlines()) == 2 and said.count("1 ahead of main  clean  merges cleanly") == 2, said)
    code, said = h.run("merge", "fix-one"); ok("one merges", code == 0 and "TWO" in h.read(h.app + "/app.txt") and "merged into main" in said, said)
    e = h.log()[-1]; ok("the log has branch, base, test and commit", e["ev"] == "merged" and e["branch"] == "orchex/fix-one" and len(e["base"]) == 40 and e["tested"] == "passed: true" and e["commit"] == h.git("rev-parse", "main"), e)
    _, said = h.run("worktrees"); ok("the other now shows its conflict before anyone merges", "CONFLICTS with main" in said, said)
    was, tip = h.git("rev-parse", "main"), h.git("rev-parse", "orchex/fix-two")
    code, said = h.run("merge", "fix-two"); ok("a conflict stops at the rebase and shows both sides", code == 1 and "stopped at the rebase step" in said and re.search(r"main has:\n\s+TWO\n\s+the session has:\n\s+2\n", said), said)
    ok("and changes nothing", h.git("rev-parse", "main") == was and h.git("rev-parse", "orchex/fix-two") == tip and not h.git("status", "--porcelain", at=h.tree("fix-two")))
    ok("and is in the log", h.log()[-1]["ev"] == "refused" and h.log()[-1]["text"].startswith("rebase"))
    code, said = h.run("resolve", "fix-two"); ok("its own session is asked to sort it out", code == 0 and "is sorting out" in said, said)
    said = h.report(); ok("and reports that it is ready", "::merge fix-two" in said, said)
    code, said = h.run("merge", "fix-two"); ok("then it merges, without asking about the conflict again", code == 0 and h.read(h.app + "/app.txt") == "one\n2\nTWO\nthree\n", said)
    code, said = h.run("merge", "fix-two"); ok("nothing new is not merged twice", code == 1 and "nothing new to merge" in said, said)
    h.start("Slow", "echo s > s.txt; sleep 4"); h.wait(lambda: h.read(h.tree("slow") + "/s.txt"))
    code, said = h.run("merge", "slow"); ok("one that is still working is not merged", code == 1 and "still working" in said, said)
    code, said = h.run("discard", "slow"); ok("nor discarded", code == 1 and os.path.isdir(h.tree("slow")), said)
    h.report(); open(h.tree("slow") + "/more.txt", "w").write("x")
    code, said = h.run("merge", "slow"); ok("one with uncommitted changes is not merged", code == 1 and "not committed" in said and "check step" in said, said)
    os.remove(h.tree("slow") + "/more.txt"); open(h.app + "/s.txt", "w").write("the person's own\n")
    code, said = h.run("merge", "slow"); ok("a merge that would overwrite the person's own file stops, and the file stays", code == 1 and "merge step" in said and h.read(h.app + "/s.txt") == "the person's own\n", said)
    code, said = h.run("merge", "slow", ORCHEX_ROLE="agent"); ok("an agent can't merge", code == 1 and "only the person" in said, said)
    code, said = h.run("merge", "nope", "fix-one"); ok("a name that is none stops before anything", code == 1 and "Nothing was merged" in said, said)


def queue(h):
    ok = h.ok
    # Fine apart, broken together, without a conflict git could see.
    for t, f in (("Left", "left.txt"), ("Right", "right.txt"), ("Third", "third.txt")): h.start(t, f"echo x > {f}")
    got = ""
    for _ in range(3): got += h.report(6) if got.count("::merge") < 3 else ""
    code, said = h.run("merge", "--all")
    ok("a queue tests each on top of the last, and stops only the one that breaks", code == 1 and "2 of 3 merged" in said and "stopped at the test step" in said, said)
    ok("the ones that passed are in, the broken one is not", sorted(f for f in os.listdir(h.app) if f.endswith(".txt")) in (["app.txt", "left.txt", "third.txt"], ["app.txt", "right.txt", "third.txt"]), os.listdir(h.app))
    bad = [e for e in h.log() if e["ev"] == "refused"]; ok("its failure is logged with the test", len(bad) == 1 and bad[0]["tested"].startswith("failed: "), bad)
    b = bad[0]; ok("its branch is back where it was", h.git("rev-parse", b["branch"]) == [e for e in h.log() if e["ev"] == "committed" and e["tree"] == b["tree"]][-1]["commit"])
    ok("main passes its test", subprocess.run(["sh", "-c", TOGETHER], cwd=h.app).returncode == 0)


def resuming(h):
    ok = h.ok
    h.work("Old", "echo 1 > o.txt"); _, past = h.call("past_sessions", project="app"); i = re.search(r"in worktree old\), id (\S+)", past); ok("its conversation is listed with its worktree", i, past); i = i[1]
    good, said = h.start("Again", "echo 2 > p.txt", resume=i); ok("while it is open, a second session can't get into the same worktree", not good and "Send it a message" in said, said)
    h.stop("Old"); good, said = h.start("Again", "echo 2 > p.txt", resume=i); rep = h.report()
    ok("resumed, it is back in the same worktree and says so", good and "back in the worktree" in said and "trees/app/old" in rep and h.read(h.tree("old") + "/p.txt"), said + rep)
    h.stop("Again"); shutil.rmtree(h.tree("old")); h.start("Again", "echo 3 > q.txt", resume=i); h.report()
    ok("with its folder deleted by hand, it gets it back from the branch", h.read(h.tree("old") + "/o.txt") and h.read(h.tree("old") + "/q.txt"))
    open(h.tree("old") + "/left.txt", "w").write("not committed\n")
    code, said = h.run("discard", "old"); sha = re.search(r"commit ([0-9a-f]{40})", said)
    ok("discard removes the folder and the branch", code == 0 and not os.path.exists(h.tree("old")) and not h.git("branch", "--list", "orchex/old"), said)
    ok("closes its session", "Again" not in h.call("list_sessions")[1]); ok("logs the commit first", sha and h.log()[-1]["ev"] == "discarded" and h.log()[-1]["commit"] == sha[1])
    ok("which still has everything, also what was not committed", h.git("show", f"{sha[1]}:left.txt") == "not committed" and h.git("show", f"{sha[1]}:q.txt") == "3")
    ok("and which git will not clean up", sha[1] in h.git("for-each-ref", "refs/orchex/discarded"))
    good, said = h.start("Back", "echo 4 > r.txt", resume=i); rep = h.report(); ok("resumed after that, it starts from the project and says so", "was discarded" in said and "trees/app/old" in rep and not h.read(h.tree("old") + "/q.txt"), said + rep)
    d = os.path.join(h.dir, "u/.claude/projects", re.sub("[^A-Za-z0-9]", "-", h.app)); os.makedirs(d); open(d + "/before.jsonl", "w").write(json.dumps({"type": "last-prompt", "lastPrompt": "older"}) + "\n")
    good, said = h.start("Before", "echo 5 > t.txt", resume="before"); h.report(); ok("a conversation from the project's folder goes on there, and says so", "has no worktree" in said and h.read(h.app + "/t.txt"), said)
    os.remove(h.app + "/t.txt")
    h.start("Killed", "echo half > half.txt; sleep 30"); h.wait(lambda: h.read(h.tree("killed") + "/half.txt")); h.stop("Killed")
    ok("a session closed in mid-work leaves a commit", h.wait(lambda: h.git("show", "orchex/killed:half.txt") == "half"))
    h.work("Done", "echo d > d.txt; echo secret > .env"); h.run("merge", "done"); h.stop("Back")
    _, said = h.run("worktrees", "prune"); ok("prune keeps what is open or not merged", "app/done: session" in said and "app/killed: 1 commit not merged" in said, said)
    h.stop("Done"); _, said = h.run("worktrees", "prune"); ok("and removes what is merged and closed", "removed  app/done" in said and not os.path.exists(h.tree("done")) and os.path.exists(h.tree("killed")), said)
    os.makedirs(h.tree("stray")); _, said = h.run("worktrees"); ok("a folder nobody recorded is still listed", "app/stray  not in the log" in said, said)


def odd(h):
    ok = h.ok
    good, said = h.start("Plain", "true"); ok("a project that is not in git is refused, with both ways out", not good and "git init" in said and "ctrl+b, then :isolate off (over ssh or in a narrow window: ::isolate off)" in said, said)
    h.call("set_worktrees", project=h.name, text="off"); good, said = h.start("Plain", "echo x > x.txt"); h.report()
    ok("with worktrees off it works in the folder, and says so", good and "project's own folder" in said and h.read(h.app + "/x.txt"), said)
    h.call("set_worktrees", project=h.name, text="on"); h.git("init", "-q"); good, said = h.start("Early", "true"); rep = h.report()
    ok("a repository without a commit says what is missing", "has no commit yet" in rep, said + rep)


def inner(h):
    ok = h.ok; rep = h.work("It's \"odd\" $(x)", "echo x > x.txt")
    ok("a project inside a repository, with a quote and a space in its name, starts in its own part", h.read(f"{h.dir}/o/trees/{h.name}/it-s-odd-x/{h.name}/x.txt"), rep)
    code, said = h.run("merge", "it-s-odd-x"); ok("and merges", code == 0 and h.read(h.app + "/x.txt"), said)
    h.git("checkout", "-qb", "feature"); h.work("On feature", "echo f > f.txt"); h.git("checkout", "-q", "main")
    code, said = h.run("merge", "on-feature"); ok("work begun on another branch goes back to that one, also when it is not checked out", code == 0 and h.git("show", f"feature:{h.name}/f.txt") == "f" and not h.read(h.app + "/f.txt"), said)


def typed(h):
    ok = h.ok; h.work("Typed", "echo t > t.txt")
    code, said = h.run("merge", "typed"); ok("without a test command and nobody to ask, nothing is merged", code == 1 and "has no test command" in said and "project.app.test" in said, said)
    def cmd(line): h.seen = b""; os.write(h.fd, b"\x02:"); time.sleep(0.3); os.write(h.fd, line.encode() + b"\r")
    see = lambda text: h.wait(lambda: text in re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", h.seen.decode(errors="replace")).replace(" ", ""))
    cmd("trees"); ok("::trees shows them", see("orchex/typed"), h.seen[-600:])
    cmd("merge typed"); ok("::merge asks for the test command", see("hasnotestcommand"), h.seen[-600:])
    os.write(h.fd, b"test -f t.txt\r"); ok("and merges with it", h.wait(lambda: h.read(h.app + "/t.txt")) and h.log()[-1]["tested"] == "passed: test -f t.txt")
    ok("and remembers it", "project.app.test = test -f t.txt" in h.read(f"{h.dir}/o/config"))
    cmd("open typed"); time.sleep(0.5); cmd("isolate off"); ok("::isolate off", h.wait(lambda: "project.app.worktrees = off" in h.read(f"{h.dir}/o/config")), re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", " ", h.seen.decode(errors="replace"))[-1500:])


def setup(h):
    ok = h.ok; cfg = f"{h.dir}/o/config"
    flat = lambda: re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", h.seen.decode(errors="replace"))
    open(h.app + "/.env", "w").write("KEY=1\n"); os.makedirs(h.app + "/node_modules/x")
    h.start("First", "cat .env > seen.txt; cat .env > /dev/null"); said = h.report()
    ok("without a setup command it asks, naming what is missing and suggesting one", "no setup command" in said and ".env, node_modules" in said and 'cp "$ORCHEX_PROJECT/.env" . && npm ci' in said, said)
    ok("and no agent runs until there is an answer", "waiting" in h.call("list_sessions")[1] and not os.path.exists(h.tree("first") + "/seen.txt"))
    h.start("Second", "cat .env > seen.txt"); more = h.report()
    _, said = h.call("send_message", session=h.sid("First"), text="Also [[echo late > late.txt]]"); ok("a message to it waits", "Kept until" in said, said)
    count = f"echo run >> {h.dir}/runs; cp \"$ORCHEX_PROJECT/.env\" . && mkdir node_modules"; runs = lambda: len((h.read(f"{h.dir}/runs") or "").splitlines())
    good, said = h.call("set_setup", project="app", text=count); rep = ""
    for _ in range(3): rep += h.report(6) if not (h.read(h.tree("first") + "/late.txt") and h.read(h.tree("second") + "/seen.txt")) else ""
    ok("one answer through the main chat starts both, each set up once", good and h.read(h.tree("first") + "/seen.txt") == h.read(h.tree("second") + "/seen.txt") == "KEY=1\n" and runs() == 2, rep + str(runs()))
    ok("and the message arrives", h.wait(lambda: h.read(h.tree("first") + "/late.txt")))
    ok("its output is kept", "$ echo run" in h.read(f"{h.dir}/o/setup/app/first.log"))
    ok("what git ignores stays out of the commit", h.wait(lambda: "seen.txt" in h.git("ls-tree", "-r", "--name-only", "orchex/first")) and ".env" not in h.git("ls-tree", "-r", "--name-only", "orchex/first"))
    _, past = h.call("past_sessions", project="app"); i = re.search(r"in worktree first\), id (\S+)", past)[1]; h.stop("First")
    while h.report(1): pass
    h.start("Again", "echo 1 > again.txt", resume=i); h.report(); ok("it does not run again on a resume", runs() == 2 and h.read(h.tree("first") + "/again.txt"), runs())
    h.stop("Again"); shutil.rmtree(h.tree("first")); h.start("Again", "echo 2 > more.txt", resume=i); h.report(); ok("but does when the folder had to be made again", runs() == 3 and h.read(h.tree("first") + "/.env"), runs())
    h.call("set_setup", project="app", text="echo broken; exit 7"); h.start("Fails", "echo on > on.txt"); said = h.report()
    ok("when it fails the agent still starts, and the report says so and where the output is", h.read(h.tree("fails") + "/on.txt") and "code 7" in said and "setup/app/fails.log" in said and "broken" in h.read(f"{h.dir}/o/setup/app/fails.log"), said)
    _, past = h.call("past_sessions", project="app"); i = re.search(r"in worktree fails\), id (\S+)", past)[1]; h.stop("Fails")
    h.call("set_setup", project="app", text=f"echo run >> {h.dir}/runs; echo x > loose.txt"); h.start("Fixed", "true", resume=i); said = h.report()
    ok("one that failed runs again on the next resume", runs() == 4 and "failed" not in said, said)
    ok("files it leaves that git does not ignore are pointed out", "does not ignore" in said and "loose.txt" in said, said)
    h.call("set_setup", project="app", text=f"(sleep 300 & echo $! > {h.dir}/pid; wait)"); h.start("Shut", "true"); h.wait(lambda: h.read(f"{h.dir}/pid")); h.stop("Shut")
    def alive():
        try: os.kill(int(h.read(f"{h.dir}/pid")), 0); return True
        except OSError: return False
    ok("closing the session ends a setup that is still running", h.wait(lambda: not alive(), 5))
    lines = [l for l in h.read(cfg).splitlines() if ".setup" not in l]; open(cfg, "w").write("\n".join(lines) + "\n")
    h.start("Typed", "cat .env > seen.txt"); h.report()
    def cmd(line): h.seen = b""; os.write(h.fd, b"\x02:"); time.sleep(0.3); os.write(h.fd, line.encode() + b"\r")
    cmd("open typed"); time.sleep(0.6); os.write(h.fd, b'cp "$ORCHEX_PROJECT/.env" .\r'); said = h.report()
    ok("the command can be typed in the session itself", h.read(h.tree("typed") + "/seen.txt") == "KEY=1\n" and '.setup = cp "$ORCHEX_PROJECT/.env" .' in h.read(cfg), said + flat()[-800:])
    cmd("setup none"); ok("::setup sets it", h.wait(lambda: "project.app.setup = none" in h.read(cfg)), flat()[-500:])
    h.start("Bare", "echo b > b.txt"); said = h.report(); ok("none means nobody is asked", h.read(h.tree("bare") + "/b.txt"), said)


TOGETHER = "! { test -f left.txt && test -f right.txt; }"


def job(j):
    fn, more = j; h = Home(**more)
    try: fn(h)
    except Exception as e: h.ok(f"{fn.__name__} ran to its end", False, repr(e))
    finally: h.close()
    return fn.__name__, h.out


def main():
    bad = n = 0
    jobs = [(merging, {}), (queue, {"test": TOGETHER}), (resuming, {}), (odd, {"files": {}}), (inner, {"inner": "it's mine"}), (typed, {"test": ""}), (setup, {"files": {"app.txt": "one\n", ".gitignore": ".env\nnode_modules\n", "package-lock.json": "{}\n"}})]
    with ThreadPoolExecutor(7) as pool:
        for name, out in pool.map(job, jobs):
            print(name)
            for good, what in out: n += 1; bad += not good; print("  ok  " if good else "  BAD ", what)
    print(f"{n - bad} of {n} hold"); sys.exit(bad > 0)


if __name__ == "__main__": main()
