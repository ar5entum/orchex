#!/usr/bin/env python3
"""Runs Orchex end to end at phone sizes, away from your own Orchex.

    python3 tools/phone_check.py ./orchex
    python3 tools/phone_check.py ./orchex 77x44     only the parts with that in their name

Needs tmux, which stands in for the phone's terminal. The agents are stand-ins too. Every key sent is
one a soft keyboard has: characters, enter and backspace.
"""
import fcntl, json, os, pty, re, select, shutil, struct, subprocess, sys, tempfile, termios, time
from concurrent.futures import ThreadPoolExecutor

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "./orchex")
PI = '#!/bin/sh\necho PI-READY\n[ -f "$HOME/long" ] && i=0 && while [ $i -lt 3000 ]; do echo "old line $i of a long chat"; i=$((i+1)); done\nexec cat\n'
# Says its size whenever that changes, and answers a menu by arrows as Claude does.
CLAUDE = """#!/usr/bin/env python3
import os, signal, sys, tty
def size(*_):
    s = os.get_terminal_size(); os.write(1, f"SIZE {s.columns}x{s.lines}\\r\\n".encode())
signal.signal(signal.SIGWINCH, size)
tty.setraw(0); size()
while True:
    b = os.read(0, 99)
    os.write(1, ("GOT " + repr(b) + "\\r\\n").encode())
"""


# Draws every row by position, as a full-screen program does, so one laid out for another size shows.
RULER = """#!/usr/bin/env python3
import os, signal, tty
def draw(*_):
    s = os.get_terminal_size()
    os.write(1, ("\\x1b[2J" + "".join(f"\\x1b[{y};1H" + (f"row {y} of {s.lines}, {s.columns} wide " + "." * 300)[:s.columns - 4] + " END" for y in range(1, s.lines + 1))).encode())
signal.signal(signal.SIGWINCH, draw)
tty.setraw(0); draw()
while True: os.read(0, 99); draw()
"""


# A full-screen chat as Pi is: arrows step through old prompts, the wheel and ctrl+home and ctrl+end scroll.
# It prints a line when it gets a `+`.
CHAT = """#!/usr/bin/env python3
import os, re, select, tty
lines = [f"said {n}" for n in range(300)]; top = None; past = 0; typed = ""
def draw():
    s = os.get_terminal_size(); h = s.lines - 2; end = len(lines) - h; at = end if top is None else top
    os.write(1, ("\\x1b[H" + "".join(l + "\\x1b[K\\r\\n" for l in lines[at:at + h]) + ("JUMP TO LATEST" if at < end else "") + f"\\x1b[K\\r\\nprompt {past} [{typed}]\\x1b[K").encode())
tty.setraw(0); os.write(1, b"\\x1b[?1049h\\x1b[?1000h\\x1b[?1002h\\x1b[?1006h"); draw()
was = os.get_terminal_size()
while True:
    if not select.select([0], [], [], 0.05)[0]:
        if os.get_terminal_size() != was: was = os.get_terminal_size(); draw()
        continue
    b = os.read(0, 4096).decode(errors="replace")
    for k in re.findall(r"\\x1b\\[<\\d+;\\d+;\\d+[Mm]|\\x1b\\[[0-9;]*[A-Z~]|.", b, re.S):
        h = os.get_terminal_size().lines - 2; end = len(lines) - h; at = end if top is None else top
        if k.startswith("\\x1b[<64"): at = max(at - 1, 0)
        elif k.startswith("\\x1b[<65"): at += 1
        elif k == "\\x1b[1;5H": at = 0
        elif k == "\\x1b[1;5F": at = end
        elif k == "\\x1b[A": past += 1
        elif k == "\\x1b[B": past -= 1
        elif k == "+": lines.append(f"said {len(lines)}"); at += top is None
        elif k == "\\x7f": typed = typed[:-1]
        elif k >= " ": typed += k
        top = None if at >= len(lines) - h else at
    draw()
"""
# An agent without the mouse or the whole screen: Orchex itself keeps what it printed.
PLAIN = """#!/usr/bin/env python3
import os, tty
tty.setraw(0); n = 0
def say(k):
    global n
    for _ in range(k): n += 1; os.write(1, f"out {n}\\r\\n".encode())
say(300)
while True:
    b = os.read(0, 99)
    if b"+" in b: say(3)
    if b"\\x1b" in b: os.write(1, b"ESCAPE " + repr(b).encode() + b"\\r\\n")
"""


class Home:
    def __init__(self, long=False, claude=CLAUDE, pi=PI):
        self.dir = tempfile.mkdtemp(dir="/tmp", prefix="oxp")
        d = self.dir
        for p in ("u/code/app", "u/code/web", "b", "o/conductor"): os.makedirs(f"{d}/{p}")
        for p in ("app", "web"):
            for a in (["init", "-q"], ["-c", "user.name=T", "-c", "user.email=t@localhost", "commit", "-q", "--allow-empty", "-m", "first"]): subprocess.run(["git", *a], cwd=f"{d}/u/code/{p}", check=True, capture_output=True)
        for name, text in (("pi", pi), ("claude", claude)):
            with open(f"{d}/b/{name}", "w") as f: f.write(text)
            os.chmod(f"{d}/b/{name}", 0o755)
        if long: open(f"{d}/u/long", "w").close()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("ORCHEX_", "TMUX", "CLAUDE", "SSH_")) and k != "COLORTERM"}
        self.env.update(ORCHEX_HOME=f"{d}/o", HOME=f"{d}/u", PATH=f"{d}/b:{self.env['PATH']}", TERM="xterm-256color", SHELL="/bin/sh", ORCHEX_SPLASH="off")

    def close(self):
        subprocess.run([BIN, "stop"], env=self.env, capture_output=True, timeout=20)
        shutil.rmtree(self.dir, ignore_errors=True)


class Phone:
    """One window on a home."""
    def __init__(self, home, cols, rows, name="p", ssh=False):
        self.home, self.cols, self.sock = home, cols, f"{home.dir}/{name}.t"
        self.tm("-f", "/dev/null", "new-session", "-d", "-x", str(cols), "-y", str(rows), "sh")
        for o in (("status", "off"), ("set-clipboard", "on"), ("escape-time", "0")): self.tm("set", "-g", *o)
        self.tm("resize-window", "-x", str(cols), "-y", str(rows))
        self.raw = f"{home.dir}/{name}.raw"; self.tm("pipe-pane", "-O", f"exec cat > {self.raw}")
        self.lit(f"{'SSH_TTY=/dev/ttys999 ' if ssh else ''}exec {BIN} {home.dir}/u/code/app"); self.enter()

    def tm(self, *a): return subprocess.run(["tmux", "-S", self.sock, *a], env=self.home.env, capture_output=True, text=True).stdout
    def lit(self, t): self.tm("send-keys", "-l", t)
    def enter(self): self.tm("send-keys", "Enter")
    def back(self): self.tm("send-keys", "BSpace")
    def screen(self): return self.tm("capture-pane", "-p")
    def last(self): return self.screen().rstrip("\n").split("\n")[-1]
    def mouse_on(self): return self.tm("display", "-p", "#{mouse_any_flag}").strip() == "1"

    def see(self, want, t=6):
        """Waits until `want` is on screen, given as text or as a test of the screen."""
        end = time.time() + t
        while time.time() < end:
            s = self.screen()
            if want(s) if callable(want) else want in s: return True
            time.sleep(0.05)
        return False

    def cmd(self, text, colons="::"):
        self.lit(colons); self.see(lambda s: "▏" in s, 2)
        self.lit(text); self.see(text + "▏", 2); self.enter()

    def tap(self, col, row):
        for end in "Mm": self.lit(f"\x1b[<0;{col};{row}{end}")

    def modes(self):
        """The screen and mouse modes the window has asked for, from the bytes it sent."""
        on = set()
        with open(self.raw, "rb") as f:
            for nums, end in re.findall(rb"\x1b\[\?([0-9;]+)([hl])", f.read()):
                for n in nums.split(b";"): (on.add if end == b"h" else on.discard)(int(n))
        return on

    def swipe(self, rows, row=6):
        """A finger moved over that many rows, down the screen when positive, by the rule in Termux's
        TerminalView.doScroll: it knows mouse modes 1000 and 1002 but not 1003, and sends arrow keys to
        a full-screen program that asked for neither."""
        on, back, col = self.modes(), rows > 0, self.cols - 9  # where a session is, beside the list too
        if on & {1000, 1002}: one, self.sent = f"\x1b[<{64 if back else 65};{col};{row}M", "wheel"
        else: one, self.sent = f"\x1b[{'A' if back else 'B'}", "arrows"
        self.lit(one * abs(rows)); return self.sent

    def close(self): self.tm("kill-server")


def walk(cols, rows, mouse, ssh):
    """Every action, by typed words alone, or with taps where a tap does the same."""
    # From 100 columns the list stays beside the session, over ssh too.
    wide = cols >= 100
    pane = f"{cols - 33}x{rows - 2}" if wide else f"{cols}x{rows - 1}"
    share = wide or rows >= 24
    out, home = [], Home()
    slug = "--" + os.path.realpath(f"{home.dir}/o/conductor")[1:].replace("/", "-") + "--"
    os.makedirs(f"{home.dir}/u/.pi/agent/sessions/{slug}")
    said = "The login page overflowed on narrow screens. " * 4 + "\nRun:\n  npm test -- --grep 'login page' --reporter dot --bail --timeout 5000"
    with open(f"{home.dir}/u/.pi/agent/sessions/{slug}/2026_x.jsonl", "w") as f:
        for role, text in (("user", "why does login fail?"), ("assistant", said)):
            f.write(json.dumps({"type": "message", "message": {"role": role, "content": [{"type": "text", "text": text}]}}) + "\n")
    p = Phone(home, cols, rows, ssh=ssh)
    ok = lambda what, good: out.append((bool(good), what if good else what + "\n" + p.screen()))
    try:
        ok("opens on the main chat, saying how to get the menu", p.see("PI-READY") and (wide or p.screen().startswith("PI-READY")) and ":: menu" in p.last())
        p.lit("::"); ok("every command is on screen at once", p.see(lambda s: all(w in s for w in ("list", "swarm", "leave", "copy"))))
        p.back(); p.see(":: menu")
        p.cmd("list"); ok("the list, with the wordmark", p.see("╚═╝╩╚═╚═╝╩ ╩╚═╝╩ ╚═") and p.see("app"))
        if mouse: p.tap(5, 8)
        else: p.lit("j")
        p.lit("c"); ok("an agent starts and has the whole pane", p.see(f"SIZE {pane}"))
        for typed in ("：：", ": :", ":\u00a0:", "∷"):
            p.cmd("size\u00a0", typed); ok(f"{typed!r} opens the command line too", p.see(f"{cols}x{rows}: {'desktop' if wide else 'phone'} layout, :: opens")); p.cmd("up"); p.see("GOT")
        p.cmd("down enter"); ok("arrows and enter reach it", p.see(r"GOT b'\x1b[B'") or p.see(r"GOT b'\x1b[B\r'"))
        p.cmd("esc"); ok("so does esc", p.see(r"GOT b'\x1b'"))
        p.cmd("ctrl+c"); ok("so does ctrl+c", p.see(r"GOT b'\x03'"))
        p.cmd("read"); ok("a page to read frees the mouse for selecting", p.see("q close") and p.see(lambda _: not p.mouse_on()))
        p.lit("q"); ok("and gives it back", p.see(lambda s: ":: menu" in s and p.mouse_on()))
        p.cmd("below"); p.see(lambda s: re.search(r"[$#%]\s*$", s, re.M))
        p.lit("echo $((6*7))\r"); ok("a terminal, and typing in it", p.see(lambda s: re.search(r"^(.*│)?42\b", s, re.M)))
        both = p.see(lambda s: "GOT" in s, 0.5)
        ok(f"session and terminal {'share' if share else 'take turns in'} the window", both == share)
        if both:
            edge = lambda: next(i for i, l in enumerate(p.screen().split("\n")) if re.match(r"(.*│)? terminal", l))
            was = edge()
            if mouse:
                x = cols - 9; p.lit(f"\x1b[<0;{x};{was + 1}M"); p.lit(f"\x1b[<32;{x};{was - 1}M"); p.lit(f"\x1b[<0;{x};{was - 1}m")
            else: p.cmd("resize"); p.lit("kk"); p.enter()
            ok("the split is resized", p.see(lambda _: edge() == was - 2))
        else:
            p.cmd("resize"); ok("resizing says why it can't", p.see("too small"))
        p.cmd("hide"); ok("and put away", p.see(lambda s: "terminal:" not in s))
        p.cmd("float"); ok("the floating terminal", p.see("(floating)") or p.see("(float"))
        p.cmd("hide"); p.see(lambda s: "float" not in s)
        p.cmd("focus app"); p.see("Auto"); p.enter()
        ok("focus on a project", p.see("focus: app")); p.cmd("focus auto"); p.see("enter chooses"); p.enter(); ok("and back to Auto", p.see(" auto "))
        p.cmd("send"); p.see("to ")
        text = "please find out why the login page fails on phones, and say what you would change first"
        p.lit(text); squash = lambda s: re.sub(r"\s", "", s)
        ok("a long message is all visible while typed", p.see(lambda s: squash(text) in squash(s)))
        p.tm("send-keys", "-N", str(len(text) + 1), "BSpace"); ok("backspace leaves it", p.see(":: menu"))
        p.cmd("cancel s1"); ok("cancelling a swarm asks", p.see("Stop swarm s1?")); p.lit("y"); ok("and is answered", p.see(lambda s: "s1" in s and "Stop swarm" not in s))
        p.cmd("swarm"); ok("swarms are listed", p.see("No swarms yet")); p.lit("q")
        p.cmd("chat"); p.see("PI-READY"); p.cmd("copy"); p.see("copied")
        ok("the last answer is copied whole and unwrapped", p.see(lambda _: p.tm("show-buffer") == said.strip()))
        p.cmd("read"); ok("and is readable at this width", p.see(lambda s: "── chat ──" in s and squash(said)[-40:] in squash(s))); p.lit("q")
        p.cmd("open claude"); p.see("SIZE"); p.cmd("close"); p.see("y stops it"); p.lit("y"); ok("a session closes", p.see("PI-READY"))
        p.cmd("leave"); ok("leaving", p.see(lambda s: "Left Orchex" in s or s.strip() == ""))
    finally: p.close(); home.close()
    return f"{cols}x{rows} {'over ssh, ' if ssh else ''}{'with' if mouse else 'without'} mouse", out


def scrolling(cols, rows, ssh):
    """Swipes and typed scrolling, in a chat that keeps its own history and in an agent that does not."""
    out, home = [], Home(claude=PLAIN, pi=CHAT)
    p = Phone(home, cols, rows, ssh=ssh)
    ok = lambda what, good: out.append((bool(good), what if good else what + "\n" + p.screen()))
    def first():
        found = re.search(r"(said|out) (\d+)", p.screen()); return int(found[2]) if found else -1
    def moved(was, by, t=3): return p.see(lambda _: first() == was + by, t)
    def settled():
        """The first line, once the program has been given its final size."""
        was, since = first(), time.time()
        while time.time() < since + 0.6:
            time.sleep(0.05)
            if first() != was: was, since = first(), time.time()
        return was
    try:
        p.see("said 299"); end = settled()
        ok("a swipe arrives as the wheel", p.swipe(7) == "wheel")
        ok("it scrolls the chat and leaves old prompts alone", moved(end, -7) and "prompt 0 []" in p.screen())
        ok("the chat says it is scrolled back", "JUMP TO LATEST" in p.screen())
        p.lit("+++"); time.sleep(0.4); ok("new output does not move it", first() == end - 7)
        p.swipe(-12); ok("swiping to the end follows output again", p.see("said 302")); p.lit("+"); ok("and keeps following", p.see("said 303") and "JUMP" not in p.screen())
        end = settled()
        p.cmd("scroll -10"); ok("::scroll -10 goes back ten lines", moved(end, -10))
        p.cmd("scroll –10"); ok("again, from there, with the dash a phone types", moved(end, -20))
        p.cmd("scroll 5"); ok("::scroll 5 goes forward", moved(end, -15))
        p.cmd("top"); ok("::top", p.see("said 0\n"))
        p.cmd("bottom"); ok("::bottom", moved(end, 0) and "JUMP" not in p.screen())
        p.lit("\x1b[A"); ok("the up key still steps through old prompts", p.see("prompt 1 []") and first() == end)
        p.cmd("read"); p.see("q close"); ok("the page for reading lets go of the mouse", not p.modes() & {1000, 1002, 1003}); p.lit("q"); p.see(":: menu")
        ok("and takes it back in full", {1000, 1002, 1003, 1006} <= p.modes())
        p.cmd("list"); p.see("app"); p.lit("jc"); p.see("out 300"); end = settled()
        p.swipe(2); ok("in an agent without a history of its own, a swipe scrolls too", moved(end, -6))
        ok("with a marker", "↓ 6 newer lines · ::bottom" in p.screen()); p.swipe(1); moved(end, -9)
        where = first(); p.cmd("scroll -10"); ok("typed scrolling goes on from there", moved(where, -10) and "↓ 19 newer" in p.screen())
        p.cmd("top"); ok("::top there", p.see("out 1\n"))
        p.cmd("bottom"); ok("::bottom there", moved(end, 0) and "newer" not in p.screen() and "ESCAPE" not in p.screen())
        p.cmd("leave"); p.see(lambda s: "Left Orchex" in s or s.strip() == ""); time.sleep(0.3)
        ok("leaving gives the mouse back", not p.modes() & {1000, 1002, 1003, 1006})
        said = open(f"{home.dir}/o/windows").read(); ok("how the swipe came is kept for next time" if ssh else "on this computer swipes are not noted", ("a swipe came as wheel reports" in said) == ssh)
    finally: p.close(); home.close()
    return f"{cols}x{rows} scrolling", out


def link(cols, rows, ssh):
    """What crosses the ssh link, counted on the wire."""
    out, home = [], Home(long=True)
    ok = lambda what, good: out.append((bool(good), what))

    def start():
        pid, fd = pty.fork()
        if pid == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            os.execve(BIN, ["orchex", f"{home.dir}/u/code/app"], {**home.env, **({"SSH_TTY": "/dev/ttys999"} if ssh else {})})
        return fd

    def read(fd, t):
        n = 0; first = None; begun = time.time()
        while time.time() < begun + t:
            if select.select([fd], [], [], 0.02)[0]:
                try: got = os.read(fd, 65536)
                except OSError: break
                first = first or time.time() - begun; n += len(got)
        return n, first
    try:
        fd = start(); n, _ = read(fd, 3); ok(f"first start, while the chat prints 3000 lines: {n} bytes", n < 60_000)
        costs, waits = [], []
        for c in b"hello there":
            os.write(fd, bytes([c])); n, first = read(fd, 0.25); costs.append(n); waits.append(first or 9)
        ok(f"a key costs at most {max(costs)} bytes and shows after at most {max(waits) * 1000:.0f} ms", max(costs) <= 20 and max(waits) < 0.1)
        os.write(fd, b"::"); n, _ = read(fd, 0.5); ok(f"opening the command line: {n} bytes", n < 2500); os.write(fd, b"term\r"); read(fd, 1.5)
        os.write(fd, b"i=0; while [ $i -lt 600 ]; do echo n$i; sleep 0.005; i=$((i+1)); done\r"); n, _ = read(fd, 5)
        ok(f"600 lines printed one by one: {n} bytes", n < 9_000)
        os.close(fd); time.sleep(0.4)
        fd = start(); n, _ = read(fd, 1.5); ok(f"coming back after the connection dropped, 3000 lines of history: {n} bytes", 0 < n < 4_000); os.close(fd)
    finally: home.close()
    return f"{cols}x{rows} link", out


def two_windows():
    """A desktop window left open while a phone looks in."""
    out, home = [], Home()
    ok = lambda what, good: out.append((bool(good), what))
    desk = Phone(home, 150, 40, "d")
    try:
        ok("the desktop opens as before, with its hints", desk.see("PI-READY") and desk.see("alt+i float") and ":: menu" not in desk.screen())
        desk.tm("send-keys", "C-b", "Left"); desk.lit("jc"); desk.see("SIZE 117x38")
        desk.lit("std::x"); ok("on the desktop :: is just text", desk.see(lambda s: "::" in s or s.count("GOT b':'") == 2))
        phone = Phone(home, 40, 20)
        ok("the phone gets its own size", phone.see("SIZE 40x19"))
        time.sleep(2.2)
        desk.lit("k"); ok("using the desktop again takes the size back", desk.see(lambda s: s.count("SIZE 117x38") >= 2))
        time.sleep(2.2); phone.lit("k"); ok("and the phone takes it in turn", phone.see(lambda s: s.count("SIZE 40x19") >= 2))
        phone.close()
        phone = Phone(home, 100, 14, "l"); ok("a phone on its side has the command line too", phone.see(":: menu")); phone.close()
    finally: desk.close(); home.close()
    return "two windows", out


def here():
    """The sizes of a phone in a window on this computer: nothing of the phone's may show."""
    out, home = [], Home()
    try:
        for i, (cols, rows) in enumerate(((77, 44), (171, 20))):
            p = Phone(home, cols, rows, f"h{i}")
            good = p.see("PI-READY") and p.see("ctrl+b ?") and ":: menu" not in p.screen() and "projects" in p.screen()
            p.lit("std::x"); good = good and p.see("std::x") and "▏" not in p.screen()
            out.append((good, f"{cols}x{rows} keeps the desktop layout, and :: is just text")); p.close()
    finally: home.close()
    return "on this computer", out


def idle():
    """What a phone nobody is typing on shows, while the desktop has the same session open."""
    out, home = [], Home(claude=RULER)
    desk = Phone(home, 150, 40, "d")
    whole = lambda s: "77 wide" in s and all(l.endswith("END") for l in s.split("\n")[:43])
    try:
        desk.see("PI-READY"); desk.tm("send-keys", "C-b", "Left"); desk.lit("jc"); desk.see("END")
        phone = Phone(home, 77, 44, ssh=True)
        out.append((phone.see(whole), "a phone that opens it gets it whole")); time.sleep(2.2)
        out.append((whole(phone.screen()), "and it stays whole while nobody types"))
        desk.lit("k"); desk.see("117 wide"); time.sleep(0.5)
        out.append((None if not whole(phone.screen()) else False, "a key on the desktop scrambles the idle phone, which the README says is left as it is"
            if not whole(phone.screen()) else "the idle phone is no longer scrambled: make this a plain check, and take the decision out of the README"))
        phone.lit("k"); out.append((phone.see(whole), "until a key on the phone puts it right"))
        phone.close()
    finally: desk.close(); home.close()
    return "an idle phone", out


def main():
    sizes = ((40, 20, False), (50, 24, False), (60, 30, False), (77, 44, True), (171, 20, True))
    jobs = [(f"{c}x{r}", lambda c=c, r=r, s=s, m=m: walk(c, r, m, s)) for c, r, s in sizes for m in (False, True)]
    jobs += [(f"{c}x{r} link", lambda c=c, r=r, s=s: link(c, r, s)) for c, r, s in ((40, 20, False), (77, 44, True))]
    jobs += [(f"{c}x{r} scrolling", lambda c=c, r=r, s=s: scrolling(c, r, s)) for c, r, s in sizes]
    jobs += [("two windows", two_windows), ("here", here), ("idle", idle)]
    if len(sys.argv) > 2: jobs = [j for j in jobs if sys.argv[2] in j[0]]
    bad = total = known = 0
    with ThreadPoolExecutor(9) as pool:
        for name, out in pool.map(lambda j: j[1](), jobs):
            print(name)
            for good, what in out:
                if good is None: known += 1; print("  known " + what); continue
                total += 1; bad += not good
                print(("  ok    " if good else "  FAIL  ") + what)
    print(f"{total - bad} of {total} checks hold, {known} known problem")
    return 1 if bad else 0


if __name__ == "__main__": sys.exit(main())
