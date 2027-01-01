#!/usr/bin/env python3
"""Runs the harness registry and the splash end to end, away from your own Orchex.

    python3 tools/harness_check.py ./orchex

The harnesses are stand-ins: one whose screen is read, one that reports through hooks, one that can't
report and one added in `harnesses` while Orchex runs. No model is asked anything.
"""
import fcntl, json, os, pty, re, select, shutil, signal, socket, struct, subprocess, sys, tempfile, termios, time
from concurrent.futures import ThreadPoolExecutor

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "./orchex")
SAYS = 'printf "%s\\n" "$(basename "$0")" "$@" > "$HOME/args-$(basename "$0")"\n'
PI = '#!/bin/sh\n[ "$1" = --version ] && { echo 1.0.0; exit; }\n' + SAYS + 'echo "$ORCHEX_SESSION" > "$HOME/sid"\necho PI-READY\nexec cat\n'
# Works for a while on anything but a task with "ask" in it, which needs a yes first.
SCREEN = """#!/usr/bin/env python3
import os, sys, time, tty
if "--version" in sys.argv: print("tool 1.0.0"); sys.exit()
open(os.environ["HOME"] + "/args-" + os.path.basename(sys.argv[0]), "w").write("\\n".join([os.path.basename(sys.argv[0])] + sys.argv[1:]) + "\\n")
say = lambda s: os.write(1, ("\\x1b[2J\\x1b[H" + s).encode())
def work(t):
    for i in range(6): say(f"\\u2022 Working ({i}s \\u2022 esc to interrupt)\\r\\n> "); time.sleep(0.15)
    say(f"\\u2022 did {t}\\r\\n\\r\\n> \\r\\n  ? for shortcuts")
def task(t):
    if "ask" in t: say("Would you like to run the\\r\\n  following command?\\r\\n  $ make\\r\\n> 1. Yes, proceed"); os.read(0, 99)
    work(t.strip()[-12:])
tty.setraw(0); say("> \\r\\n  ? for shortcuts")
if len(sys.argv) > 1 and "Task from" in sys.argv[-1]: task(sys.argv[-1].split("\\n")[2])
got = ""
while True:
    got += os.read(0, 4096).decode()
    if got.endswith("\\r"): task(got[:-1]); got = ""
"""
HOOKS = """#!/usr/bin/env python3
import json, os, subprocess, sys, time
if "--version" in sys.argv: print("tool 1.0.0"); sys.exit()
open(os.environ["HOME"] + "/args-gemini", "w").write("\\n".join(["gemini"] + sys.argv[1:]) + "\\n")
hooks = json.load(open(os.environ["GEMINI_CLI_SYSTEM_DEFAULTS_PATH"]))["hooks"]
def fire(event, **more):
    for h in hooks[event][0]["hooks"]: subprocess.run(h["command"], shell=True, input=json.dumps({"hook_event_name": event, **more}).encode())
fire("SessionStart", source="startup"); fire("BeforeAgent", prompt=sys.argv[-1]); time.sleep(0.3)
fire("Notification", notification_type="ToolPermission", message="may I run make"); time.sleep(0.3)
fire("AfterAgent", prompt="x", prompt_response="gemini did it"); time.sleep(60)
"""
# Claude as an older Orchex left it running: nothing in its environment says which harness it is.
CLAUDE = """#!/usr/bin/env python3
import json, os, subprocess, sys, time
if "--version" in sys.argv: print("tool 1.0.0"); sys.exit()
hooks = json.load(open(sys.argv[sys.argv.index("--settings") + 1]))["hooks"]; os.environ.pop("ORCHEX_HARNESS", None)
def fire(event, **more): subprocess.run(hooks[event][0]["hooks"][0]["command"], shell=True, input=json.dumps({"hook_event_name": event, **more}).encode())
fire("SessionStart"); fire("UserPromptSubmit", prompt="x"); fire("Stop", last_assistant_message="claude did it"); time.sleep(60)
"""
VERSIONED = '#!/bin/sh\ncase "$*" in *--version*) echo "tool 1.2.3";; *--help*) echo "--model --config";; *READY*) echo READY;; *) exec cat;; esac\n'


class Home:
    def __init__(self, **programs):
        self.dir = d = tempfile.mkdtemp(dir="/tmp", prefix="oxh")
        for p in ("u/code/app", "u/code/web", "b", "o/conductor"): os.makedirs(f"{d}/{p}")
        for p in ("app", "web"):
            for a in (["init", "-q"], ["-c", "user.name=T", "-c", "user.email=t@localhost", "commit", "-q", "--allow-empty", "-m", "first"]): subprocess.run(["git", *a], cwd=f"{d}/u/code/{p}", check=True, capture_output=True)
        self.write("projects", "".join(os.path.realpath(f"{d}/u/code/{p}") + "\n" for p in ("app", "web")))
        for name, text in {"pi": PI, **programs}.items(): self.program(name, text)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("ORCHEX_", "TMUX", "CLAUDE", "SSH_")) and k != "COLORTERM"}
        # Only the stand-ins and the system, so what this computer has installed does not matter.
        py = os.path.dirname(os.path.realpath(shutil.which("python3")))
        self.env.update(ORCHEX_HOME=f"{d}/o", HOME=f"{d}/u", PATH=f"{d}/b:{py}:/usr/bin:/bin", TERM="xterm-256color", SHELL="/bin/sh")

    def program(self, name, text):
        with open(f"{self.dir}/b/{name}", "w") as f: f.write(text)
        os.chmod(f"{self.dir}/b/{name}", 0o755)

    def args(self, name, t=5):
        """What the stand-in was started with, once it has said so."""
        path, end = f"{self.dir}/u/args-{name}", time.time() + t
        while time.time() < end:
            if os.path.exists(path) and open(path).read(): return open(path).read()
            time.sleep(0.05)
        return ""

    def write(self, name, text):
        with open(f"{self.dir}/o/{name}", "a") as f: f.write(text)

    def call(self, op, **more):
        sid = int(open(f"{self.dir}/u/sid").read())
        s = socket.socket(socket.AF_UNIX); s.connect(f"{self.dir}/o/daemon.sock"); s.settimeout(10)
        body = json.dumps({"op": op, **more}).encode()
        s.sendall(struct.pack("<IBI", len(body) + 5, 11, sid) + body)
        rx = b""
        while len(rx) < 9 or len(rx) < 4 + struct.unpack("<I", rx[:4])[0]: rx += s.recv(65536)
        s.close(); return struct.unpack("<I", rx[5:9])[0] == 1, rx[9:].decode()

    def report(self, t=8):
        end = time.time() + t
        while time.time() < end:
            _, said = self.call("take_reports")
            if said: return said
            time.sleep(0.1)
        return ""

    def run(self, *a, **k): return subprocess.run([BIN, *a], env=self.env, capture_output=True, text=True, timeout=60, **k)
    def close(self): self.run("stop"); shutil.rmtree(self.dir, ignore_errors=True)


class Window:
    def __init__(self, home, cols=100, rows=30, **env):
        self.out, self.begun = [], time.time()
        pid, fd = pty.fork()
        if pid == 0:
            time.sleep(0.05); os.execve(BIN, ["orchex", f"{home.dir}/u/code/app"], {**home.env, **env})
        self.pid, self.fd = pid, fd; self.size(cols, rows)

    def size(self, cols, rows): fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    def type(self, b): os.write(self.fd, b)

    def read(self, t):
        end = time.time() + t
        while time.time() < end:
            if select.select([self.fd], [], [], 0.01)[0]:
                try: self.out.append((time.time() - self.begun, os.read(self.fd, 65536)))
                except OSError: break

    def when(self, test):
        """When what had been printed so far first passed."""
        all_ = b""
        for at, b in self.out:
            all_ += b
            if test(all_.decode(errors="replace")): return at
        return None

    def splash(self): return self.when(lambda s: len(re.findall(r"[%#*@]", re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", s))) > 60)
    def normal(self): return self.when(lambda s: any(w in s for w in ("PI-READY", "projects", "menu")))
    def close(self):
        try: os.kill(self.pid, signal.SIGKILL)
        except OSError: pass
        os.waitpid(self.pid, 0); os.close(self.fd)


def registry():
    out, home = [], Home(codex=SCREEN, gemini=HOOKS, claude=CLAUDE)
    ok = lambda what, good, seen="": out.append((bool(good), what if good else f"{what}\n{seen}"))
    w = Window(home, ORCHEX_SPLASH="off")
    try:
        w.read(1.5)
        ok("the main chat starts as it always has", home.args("pi").split("\n")[:-1] == ["pi", "-e", f"{home.dir}/o/pi-extension.ts", "--no-builtin-tools", "--session-id", "orchex-conductor"], home.args("pi"))
        good, said = home.call("start_agent", project="app", title="One", text="build it", agent="codex", model="big", effort="high")
        ok("a screen-read harness starts with a model and an effort", good and "by itself" in said, said)
        ok("with the arguments its entry says", home.args("codex").startswith("codex\n--model\nbig\n--config\nmodel_reasoning_effort=high\nTask from"), home.args("codex"))
        said = home.report(); ok("its answer arrives, without the frame of its screen", "did build it" in said and "shortcuts" not in said, said)
        sid = int(re.search(r"session (\d+)", said)[1])
        home.call("send_message", session=sid, text="more"); said = home.report(); ok("so does the answer to a second message", "did more" in said, said)
        home.call("send_message", session=sid, text="ask me"); said = home.report()
        ok("a question reaches the main chat", "Needs the person" in said and "$ make" in said, said)
        _, listed = home.call("list_sessions"); ok("and shows as waiting", "waiting" in listed, listed)
        # As the person would, in the session itself.
        s = socket.socket(socket.AF_UNIX); s.connect(f"{home.dir}/o/daemon.sock"); s.sendall(struct.pack("<IBI", 6, 1, sid) + b"1"); s.close()
        said = home.report(); ok("once answered it goes on and reports", "did ask me" in said, said)

        home.call("start_agent", project="app", title="C", text="build it"); said = home.report(); ok("Claude reports as it did, also from a session an older Orchex started", "claude did it" in said, said)
        good, said = home.call("start_agent", project="app", title="Two", text="build it", agent="gemini"); ok("a harness with hooks starts", good, said)
        said = home.report(); ok("its question arrives", "may I run make" in said, said)
        if "gemini did it" not in said: said = home.report()
        ok("and its own last words as the report", "gemini did it" in said, said)

        good, said = home.call("start_agent", project="app", title="Three", text="x", agent="opencode"); ok("one that is not installed gives the command that installs it", not good and "npm install -g @opencode/cli" in said, said)
        good, said = home.call("set_project_agent", project="web", agent="opencode"); ok("and can't become a project's default", not good and "not installed" in said, said)
        good, said = home.call("start_agent", project="app", title="Three", text="x", agent="claude:a'b"); ok("a model that is not one is refused", not good, said)

        home.program("seven", SCREEN); home.write("harnesses", '[seven]\nprompt = --go "$ORCHEX_TASK"\nreports = screen\nbusy = esc to interrupt\n')
        good, said = home.call("set_project_agent", project="web", agent="seven"); ok("a seventh harness is the default of a project, without a restart", good and "seven" in said, said)
        good, said = home.call("start_agent", project="web", title="Four", text="build it"); ok("and runs there unasked", good and home.args("seven").startswith("seven\n--go\nTask from"), said + home.args("seven"))
        said = home.report(); ok("and reports", "did build it" in said, said)
        _, said = home.call("list_agents"); ok("the main chat can see all of that", "web uses seven" in said and "opencode, not installed" in said and "claude (the default)" in said, said)
        good, said = home.call("open_project", project="app", title="Six", agent="codex", resume="latest"); ok("not while a session is open in its worktree", not good and "Send it a message" in said, said)
        home.call("stop_session", session=sid)
        good, said = home.call("open_project", project="app", title="Six", agent="codex", resume="latest")
        time.sleep(0.5); ok("the latest conversation can be gone on with", good and home.args("codex") == "codex\nresume\n--last\n", said + home.args("codex"))
    finally: w.close(); home.close()
    return "registry", out


def doctor():
    out, home = [], Home(codex=VERSIONED)
    ok = lambda what, good, seen="": out.append((bool(good), what if good else f"{what}\n{seen}"))
    try:
        r = home.run("doctor"); ok("what is missing is listed, and fails when it is in use", "claude: not installed" in r.stdout and r.returncode == 1, r.stdout)
        ok("what is there has its version", "Codex CLI 1.2.3" in r.stdout, r.stdout)
        r = home.run("doctor", "codex"); ok("one that answers passes", "answered" in r.stdout and r.returncode == 0, r.stdout + r.stderr)
        home.program("codex", VERSIONED.replace("1.2.3", "1.3.0").replace("--model ", "").replace("READY*) echo READY", "READY*) echo no; exit 3"))
        r = home.run("doctor", "codex"); ok("an upgrade is noticed", "as 1.2.3" in r.stdout, r.stdout)
        ok("and an option that went with it", "no longer mentions --model" in r.stdout, r.stdout); ok("and that it does not answer", "did not give it" in r.stdout and r.returncode == 1, r.stdout)
        home.write("harnesses", "[codex]\nbuzy = x\n"); r = home.run("doctor"); ok("a mistake in the file is named", "line 2: there is no key buzy" in r.stdout, r.stdout)
        ok("it starts nothing", not os.path.exists(f"{home.dir}/o/daemon.sock"))
    finally: home.close()
    return "doctor", out


def splash(name, want, again=False, rested=False, config="", env={}, during=None, size=(100, 30), length=1.5):
    home = Home(); out = []
    ok = lambda what, good, seen="": out.append((bool(good), what if good else f"{what}\n{seen}"))
    if config: home.write("config", config)
    try:
        if again: w = Window(home); w.read(1.5); w.close()
        if rested: home.write("splash-at", str(int(time.time()) - 61))
        w = Window(home, *size, **env)
        try:
            if during:
                while not w.splash() and time.time() < w.begun + 3: w.read(0.02)
                during(w)
            w.read(2.2); at, normal = w.splash(), w.normal()
            ok("the splash shows" if want else "no splash", (at is not None) == want, f"splash {at}, normal {normal}")
            ok("the normal screen follows", normal is not None)
            if want and normal:
                stay = normal - at
                ok(f"after {stay:.2f} s", stay < 0.35 if during else length - 0.2 < stay <= length + 0.1, f"stayed {stay}")
            if during:
                shown = b"".join(b for _, b in w.out).decode(errors="replace")
                ok("the wordmark is drawn once", shown.count("╔═╗╦═╗╔═╗╦ ╦╔═╗═╗ ╦") <= 2)
        finally: w.close()
    finally: home.close()
    return f"splash, {name}", out


def typed():
    """A letter typed over the splash ends it and arrives in the main chat, whose stand-in prints what it gets."""
    home = Home()
    try:
        w = Window(home); w.read(1.6); w.close(); w = Window(home)
        try:
            while not w.splash() and time.time() < w.begun + 3: w.read(0.02)
            n = len(w.out); w.type(b"zqx"); w.read(1.0); after = b"".join(b for _, b in w.out[n:]).decode(errors="replace")
            return "splash, typing over it", [("zqx" in re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", after), "what was typed reaches the main chat")]
        finally: w.close()
    finally: home.close()


def piped():
    home = Home()
    try:
        r = subprocess.run([BIN], env=home.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        return "splash, not a terminal", [(len(re.findall(rb"[%#*@]", re.sub(rb"\x1b\[[0-9;?]*[a-zA-Z]", b"", r.stdout))) < 20, "no splash")]
    except subprocess.TimeoutExpired as e:
        return "splash, not a terminal", [(len(re.findall(rb"[%#*@]", e.stdout or b"")) < 20, "no splash")]
    finally: home.close()


def main():
    jobs = [registry, doctor, piped,
        lambda: splash("first start", True), lambda: splash("coming back at once, shorter", True, again=True, length=0.6), lambda: splash("coming back after a minute", True, again=True, rested=True),
        lambda: splash("ORCHEX_SPLASH=off", False, env={"ORCHEX_SPLASH": "off"}), lambda: splash("splash = off", False, config="splash = off\n"),
        lambda: splash("splash_seconds = 0", False, config="splash_seconds = 0\n"), lambda: splash("splash_seconds = 0.8", True, config="splash_seconds = 0.8\n", length=0.8),
        lambda: splash("coming back, splash_quick_seconds = 0", False, again=True, config="splash_quick_seconds = 0\n"),
        lambda: splash("TERM=dumb", False, env={"TERM": "dumb"}), lambda: splash("a tiny window", False, size=(22, 12)),
        lambda: splash("a key", True, during=lambda w: w.type(b" ")), lambda: typed(), lambda: splash("a resize", True, during=lambda w: w.size(90, 28))]
    bad = n = 0
    with ThreadPoolExecutor(6) as pool:
        for name, out in pool.map(lambda j: j(), jobs):
            print(name)
            for good, what in out: n += 1; bad += not good; print("  ok  " if good else "  BAD ", what)
    print(f"{n - bad} of {n} hold"); sys.exit(bad > 0)


if __name__ == "__main__": main()
