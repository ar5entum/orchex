# Orchex

Orchex is a terminal app for working with many coding agents through one chat. You talk to the **conductor**. It starts
agents such as Claude Code or Codex in the right project, each in its own copy of the code, and their reports come back to
the chat by themselves. A background process owns the sessions, so closing the window never stops an agent. It works a bit
like tmux, down to `ctrl+b`, and also from a phone over ssh.

It is young, made by one person for their own use, and written in [Blood](https://blood-lang.org), a language that calls itself
early pre-alpha. Expect rough edges.

![Orchex starts an agent from one sentence, shows its worktree and change, merges it, and opens on a phone](docs/demo.gif)

*One sentence starts an agent in its own worktree; its work is tested and merged when you say so; then the same session at phone size. Orchex,
git and the merge are real. The main chat and the agent are scripted, and say so on screen.*

## Install

    curl -fsSL https://raw.githubusercontent.com/ar5entum/orchex/main/install.sh | bash

**Run the same line again to update.** It replaces the program and nothing else: your settings, notes, worktrees and logs in `~/.orchex` are
never touched, and if you have the newest already it says so. An open Orchex goes on with the old version until you leave
(`ctrl+b d`) and run `orchex` again; `orchex stop` first renews its background process too, which ends your sessions.

It downloads the source of the newest commit, checks it, builds it, and puts one file in `~/.local/bin`. It never uses sudo. If something
is missing it says what it would install and where, and asks first:

- **[Blood](https://blood-lang.org)**, the language it is built with, at the version it needs.
- **[Pi](https://pi.dev)**, which the conductor runs on.
- **[Claude Code](https://code.claude.com/docs)**, if you have none of the [agent programs](#harnesses).

Sign in to Pi and your agent program once by themselves. Orchex starts them as they are and never asks for a key. What the agents use is
billed by, or counts towards, those accounts.

Options go after `bash -s --`, as in `... | bash -s -- --dry-run`:

| Option | Does |
| --- | --- |
| `--dry-run` | says what it would do and changes nothing |
| `--version REF` `--branch NAME` | installs a certain commit or tag, or a branch's newest commit |
| `--prefix DIR` | installs `DIR/bin/orchex` instead |
| `--yes` | installs what is missing without asking |
| `--add-path` | adds the folder to `PATH` in your shell's profile, once; without it you are shown the line |
| `--uninstall` | removes the program and that line; `~/.orchex` stays |

It works on **Macs with Apple silicon and macOS 15 or newer**, with the Xcode Command Line Tools (`xcode-select --install`), which is where Orchex is
used and tested. Linux on x86-64 and arm64 needs clang 16 or newer, and hasn't been tried. Intel Macs aren't supported. Sessions also need git.

To build it yourself, in a clone: `blood pkg fetch`, then `blood build -o orchex`, with Blood 0.0.23.

## First run

1. Run `orchex` from any folder. The chat in front of you is the conductor.
2. Tell it what you want: "In billing, fix the login redirect." It finds the project by name, starts an agent, and says so. If
   several projects fit, it asks.
3. Keep talking, or leave with `ctrl+b d`. The agent goes on without you, and its report arrives in the chat.
4. The report names the command that merges the work. Press `ctrl+b`, then type `:merge fix-login-redirect`, or run
   `orchex merge fix-login-redirect` in a shell. Over ssh or in a narrow window, type `::merge fix-login-redirect` instead. Until you do, your own folder hasn't changed.

The first time you merge in a project, Orchex asks how to test it. A new copy of a project has no `.env` or `node_modules`, so it may
also ask for [a command that brings them](#setting-up-a-worktree). `ctrl+b ?` shows every key.

Projects have to be in git with at least one commit, unless you [turn worktrees off](#worktrees).

## What isn't verified

Claude Code, Pi, Codex and OpenCode have each done a real task through Orchex. **Gemini CLI has never been run with it**; its entry comes from
its documentation. **Antigravity has only been checked against recordings of its screen**, not the program itself. **Swarms run Claude only.**
Linux is untested. Worktrees keep agents out of each other's way, but **nothing here is a sandbox**: an agent can reach whatever your user account can.

## Commands

    orchex            open Orchex, from any folder
    orchex stop       stop every session and the background process
    orchex swarm      run a build swarm (below)
    orchex worktrees  each session's worktree, branch and whether it merges; orchex merge <name> merges one (below)
    orchex doctor     which agent programs are installed, and whether they still fit (below)
    orchex config     every setting as it counts now, where it is from, and lines that have no effect (below)
    orchex size       check this terminal, when the screen looks wrong

After an upgrade, run `orchex stop` and then `orchex`. That closes every open session.

The conductor has no file or shell tools of its own. Agents run in Claude Code unless you say otherwise; see
[Harnesses](#harnesses) for the others.

## Projects

Orchex finds projects by itself: folders you have used with Pi or Claude Code, and git repositories
in your code folder. Say a project's name; you never need its path. New projects are created in the
code folder.

Say "continue my work on billing" and the conductor opens that project with your last Pi or Claude
Code conversation there. If it is still open in another window, you get a copy.

Agents work in the background and the conductor tells you what they did. Say "show me" a session, or
pick it in the list, when you want to look at one.

On **Auto** the conductor can use every project. Focus on one, with `ctrl+b p`, and Orchex refuses
anything outside it; reports from other projects wait until you go back. Focus limits the
conductor. It does not sandbox agents, which can still open files outside their folder.

## Keys

Press `ctrl+b`, then:

| Key | Does |
| --- | --- |
| `←` `→` | move between projects, session and terminal |
| `↑` `↓` | open the previous or next session |
| `p` | focus on one project, or go back to Auto |
| `c` | new session with your default agent |
| `C` | choose the agent for a new session; `tab` makes it the default |
| `m` | send a quick message without opening the session |
| `a` | add a project to the list |
| `x` | close the selected session, or the terminal you are in |
| `r` | resize the terminal on the right or below |
| `s` | [settings](#settings) |
| `t` / `T` | pick a theme / switch light and dark |
| `PgUp` `PgDn` | scroll back |
| `d` | leave; sessions keep running |
| `:` | type a command as a word; see [From a phone](#from-a-phone) |
| `?` | all keys |

Terminals open and close with NvChad's keys, without `ctrl+b`:

| Key | Does |
| --- | --- |
| `alt+i` | floating terminal over whatever is on screen |
| `alt+v` | terminal on the right |
| `alt+h` | terminal below |

Press the same key again to hide it; what runs in it keeps running. `alt+v` and `alt+h` move the same
terminal; the floating one is a second. Each project has its own pair. To send one of these keys to
the program instead, press `ctrl+b` first. On macOS the Option key has to act as Alt: in iTerm2, set
it to `Esc+` in the profile's key settings.

To resize the terminal on the right or below, drag the line beside it or the title above it. Or press
`ctrl+b r`: arrows move the edge, `=` goes back to the usual size, `enter` keeps it and `esc` undoes it.
Each project remembers its own width and height. On the right needs a window of 130 columns; in a
smaller one the session and the terminal take turns.

In the project list, `m`, `c`, `C`, `a` and `x` work without `ctrl+b`.

## From a phone

Connect with any ssh app and run `orchex`. Nothing has to be set. Over ssh, a window under 100 columns shows one thing
at a time, the session, the project list or the terminal, on every row but the last; on the computer itself that
starts under 70. From 24 rows, `below` shows the session and the terminal together.

**`::` is for ssh and narrow windows.** There, type `::` in a session, then a word and enter, so that a phone needs only ordinary
characters. **In an ordinary window on the computer, press `ctrl+b`, then type `:` and the word.** There `::` is just text, which goes
to the program in front of you. The commands are the same:

| Where | Type |
| --- | --- |
| An ordinary window on the computer | `ctrl+b`, then `:trees` |
| Over ssh, at any size, or a window under 70 columns or 18 rows | `::trees` |
| In the project list, anywhere | `:trees` |

The bottom line says `:: menu` wherever `::` works.

| Word | Does |
| --- | --- |
| `list` `chat` `back` `next` `prev` `open login` | move around |
| `send fix it` | message the open session |
| `esc` `tab` `up` `down 2 enter` `ctrl+c` `key y` | press keys the phone does not have |
| `scroll -10` `scroll 10` `pgup` `pgdn` `top` `bottom` | scroll; see [Scrolling](#scrolling) |
| `read` | plain text over the whole window, to read or select; `n` and `p` go from message to message, `g` and `G` to the start and end |
| `copy` | copy the main chat's last message, or this screen elsewhere; also `copy report`, `copy 20`, `copy all` |
| `term` `below` `float` `hide` `resize` | the terminal |
| `default codex` | the agent for this project; `default` alone says which it is |
| `new` `agent` `close` `focus` `add` `theme` `light` | as the keys above |
| `swarm` `cancel s1` | see or stop a swarm |
| `trees` `merge NAME` `resolve NAME` `discard NAME` `prune` | sessions' worktrees; see [Worktrees](#worktrees) |
| `settings` `settings splash` | what is set and where it is from; see [Settings](#settings) |
| `setup npm ci` | what each new worktree of this project runs first; `setup` alone shows it |
| `isolate off` | new sessions in this project share its folder; `isolate on` undoes it |
| `help` `leave` | |

The start of a word is enough, and enter alone repeats the last key or page. In a list, `:` moves down and backspace
goes back. Where `::` is live, `:::` types a real one, as in `std:::vec`.

Phone keyboards change what is typed, so these count as `::` too: `: :` with one space, breaking or not; the look-alikes
`：：` `∶∶` `﹕﹕` `꞉꞉` `∷`; and `::` or `::list` arriving as a paste, which then waits for enter. Spaces the keyboard
adds around the word do not matter. For any other way of writing it, `orchex size` shows what arrives.

Orchex knows it is over ssh from `SSH_TTY`, `SSH_CLIENT` or `SSH_CONNECTION`. Inside tmux or screen those say where tmux
was started, not where you are: attached from a phone to a tmux started on the computer, Orchex keeps to 70 columns.
Run `orchex` outside tmux, or as `SSH_TTY=1 orchex`.

`copy` needs an ssh app that lets programs set the clipboard (OSC 52). Where it does not, use `read` and select.

With a window open on the computer too, the one you type in sets the size.

**Known limitation:** if both show the same session, a key typed on the computer scrambles it on the phone, and the other
way round, until you type there or leave and open Orchex again (`ctrl+b d`, or `::leave` on the phone, then `orchex`). This is deliberate:
fixing it would mean sending every window each new size in order with the output, which isn't worth it. `tools/phone_check.py` lists it as known.

If the screen looks wrong or `::` does nothing, connect again and, before opening Orchex, run `orchex size` on the phone. It
compares the size the system reports with the terminal's own answer, shows which layout that gets, and asks you to type
`::` to see what the keyboard really sends. The report is kept in `~/.orchex/size-report.txt`. In Orchex, the command
`size` shows the size and layout.

## Scrolling

Swipe, or turn the wheel, over the main chat, an agent or a terminal. It stays where you leave it while new output
arrives, and a line at the bottom says so until you are back at the end: Pi's and Claude's own "jump" line, which you can
tap, or `↓ 12 newer lines` from Orchex where the program keeps no history itself.

As [commands](#from-a-phone), `scroll -10` goes back ten lines and `scroll 10` forward, `scroll` alone is ten back, `top` and `bottom` go to
the ends. Enter alone in the command line repeats the last one. Pi counts lines exactly; Claude moves by its own wheel
step, about twice as far.

`↑` and `↓` are never scrolling. They go to the program, where at an empty prompt they step through what you asked before,
as in Pi and Claude anywhere else.

A terminal app sends a swipe as wheel reports only if the program asked for the mouse, and otherwise as arrow keys, which
step through old prompts instead. Termux does not know the mode that reports every movement (1003), so Orchex asks for the
two older ones (1000 and 1002) as well. While a program has the mouse, a tap in Termux is a click and does not bring up the
keyboard: use the KEYBOARD button in the drawer at its left edge.

How the first swipe of each window over ssh arrived is kept in `~/.orchex/windows`, so if scrolling goes wrong again, look
there for `a swipe came as`. Nothing else you type is kept.

## Settings

Press `ctrl+b s` to see and change what is set; over ssh or in a narrow window, type `::settings`. Arrows and `enter` are enough, and `x`
takes a setting's line out of the file. Each value says where it is from:

| Label | The value is from |
| --- | --- |
| `built in` | Orchex itself; nothing sets it |
| `global:4` | line 4 of the config, for every project |
| `project:7` | line 7 of the config, for this project alone; it comes before a global one |
| `env` | the environment, which comes before the file |

What can't work is refused with the reason, and only the line you change is written. `orchex config` prints the same in a shell, and
exits with 1 when a line has no effect, such as a misspelled key.

The file is `~/.orchex/config`, one `key = value` per line; `ORCHEX_HOME` moves that folder. A comment needs a line of its own, starting with `#`.

An agent is a name for a command, so it sets both the harness and the model. Every harness is one, and so are
`claude-opus`, `claude-sonnet` and `claude-haiku`. Add or change them with:

    agent.reviewer = claude --model opus --permission-mode plan
    agent.quick = codex:gpt-5.5:low
    agent = reviewer
    project.billing.agent = codex

`agent` is the default, and `project.<name>.agent` the default of one project; `claude` if neither is set. Where two
projects have the same name, use the whole folder instead. Wherever an agent is named, `harness:model` or
`harness:model:effort` works too, and the main chat can name a model and an effort for one session. Changes apply to the next session you start.

`agent.claude = claude:opus:high` gives a harness itself a model and an effort, which everything that runs it then uses; in the
settings they are the two lines under its name.

For one session, choose with `ctrl+b C`, where you can also type `codex:gpt-5.5:high`, or ask the main chat for it. For a
project, type `default codex` at `ctrl+b :`, or tell the main chat. `default default` goes back to the usual one.

    conductor = big-pi      the agent the conductor runs, which has to be a Pi one
    root = ~/code           your code folder; repeat the line for more than one
    worktrees = off         sessions share the project's folder; see Worktrees below
    swarm_budget = 5        the most dollars one swarm may ask for; not a limit on ordinary sessions
    splash = off            no splash; ORCHEX_SPLASH=off does the same for one run
    splash_seconds = 1.5    how long the splash stays; 0 is the same as off
    splash_quick_seconds = 0.6    how long when the last one was under a minute ago; 0 for none then

Decisions the conductor saves for a project are in `~/.orchex/notes`.

The splash is the Orchex wordmark in a slowly drifting field of characters, in the colours of your theme. It plays each time you
open Orchex, for 1.5 seconds, while the main chat starts or your sessions load behind it. When the last one was less than a minute
ago it takes 0.6 seconds. Any key ends it: enter, space and escape only that, others also arrive where they were going. To turn it
off, put `splash = off` in the config; the two times are settings too, up to 10 seconds. It never shows outside a real terminal, or in a
window too small for the wordmark.

## Harnesses

A harness is the program an agent runs in. Each is an entry in a registry, not code:

| Name | Program | Reports | Tried |
| --- | --- | --- | --- |
| `claude` | Claude Code | through its hooks | yes |
| `pi` | Pi | with a tool of its own; the only one the main chat can run in | yes |
| `codex` | Codex CLI | read from its screen | yes |
| `gemini` | Gemini CLI | through its hooks | no, from its documentation |
| `antigravity` | Antigravity CLI, `agy` | read from its screen | only on recordings of its screen |
| `opencode` | OpenCode | read from its screen; takes an effort only together with a model | yes |

`orchex doctor` says which are installed, their versions, and whether an upgrade took away an option Orchex uses. For one
that is missing it gives the command that installs it.
`orchex doctor codex` also asks that one for a single word, which its own account pays for, and remembers the version that
answered. It fails when something in use does not work, so scripts can use it. A session whose program is not installed
says so and does not start, and no project can have it as its default. If a default goes missing later, the usual one is
used and Orchex says so. The main chat's list of sessions has the version each was started with, and a report says when the
program was upgraded while its session was open.

To add a harness, or change one, write an entry in `~/.orchex/harnesses`. It is read each time a session starts, so there
is nothing to rebuild or restart:

    [mytool]
    title = My Tool
    command = mytool
    prompt = --ask "$ORCHEX_TASK"
    model = --model $MODEL
    reports = screen
    busy = Thinking | Running
    asks = Allow this?
    smoke = --once "$PROMPT"

An entry with a built-in name changes only the keys it gives, for example where the program is:

    [codex]
    command = /Applications/ChatGPT.app/Contents/Resources/codex

| Key | Is |
| --- | --- |
| `title` `command` | its name for people, and the program with whatever always goes with it |
| `args` `env` | arguments of every session, and `NAME=value` words for its environment |
| `prompt` `model` `effort` | how it takes a task, a model and an effort: `$ORCHEX_TASK`, `$MODEL`, `$EFFORT`. A model given as `NAME=value` goes in its environment, and an effort with `$MODEL` in it becomes part of the model's name |
| `resume` `copy` `last` | how it goes on with conversation `$ID`, with a copy of it, and with the latest one |
| `reports` | how Orchex knows what it is doing: `hooks`, `screen`, or `none` |
| `busy` `asks` `skip` | for `screen`: words on its screen while it works, while it needs you, and in lines that are no part of an answer; ` \| ` between them |
| `idle` `lines` | words it shows when it is ready, so that a screen with none of these is reported as unclear instead of done; and how many of its last lines count, 25 unless given |
| `answer` `enter` | what starts the lines that repeat your task; and milliseconds between pasting a message and enter, 150 unless given |
| `hook.ready` `hook.working` `hook.settled` `hook.waiting` | for `hooks`: the names of its events |
| `hook.waiting.only` `hook.asked` `hook.reply` `hook.why` | which waiting events count, and the fields with what was asked, the answer, and the question |
| `version` `help` `smoke` | for doctor: `--version` and `--help` unless it differs, and how to ask it one thing, `$PROMPT` |
| `checked` `install` | the version the entry was tried with, and the command that installs it |
| `past` `trust` `titles` `conductor` | things Orchex has code for, so far only for Claude Code and Pi |

Hooks have to take Claude Code's form, `{"hooks": {"Event": [{"hooks": [{"type": "command", "command": "..."}]}]}}` in and
JSON with `hook_event_name` out. Orchex writes them to `$ORCHEX_HOME/<name>-hooks.json`; `args` or `env` has to point there.
Without an entry a program still runs, as `agent.x = program`, but can't report.

To contribute one: get it working in `~/.orchex/harnesses`, run `orchex doctor <name>`, move the entry to the end of
`harness.blood`, add its name to the list in `harness_tests.blood`, and say in a comment what you tried. Nothing in the
daemon changes. Listing past conversations by title does need a reader, in `history.blood`.

## Worktrees

In a git project every new agent session gets its own copy of the project, a git worktree, on its own branch. Sessions can't
overwrite each other's files, and your folder does not change until you merge. Both are named after the session: "Fix login"
works in `~/.orchex/trees/<project>/fix-login` on `orchex/fix-login`.

When a session finishes its turn, Orchex commits what is there to its branch, in your name, and the report has the branch,
what changed and the command to merge it. Nothing is ever merged by itself, and agents can't do it.

The commands in the middle column are typed after `ctrl+b`, or with `::` in place of `:` over ssh or in a narrow window; see
[From a phone](#from-a-phone).

| In a shell | In Orchex | Does |
| --- | --- | --- |
| `orchex worktrees` | `:trees` | one line each: session, branch, commits ahead, uncommitted changes, whether it merges now |
| `orchex worktrees <name>` | `:trees NAME` | one of them: its folder, commits, files and history |
| `orchex merge <name>...` | `:merge NAME` | merges them one after the other; `--all` for every one with something new |
| `orchex resolve <name>` | `:resolve NAME` | has the session in that worktree sort out its conflicts |
| `orchex discard <name>` | `:discard NAME` | closes the session and removes its worktree and branch |
| `orchex worktrees prune` | `:prune` | removes the worktrees that are merged and whose session is closed |

A name can also be a session's number, or `<project>/<name>` where two projects have the same one.

A merge checks that the session is idle and everything is committed, rebases the branch on the one it began from, runs the
project's tests in the worktree, and only then moves that branch forward. If a step fails it says which, puts the session's
branch back, and your branch has not changed. In a queue each one is tested on top of those merged before it, and one that
fails does not stop the rest. For a conflict it shows the files and what both sides have there; Orchex never settles one.
The tests are the line `project.<name>.test = npm test` in the config; the first merge asks for it, and `none` merges untested.

Discarding first keeps everything, also what was not committed, as a commit under `refs/orchex/discarded/`, and prints it.
What happened to each worktree, with commits and test results, is in `~/.orchex/trees.jsonl`.

### Setting up a worktree

A new worktree has only what is in git: no `.env`, no `node_modules`. Give the project a command that brings them, with
the command `setup`, through the main chat, or in the config. In it `$ORCHEX_PROJECT` is the project's own folder:

    project.billing.setup = cp "$ORCHEX_PROJECT/.env" . && npm ci
    project.billing.setup_minutes = 20      10 unless given

- It runs before the agent starts, once for each worktree. Going on with a conversation does not run it again, unless it
  failed there, you changed the command, or the worktree's folder had to be made again.
- If there is none and your folder has things the worktree lacks, such as `.env`, `node_modules` or `.venv`, the session
  asks, with a suggestion, on its own screen and through the main chat. `none` means never. After ten minutes it goes on without.
- When it fails or takes too long the agent starts anyway, it is told, and so are you in the report. The output is on the
  session's screen and in `~/.orchex/setup/<project>/<name>.log`.
- Files it leaves that git does not ignore become part of the session's commit; the report names them.
- Swarms run it too, in each attempt, if the project is the whole repository. There a failure ends the attempt before
  anything is spent.

Good to know:

- A session starts from your last commit. Your uncommitted changes are not in it.
- Your git hooks and commit signing don't run for these commits and merges.
- Going on with an old conversation goes back to its worktree. If that is gone it gets a new one in the same place, and one
  from before worktrees goes on in the project's folder; Orchex says so each time.
- Terminals open in the project's folder, not in a worktree.
- It is not a sandbox. An agent can still write elsewhere, and ports, databases and caches are shared as before.
- A project that is not in git is refused, as its sessions could overwrite each other. Run `git init` and commit, or let them
  share the folder with the command `isolate off`. In the config that is `project.<name>.worktrees = off`, or `worktrees = off` for all.

## Swarms

A build swarm is a set of tasks that run without anyone watching. Each task gets its own copy of the
project, a git worktree, and its result is a commit. Your folder and branches are left alone, and nothing
appears in the list; the main chat gets one report at the end.

Write the tasks in a file, go to a git project in a terminal, and run `orchex swarm run <file>`:

    {
      "name": "Add and multiply",
      "agent": "claude-haiku",
      "budget": 0.60, "per_attempt": 0.10, "minutes": 10, "slots": 2,
      "nodes": [
        { "key": "left",  "brief": "Add add() to calc.py.", "check": "python3 -c 'import calc; calc.add'" },
        { "key": "right", "brief": "Add mul() to calc.py.", "check": "python3 -c 'import calc; calc.mul'" },
        { "key": "join",  "brief": "Have both in calc.py.", "base": "left", "read": ["right"], "check": "python3 test.py" }
      ]
    }

- `base` is the task whose commit this one starts from; `read` lists tasks it is shown. It waits for all of them,
  or for `at_least` that many. A task can only name tasks above it.
- `check` decides whether a task worked. Without one, a refused permission counts as failure.
- `budget` and `per_attempt` are in dollars. A run starts only if its whole `per_attempt` still fits. `slots` is how many run at
  once, `minutes` how long one may take.
- Agents may edit files and look at git; any other command is refused unless the agent's own command line in the config
  allows it, for example `agent.builder = claude --model haiku --allowedTools 'Bash(npm test:*)'`.

`swarm_budget = 5` in the [settings](#settings) is the most dollars one swarm may ask for; `orchex swarm run` refuses a file whose `budget`
is higher. **It limits swarms only, each by itself.** It is no cap on all of them together, and ordinary sessions have no spending limit in
Orchex: what they use is up to their own programs and accounts.

An attempt that is stopped half-way, because its time was up, the swarm was cancelled or something crashed, is not lost: what
it had is committed first, marked as interrupted, and the report has the commit. Only files git ignores are not in it. If it
can't be committed the folder stays where it is and the report says where.

`orchex swarm show` lists swarms, `show <id>` gives one's commits and cost, and `cancel <id>` stops it. Swarms stop
with Orchex and go on when you next open it. The commits stay under `refs/orchex/` in the project until you delete
those refs.

A worktree is not a sandbox: an agent's shell can still reach the rest of your computer. Run tasks you trust.

## Building

[Install](#install) says how. `blood test` runs the unit tests, and these run the built program, away from your own Orchex and
without any real agent:

- `python3 tools/swarm_check.py ./orchex`: swarms
- `python3 tools/tree_check.py ./orchex`: worktrees and merging, with real git
- `python3 tools/harness_check.py ./orchex`: harnesses, doctor and the splash
- `python3 tools/settings_check.py ./orchex`: settings and `orchex config`; needs tmux
- `python3 tools/install_check.py`: `install.sh`, in throwaway homes; downloads from GitHub
- `python3 tools/phone_check.py ./orchex`: phone sizes; needs tmux

To record the demo again after a change to the interface, install [vhs](https://github.com/charmbracelet/vhs) (`brew install vhs`) and tmux, then run
`blood build -o orchex && vhs docs/demo.tape` from the top of the repository. It takes about half a minute and writes `docs/demo.gif`. It runs in a throwaway home
made by `tools/demo.py`, with a small example project and scripted agents, so it touches none of your sessions, uses no account and
costs nothing. Each step waits for its text to appear, so a step that no longer works stops the recording instead of showing something
wrong. Watch the result before you commit it.

Commit messages carry no credits for tools. `git config core.hooksPath tools/hooks` turns on the hook that removes them; do that once
in a new clone.

Themes are generated from NvChad's base46 by `tools/gen_themes.lua`.

The designs are in `docs/`: [swarms](docs/orchestrator-design.md), [research swarms](docs/research-swarms.md) and
[intent routing](docs/intent-routing.md), which are partly or wholly unbuilt, and
[what Blood costs and gives](docs/blood-benchmark.md).

## Licence

[Apache License 2.0](LICENSE). Parts by others, with their licences, are in [THIRD_PARTY.md](THIRD_PARTY.md).
