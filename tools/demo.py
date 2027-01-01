#!/usr/bin/env python3
"""The world `docs/demo.tape` is recorded in: a throwaway home with a small project, and scripted agents.

    eval "$(python3 tools/demo.py home ./orchex)"     in a shell of its own; `demo_end` removes it all

Orchex, git, the worktree, the test and the merge are real. The two programs that would think, and cost
money, are played by this file: `pi`, the main chat, and `claude`, the agent. Both say that they are scripted.
"""
import glob, json, os, re, select, shlex, shutil, socket, struct, subprocess, sys, tempfile, textwrap, time, tty

HERE = os.path.abspath(__file__)
CART = '''def average(prices):
    return sum(prices) / len(prices)
'''
FIXED = CART.replace("    return", "    if not prices:\n        return 0\n    return")
TEST = '''from cart import average

assert average([2, 4]) == 3
assert average([]) == 0
print("ok")
'''
DIM, RED, GREEN, BOLD, OFF = "\x1b[2m", "\x1b[31m", "\x1b[32m", "\x1b[1m", "\x1b[0m"


def sweep(orchex):
    """Ends what a recording that stopped halfway left behind."""
    for d in glob.glob("/tmp/orchex-demo-*"):
        if os.stat(d).st_uid != os.getuid() or not os.path.isdir(f"{d}/orchex"): continue
        subprocess.run(["tmux", "-L", "orchex-demo", "kill-server"], capture_output=True)
        subprocess.run([orchex, "stop"], env={**os.environ, "ORCHEX_HOME": f"{d}/orchex"}, capture_output=True, timeout=10); shutil.rmtree(d)


def home(orchex):
    orchex = os.path.abspath(orchex)
    if not os.access(orchex, os.X_OK): sys.exit(f"echo 'no {orchex}: build it first with blood build -o orchex'")
    sweep(orchex)
    d = os.path.realpath(tempfile.mkdtemp(dir="/tmp", prefix="orchex-demo-")); shop = f"{d}/home/code/shop"
    for p in (shop, f"{d}/bin", f"{d}/orchex/conductor"): os.makedirs(p)
    def write(path, text, mode=0o644):
        with open(path, "w") as f: f.write(text)
        os.chmod(path, mode)
    for name in ("pi", "claude"): write(f"{d}/bin/{name}", f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(HERE)} {name} \"$@\"\n", 0o755)
    os.symlink(orchex, f"{d}/bin/orchex"); os.symlink(sys.executable, f"{d}/bin/python3")
    write(f"{d}/home/.gitconfig", "[user]\n\tname = Demo\n\temail = demo@localhost\n[init]\n\tdefaultBranch = main\n")
    write(f"{d}/home/.claude.json", json.dumps({"projects": {shop: {"hasTrustDialogAccepted": True}}}))
    write(f"{d}/orchex/projects", shop + "\n"); write(f"{d}/orchex/config", "project.shop.test = python3 test_cart.py\n"
          "theme = blood\ntoggle_dark = blood\ntoggle_light = blood\n")  # both, or it follows the light or dark setting of the Mac
    write(f"{shop}/cart.py", CART); write(f"{shop}/test_cart.py", TEST); write(f"{shop}/.gitignore", "__pycache__/\n")
    env = {"HOME": f"{d}/home", "ORCHEX_HOME": f"{d}/orchex", "PATH": f"{d}/bin:{os.environ['PATH']}", "SHELL": "/bin/sh", "TERM": "xterm-256color", "COLORTERM": "truecolor"}
    for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "A small shop"]): subprocess.run(["git", *a], cwd=shop, env={**os.environ, **env}, check=True, capture_output=True)
    # From inside Orchex or ssh those would change what it does.
    print("unset " + " ".join(k for k in os.environ if k.startswith(("ORCHEX_", "SSH_", "TMUX", "CLAUDE", "GIT_"))) + " 2>/dev/null")
    for k, v in env.items(): print(f"export {k}={shlex.quote(v)}")
    print(f"PS1='$ '; cd {shlex.quote(shop)}")
    print("phone() { SSH_TTY=phone tmux -L orchex-demo -f /dev/null new-session -s phone -x 77 -y 44 orchex \\; set status off \\; set window-size manual \\; resize-window -x 77 -y 44 \\; set fill-character ' '; }")
    print(f"demo_end() {{ tmux -L orchex-demo kill-server 2>/dev/null; orchex stop; cd /; rm -rf {shlex.quote(d)}; }}")


def call(op, **more):
    s = socket.socket(socket.AF_UNIX); s.connect(os.environ["ORCHEX_HOME"] + "/daemon.sock")
    body = json.dumps({"op": op, **more}).encode(); s.sendall(struct.pack("<IBI", len(body) + 5, 11, int(os.environ["ORCHEX_SESSION"])) + body); got = b""
    while len(got) < 9 or len(got) < 4 + struct.unpack("<I", got[:4])[0]:
        part = s.recv(65536)
        if not part: break
        got += part
    s.close(); return got[9:].decode()


def say(text="", end="\r\n"): sys.stdout.write(text.replace("\n", "\r\n") + end); sys.stdout.flush()


class Chat:
    """What was said, and a line to type on, drawn again whenever the window changes."""
    def __init__(self, title): self.title, self.said, self.typed, self.size = title, [], "", None; tty.setraw(0)

    def add(self, text, colour=""): self.said.append((text, colour)); self.draw()

    def draw(self):
        cols, rows = self.size = tuple(os.get_terminal_size()); lines = []
        for text, colour in self.said:
            for l in text.split("\n"): lines += [colour + x + OFF for x in textwrap.wrap(l, cols - 4) or [""]]
            lines.append("")
        lines = lines[-(rows - 5):]
        say("\x1b[H" + "".join(f"  {l}\x1b[K\n" for l in [f"{BOLD}{self.title}{OFF}", "", *lines]) + f"\x1b[J\x1b[{rows - 1};1H  › {self.typed}\x1b[K", end="")

    def key(self, wait=0.2):
        """A line once enter is pressed."""
        if tuple(os.get_terminal_size()) != self.size: self.draw()
        if not select.select([0], [], [], wait)[0]: return None
        for c in re.sub(r"\x1b\[[0-9;?<]*[A-Za-z~]", "", os.read(0, 4096).decode(errors="replace")):
            if c == "\r": line, self.typed = self.typed, ""; self.draw(); return line
            self.typed = self.typed[:-1] if c == "\x7f" else self.typed + c if c >= " " else self.typed
        self.draw(); return None


def pi():
    chat = Chat("main chat (scripted for this demo)"); chat.add("What are we working on?")
    while True:
        line = chat.key()
        if line:
            chat.add("› " + line, DIM); time.sleep(0.5)
            call("start_agent", project="shop", title="Fix empty cart", text="average() in cart.py fails for an empty cart. Return 0, and run test_cart.py.")
            chat.add("I started \"Fix empty cart\" in shop. It works in its own worktree, and I'll tell you when it reports.")
        try: news = call("take_reports")
        except OSError: continue
        if news: chat.add(news)


def claude(args):
    hooks = json.load(open(args[args.index("--settings") + 1]))["hooks"]
    def fire(event, **more): subprocess.run(hooks[event][0]["hooks"][0]["command"], shell=True, input=json.dumps({"hook_event_name": event, **more}).encode())
    tty.setraw(0); fire("SessionStart"); say(f"{BOLD}claude (scripted for this demo){OFF}\n")
    if args[-1].startswith("Task from"):
        fire("UserPromptSubmit", prompt="Fix empty cart"); say("● average() divides by zero when the cart is empty.\n"); time.sleep(1.5)
        open("cart.py", "w").write(FIXED); say("● Edited cart.py"); time.sleep(0.3)
        diff = subprocess.run(["git", "diff", "--unified=1", "cart.py"], capture_output=True, text=True).stdout
        for l in diff.splitlines()[5:]: say("    " + {"+": GREEN, "-": RED}.get(l[:1], DIM) + l + OFF)
        time.sleep(2); r = subprocess.run(["python3", "test_cart.py"], capture_output=True, text=True)
        say(f"\n● python3 test_cart.py: {(r.stdout + r.stderr).strip()}"); time.sleep(1.5)
        fire("Stop", last_assistant_message="An empty cart now averages 0, and the test passes."); say("\n● An empty cart now averages 0, and the test passes.")
    while os.read(0, 4096): pass


if __name__ == "__main__":
    what, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if rest == ["--version"]: print("1.0.0")
    elif what == "home" and rest: home(rest[0])
    elif what == "pi": pi()
    elif what == "claude": claude(rest)
    else: sys.exit(__doc__)
