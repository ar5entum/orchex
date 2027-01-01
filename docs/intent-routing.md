# Intent routing

**This file answers: when a task arrives, which agents should work on it, in what order, and who decides?** For running many
agents unattended, see [orchestrator-design.md](orchestrator-design.md) and [research-swarms.md](research-swarms.md).

Status: 1 January 2027. A proposal; nothing here is built.

## Decision

**Intent picks the pipeline. Role picks the agent.** The conductor sorts a task into one of nine intents. Each intent has a fixed
sequence of roles, and a table of four rows says which `harness:model:effort` fills each role. Every pick is logged with its
reason. Nothing learns, and nothing switches model in mid-session.

Until the person fills in the table, every role runs their usual agent, as today.

### What the evidence allows

From a survey of model routers, coding agents and recent papers. For the three papers linked here, only the abstracts were
read.

| Finding | What it means here |
| --- | --- |
| Codex reviewing Claude's work cut the pass rate from 91.4% to 82.8% on 116 tasks. Claude reviewing Codex raised it from 71.6% to 89.7%. Claude reviewing Claude changed nothing ([paper](https://arxiv.org/abs/2607.21656)) | A reviewer reports and never edits. It is at least as strong as the writer. "Another vendor" is a thing to measure, not a safety feature |
| Identical runs differed more than agent pairings did. Ranking them takes tens to over a hundred runs each ([paper](https://arxiv.org/abs/2609.33812)) | Our log can show an obvious failure. It can't crown a best model |
| Routing saves cost. Accuracy gains are small, or vanish against a fixed rule | Use a fixed rule. Judge it by cost at equal outcomes |
| Asked whether code was correct, agents were right 53% of the time ([paper](https://arxiv.org/abs/2611.02207)) | A command decides whether work passed, never an opinion |
| Changing model in mid-session throws away the prompt cache | Choose once, when a session starts |

In that review test the reviewer couldn't run tests and the tasks were contest problems, so the numbers won't carry over exactly.
The warning does.

**Fresh context** is this design's rule for review: a new session that gets the task and the diff, but not the author's
conversation. The reason is plain logic, since an author's transcript also carries the author's mistakes. The findings don't
test it, so it gets measured too.

## 1. The intents

| Intent | The task is done when | Not to be confused with |
| --- | --- | --- |
| `explore` | A question about this code is answered, with files and lines | `research`: the answer is outside the project |
| `plan` | There is a plan someone else could carry out | `explore`: nothing has to be decided |
| `implement` | Behaviour changed as asked | `refactor`: behaviour must not change |
| `refactor` | Structure, version or platform changed and behaviour did not | `implement` |
| `test` | Tests exist that fail when the code is wrong | `implement`: tests that come with a feature belong to it |
| `review` | Each claim or change is confirmed, refuted or left open, with evidence | `test`: nothing is added to the project |
| `research` | A question is answered from sources that are cited | `explore` |
| `release` | A package or release is ready for the person to publish | `implement` |
| `docs` | A reader can do something they couldn't before | `plan`, whose reader is an agent |

A bug with an unknown cause is `explore`, then `implement`. A request with two intents becomes two tasks. If the conductor can't
tell, it asks one question or starts with `explore`, which changes nothing.

**Why the set is closed.** A table can only have rows for names known in advance. Outcomes can only be compared if enough tasks share
a name; with free-form labels every task is a category of one. And a closed set can be wrong visibly.

There is therefore one way out: `none`. It runs the usual agent, as today, and is logged. If more than one task in ten is `none`
over 50 tasks, the set is wrong and gets edited by hand. Forcing tasks into the nearest box would hide that.

## 2. The roles

| Role | Does | Tools | Agent, as a starting guess | Active time | May not |
| --- | --- | --- | --- | --- | --- |
| **Scout** | Finds and quotes | Read, search | Small model, medium effort | 10 min | Edit, run commands, recommend a design |
| **Planner** | Decides, and writes steps, files, risks and the check | Read, search | Strongest, high effort | 20 min | Edit, or start building |
| **Builder** | Changes files in its own worktree | Read, edit, run | Mid-tier, medium effort, if the gate below holds; else strongest | 60 min | Commit, merge, push, or change the check to make it pass |
| **Verifier** | Runs the code and says what happened | Read, run | The project's test command first; an agent only where there is none | 15 min | Fix what it finds |
| **Critic** | Looks for what is wrong, in fresh context | Read, search, the diff | Same as the builder's or stronger | 15 min | Edit, or see the builder's conversation |
| **Researcher** | Answers from cited sources | Web | Mid-tier, medium effort | 30 min | See private code |

The times and tiers are guesses to be corrected from the log.

**The gate for a cheaper builder.** The work is already decided, can be checked by a command, stays within named files, and is big
enough to be worth handing over. If any of the four fails, use the strongest model. Without a test command it always fails.

**Why the researcher can't see code.** An agent with both the web and private code can be tricked by a page into leaking the code
in a search. [research-swarms.md](research-swarms.md) has the same rule.

**A tool policy is enforced by the program, not by the brief.** "Please don't edit" is not a policy. These options appear in
the installed versions' own help; none has been tried under Orchex as a role:

| Harness | Read-only by | Watch for |
| --- | --- | --- |
| Claude Code | `--tools Read,Grep,Glob` | MCP servers bring tools of their own |
| Codex | `--sandbox read-only` | Whether it can reach the web needs checking |
| Pi | `--tools read,grep,find,ls` | It keeps MCP tools, and may shut out Orchex's own report tool |
| OpenCode | Permissions in its config | Orchex already passes the model in the same environment variable |

If a harness can't enforce a role's policy, it can't fill that role. Even then this is not a sandbox: a builder or verifier with a
shell can write anywhere.

**Budgets are in active minutes,** because that is what Orchex can measure for every harness. Claude's `--max-budget-usd` works only
with `--print`, so an interactive session can't be capped in dollars. At the limit the conductor is told and the session goes on:
stopping someone's agent is the person's call. Unattended swarms keep their hard caps.

## 3. The pipelines

`→` is serial, `×n` may fan out, and `[ ]` is skipped unless its condition holds.

| Intent | Pipeline |
| --- | --- |
| `explore` | scout ×1–3 |
| `plan` | [scout ×1–3] → planner → [critic] |
| `implement` | [planner] → builder → verifier → [critic] |
| `refactor` | planner → verifier (before) → builder → verifier (after) → critic |
| `test` | builder → verifier, which must also see the new tests fail on broken code |
| `review` | verifier and critic, side by side |
| `research` | researcher ×1–3, one sub-question each → one of them writes it up → critic checks claims against sources |
| `release` | planner (a checklist) → builder → verifier → **stop** |
| `docs` | [scout] → builder → verifier (runs every command shown) |

- **Planner** is skipped when the brief already names the change and the check.
- **Critic** runs when the change is over about 200 lines, when it touches money, logins, deletion or migrations, or when there is no
  test command.
- **Scout** runs when the planner would otherwise have to guess where things are.

**What may fan out:** scouts, researchers, and a verifier beside a critic. They change nothing, so they can't collide.

**What must be serial:** planning, because two plans need a third to choose. Building, because parallel builders make conflicts;
if a plan splits into independent parts, those are separate tasks. And verifying before critique, because there is no point in
criticising code that doesn't run.

**After a critique** the builder gets the findings once and answers each: fixed, or not and why. Then the verifier runs again. If the
check passed before and fails now, the earlier commit is the result. That is the protection against the drop from 91.4% to
82.8%. There is no second round.

**Handoffs are artifacts, passed on word for word:** a plan, a commit, a list of findings. If the conductor retells a plan, the
builder carries out the conductor's version.

**Every pipeline ends before the merge.** Merging stays the person's command. For `release`, so do tagging, signing, pushing and
publishing.

## 4. Who picks the agent

First match wins:

1. **The person asked for it.** "Use Codex" beats everything except a tool policy: it picks who does the work, not what they may do.
2. **The table.** Up to four rows, one per role, each an ordered list:

       route.scout   = claude:haiku:medium, default
       route.planner = claude:opus:high, ask
       route.builder = claude:sonnet:medium, claude:opus:high
       route.critic  = claude:opus:high, skip

   `default` is the usual agent, `ask` stops for the person, and `skip` leaves the stage out. For the builder, a failed gate
   starts at the second entry. These rows are a suggestion, not something measured.
3. **The conductor's judgement,** only for a role without a row, and only among agents in the person's pool.
4. **The usual agent,** if the conductor has no reason to prefer another.

The daemon applies the table, not the conductor. The conductor says which intent and role it wants, and Orchex works out the agent
and writes the log. A model can't then forget the table or misreport what it did.

**The pick and its reason are always recorded and always shown,** in one line: "Builder is claude:sonnet:medium: table, and the gate
holds." A reason must name something about the task. "Best for coding" is not a reason.

This reverses a deliberate rule. The conductor is now told to leave the agent out unless the person names one. Until a table
exists, that rule stays.

## 5. Failure, escalation, fallback

**Escalation** means the work wasn't good enough, so a stronger agent tries. **Fallback** means an agent couldn't run, so an equal one does.
They are logged apart, because only the first says anything about quality.

| Stage | It failed when | Then |
| --- | --- | --- |
| Scout | No file and line, or "not found" without saying where it looked | One retry with a better question, then the planner's model |
| Planner | No check, or steps that still contain a decision | Ask the person |
| Builder | The check fails after one repair in the same session, it says it is blocked, or it changed the check | Escalate |
| Verifier | It couldn't run the check, which is not the same as the check failing | Ask the person. Never read it as a pass |
| Critic | Findings without a place in the code or a way to fail | Drop those findings. Don't rerun |
| Researcher | Claims without a source that was opened | One retry, then report them as unsourced |

Slow isn't failure, nor is a long answer, nor the conductor's unease.

**Rules for escalating**

- Once per stage, one entry down the row. After that, ask the person.
- Always a **new session** with the brief, the diff and the failing output. Never a model switch inside the old one.
- Always explicit: the conductor says what failed and what comes next, and it is logged before the new session starts.
- Never past the end of the row, and never from a login to a key that bills per token, without asking.

**When a harness is missing or a usage window is used up**

1. The next entry in the row that can enforce the role's tool policy.
2. For a critic: skip the stage and say so. A weaker critic is worse than none, and the check still stands.
3. For a scout, builder or researcher: the usual agent.
4. For a planner, or if nothing is left: wait and ask, saying when the window resets if that is known.

Money is its own boundary. One program may bill per token while another uses a subscription. A fallback that starts spending money is a
question, never a default.

A missing program is noticed today. A used-up window is not, so in v1 that fallback begins when the person or the conductor sees the
message.

## 6. The log

`~/.orchex/routes.jsonl`: one JSON object per line, only ever added to, written only by the daemon. Each line has `v` (1), `at` (Unix seconds),
`ev`, and `task`, an id such as `t41` that is never reused.

| `ev` | Fields |
| --- | --- |
| `task` | `project`, `title`, `intent`, `pipeline` (role names in order), `skipped` (role and why), `table` (hash of the route lines in force) |
| `stage` | `stage` (number within the task), `role`, `try`, `session`, `agent` (`harness:model:effort`, as started), `version`, `by`, `reason`, `gate`, `input` (commits or reports it was given), `tree` |
| `ended` | `stage`, `result`, `why`, `check`, `commit`, `active_s`, `waiting_s`, `wall_s`, `cost_usd`, `cost_from`, `findings` |
| `escalated` `fell_back` | `stage`, `from`, `to`, `why`, `asked` (whether the person agreed) |
| `outcome` | `outcome`, `commit`, `follow_ups` |

- `by`: `person`, `table`, `conductor` or `default`.
- `gate`: for builders, which of the four conditions held: `{"decided":true,"checkable":true,"contained":true,"bulky":false}`.
- `result`: `ok`, `failed`, `blocked`, `stopped` or `crashed`. `check`: `passed`, `failed`, `not_run` or `none`.
- `active_s` counts only while the session is working, not while it waits for the person, sits idle or is being set up.
- `cost_from`: `reported`, `estimated` or `unknown`. With `unknown`, `cost_usd` is null, **never 0**.
- `findings`: for critics, how many were `fixed`, `rejected` and `open`.
- `outcome`: `merged`, `discarded`, `answered` (nothing to merge) or `abandoned` (no activity for 14 days). `follow_ups` counts
  the corrections the person sent before that.

```json
{"v":1,"at":1798790000,"ev":"task","task":"t41","project":"/code/billing","title":"Retry webhooks","intent":"implement","pipeline":["builder","verifier"],"skipped":[["planner","brief names the change and the check"],["critic","40 lines, has a check"]],"table":"9c1f"}
{"v":1,"at":1798790001,"ev":"stage","task":"t41","stage":1,"role":"builder","try":1,"session":88,"agent":"claude:sonnet:medium","version":"2.1.358","by":"table","reason":"first entry, gate holds","gate":{"decided":true,"checkable":true,"contained":true,"bulky":true},"input":["4be1c0"],"tree":"billing/retry-webhooks"}
{"v":1,"at":1798790600,"ev":"ended","task":"t41","stage":1,"result":"ok","check":"not_run","commit":"a77d02","active_s":412,"waiting_s":30,"wall_s":599,"cost_usd":null,"cost_from":"unknown"}
{"v":1,"at":1798791000,"ev":"ended","task":"t41","stage":2,"result":"ok","check":"passed","active_s":21,"waiting_s":0,"wall_s":21,"cost_usd":0,"cost_from":"reported"}
{"v":1,"at":1798794000,"ev":"outcome","task":"t41","outcome":"merged","commit":"c09e5b","follow_ups":0}
```

Stage 2's own `stage` line is left out above. It was the test command, so its agent would be `command`, and its cost really is 0.

**The outcome comes from the merge log and the check, never from an agent's account of itself.** Briefs and answers are not stored here,
only titles, and the file stays on this computer.

`orchex routes` prints tasks, first-try passes, follow-ups, active time and known cost by role and agent, always with the number of
tasks. Below 20 tasks it shows counts and no percentages.

## 7. What first run asks

Pressing Enter at every question leaves Orchex exactly as it is today.

| Question | Enter means |
| --- | --- |
| Which agent should run the main chat? | Pi, the only one that can for now |
| Which agents may it use? Only installed ones are listed | The usual one alone. No `route` lines are written |
| Use different models for different work? Shows the four rows | No |
| How long may an agent work before you're told? | The times in section 2 |
| How is this project tested? Asked once per project, as the command `merge` does today | Asked again at the first merge |

It doesn't ask about roles, pipelines, intents or effort. Nobody can answer those before using it. Nor does it pick a second vendor
because one happens to be installed: finding a program isn't permission to spend on it.

## 8. v1, and what would justify more

**v1 is three things:** the table in section 4, the log in section 6, and the questions in section 7. The conductor names an intent and follows
the pipeline by starting sessions one at a time, as it can now. The verifier is the project's test command.

**What has to be fixed first.** Today's Orchex gets in the way in five places:

| Today | So |
| --- | --- |
| A report keeps only its last 5,500 bytes, and the conductor retells it | A long plan loses its beginning. Plans and findings need a file that is passed on whole |
| A new session always starts from the project's current commit | A critic can read another session's branch with git, but a separate verifier has no working copy of it. Sessions must be able to start from a named commit |
| `start_agent` takes an agent, not a role | It needs `intent`, `role`, `task` and `reason` |
| Every agent session opens in a project | A researcher kept away from private code has nowhere to run. Until it has, `research` is `none` in projects with private code |
| Interactive sessions report no cost | `unknown` at first. Claude's own session files may allow an estimate |

The second isn't needed while the verifier is just the test command, which runs in the builder's own worktree.

**v1 works if,** after 30 real tasks, every session has a log line with a reason, `none` is under one in ten, and the person has not
turned it off. It does not have to show that routing helps. Thirty tasks can't.

**Evidence that would justify going further**

| Next step | Only if the log shows |
| --- | --- |
| Pipelines run by Orchex, not by the conductor | The conductor skipped or reordered stages in over 10% of 50 tasks |
| A fifth row, or rows per intent | One intent with 20 or more tasks clearly failing in a role that works elsewhere |
| A critic from another vendor | A trial with vendors assigned by coin toss: more findings confirmed by a check, and no more checks broken afterwards |
| Automatic fallback when a window runs out | It happened more than twice a month |
| Claims that one agent is better | About 200 tasks a side to tell 80% from 90%, or 80 a side to tell 60% from 80% |
| A learned router | Thousands of tasks, **and** a fixed table that measurably loses. I don't expect either here |

The numbers of tasks a side are my calculation, at the usual 5% error and 80% power. One person won't reach 200 similar tasks
soon, which is the point: tune for cost and for visible failures, and leave rankings to people with a benchmark.

## What I'd refuse to build

- **A learned router or classifier.** We can't gather the runs to train one, or even to tell whether it works.
- **Switching model in mid-session.** It costs the cache and blurs which model did what, which ruins the log.
- **Several models voting on, or racing at, the same task.** It multiplies usage for a small gain. The person can still ask for it once.
- **A critic that edits, or one chosen for being another vendor.** The best evidence we have shows it doing harm.
- **Silent escalation or fallback.** It hides both the cost and the failure we most need to see.
- **A score for each model, or picks from public benchmarks.** It would look like knowledge and be noise.
- **A gateway or proxy.** It routes requests, not sessions, and pulls towards handling login tokens. Orchex starts the real program and never touches its token.
- **A tenth intent added on the fly.** Edit the set by hand, with the log open.

## Decisions for you

1. **May the conductor pick agents at all?** I'd say yes, but only through a table you have accepted.
2. **Which agents go in the pool?** Claude Code, Pi, Codex and OpenCode have each done a real task through Orchex. Gemini CLI and Antigravity
   haven't been run. I'd start with Claude alone at different sizes, so that the first 30 tasks vary one thing.
3. **May a critic's findings go straight to the builder?** I'd say yes, once, with the earlier commit kept.
