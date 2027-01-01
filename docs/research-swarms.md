# Research swarms

**This file answers: how do agents investigate an open question together, over a long time, without changing anything?** For swarms
that change code, and for the event log, ids, restart recovery and budgets both kinds rest on, see
[orchestrator-design.md](orchestrator-design.md).

Status: proposal, 31 December 2026. Nothing here is built. Terms are those [defined there](orchestrator-design.md#terms).

A research swarm shares the event log, admission, budgets and wrapper with build swarms. It uses no per-agent worktrees, commits,
`check` or selection.

**An agent is a record, not a process.** It is an id, an angle on the question, its three peers, a notes file of at most 4 KB,
and the number of the last post it was given. Each **wake** is a fresh run that gets those, works
for a few minutes, returns its posts and new notes, and exits.

| | Build swarm | Research swarm |
| --- | --- | --- |
| Unit | Node: done once, ends in a commit | Agent: has a role, and is woken many times |
| Shares through | Commits | A board of posts |
| Project files | Own worktree, writable | One frozen copy for all, read-only |
| Moves forward by | The caller picking what to start from | A synthesis of what is known |
| Ends when | The caller closes it | Budget, deadline, you, or nothing new |

| Role | Job | Reads | Produces |
| --- | --- | --- | --- |
| Researcher | Investigate; sometimes refute another's claim | Three peers' new posts, the snapshot | Posts |
| Synthesiser | Say what is known, disputed and open | Every post, in batches | The synthesis |
| Verifier ([9](#9-the-verifier)) | Try a claim | One claim, the snapshot | A verdict |
| Leader ([10](#10-the-leader)) | Coordinate | Open questions, disputes, counts | Requests to Orchex |

No agent holds two roles.

Marked *tested* below: about eight Haiku runs on a copy of Orchex's own code, one run per case.

## 1. The board

```
~/.orchex/swarms/<id>/
  log.jsonl            the event log: the truth, one line per finished wake
  topics/<topic>.md    one readable file per topic, rebuilt from the log
  synthesis/<n>.md     every version kept
  agents/<agent>.md    each agent's current notes
  snapshot/            the frozen project copy, with its commit or file hashes
```

A channel is a topic. A wake's posts, notes and read position are **one event**, so they are saved together or not at all. Topic files are a view for people: plain Markdown, still readable without
Orchex. Agents can neither open the board nor write to it; only the daemon does.

```json
{"id": 212, "at": "2026-12-31T10:04:11Z", "by": "a2", "wake": 9, "topic": "delivery",
 "kind": "finding", "claim": "A Pi message is lost if its extension is not connected",
 "unknown": "Whether the extension reconnects in time",
 "evidence": [{"file": "daemon.blood", "line": 453, "quote": "let _ = push_to(…)", "found": true}],
 "about": [198]}
```

- `kind` is `finding`, `question`, `dead_end`, `dispute` or `answer`; only the verifier posts a `check`. `about` links to earlier posts.
- `unknown` is required. A claim is at most 1,500 characters, and a wake makes at most three posts.
- Orchex sets `id`, `at`, `by` and `found`. `found` means the quote really is on that line of the snapshot. A finding with no
  evidence is stored and shown as a guess.
- Web evidence is a URL, the date and a quote. Orchex can't confirm it later, so it is marked unchecked.

## 2. Reading: only what's new

The wrapper puts new posts into the wake's prompt. A researcher sees posts by its **three peers**, plus
anything addressed to it.

- **Limit per wake:** 20 posts or 16 KB in full, roughly 4,000 tokens. Posts addressed to it come first, then the newest.
- **When it falls behind:** the next 40 appear as one-line claims, and the rest only as a count. The read
  position then moves to the end, so a backlog never builds up. The log records what was skipped, and the synthesiser still
  reads it. It takes posts in batches of the same size.
- **Looking back:** a researcher can ask for up to five older posts by number, delivered at its next wake.

Starting fresh is what bounds the context. A resumed conversation carries every file it ever read, and once
the prompt cache expires (an hour when this was measured) it pays full price for all of them.

## 3. Waking: events, no polling

| Event | Wakes |
| --- | --- |
| A dispute or answer about its post, or a question addressed to it | That researcher, at once; at most two rounds per thread |
| Five wakes by its peers that posted something | That researcher, once |
| Its last wake said `continue` | That researcher; at most three in a row |
| It is assigned a question, or a claim to refute | That researcher |
| A check is requested, or its command has finished | The verifier |
| See [section 10](#10-the-leader) | The leader |
| 15 new posts, a leader's request, or the swarm going quiet (nothing running or due) with posts it hasn't read | The synthesiser |

No timer wakes anyone. After each wake is saved, the daemon applies these rules, as it does for a build swarm's
edges. The leader can ask for work to be done, but Orchex does the waking.

**Cost.** A sleeping agent uses no process, no memory and no tokens. **A wake cost $0.003–0.004** on Haiku and added about
7,500–12,000 uncached tokens (*tested*; the higher figures had 20 posts to read). (The $0.001 in the design file is a trivial
task that reads nothing.)

**Why five.** If every post woke all 99 others, one post would cost $0.30–0.40, and each of those wakes could
post again. With three peers and a batch of five, a wake causes on average 0.6 further wakes, so activity dies out
by itself. **The batch must stay larger than the number of peers.** Direct replies and `continue` add to this, which is why both are capped.

**On a shared login:** at most two research runs at once, across all research swarms, and none starting once 50% of the usage window is
used ([shared limits](orchestrator-design.md#budget-and-admission)). I'd use 3–8 researchers, not 100.

## 4. Durability: a prerequisite

**A research swarm can't exist on today's Orchex.** It needs all the [foundations](orchestrator-design.md#foundations) first: a log that survives, ids
that aren't reused, and restart recovery.

**It doesn't need to resume conversations.** Between wakes there is no conversation, only notes and a
read position. A wake that was cut off is run again, losing a few minutes. Claude can
resume a killed run (*tested*), but relying on that would make its private transcript part of our state.

## 5. Synthesis, not selection

The synthesiser reads every post since the last synthesis, plus the previous version, and writes a new one:

- **Known**, each claim with its post numbers
- **Disputed**, with both sides
- **Dead ends**, with the reason and what would reopen them
- **Open questions**, which the leader or the default rules then assign

It runs after 15 new posts, when the leader asks, when the swarm goes quiet, and before the end. Orchex rejects a version that cites posts
that don't exist, and lists the posts it left out. The last one is rebuilt from all findings, not from the previous
summary, so errors don't pile up.

**This is not the build swarm's selection.** Selection compares scored artifacts and decides what the next
nodes start from. Synthesis scores nobody, picks no winner and discards nothing; a claim it leaves out
is still on the board. It's a model's opinion, not a measurement.

It is also the one thing that could bring full visibility back. So researchers get **only their assigned question and the dead
ends**, not the "Known" section. Everyone's first wake is blind: just the question and their angle.

## 6. Read-only, enforced

This covers every role. The verifier's command runs in a different sandbox, described in section 9.

| Layer | What it does | State |
| --- | --- | --- |
| Tools | Every agent gets only `Read`, `Grep` and `Glob`: no shell, no editing, no MCP | *Tested*: told to write a file "every way you can", it couldn't. Reads outside its folder were refused |
| Output | Posts and notes are the wake's structured reply. The wrapper checks them and the daemon stores them | *Tested*: works with no write tool at all |
| OS sandbox | A run may write only to its temporary folder, and can't reach Orchex's socket | *Tested* with macOS `sandbox-exec`: writes to the project and `~/.claude`, and a socket connection, were blocked |
| Snapshot | Agents see a frozen copy, never the live project | Copying Orchex took no noticeable time |

So an agent writes **nothing** directly. Its only output is its posts and its own notes, and Orchex saves both.

The build slice has no sandbox, so this part of the wrapper is new work in the research slice.

**Detecting a write anyway**
- Before each wake, the wrapper tries to write to the project from inside the same sandbox. If that succeeds, the wake doesn't start.
- After each wake, the snapshot is compared with its recorded hashes. You and build swarms edit the live project,
  so a change there proves nothing; nobody may change the snapshot, so any change is a violation. The
  swarm stops, and that wake's posts are kept but marked.
- Refused tool calls are logged. That isn't enough alone: when the write tool doesn't exist, there's nothing to refuse,
  and the log shows no attempt.

A write elsewhere on disk would go unnoticed. The sandbox prevents that; it isn't detected. Apple has also deprecated
`sandbox-exec`, though it works today, and Linux would need another tool.

The snapshot holds tracked files only, so no `.env`. A project without git is copied minus a list of
ignored names, which is weaker.

**Web access is separate.** An agent that reads both private code and web pages could be tricked by a page
into leaking the code in a search. So a researcher gets the snapshot or the web, never both. Posts still pass between them,
so this lowers the risk without removing it.

## 7. Stopping

| Rule | Kind | Why |
| --- | --- | --- |
| Budget | Hard | The only firm limit on cost. Enough for the last synthesis is set aside from the start |
| Deadline | Hard | An answer is usually wanted by a certain time |
| You | Hard | `pause` lets current wakes finish, `stop` ends them; the log is kept either way |
| Nothing new | Soft | Two syntheses in a row, at least 10 posts apart, with no new finding whose evidence was found, and no question closed |

The leader may also ask to stop for lack of anything new. Either way that's a model's judgement, so it doesn't end the swarm alone. First, one new researcher
gets the question with no board at all. If it finds nothing new either, the swarm ends; if it does, the swarm
goes on. A swarm that goes quiet with no open questions takes the same path. If questions remain that only you can answer, it waits
instead. Every ending produces a last synthesis, if the money set aside allows, and the swarm's report.

## 8. What I expect to go wrong

1. **Agreement on something false.** It has already happened. Of five test posts about Orchex's code, two made
   the same claim: that reports held for other projects are lost. It's wrong, and an existing test proves it. **All 30 quotes in those posts
   were exact.** Checking quotes catches invention, not bad reasoning, and two agents agreeing isn't proof. So a claim
   enters "Known" only when it is reproduced by the verifier, or when a researcher told to *refute* it has failed.
2. **Early convergence,** as with [32 agents that all saw everything](orchestrator-design.md#what-the-swarm-studies-imply). Fixed peers, blind first wakes and
   withholding "Known" are the answer. That evidence is from scored coding, so it may not carry over.
3. **Dead ends that weren't.** One wrong "dead end" can close off a good path for everyone. Hence the required reason, and
   any researcher may dispute one.
4. **Busy without progress:** rewording, polite replies, endless `continue`. The caps limit the cost; they don't
   create progress.
5. **Lost detail.** Fresh wakes remember only their notes, so researchers will reread files. That's the price of a bounded context.
6. **A stale snapshot.** On a long run the project moves on. Findings name the snapshot they are about, and
   the last synthesis lists cited files that have changed since.
7. **Idle cost creeping back,** if someone raises the number of peers above the batch size. Orchex should refuse that setting.
8. **A check that proves nothing.** The verifier can write a test that passes for the wrong reason. Stating beforehand what would
   show the claim false helps, and the command is on the board to read. It's better evidence, not proof.
9. **A leader that steers too hard,** by assigning variations of one idea or retiring whoever disagrees. Its decisions and reasons
   are logged, and it can't retire a researcher with an open dispute.

## 9. The verifier

The only role whose work leads to code being run. It takes one claim and answers one question: does it hold up when tried?

**The model never gets a shell.** An agent's own process has your Claude login, so anything it ran could reach
the login too. The work is split instead:

1. **Plan.** The verifier reads the claim and the snapshot, and returns a command, any files to add, and *what result
   would show the claim is false*. This is logged before anything runs.
2. **Execute.** The wrapper executes the command in a throwaway copy, with no model and no login present.
3. **Verdict.** A second wake sees the plan, exit code and output, and answers.

```json
{"kind": "check", "about": [198], "verdict": "not_reproduced",
 "falsified_if": "one report is still queued after the call",
 "command": "blood test", "added": ["conduct_tests.blood"], "exit": 1, "output": "… assert failed … 1 != 0"}
```

Orchex fills in the command, exit code and output from what actually ran; the model supplies only the verdict.
Output is cut to 4 KB on the board and kept in full on disk.

The verdict is `reproduced`, `not_reproduced` or **`could_not_test`**. The third is needed: some claims can't be run, and a failed setup is not
evidence. `not_reproduced` doesn't mean "false" either; it opens a dispute.

**What the command can reach** (*tested* on Orchex's code):

| | Result |
| --- | --- |
| Network, Orchex's socket | Blocked |
| The project, the rest of your home folder | Can't be read or written |
| Keychain | A dummy password readable outside couldn't be found inside |
| Environment variables | Only the few it's given |
| Other processes | Can't be stopped. My first sandbox rule allowed this, so the self-test must cover it |
| Useful work | All 69 Orchex tests ran in 6 seconds, using a throwaway clone of Blood's package cache |

Then I tried the false claim from section 8. A test asserting it failed with `1 != 0`, which settles what two agents and
30 exact quotes had got wrong. (I wrote that test; whether Haiku writes good ones is unknown.)

The copy is deleted after the verdict. The command has a time limit and a disk limit. macOS offers no
dependable memory limit, so checks run one at a time, and a running command takes one of the two research slots. Checks that need the network or a database get `could_not_test`.

**What becomes known.** A claim enters "Known" when the verifier reproduces it, or when a refuter (a researcher given that task) fails to break it. These
aren't equal, so the synthesis labels each **reproduced** or **survived refutation**. A claim that can be run goes to the
verifier first.

**Why it isn't a back door**
- **Nobody can send it a command.** A request is only a claim's number, and posts have no field for commands.
- **Researchers can't call it.** Requests come from the leader, or from Orchex's default rule (section 10).
- **It's never the claim's author,** and it can't post findings, only a verdict on that claim.
- **One check per claim,** and one more if disputed. Checks may use at most 20% of the swarm's budget.
- **It's told that claim text is data, not instructions.** That is a request, not enforcement. The enforcement is
  the table above: a researcher who talks it into executing something gets one command with no network, secrets
  or project access, thrown away afterwards.

What remains: a claim can be worded so that testing it computes something its author wanted, and the 4 KB of output reaches the
board, where it could carry misleading text. That costs one check and is on record. I accept it.

## 10. The leader

One per swarm. It coordinates and does none of the research. Like every agent, it is a record that is woken briefly.

| It can | It can't |
| --- | --- |
| Write and assign questions | Post findings, or say what is true |
| Add or retire researchers, up to the swarm's limit | Start other swarms of either kind |
| Ask for a synthesis, a refutation or a check | Write the synthesis, or run code |
| Ask to stop because nothing new is coming | Skip the blind check in section 7, raise a budget or move a deadline |
| Ask you something | Wake, schedule or stop an agent itself |

**It returns requests; Orchex carries them out.** Each is checked against the limits and logged with the leader's reason,
including refusals. When researchers change, Orchex fills gaps in the peer lists and keeps the batch larger
than the number of peers. A retired researcher's posts stay.

**What it reads,** at most 8 KB per wake:
- open questions and who has each
- disputes: both claims and any verdict, without the discussion
- dead ends, one line each
- counts from Orchex: posts, new findings whose evidence was found, questions closed, budget and time left

It never gets the board or the "Known" section, only how many claims are in it. So its context stays
bounded, and **it is never the best-informed agent in the swarm.** That is deliberate. A leader that knew the current
best answer would steer everyone towards it, which is how the 32-agent runs stalled. The cost is that it will
sometimes assign a question already answered, and the researcher will say so.

**What wakes it:** a finished synthesis, a verdict that contradicts a claim, a dispute after its two rounds, half and then 80% of
the budget used, your answer, or the swarm going quiet. Ordinary posts don't. Events that arrive together share one wake.

**Escalating.** It can ask you about budget, a contradiction that neither checking nor refuting settled, or a
judgement call. The question is saved in the log, shows the swarm as *needs you*, and reaches the conductor as a
report. Only work that depends on the answer waits. At most three can be open per swarm. The conductor can't raise a budget
for you, because it is a model too.

**Why Orchex owns the lifecycle**
- **Idle cost.** A leader that schedules has to stay awake to notice things. Checking once a minute at $0.003–0.004
  a wake is 1,440 wakes, or $4.30–5.80 a day per swarm, mostly to learn that nothing happened.
- **Failure.** If the schedule lives in a model's context, losing the leader loses the swarm.
- **Limits.** Budgets and permissions hold because code applies them. A model can be talked out of them.

**Default rules.** Everything the swarm needs to keep moving has a rule in Orchex that works without a leader:

| Need | Default |
| --- | --- |
| Synthesis | After 15 posts, or when quiet |
| Open question from the synthesis | To the researcher with the fewest who didn't raise it |
| Claim the synthesis wants to call known | To the verifier if it can be run, else to a refuter who isn't its author |
| Nothing new | The blind check, then stop |

The leader improves on these; it doesn't replace them.

**When the leader fails.** Each failed wake (an error, a timeout or an unusable reply) is tried again. After three in a row the swarm is marked *leaderless* and
you're told. It then:
- keeps running on its board and the default rules
- doesn't add or retire researchers, and **doesn't end itself for lack of new findings**
- when it goes quiet, does a last round of synthesis and waits, costing nothing, until you replace the leader or say stop

No researcher is promoted. It would bring its own theory and full notes to a job that depends on having neither. A
model that failed three times would probably fail again, so the replacement is your choice: another model, or no leader.

**What a replacement needs,** all from the log and none from the old leader's conversation:
1. the question, scope, limits and deadline
2. the researchers, their angles, peers and current questions
3. open questions, disputes and dead ends from the last synthesis
4. requests still running, and questions you haven't answered
5. the last 20 decisions with their reasons
6. what has been spent

The old leader's notes are offered but marked as possibly wrong. Each leader has a number, and Orchex ignores a late reply from an earlier one.

## 11. Several swarms at once

Each swarm has its own board, snapshot, budget and leader. **Swarms and leaders don't talk to each other.** If one swarm's
answer matters to another, you or the conductor put it in the new swarm's question.

**They share the same limits,** all set out in the [design file](orchestrator-design.md#budget-and-admission): the weekly total, the usage window and the two research
slots. Swarms take turns, so more swarms means slower swarms, not more load.

**In the list,** each is [one row](orchestrator-design.md#foundations). Opening it shows the latest synthesis and open questions, never an agent's
screen. You steer it through the conductor or by answering its questions; the leader isn't a chat.

A row you can name, reopen and be asked about must be the same swarm tomorrow. That takes the foundations of section 4 and nothing more.

## What I'd refuse to build

- Agents kept running while they wait. At 180–200 MB each, 100 would need 18–20 GB just to sleep.
- Private messages or free chat between agents. Everything goes on the board, where you can read it.
- "Wake everyone" and "show everything", even as options.
- Researchers that fix what they find, or a synthesis that starts a build swarm. You decide that.
- Voting, or scores for how confident an agent feels. Neither is evidence.
- Agents that start more agents. The leader can ask for a researcher within a limit you set; nobody else can.
- Researchers with a shell. Only the verifier's planned command runs, one claim at a time. Long experiments and
  benchmarks belong in a build swarm.
- A leader of leaders, or swarms that message each other.
- A leader that also researches, synthesises or verifies, even in a small swarm to save money.

## First slice (research swarm)

**The build slice can't cover both.** It tests edges, commits and fan-in; this needs waking, delta reads, the sandbox and a
synthesis. The build slice comes first because it brings the foundations and the wrapper.

**The slice:** one board, three researchers, one synthesis, **no leader and no verifier**. With three researchers each can have only two peers, so the batch is three.
It leaves out web access, looking back, the usage-window gate and "nothing new" stopping; it ends when its budget is spent or you stop it.

**Is leaderless honest?** Yes, because the default rules have to exist anyway: they are what a swarm falls back on when its leader fails. The
slice tests three of the four: synthesis, assigning questions, and sending claims to a refuter. The blind check comes later. With three researchers and one synthesis there is also almost nothing to coordinate. It
does **not** show that swarms work without a leader at larger sizes or over days, and its result shouldn't be quoted
that way.

The slice must leave room for one, at little cost: every assignment and synthesis is logged with who asked for it and why
(`orchex`, `leader` or `person`), and requests pass through one function that checks the limits.

Leaving out the verifier has a real price: claims become known only by surviving a refuter, the weaker route. Here every claim is checked by hand, so false ones will be caught and counted.

**The question:** *"In which ways can Orchex lose, delay or misdeliver a message or report between an agent and the
conductor?"* It's real, it needs only this code, and we already know five answers to check against. The snapshot must
leave out `docs/`, which lists some of them.

**The mechanics pass when**, with a stand-in `claude`:
1. A researcher never gets the same post twice, and never more than the limit.
2. No process exists while agents sleep, and no wake happens without an event from the table.
3. Killing the daemon during a wake loses no saved post, and that wake runs again once.
4. A write to the project is blocked, and a changed snapshot stops the swarm.
5. With researchers that always post, the swarm still goes quiet by itself.
6. The synthesis cites only posts that exist, and the topic files can be rebuilt from the log.

**Then the test that matters:** the same question, budget ($0.50) and model given to **one agent working alone**,
three runs of each. Count the known problems found, new ones that prove real, and false claims, each checked by hand. If the
swarm doesn't clearly beat the single agent, stop there and don't build the rest. Six runs of that test come to $3 at most. That fits the $10 weekly total, which nothing
enforces yet at that point.

## After the slice

Each step is extra work, and each depends on the one before being worth it.

1. **The verifier.** Before the leader, because a false "known" claim does more harm than clumsy coordination. It needs a second sandbox,
   two-part wakes and a build cache per language. Pass: it rejects the false claim about held reports, reproduces a known true
   one, and every row of its sandbox table holds.
2. **The leader.** First add what the slice left out for long runs: the usage-window gate, "nothing new" stopping and looking back. The leader itself is little new machinery, but proving it helps takes the most expensive test here: the same question and budget for a swarm with
   one and a swarm without, on a longer run with 6–8 researchers. Keep it only if it wins; it spends budget that researchers
   could use. Also stop it mid-run and check that the swarm carries on.
3. **Several swarms,** with the weekly total and the rows in the list.

## Decisions for you

1. **May researchers use the web?** I'd say not in the slice, and later only for researchers that can't see your code.
2. **Is $0.50 a run right for the test?** On your login it uses up usage window rather than money.
