#!/usr/bin/env python3
"""Runs the settings screen and `orchex config` end to end, away from your own Orchex.

    python3 tools/settings_check.py ./orchex
    python3 tools/settings_check.py ./orchex show     also prints the screens

Needs tmux. The agents are stand-ins.
"""
import os, re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "./orchex")
SHOW = "show" in sys.argv
CONFIG = """# lined up by hand
agent     = claude-opus
worktrees = on

# the shop
project.shop.agent = codex:gpt-5.5:high
project.shop.test  = make test
splash_second = 2
"""
PROGRAM = '#!/bin/sh\n[ "$1" = --version ] && { echo "%s"; exit; }\necho READY\nexec cat\n'


class Home:
    def __init__(self, config=CONFIG, **env):
        self.dir = d = os.path.realpath(tempfile.mkdtemp(dir="/tmp", prefix="oxc")); self.sock = os.path.basename(d)
        for p in ("b", "o", "u/code/shop", "u/code/billing"): os.makedirs(f"{d}/{p}")
        for name, version in (("pi", "0.9.1"), ("claude", "2.1.358 (Claude Code)"), ("codex", "codex-cli 0.153.4"), ("make", ""), ("npm", "")):
            with open(f"{d}/b/{name}", "w") as f: f.write(PROGRAM % version)
            os.chmod(f"{d}/b/{name}", 0o755)
        self.write("projects", f"{d}/u/code/shop\n{d}/u/code/billing\n")
        if config: self.write("config", config)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("ORCHEX", "TMUX", "SSH_", "CLAUDE"))}
        self.env.update(ORCHEX_HOME=f"{d}/o", HOME=f"{d}/u", PATH=f"{d}/b:/usr/bin:/bin", TERM="xterm-256color", SHELL="/bin/sh", ORCHEX_SPLASH="off", **env)

    def write(self, name, text):
        with open(f"{self.dir}/o/{name}", "w") as f: f.write(text)

    def read(self):
        with open(f"{self.dir}/o/config") as f: return f.read()

    def run(self, *a): return subprocess.run([BIN, *a], env=self.env, capture_output=True, text=True, timeout=60)

    def tmux(self, *a): return subprocess.run([shutil.which("tmux"), "-L", self.sock, "-f", "/dev/null", *a], env={**self.env, "PATH": os.environ["PATH"]}, capture_output=True, text=True).stdout

    def open(self, cols, rows, ssh=False):
        set_ = "SSH_TTY=x " if ssh else ""
        self.tmux("new-session", "-d", "-s", "w", "-x", str(cols), "-y", str(rows), f"PATH='{self.env['PATH']}' {set_}'{BIN}'", ";", "set", "status", "off", ";", "set", "-s", "escape-time", "0")
        return self.see("READY")

    def keys(self, *ks):
        for k in ks: self.tmux("send-keys", "-t", "w", *(("-l", k[1:]) if k[0] == "=" else (k,))); time.sleep(0.03)

    def screen(self): return self.tmux("capture-pane", "-p", "-t", "w")

    def see(self, text, wait=8):
        end = time.time() + wait
        while time.time() < end:
            # Text may be wrapped inside the box.
            if text in re.sub(r"[│\s]+", " ", self.screen()): return True
            time.sleep(0.05)
        return False

    def close(self): self.tmux("kill-server"); self.run("stop"); shutil.rmtree(self.dir, ignore_errors=True)


def command():
    out, h = [], Home(); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    try:
        r = h.run("config"); said = r.stdout + r.stderr
        ok("a misspelled key fails", r.returncode == 1, said); ok("and is named, with its line and what was meant", "line 8: splash_second = 2" in r.stderr and "did you mean splash_seconds?" in r.stderr, said)
        for line in (r"agent +claude-opus +global:2", r"conductor +pi +built in", r"agent +codex:gpt-5.5:high +project:6", r"test +make test +project:7", r"Claude Code +installed, 2.1.358", r"Gemini CLI +not installed\n", r"splash +off +env", r"swarm_budget +no limit +built in"):
            ok(f"it says {line}", re.search(line, r.stdout), said)
        ok("with how to install what is missing", "npm install -g @google/gemini-cli" in r.stdout, said); ok("it starts nothing", not os.path.exists(f"{h.dir}/o/daemon.sock")); ok("and changes nothing", h.read() == CONFIG)
        h.write("config", CONFIG.replace("splash_second ", "splash_seconds ")); r = h.run("config"); ok("once put right it passes", r.returncode == 0 and not r.stderr, r.stdout + r.stderr)
        h.write("config", ""); ok("an empty file passes", h.run("config").returncode == 0); os.remove(f"{h.dir}/o/config"); ok("so does none", h.run("config").returncode == 0)
        if SHOW: h.write("config", CONFIG); r = h.run("config"); print("--- orchex config\n" + r.stdout + r.stderr)
    finally: h.close()
    return "orchex config", out


def budget():
    out, h = [], Home("swarm_budget = 1\n"); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    try:
        g = lambda *a: subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b", *a], cwd=f"{h.dir}/u/code/shop", env=h.env, capture_output=True)
        g("init", "-q"); g("commit", "-q", "--allow-empty", "-m", "x")
        with open(f"{h.dir}/p.json", "w") as f: f.write('{"name":"x","budget":1.5,"per_attempt":0.1,"nodes":[{"key":"a","brief":"b"}]}')
        r = subprocess.run([BIN, "swarm", "run", f"{h.dir}/p.json"], cwd=f"{h.dir}/u/code/shop", env=h.env, capture_output=True, text=True, timeout=30)
        ok("a swarm that asks for more than swarm_budget is refused", r.returncode == 1 and "asks for $1.50" in r.stderr and "allows $1.00" in r.stderr, r.stdout + r.stderr); ok("before anything starts", not os.path.exists(f"{h.dir}/o/daemon.sock"))
    finally: h.close()
    return "swarm_budget", out


def screens(cols, rows):
    out, h = [], Home(); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    def shot(name):
        s = h.screen()
        ok(f"{name}: no row is cut or wrapped", all(len(l) <= cols for l in s.split("\n")) and s.count("╭") == 1 and s.count("╰") == 1, s)
        if SHOW: print(f"--- {cols}x{rows}, {name}\n{s}")
    try:
        ok("Orchex opens", h.open(cols, rows), h.screen())
        # By now Orchex has written down the theme the computer goes by.
        time.sleep(0.3); was = h.read(); ok("what it adds itself goes at the end", was.startswith(CONFIG), was)
        h.keys("C-b", "=s"); ok("ctrl+b s opens the settings", h.see("general") and h.see("problems 1"), h.screen()); shot("sections")
        h.keys("Right"); ok("a value says where it is from", h.see("line 2 of"), h.screen()); shot("general")
        h.keys("Enter", "C-u", "=claud", "Enter"); ok("a wrong name is refused, and stays to be corrected", h.see("did you mean claude?"), h.screen()); shot("refused"); ok("and nothing is saved", h.read() == was)
        h.keys("C-u", "=claude:opus:high", "Enter"); ok("a right one is saved", h.see("saved; counts"), h.screen()); shot("saved")
        ok("on its own line, with the rest of the file as it was", h.read() == was.replace("claude-opus", "claude:opus:high"), h.read())
        h.keys("Left", "Down", "Right"); ok("harnesses show what is installed, with its version", h.see("installed, 2.1.358", 12) and h.see("not installed"), h.screen()); shot("harnesses")
        h.keys("Down", "Enter", "=sonnet", "Enter"); ok("a harness takes a model", h.see("sonnet") and h.read().endswith("agent.claude = claude:sonnet\n"), h.read())
        h.keys("=x"); time.sleep(0.2); ok("x takes the line out again", h.read() == was.replace("claude-opus", "claude:opus:high"), h.read())
        h.keys(*["Down"] * 8); ok("a missing one says how to install it", h.see("npm install -g @google/gemini-cli"), h.screen()); shot("missing harness")
        h.keys("Left", "Down", "Right"); ok("projects are listed", h.see("own agent, test"), h.screen()); h.keys("Right"); ok("a project's own values are marked", h.see("project:6") and h.see("settings: shop"), h.screen()); shot("project")
        h.keys("Down", "Down", "Enter", "=pnpm install", "Enter"); ok("a command that is not there is refused", h.see("no program pnpm"), h.screen()); h.keys("C-u", "=npm ci", "Enter"); ok("one that is there is saved", h.see("saved; counts from the next new worktree") and "project.shop.setup = npm ci\n" in h.read(), h.read())
        h.keys("Left", "Left", "Down", "Right"); ok("the environment shows as the source", h.see("ORCHEX_SPLASH=off"), h.screen()); shot("splash")
        h.keys("Left", "Down", "Right"); ok("budgets", h.see("swarm, at most"), h.screen()); shot("budgets")
        h.keys("Left", "Down", "Right"); ok("problems name the line and the mistake", h.see("did you mean splash_seconds?"), h.screen()); shot("problems")
        h.keys("Enter", "C-u", "=splash_seconds = 2", "Enter"); ok("one can be put right there", h.see("none") and "splash_seconds = 2\n" in h.read() and "splash_second =" not in h.read(), h.read())
        h.keys("Escape"); ok("esc goes back to the session", h.see("READY"), h.screen()); ok("orchex config agrees", h.run("config").returncode == 0)
    finally: h.close()
    return f"settings at {cols}x{rows}", out


def phone(cols, rows):
    out, h = [], Home(); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    try:
        h.open(cols, rows, ssh=True); time.sleep(0.3); was = h.read(); h.keys("=::settings splash", "Enter"); ok("::settings splash goes to that section", h.see("quick seconds"), h.screen())
        h.keys("=:", "=:", "Enter", "=0.9", "Enter"); ok("colons move, enter edits and saves", h.see("saved") and h.read() == was + "splash_quick_seconds = 0.9\n", h.read() + h.screen())
        s = h.screen(); ok("no row is cut or wrapped", s.count("╭") == 1 and s.count("╰") == 1, s)
        if SHOW: print(f"--- phone {cols}x{rows}\n{s}")
        h.keys("BSpace", "BSpace"); ok("backspace leaves", h.see(":: menu"), h.screen())
    finally: h.close()
    return f"phone at {cols}x{rows}", out


bad = n = 0
with ThreadPoolExecutor(3 if not SHOW else 1) as pool:
    for name, out in pool.map(lambda j: j(), [command, budget, lambda: screens(100, 30), lambda: screens(60, 24), lambda: phone(77, 44), lambda: phone(40, 20)]):
        print(name)
        for good, what, seen in out:
            n += 1; bad += not good; print(f"  {'ok  ' if good else 'BAD '} {what}" + ("" if good else f"\n{seen}"))
print(f"{n - bad} of {n} hold"); sys.exit(bad > 0)
