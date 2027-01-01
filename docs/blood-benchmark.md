# Does Blood give Orchex anything?

Measured 30 December 2026 on an Apple M5 (10 cores, 16 GB), macOS 26.6.2.

## Answer

**Blood gives Orchex nothing a user could feel, compared with Rust.** It does give something measurable. Its terminal
library, `pkg/vt`, parses 2.7 times faster than the usual Rust one and uses a third of the memory. But a session's cost
is the agent running in it, not Orchex: 100 busy sessions take 6% of one core in Blood and 9% in Rust.

- **Against Go, there is one difference a user might notice:** memory. With full scrollback, a session takes 83 MB in Go
  and 9 MB in Blood. Keeping 2,000 lines instead of 10,000 brings Go to 19 MB.
- **The advantage is the library, not the language.** With its screen turned off, the Rust daemon costs about the same CPU as
  Blood with its screen on. tmux, written in C, uses less memory per session than Blood.
- **The one delay a user could feel today is Orchex's own.** Opening the UI on 100 sessions takes 107 ms because
  the daemon retries full sockets on a 4 ms timer. A small change in Blood brings it to 9 ms. A rewrite isn't needed.
- **The cost is in contributors and stability.** Blood calls itself "early pre-alpha" with "no backward compatibility
  before 1.0". It had five releases in the last five days and takes no outside pull requests.

**Recommendation:** publish without a rewrite, and don't give performance as the reason for Blood. If outside
contributors matter to you, port to Rust, and do it early: the app is about 3,100 lines of code now. See
[What to do](#what-to-do).

## What was compared

| Name | What it is |
| --- | --- |
| **Blood** | The installed `orchex` binary, unchanged, in its own `ORCHEX_HOME`. Blood 0.0.23, release build |
| **Blood, patched** | The same source with the socket fix [below](#the-attach-fix) |
| **Rust** | A port: one thread and a poll loop, as in Orchex. `mio`, `portable-pty`, `alacritty_terminal` |
| **Go** | A port: goroutines for each session. `creack/pty`, `charmbracelet/x/vt` |
| **Python + tmux** | A port: tmux 3.6a owns the terminals, and an `asyncio` process relays through tmux control mode |

The ports speak Orchex's own wire protocol, so one test program drove all five. They cover the core of the daemon:
sessions, screens, replay on attach, input, resize, state, agent status and reports. They do **not** cover project
search, past conversations, notes, scope, themes or messages to agents. The Rust and Go ports also have a small UI with a
session list and one open pane.

## Results: daemon

Medians of three rounds. Lower is better unless the row says otherwise.

| | Blood | Blood, patched | Rust | Go | Python + tmux |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Starting** | | | | | |
| Daemon start to first connection, ms (1) | 25 | 25 | 2.0 | 2.6 | 37 |
| Start a session, ms | 0.76 | 0.75 | 1.35 | 1.15 | 0.89 |
| Until its program's first output, ms | 3.5 | 3.5 | 4.1 | 3.7 | 3.6 |
| 70 sessions at once, all with output, ms | 177 | 66 | 111 | 102 | 85 |
| **Memory** | | | | | |
| Daemon with no sessions, MB | 1.1 | 1.1 | 1.0 | 3.3 | 18.7 |
| Per idle session (one screen of text), MB | 0.09 | 0.08 | 0.24 | 1.26 | 0.05 |
| Per session with full scrollback (10,000 lines), MB | 9.1 | 9.1 | 26.9 | 83 | 6.1 |
| The same, keeping 2,000 lines, MB | – | – | 5.6 | 19 | – |
| **CPU, % of one core** | | | | | |
| 100 idle sessions | 0 | 0 | 0 | 0 | 0 |
| 10 sessions redrawing 20 times a second | 0.7 | 0.8 | 1.1 | 5.0 | 9.9 |
| 50 sessions | 3.0 | 3.1 | 4.9 | 16 | 45 |
| 100 sessions | 6.0 | 5.8 | 8.8 | 22 | 47 |
| **Keystroke to echo, ms** | | | | | |
| Nothing else running, median | 0.07 | 0.07 | 0.07 | 0.10 | 0.33 |
| Beside 50 busy sessions, p99 | 0.29 | 0.35 | 0.43 | 2.7 | 4.2 |
| Beside 100 busy sessions, p99 | 0.49 | 0.71 | 0.84 | 4.9 | 3.1 |
| **Throughput** | | | | | |
| 1 session flat out, MB/s (higher is better) | 160 | 146 | 115 | 59 | 16 |
| 50 sessions flat out, MB/s (higher is better) | 175 | 220 | 124 | 91 | 15 |
| CPU per MB in that test, ms | 4.5 | 4.5 | 7.8 | 85 | 123 |
| **Opening a UI** | | | | | |
| On 100 idle sessions, ms | 107 | 8.5 | 4.3 | 19 | 40 |
| On 10 sessions with full scrollback, ms | 144 | 20 | 19 | 43 | 85 |
| **Agent status call, median, ms** | 0.012 | 0.011 | 0.013 | 0.021 | 0.043 |

(1) Not like for like: Orchex also loads its themes and writes the Pi extension and Claude hooks. Starting the process
itself takes 1.7 ms in Blood, 1.6 in Rust and 2.2 in Go, so the rest is Orchex's startup work, not the language.

All five daemons handled 100 sessions. In a separate test, 50 sessions sent 400 MB in total through Blood, Rust and Go
without losing the UI.

## Results: UI, size and parser

| | Blood | Rust | Go |
| --- | ---: | ---: | ---: |
| UI start with the daemon running, ms | 15 | 7 | 6 |
| UI start that also starts the daemon, ms (2) | 60 | 41 | 39 |
| UI memory with 50 idle sessions, MB | 4.8 | 13 | 58 |
| UI CPU beside 50 busy sessions, % of one core | 17 | 11 | 24 |
| Binary, MB (3) | 2.5 | 0.9 | 4.3 |
| Terminal parser alone, one core, MB/s (higher is better) | 697 | 259 | 79 |

(2) At least 30 ms of this is Orchex's fixed wait before it first tries the new daemon again; the ports copy it.
(3) The ports leave features out, so they would grow. Python + tmux needs a Python runtime and tmux.

The real UI does more than the two small ones, so the UI rows show the scale, not a ranking.

### Where the difference comes from

The same 50-session flood, with parts of each port changed:

| | CPU per MB, ms | Per full session, MB |
| --- | ---: | ---: |
| Blood | 4.6 | 9.1 |
| Rust | 8.1 | 27 |
| Rust, no screen kept | 4.1–4.5 | 0.3–0.4 |
| Rust, 2,000 lines | 7.0 | 5.6 |
| Go | 69 | 84 |
| Go, no screen kept | 20 | 3 |
| Go, 2,000 lines | 37 | 19 |

For Rust, the whole gap is the terminal library. For Go it is mostly the library, plus some cost from the runtime.

## Could a user feel it?

**Speed: no.** Echo stays under 1 ms in Blood and Rust, and under 5 ms in all of them, even beside 100 busy sessions. A
60 Hz screen shows a new frame every 17 ms.

**Memory: not against Rust.** The 21 Claude Code and Pi processes running on this machine used 42–169 MB each, with a median of
about 110 MB. For 50 sessions that all have full scrollback:

| | Agents | Daemon | Daemon keeping 2,000 lines |
| --- | ---: | ---: | ---: |
| Blood | about 5.5 GB | 0.45 GB | – |
| Rust | about 5.5 GB | 1.3 GB | 0.28 GB |
| Go | about 5.5 GB | 4.2 GB | 0.96 GB |
| Python + tmux | about 5.5 GB | 0.32 GB | – |

Only Go with 10,000 lines would add real pressure on a 16 GB machine. Orchex sends just 2,000 lines to a UI when it
attaches, so a shorter limit would lose little.

**In real use, the daemon barely registers.** The daemon that has been running here for almost four days has used 17 seconds
of CPU.

## Costs outside performance

| | Blood | Rust | Go | Python + tmux |
| --- | --- | --- | --- | --- |
| Stability | "Early pre-alpha", no compatibility before 1.0 | Stable | Stable | Stable |
| Releases, 25–30 December | 5 (0.0.23 to 0.0.27) | – | – | – |
| Code lines, daemon core (4) | about 640 | 411 | 524 | 194 |
| First check or build, s (5) | 1.3 check, 5.5 build | 6.2 check, 8.3 build | 2.7 build | none |
| After an edit: check / release build, s | 0.1 / 0.9 | 0.1 / 2.0 | 0.1 / 0.2 | none |
| Toolchain on disk | 227 MB, plus a 3.1 GB cache here | 443 MB | 272 MB | 18 MB venv, plus tmux |
| PTY, sockets, JSON, TUI | All first-party, all used by Orchex | Several established crates | Established modules | tmux, standard library |
| If a library has a bug | Report it and wait, or keep a fork | Patch or switch | Patch or switch | Patch or switch |
| Debugger | `lldb` sets breakpoints by file and line (6) | `lldb`, `gdb` | `delve` | `pdb` |
| Profiler | `blood profile` built in | `samply`, Instruments | `pprof` built in | `cProfile` |
| Editor | Highlighting; language server without completion, rename or find references | Full | Full | Full |
| macOS | Apple silicon only, macOS 15+ | Intel and Apple silicon | Intel and Apple silicon | Intel and Apple silicon |
| Linux | x86-64 (Haswell or newer) and arm64, Clang 16+ | Yes | Yes | Yes |
| Windows | Experimental | Yes, but Orchex's Unix sockets need work | Same | No tmux |

(4) Without comments or blank lines. The Blood figure is the matching functions in `daemon.blood` plus `proto.blood`. It
includes some session naming and message queueing that the ports leave out, so read these as "similar", not as a ranking.
(5) After dependencies were downloaded. Blood checks and builds all of Orchex; the others build only the ports.
(6) A breakpoint resolved in a debug build. I did not get as far as stopping on one and reading variables.

**Three points in Blood's favour.** Its edit-and-check loop is as fast as any here. Its packages cover everything
Orchex needs with no third-party code. And the churn hasn't hurt yet: Orchex checks, builds and passes all 57 tests on 0.0.27
with only the version pin and lockfile changed. Even so, 0.0.27's own upgrade notes list 41 removed and 297 changed
signatures in the standard library and packages since 0.0.26, two days earlier.

### What a new contributor needs

1. An Apple silicon Mac or a supported Linux machine, and the Xcode Command Line Tools or Clang 16+.
2. Blood 0.0.23 from its install script. Homebrew has no formula for it, but has both Go and Rust.
3. `blood pkg fetch`, which took 14 seconds. `blood check` and `blood build` both fail without it.
4. To learn Blood. GitHub's search doesn't recognise it as a language, but finds 2.7 million Go repositories and 1.7 million
   Rust ones.

## What to do

1. **Publish without a rewrite.** Nothing measured here justifies holding the release for one.
2. **Don't claim Blood makes Orchex fast.** The true claim is narrow: a daemon that stays small, with 100 idle
   sessions in under 10 MB.
3. **Fix the attach delay.** This is worth more to users than any change of language.
4. **Before publishing,** add `blood pkg fetch` to the README, say that Intel Macs aren't supported, and add a `LICENSE` file.
   All three are done.
5. **Decide on Rust by one question: do you want outside contributors?** If yes, port early, before the code grows. Choose Rust over
   Go because it keeps CPU and memory close to today's. If Orchex stays mostly your own work, Blood is fine.
6. **If you stay, port when one of these happens:** an upgrade costs more than a day, a bug in `vt` or `pty` blocks you, or people ask
   for Intel Macs.

I would not move to Python + tmux. It is the least code, but it uses the most CPU, and `new-window` crashed tmux 3.6a's server
when `window-size manual` was set globally.

### The attach fix

The daemon waits only for sockets to become readable. When a UI's socket is full, it sleeps 4 ms (`RETRY_NS`) and tries again. macOS
socket buffers are small, so a large replay takes many of those sleeps. Asking the poller to report when there is room removes them.
All 57 tests pass with this change. It isn't applied to the project.

In `daemon.blood`, add `armed: bool` to `Client`, set it to `false` in `accept_client`, and replace the first loop in `turn`:

```rust
for i in 0..d.clients.len() {
    let full = d.clients[i].tx.len() > 0
    if full != d.clients[i].armed {
        let fd = d.clients[i].fd
        let want = if full { std.sys.Interest.of(.Readable).with(.Writable) } else { std.sys.Interest.of(.Readable) }
        let _ = try { std.sys.Poll.modify(mut d.poll, fd, std.sys.Token { raw: TOK_CLIENT | fd.to_u64() }, want)?; true } catch { std.sys.IoError { .. } => false }
        d.clients[i].armed = full
    }
}
```

## Method

- **Sessions** ran a small C program that printed one screen and waited, echoed input, filled the scrollback, redrew
  nine lines 20 times a second like a coding agent, or sent coloured text as fast as it could. No real agents ran in the tests.
- **Timing** was done in C, in a client that speaks Orchex's protocol. It checked that every flood arrived complete.
- **Memory** is macOS's physical footprint. **CPU** is user plus system time. For Python + tmux, both add up the relay, the tmux
  server and its control client.
- **Rounds:** three, in a different order each time, one daemon at a time. Each start-up figure is the median of 6 to 24
  starts. The parser test fed 64 MB in 1 KB pieces, three times.
- **Versions:** Rust 1.101.0, Go 1.27.5, Python 3.13.11, `alacritty_terminal` 0.26, `x/vt` 0.1.2.

### Limits

- **I wrote the ports for this test.** An expert could make them faster. I fixed the inefficiencies I found, such as a buffer cleared on every
  read, before recording any results.
- **The ports slow down their input when a UI falls behind.** Orchex doesn't; it drops a UI that is 64 MB behind. The ports hit that limit in early
  runs, and Orchex didn't.
- **The machine was in use,** with about 20 agents open. Most figures varied by under 15% between rounds. Blood's CPU and echo figures varied by up to
  half, and the p99 echo times by more, so don't rank Blood against Rust on echo.
- **Not tested:** Linux, Windows, Intel Macs, days-long runs, and other terminal libraries for Rust or Go.
