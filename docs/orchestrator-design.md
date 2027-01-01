# From sessions to swarms

**This file answers: how does Orchex run many agents that change code, and what do all swarms rest on?** For how
agents investigate an open question together without changing anything, see [research-swarms.md](research-swarms.md).

Status: 31 December 2026. The [first slice](#first-slice-build-swarm) is built; the rest is a proposal.

## Decision

Orchex gains one new thing: a **swarm**, a group of agents that runs without anyone watching. Sessions
and the conductor stay as they are. There are two kinds:

- **Build swarms** change code: a graph of tasks whose results are commits. They are described here.
- **Research swarms** investigate open questions: agents share a board and change nothing.

[Foundations](#foundations) and [Budget and admission](#budget-and-admission) apply to both kinds. Everything else here is
about build swarms.

For build swarms:

- A task runs in its own git worktree, and its result is a commit.
- Orchex runs the graph. **It never decides what "better" means.** Scoring, iterating and stopping
  belong to the program that calls it.
- 100 agents is the size of an iteration, not the number of processes running at once. On this Mac, start with
  about 8 runs at once and measure from there.

## Terms

Both files use these words, and only these, for these things.

| Term | Means |
| --- | --- |
| Agent | A model working in a swarm, whatever its role. Always a record in the log; a process only during a run. In a build swarm, one lineage of nodes counts as one agent |
| Agent command | The config entry that says which program and model to use, such as `claude-haiku` |
| Run | One headless `claude -p` process. An attempt (build) or a wake (research) is one run |
| Node, attempt | A build task, and one try at it |
| Wake | One turn of a research agent |
| Peer | A relation, not a role: the agents whose work a given agent is shown. Each has three, or all the others if there are fewer, picked at random once and then kept |
| Caller | The program that starts a build swarm and scores its results |
| Wrapper | Orchex's own process around a run. It prepares the run, checks what comes back and tells the daemon |
| Usage window | How much of the Claude login's 5-hour and weekly allowance is used |
| You | The person using Orchex; `person` in the log |

## Foundations

Both kinds of swarm need these, and today's Orchex lacks them.

**Event log.** `~/.orchex/swarms/<id>/log.jsonl` holds every event, append-only, and is the record that decides what happened. Each event is one line,
and a torn last line is ignored after a crash. What is too big for it is stored elsewhere and named in it by commit or hash: artifacts, a research
swarm's snapshot, full command output. Every other file under that folder can be rebuilt from the log.

**One writer.** Agents never write shared state. Only the daemon writes the log and the files built from it. Only the wrapper makes
commits, and it hands what a run returned to the daemon.

**Lasting ids.** Swarms, agents and sessions get ids that are never reused. Projects are recorded by folder. Today both project and
session numbers are handed out again after a restart.

**Restart recovery.** At startup the daemon rebuilds its state from the logs:
- finished work stays finished
- a run that was cut off starts again from the same input, and doesn't count as a failed try
- a paused swarm stays paused, unanswered questions stay open, and budget reservations hold
- a swarm's report stays in the log until the conductor has taken it

Nothing restarts the daemon after a reboot, and nothing runs while the Mac sleeps. Swarms go on when you next open Orchex.
Bringing back your *interactive* sessions is a separate feature that swarms don't wait for.

**One report per swarm** reaches the conductor, not one per agent.

**One row per swarm** in the list, under its project like a session: a name, a status dot (working, idle, needs you, ended) and spend against
budget. A new swarm never takes over your screen.

## Why today's sessions can't be the unit

| In the code today | Why a swarm can't rest on it |
| --- | --- |
| `spawn` runs every agent in the project's folder | Agents overwrite each other, and nothing records who changed what |
| "Done" is a chat reply (`settled` → `finish`), and `owed` is one bool | No exit result, no check, and a second report can be lost |
| `Report` is text, cut to 6,000 bytes, read by the conductor | Fan-in would depend on a model reading prose |
| Sessions and reports exist only in the daemon's memory | A restart loses everything |
| Project and session ids are handed out again at each start | They can't be used in anything saved |
| Nothing limits `start_agent` | 100 requests start 100 processes |

## Object model

```
Swarm      id, repo dir, base commit, budget, slots, open | closed
Node       key, brief, agent command, edges, at_least, check, tries
Edge       from (a node), use: Base | Read
Attempt    node, number, session, worktree, state, cost, denials
Artifact   ref, commit, result, from (an attempt), built on (commits); never changes
Worktree   path, attempt, base commit
Budget     usd, usd per attempt, minutes per attempt, disk per attempt
Selection  candidates, scores, policy name, which node starts from what; a record, not code
```

**Node, attempt, session.** A node is work to be done. An attempt is one try at it. A session is the
process an attempt runs in, so each attempt has exactly one session, and a node has one per try. Today's
sessions have no node and don't change. A swarm's sessions get a new `kind`, `node` or `wake`, which keeps them out of
the conductor's `send_message` and out of the list, where 100 rows would be useless.

**Edges** say what a node needs, not just what comes first:
- `Base`: the worktree starts from that node's commit. At most one per node.
- `Read`: the node is told that commit and given its result, and can inspect it with git.

A node may only point at nodes that already exist. The graph therefore can't contain a cycle, and a
caller can keep adding nodes until it closes the swarm.

**Selection** is stored so you can later ask "why did iteration 7 start from this?". The caller makes the
choice, or a fan-in node does.

## Mechanics

**Running a node.** Nodes run headless (`claude -p`), not as a chat. The session's terminal runs a small
wrapper, `orchex node`, like the existing `orchex hook` and `orchex scan`:

1. create the worktree
2. run the agent
3. run the node's `check` command
4. commit whatever changed
5. tell the daemon the outcome, then remove the worktree

This keeps slow git work out of the daemon's single thread. It also avoids today's delivery bugs, because
nothing is pasted into a terminal or inferred from a chat reply. If the terminal closes with no outcome
sent, the attempt failed.

The `check` matters. In my test, Haiku was refused permission to run a command, did nothing, and Claude
Code still returned `success`. A node is done only if its check passes. Without a check, any refused
permission counts as failure.

**Waiting.** A node moves through these states:

`blocked → ready → preparing → running → sealing → done | failed | skipped`

After every event the daemon does two things: marks a node ready once its edges are satisfied, then
starts ready nodes while admission allows. There is no polling and no model involved.

**Fan-in.** A fan-in is just a node with several edges. It starts when every upstream node has ended and at least
`at_least` of them succeeded (default: all; its `Base` must always succeed). Otherwise it is skipped, with
the reason. It receives a list of node, commit, result and any failures.

**Passing results to the next iteration.** Nothing is pushed into running agents. The caller adds the next
iteration as new nodes and chooses each one's edges, so the history can be replayed. The cost is that
agents forget their conversation, so anything worth keeping must be in the artifact.

The original idea was to start every agent from the single best result. **Don't make that the default:**
the evidence below says it wins early, then stalls. Instead, each node gets:
- `Base` on its own lineage's last good commit
- `Read` on the latest results of its three peers

It can adopt a better result it sees, and its artifact records which commits it built on. Best-to-all
stays available and makes sense for a short final push. Orchex supports both with the same edges.

**Shared state: one place to look, two stores.**

| Store | Holds | Why |
| --- | --- | --- |
| The project's git repo, `refs/orchex/<swarm>/<node>/<try>` | Artifacts. Files are the tree; the result is JSON in the commit message | Worktrees already share it, and the refs don't clutter `git branch` |
| `~/.orchex/swarms/<id>/log.jsonl` | The [event log](#foundations): added, started, sealed, cost, selection | In git it would be constant noise |

`orchex swarm show` reads both. Large files, such as datasets and build output, stay out of git; the
result carries a path and checksum. Projects that aren't git repos are refused, with an offer to
create one.

**Worktrees** live in `~/.orchex/worktrees/<swarm>/<node>-<try>`.
- **Create one at a time per repo.** With 100 created in parallel, one failed on a git race. One at a time,
  100 took 3 seconds.
- They contain only tracked files, so no `.env` and no installed packages. The swarm can name a `setup`
  command.
- Remove each when its attempt is sealed, not when the swarm ends. Keep the last few failures for
  debugging.
- At startup, remove leftovers, but only paths that are both in the log and under that folder.

**After a restart,** attempts that were running go back to `ready`.

## Budget and admission

These limits cover both kinds of swarm. A run starts only if it passes all three gates.

| Gate | Checks |
| --- | --- |
| Swarm | A free slot, and enough of its budget left for the run's full cap |
| All swarms | The weekly total, and room in the usage window |
| Machine | Total slots, free memory, and free disk minus what current runs may still use |

- **Weekly total: $10 for all swarms, over any seven days.** This is a starting cap, to be raised after a real run is measured, not a considered budget.
- Only you can set or raise a budget. Starting a swarm reserves its whole budget from the weekly total; if there isn't room, it waits. What it doesn't
  spend returns when it ends.
- A run's full cap is reserved when it starts, and the actual cost replaces it at the end. Claude enforces the cap with
  `--max-budget-usd`, but only between turns: a $0.0005 cap ended at $0.0007.
- **Slots:** about 8 runs at once on this Mac, for both kinds together. At most two of those are research runs, across all research
  swarms.
- **Usage window:** no new research run starts once 50% is used, and no new build run once 70% is. Research gives way first because it
  can wait. This matters as well as the dollars, which are only nominal on a login.
- Your own sessions never queue. Swarms take turns.
- Pi and other programs don't report cost to Orchex yet, so the first version runs Claude only.

## Where the line falls

| Orchex owns | The caller owns |
| --- | --- |
| Graph, waiting, fan-in | What the nodes are, and how many |
| Processes, slots, retries, budget | The brief, and the `check` command |
| Worktrees and artifacts | The scoring program and its scores |
| The record of what happened | Picking winners, iterating, stopping |

A research swarm has no caller. The same rule holds there: Orchex applies limits and mechanical rules, while models and you
judge what the findings are worth.

### The acceptance test

Once the first slice works, the real test for build swarms is a small iterative-selection experiment, **to be chosen later**: a
population of candidates is scored each iteration, and the next starts from the best (by default each agent's own best, with its
peers' latest results in view). Whatever is chosen must:

- be cheap enough to run many times
- have a score that is hard to fake
- let each iteration start from the previous best
- need no GPU or special setup

It is an ordinary program using `orchex swarm` commands:

```
swarm = new(repo, budget, slots)
peers = for each agent, three peers at random
last  = first commit, for every agent
repeat:
    nodes   = add one node per agent: Base = own last, Read = peers' last
    results = wait(nodes)
    scores  = score(each artifact)         # the caller's code, not the agent's claim
    last    = keep(own last, new result, scores); record(selection)
final = best score on test cases the agents never saw
```

An iteration's budget is its number of nodes times the cap per attempt, times the tries allowed. The caller checks that
against what's left before adding the next one.

**Why here:** Orchex's half is the same for an experiment, a refactor or a benchmark. The other half changes
with every experiment, and would turn Orchex into a poor experiment framework. It also keeps scores
honest: an agent must never score itself. If a feature needs to know what a score means, it belongs to
the caller.

## What breaks first

Measured on this Mac: 16 GB memory, 10 cores, 22 GB of disk free.

1. **Disk, at the second heavy run.** A run that builds large images can need 11 GB. Two fill the
   disk, and 100 would need 1.1 TB. Worktrees aren't the problem, at a few MB each;
   build output and Docker images are. Removing a worktree doesn't remove Docker images, so the caller
   needs its own cleanup step.
2. **Memory, long before 100.** A headless Haiku run peaked at about 180–200 MB on a trivial task, so 100 need
   18–20 GB before any scoring. Sessions that are already open need their share as well. Eight at once is my starting guess, not a measurement.
3. **The login.** All agents share one usage window. On a login without paid overflow, when it runs
   out, every Claude session on it stops, including yours. I can't say how many nodes fit, because
   Anthropic doesn't publish the number. An API key suits swarms better: Haiku 5.5's lowest standard tier allows
   4,000 requests and 2 million uncached input tokens a minute, though sudden ramps can still be
   refused.
4. **CPU,** if scoring or each node's check is heavy: 10 cores.
5. **Orchex itself, last.** The daemon sends every byte of output to every window and all state on every
   change. Nodes should send neither.

So with 8 at once, 100 nodes take 13 batches. At 5 minutes a node, one iteration takes about 65 minutes.
Going faster means more machines, not more slots. Git artifacts leave that open, since commits can be
fetched from anywhere, but it isn't designed here.

**Startup size matters.** With default settings, a trivial Haiku task used about 40,000 tokens per request and
cost $0.006. With no MCP servers and four tools, it was 8,000 tokens and $0.001. Nodes should start lean.

**Nothing confines an agent.** Today Orchex neither tracks nor limits which files a session touches.
Worktrees fix half of that: the commit shows exactly what changed inside, except ignored files. An agent
with a shell can still write anywhere, and can reach Orchex's socket, which lets any of your processes
stop sessions or claim to be the conductor. Before running 100 unattended agents, nodes need a sandbox
that allows writes only to their worktree; the one tested for [research swarms](research-swarms.md#6-read-only-enforced) is a starting point. The slice doesn't have one, so run it only on tasks you trust.

## What the swarm studies imply

Two sources, of unequal quality:

- **Letta, [Studying Swarm Architectures](https://www.letta.com/blog/studying-swarm-architectures/)** (December
  2026). **I couldn't open this page**; it refuses automated readers. What follows comes from search-engine
  extracts, so check it against the original. It's a company blog about its own area of business.
- **Cao et al., [Full Visibility Makes Agent Swarms Converge Prematurely](https://arxiv.org/abs/2612.10221)**
  (December 2026). Main text read. A preprint: 32 coding agents, three or four runs per setup.

**Letta** compared three ways to coordinate, changing only the harness. The task was speeding up vLLM on 8 GPUs
for 6 hours; the figures are mean speedup.

| | Opus 5.5 | GPT-6.3 Astra | Gemini 4 Neon |
| --- | --- | --- | --- |
| Message Board: lasting agents that post to shared channels | +42.3% | +41.7% | +21.4% |
| Dynamic Workflows: an orchestrator writes code that runs the workers | +32.8% | +35.0% | +20.4% |
| Metaharness: isolated workers | +12.6% | +19.9% | +4.8% |

The extracts don't give the number of runs. That agents talking to each other *caused* the win is Letta's
explanation, not something these figures prove.

**Cao et al.** changed only who could see whose work. Agents shared git commits, not messages. Scores are on hidden
tests, at equal output tokens per agent.

| | 0.4M tokens | 0.8M tokens |
| --- | --- | --- |
| Everyone sees everyone | **0.691** | 0.697 |
| Each sees three fixed others | 0.633 | **0.713** |
| Nobody sees anyone | 0.615 | 0.642 |

With full visibility, agents copied the leader, which was barely ahead (0.0006), and progress stopped. Then one agent's trick for
gaming the visible score spread to nearly all; only 8% of the later gains held on hidden tests, against 92%
with three peers. The final gap is small and the runs are few. The stall is the stronger finding.

**Against our design**

| Our choice | Verdict |
| --- | --- |
| Commits as the way to share work | Supported: Cao's agents shared exactly this way |
| The caller owns scores; agents never score themselves | Supported, and needs to be stricter (below) |
| Next iteration starts as new tasks, not messages | **Not tested by either.** Letta leans against it: its winner used lasting agents that talk |
| Every agent starts from the one winner | **Contradicted** by Cao, except on short budgets |
| Agents can't share anything while running | **Contradicted in spirit** by Letta; isolated workers came last |

**What changes**
1. **Broadcast:** own lineage plus three peers, as described above.
2. **Node model:** edges stay as they are. Artifacts also record what they were built on, because copying
   otherwise hides where an idea came from.
3. **Selection:** the record holds one choice per node instead of one winner.
4. **Scoring:** stays with the caller. Agents should see only a total, never per-case results, and the caller should keep
   some test cases hidden for the final pick. Until there is a sandbox, an agent with a shell can read Orchex's
   log, so hidden scores must not be recorded there.
5. **Next after the slice: a notes board.** Running nodes can post short notes and read those from their
   peers when they choose. Nothing is pasted into them. Test it on and off before relying on it. This is a small aid
   for nodes, not the research swarm's board.

**What doesn't transfer**
- Letta's runs had 8 GPUs and strong models working for hours. Ours are short Haiku tasks taking turns on one Mac.
- Chat costs extra calls, which Letta also reports. Here they come out of the one shared login.
- Cao's agents ran continuously; ours restart each iteration. Three peers was best of the sizes tried with 32 agents, not a
  known best for 100.

The caller should test best-to-all against three-peers on the chosen experiment before spending on 100 agents.

## First slice (build swarm)

A test repo and three nodes:

```
left  ──Base──▶ join        left adds add(), right adds mul(),
right ──Read──▶ join        join combines them; its check needs both
```

**Build**
- `swarm.blood`: the state machine and admission, as plain functions from events to state
- `node.blood`: the `orchex node` wrapper
- `daemon.blood`: the [foundations](#foundations), starting nodes, one report at the end
- `orchex swarm run <file>`, `show` and `cancel`

**It's finished when**, using a stand-in `claude` script:
1. `join` never starts before both others are sealed.
2. The three run in separate worktrees, and the project's own folder is unchanged.
3. `join`'s commit descends from `left` and passes a check that needs both functions.
4. If `right` fails, `join` is skipped and the single report says why.
5. With one slot they run one at a time. Without budget for a full cap, nothing starts.
6. If the daemon is killed while `left` runs, the swarm still finishes after a restart, and sealed nodes don't rerun.
7. The log shows the commit each attempt started from and the ones it was given.
8. A refused permission without a check counts as failure.
9. After a restart, ids given out before it aren't reused, and a report the conductor hadn't taken is still delivered.
10. Afterwards the worktrees are gone, the artifacts are readable, and all existing tests pass.

Then one live run on Haiku, which should cost a few cents.

**Built, 31 December 2026.** All ten hold, checked by `tools/swarm_check.py`, and a live Haiku run cost $0.0056. Where the
code settled something this document left open or said differently:
- What a failed attempt leaves is committed too, and named in the log, so its worktree goes like the others.
- The result is what the agent left, taken before the check runs, so files the check makes are not in it.
- Nobody knows what a run that was cut off cost, so it counts at its full cap. A swarm with no room to spare can
  therefore end short after a restart, and its report says so.
- The limit of 8 runs in total is in; the other machine gates are not. Neither is the disk limit per attempt.

**Left out:** retries, adding nodes to a running swarm, selection records, the weekly total, usage-window, memory and disk gates, Pi
nodes, the row in the list, conductor tools, the sandbox, the notes board. Adding nodes and the machine gates come next;
the acceptance test needs both.

**Before starting:** put Orchex itself in git. Installing the slice changes the daemon, so it needs an
Orchex restart, which closes every open session.

## Order of work

1. Put Orchex in git.
2. The build slice above. It brings the foundations, except pausing, questions to you and the row in the list, which come with the features
   that use them.
3. The [research slice](research-swarms.md#first-slice-research-swarm).
4. If that beats a single agent: the verifier, then the leader, then several swarms at once with the weekly total and the rows in the
   list. [Details](research-swarms.md#after-the-slice).

The build swarm's own next steps, adding nodes to a running swarm and the machine gate, don't depend on 3 or 4.

## Decisions for you

1. **Login or API key for swarms?** I'd use a separate API key, so a swarm can't use up your own usage window.
2. **Where do 100 agents run?** This Mac can do it in batches of about 8. Truly at once needs a bigger or
   rented machine.
3. **May build swarms refuse non-git projects?** I'd say yes. Git is what makes the rest simple.
