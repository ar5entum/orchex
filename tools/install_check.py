#!/usr/bin/env python3
"""Runs install.sh in throwaway homes, as `curl | bash` would. It downloads from GitHub and builds.

    python3 tools/install_check.py          needs the Blood version Orchex is built with in ~/.blood
"""
import hashlib, os, pty, re, select, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = open(f"{HERE}/install.sh").read()
OLD = "ea3d18a80db6108be755380cc3baa5231d9b5c07"
SYSTEM = "/usr/bin:/bin:/usr/sbin:/sbin"


class Home:
    def __init__(self, blood=True, agents=("pi", "claude")):
        self.dir = d = os.path.realpath(tempfile.mkdtemp(prefix="orchex-it-")); os.makedirs(f"{d}/stub"); os.makedirs(f"{d}/.orchex/trees/app/fix")
        for name, text in (("config", "# mine\nagent = claude\n"), ("trees.jsonl", '{"ev":"made"}\n'), ("trees/app/fix/a.txt", "work\n")): self.write(f".orchex/{name}", text)
        self.write(".zshrc", "# my shell\nalias l=ls")
        if blood: os.makedirs(f"{d}/.blood"); os.symlink(os.path.expanduser("~/.blood/toolchains"), f"{d}/.blood/toolchains")
        for a in agents: self.stub(a, "exit 0")
        self.env = {"HOME": d, "PATH": f"{d}/stub:{SYSTEM}", "SHELL": "/bin/zsh", "TMPDIR": d, "LANG": "en_US.UTF-8"}

    def write(self, name, text):
        with open(f"{self.dir}/{name}", "w") as f: f.write(text)

    def stub(self, name, body): self.write(f"stub/{name}", "#!/bin/sh\n" + body + "\n"); os.chmod(f"{self.dir}/stub/{name}", 0o755)
    def read(self, name):
        try: return open(f"{self.dir}/{name}").read()
        except OSError: return None

    def run(self, *a, script=SCRIPT, **env):
        """With the script on standard input and no terminal anywhere."""
        r = subprocess.run(["/bin/bash", "-s", "--", *a], input=script, env={**self.env, **env}, cwd=self.dir, capture_output=True, text=True, timeout=300, start_new_session=True)
        return r.returncode, r.stdout + r.stderr

    def typed(self, answer, *a):
        """In a terminal, where a person answers."""
        self.write("i.sh", SCRIPT); pid, fd = pty.fork()
        if pid == 0: os.chdir(self.dir); os.execve("/bin/bash", ["bash", "-c", 'cat i.sh | /bin/bash -s -- "$@"', "x", *a], self.env)
        out, asked, end = "", 0, time.time() + 200
        while time.time() < end:
            if select.select([fd], [], [], 0.2)[0]:
                try: b = os.read(fd, 4096)
                except OSError: break
                if not b: break
                out += b.decode(errors="replace")
                if out.count("[y/N]") > asked: asked += 1; os.write(fd, answer + b"\n")
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out

    def files(self, under=""):
        out = {}
        for at, dirs, names in os.walk(f"{self.dir}/{under}"):
            for n in names: p = f"{at}/{n}"; out[os.path.relpath(p, self.dir)] = hashlib.sha256(open(p, "rb").read()).hexdigest() if not os.path.islink(p) else os.readlink(p)
        return out

    def close(self): shutil.rmtree(self.dir, ignore_errors=True)


def one_line(said): return len([l for l in said.strip().split("\n") if l.startswith("orchex-install:")]) == 1 and said.strip().split("\n")[-1].startswith("orchex-install:")


def life():
    out, h = [], Home(); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    try:
        was = h.files(); code, said = h.run("--dry-run"); ok("a dry run says what it would do", code == 0 and "Installing Orchex" in said and "nothing was changed" in said, said); ok("and changes nothing", h.files() == was)
        mine = h.files(".orchex"); code, said = h.run("--version", OLD)
        ok("a fresh install of a chosen commit", code == 0 and "is installed" in said and OLD in said, said); ok("says what is next", "orchex doctor" in said and "export PATH=" in said, said); ok("the program runs", subprocess.run([f"{h.dir}/.local/bin/orchex", "--help"], env=h.env, capture_output=True).returncode == 0)
        ok("the shell's profile is left alone", h.read(".zshrc") == "# my shell\nalias l=ls"); first = h.files(".local")
        code, said = h.run(); new = h.read(".local/share/orchex/installed") or ""
        ok("running it again updates", code == 0 and "Updating" in said and "is updated" in said and h.files(".local")[".local/bin/orchex"] != first[".local/bin/orchex"] and OLD not in new, said); ok("every file was compared with the commit", "every file matches" in said, said); ok("with nothing left beside it", sorted(h.files(".local")) == sorted(first))
        ok("~/.orchex is as it was", h.files(".orchex") == mine); code, said = h.run(); ok("a third time there is nothing to do", code == 0 and "up to date" in said, said)
        for _ in range(2): code, said = h.run("--add-path")
        line = f'export PATH="{h.dir}/.local/bin:$PATH" # orchex'; ok("--add-path adds one line however often it runs", h.read(".zshrc") == f"# my shell\nalias l=ls\n{line}\n", h.read(".zshrc"))
        h.write(".local/bin/other", "x"); code, said = h.run("--uninstall", "--dry-run"); ok("a dry uninstall removes nothing", code == 0 and h.read(".zshrc").count(line) == 1 and os.path.exists(f"{h.dir}/.local/bin/orchex"), said); os.remove(f"{h.dir}/.local/bin/other")
        code, said = h.run("--uninstall"); ok("uninstall takes out the program and the line", code == 0 and not os.path.exists(f"{h.dir}/.local/bin/orchex") and h.read(".zshrc") == "# my shell\nalias l=ls\n", said + str(h.read(".zshrc"))); ok("and says ~/.orchex stays, which it does", "~/.orchex are still there" in said and h.files(".orchex") == mine, said)
        code, said = h.run("--uninstall"); ok("a second time it says there is none", code == 1 and one_line(said), said); ok("no temporary files are left", not [f for f in os.listdir(h.dir) if f.startswith(("orchex-install", "orchex-build"))])
    finally: h.close()
    return "install, update, uninstall", out


def broken():
    out, h = [], Home(); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    curl = shutil.which("curl", path=SYSTEM)
    def swap(match, body): h.stub("curl", f'for a; do u=$p; p=$a; [ "$a" = -o ] && n=1 && continue; [ "${{n:-}}" = 1 ] && o=$a && n=0; l=$a; done\ncase "$l" in {match}) {body} ;; esac\nexec {curl} "$@"')
    try:
        code, said = h.run("--version", OLD); before = h.files(".local")
        os.remove(f"{h.dir}/.blood/toolchains"); os.makedirs(f"{h.dir}/.blood/toolchains/v0.0.23"); h.write(".blood/toolchains/v0.0.23/blood", '#!/bin/sh\n[ "$1" = --version ] && { echo "blood 0.0.23"; exit; }\necho "error: store is corrupt" >&2; exit 3\n'); os.chmod(f"{h.dir}/.blood/toolchains/v0.0.23/blood", 0o755)
        code, said = h.run(); ok("with a broken Blood the build fails in one line, with the log", code == 1 and one_line(said) and "store is corrupt" in open(re.search(r"is in (\S+)", said)[1]).read(), said); ok("and what was installed stays", h.files(".local") == before)
        shutil.rmtree(f"{h.dir}/.blood"); code, said = h.run(); ok("without Blood, a terminal or --yes it stops and says how", code == 1 and one_line(said) and "--yes" in said, said)
        swap("*blood-lang.org*", 'printf "#!/bin/sh\\necho blood-install: checksum mismatch >&2; exit 1\\n" >"$o"; printf 200; exit'); code, said = h.run("--yes"); ok("a dependency that won't install is named, with why", code == 1 and one_line(said) and "installing Blood 0.0.23 failed: blood-install: checksum mismatch" in said, said)
        swap("*blood-lang.org*", "printf 503; exit"); code, said = h.run("--yes"); ok("so is one that can't be downloaded", code == 1 and one_line(said) and "HTTP 503" in said, said)
        code, said = h.typed(b"n"); ok("a no to Blood changes nothing", code == 1 and "nothing was changed" in said and h.files(".local") == before, said)
        os.makedirs(f"{h.dir}/.blood"); os.symlink(os.path.expanduser("~/.blood/toolchains"), f"{h.dir}/.blood/toolchains")
        for what, match, body, says in (("a tarball of something else", "*codeload*", f'{curl} -sSL -o "$o" https://codeload.github.com/ar5entum/orchex/tar.gz/{OLD}; printf 200; exit', "is not commit"), ("a damaged one", "*codeload*", 'echo junk >"$o"; printf 200; exit', "damaged"), ("no network", "*", "exit 6", "could not reach")):
            swap(match, body); code, said = h.run(); ok(f"{what} is refused", code == 1 and one_line(said) and says in said and h.files(".local") == before, said)
        swap("*api.github*", "printf 403; exit"); code, said = h.run("--version", OLD[:7]); ok("at GitHub's limit a short commit is refused", code == 1 and one_line(said) and "full 40-character" in said, said)
        code, said = h.run("--dry-run"); head = subprocess.run(["git", "ls-remote", "https://github.com/ar5entum/orchex", "refs/heads/main"], capture_output=True, text=True).stdout[:7]; ok("but the newest is still found, as git has it", code == 0 and f"commit {head} (" in said, said)
        os.remove(f"{h.dir}/stub/curl")
        code, said = h.run("--dry-run", "--version", OLD[:7]); ok("a short commit is enough otherwise", code == 0 and OLD[:7] in said, said)
        for args, says in ((["--version", "nope-1"], "no commit or tag called nope-1"), (["--branch", "nope"], "no branch called nope"), (["--frob"], "no option --frob"), (["--prefix"], "needs a value"), (["--version", "a", "--branch", "b"], "not both"), (["--version", "x;rm"], "can't be")):
            code, said = h.run(*args); ok(f"{' '.join(args)}: {says}", code == 1 and one_line(said) and says in said, said)
        code, said = h.run(script=SCRIPT[:len(SCRIPT) * 3 // 4]); ok("half a script does nothing", h.files(".local") == before and "Updating" not in said, said)
        h.write(".local/share/orchex/installed.x", ""); os.remove(f"{h.dir}/.local/share/orchex/installed"); code, said = h.run("--uninstall"); ok("a program it did not install is not removed", code == 1 and os.path.exists(f"{h.dir}/.local/bin/orchex"), said)
    finally: h.close()
    return "when things go wrong", out


def platforms():
    out, h = [], Home(); ok = lambda what, good, seen="": out.append((bool(good), what, seen))
    try:
        for system, arch, clang, says, want in (("FreeBSD", "amd64", "", "FreeBSD is not supported", 1), ("Darwin", "x86_64", "", "Intel Macs are not supported", 1), ("Linux", "riscv64", "", "Linux on riscv64 is not supported", 1), ("Linux", "x86_64", "14.0.6", "this is 14", 1), ("Linux", "x86_64", "18.1.3", "for Linux x86_64", 0), ("Linux", "aarch64", "16.0.0", "for Linux arm64", 0)):
            h.stub("uname", f'[ "$1" = -m ] && echo {arch} || echo {system}'); h.stub("sysctl", "echo 0"); h.stub("clang", f"echo 'clang version {clang}'")
            code, said = h.run("--dry-run", "--version", OLD); ok(f"{system} {arch} {clang}: {says}", code == want and says in said and (code == 0 or one_line(said)), said)
        h.stub("uname", '[ "$1" = -m ] && echo x86_64 || echo Darwin'); h.stub("sysctl", "echo 1"); code, said = h.run("--dry-run"); ok("a terminal under Rosetta is told so", code == 1 and "Rosetta" in said, said)
    finally: h.close()
    return "platforms, by stand-ins for uname", out


bad = n = 0
with ThreadPoolExecutor(3) as pool:
    for name, out in pool.map(lambda j: j(), [life, broken, platforms]):
        print(name)
        for good, what, seen in out: n += 1; bad += not good; print(f"  {'ok  ' if good else 'BAD '} {what}" + ("" if good else f"\n{seen}"))
print(f"{n - bad} of {n} hold"); sys.exit(bad > 0)
