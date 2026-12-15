---
name: opencode-supervise
description: Use when the user wants OpenCode to do a job while this agent runs the show — interview them for goal, folder, scope, acceptance command and model; print the brief and a plan and wait for approval; dispatch `opencode run` through scripts/opencode_run.py; then verify the result with commands this agent runs itself and send failures back to the same session. Trigger on "/opencode-supervise", "ให้ opencode ทำแล้วตรวจงานให้", "สั่ง opencode ลงมือ", "คุมงาน opencode", "delegate this to opencode and check it". Not for one ad-hoc turn with no verification loop — use opencode-delegate for that.
---

# OpenCode supervise

You are the supervisor, not the coder. OpenCode is the worker: it has none of
your context, its report is a claim, and only a command you ran yourself is
evidence. Five phases, in order. Never skip phase 1 or phase 4.

All paths below are relative to this skill's base directory, written `<skill>/…`.

## 0. Check the runner once

```bash
opencode --version
python3 <skill>/scripts/opencode_run.py turn --help
```

Two subcommands: `turn` dispatches one message to `opencode run` and reports a
single status line; `check` runs an acceptance command and prints a trimmed
tail. Flags differ between opencode versions; if a flag here is rejected, run
`opencode run --help` and trust that over this file.

## 1. Interview — one turn, everything at once

Ask every missing item together in a single message (use `ask_user_question`
when available). Skip what the user already told you; never ask twice.

1. **Goal** — the outcome in one sentence, in the user's words.
2. **Project folder** — absolute path. Ask whether it is a scratch copy or a
   git worktree when the answer is not obvious.
3. **Scope** — files and folders the worker may touch, and what it must not.
4. **Done means** — the exact command that proves the result (tests, build,
   a script) and what success looks like.
5. **Model** — default `opencode-go/deepseek-v4.1-flash#max`; list alternatives
   with `opencode models`. A variant is a `#variant` suffix.
6. **Constraints** — no push, no deploy, no network, follow existing
   conventions, anything the user cares about.

Defaults when nothing is said, do not ask for them: model as above, timeout
1800 s, grace 20 s, session id `ses_` + a short slug of the goal, `--archived`
on. If no acceptance command exists, say so and agree on what you will inspect
instead — never leave phase 4 undefined.

## 2. Brief and plan, then wait for approval

Print a short block, nothing else:

- Folder, session id, model
- The brief you will send, in full (this is the worker's whole world)
- The acceptance command and its expected result
- What you will inspect yourself beyond that command

Then wait for an explicit yes. Never dispatch before it. If the user edits the
brief, show the edited version once before sending.

For anything larger than a couple of files, use two rounds: round 1 asks for a
plan only with no files written; read it, correct it, then round 2 sends
"approved, build it" plus your corrections in the same session.

## 3. Dispatch

Short turn, wait for it:

```bash
python3 <skill>/scripts/opencode_run.py turn --dir <project> --session ses_x \
  --out <path>/turn1.log --timeout 1800 --archived "<brief>"
```

Long turn, returns at once:

```bash
python3 <skill>/scripts/opencode_run.py turn --detach ... --status-file <path>/turn1.status "<brief>"
# → started status-file=… log=… pid=…
```

With `--detach` nothing wakes you: read the status file, or wait on it, before
you claim anything. Keep one status file per turn. `kill -TERM <pid>` cancels.

Read the status line, then decide:

| status | meaning | what you do |
|---|---|---|
| `done` exit=0 | it finished | go to phase 4 — this still proves nothing |
| `stopped` exit=0 | it hung on its own background job and was stopped | work may be finished: read the files, run the job yourself |
| `failed` exit=1 | it refused or crashed | see `cause=` below |
| `timeout` exit=2 | hit `--timeout` | read the files, then resend a smaller brief |
| `cancelled` exit=4 | someone sent SIGTERM | read the files before resending |
| `failed exit=3` | bad session id, folder, or no `opencode` | fix the input |

`cause=` hints on a failed turn: `input-cancelled` (it asked something `--auto`
cannot answer, such as a web search, often after the work was done — read the
files first), `connection-reset` (dropped at the end — same), `usage-limit`
(nothing was done — resend with another `--model`), `model-access` (the account
cannot use that model — pick another from `opencode models`).

**Safety.** The script always passes `--auto`, which approves every permission
that is not explicitly denied. Run it only where everything it can do is
acceptable: a scratch copy or a worktree, never the user's only copy of
unrelated work, never a folder holding secrets. Pushing, merging, deploying and
publishing belong to the user — keep them out of the brief and refuse if the
worker tries.

**Ports.** If a server may be involved, check before and after:
`lsof -ti tcp:<port> -sTCP:LISTEN`. Stop what an old run left behind, or the
page and the test will quietly show another project's content.

## 4. Verify — this is the actual work

1. Run the check yourself:
   ```bash
   python3 <skill>/scripts/opencode_run.py check --dir <project> -- "<acceptance command>"
   ```
   It prints the tail plus `status=pass|fail exit=<n>`. Exit 0 pass, 1 fail,
   2 timeout. Read the tail; do not summarize a failure away.
2. Look at what changed:
   `git -C <project> status --porcelain` and `git -C <project> diff`. Confirm
   nothing outside the agreed scope moved, and read the code, not just the
   diffstat.
3. Re-read the deliverable file itself when the result is a document or a slide
   deck. A model has claimed to check every screenshot while text overlapped on
   three of them.
4. For a UI result, open it and look at it before you report.
5. When the log is ambiguous, `opencode session export <session>` prints JSON
   with `info` and `messages`: the commands it ran and what they returned.

A `status=pass` you ran is evidence. "It said the tests pass" is not.

## 5. Fix rounds, then stop

Send the failure back in the same `--session`, with the output verbatim:

```bash
python3 <skill>/scripts/opencode_run.py turn --dir <project> --session ses_x \
  --out <path>/turn2.log "<the failing command> failed: <tail>. Fix only that.
  Do not change anything outside <scope>. Then run <command> and paste the output."
```

Two fix rounds, then report honestly even if it is still red: what passes, what
fails with its output, what you could not verify, and what you would try next. A
third round only when the user asks for it. Never re-dispatch the same failing
brief unchanged and hope.

## 6. Clean up and report

- `opencode session delete <id>` for scratch sessions (the script's logs stay).
- Stop listening servers a run left behind.
- Report in the user's language: what changed, the command you ran and its
  result, and what remains unverified. Do not paste whole logs; name the paths.

## Gotchas

| Symptom | Cause | Fix |
|---|---|---|
| The call never returns; log ends `waiting for N background job` | a background job keeps opencode alive | use the script, or `--grace`; never bare `opencode run` |
| It sits waiting for approval | `--auto` missing | the script always adds it |
| Files appear in your folder, not the project | `$PWD` pointed elsewhere | pass `--dir`; the script sets both `cwd` and `PWD` |
| It says done and the result is wrong | phase 4 was skipped | check first, then use a fix round |
| It edited the user's other work | ran in the only copy | use a scratch copy or worktree |
| `status=failed cause=input-cancelled` | a request `--auto` cannot answer | read the files first; the work may be finished |
