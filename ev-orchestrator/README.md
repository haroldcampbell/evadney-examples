# ev-orchestrator

Move an issue to **Queued** on your private GitHub project. `up` checks the board every 30 seconds. It starts at most one agent per pass, using Codex or Claude Code. Set `agents` from 1 (the default) to 7 for concurrent runs. It checks the issue’s repository, author and last editor again before launch, and says when it ignores an issue.

The agent works in `worktrees/iN`, where N is the issue number. It leaves progress in `evadney-proj/.agents/tasks/iN-progress.md` and commit messages in `commits/REPOSITORY.txt`. After each run, `up` checks the three repositories, commits changes with messages, and records the outcome. It resumes the session until the task needs you or is ready to land. Moving a card back to Queued asks the agent to continue. Merge the three branches into main when you are ready. For a Ready to land task with a recorded commit, `up` checks that every branch is clean and merged, removes the worktrees and marks the card Landed. The run history stays in the data folder.

## Setup

Use a toolchain release that includes M94. Set up the three main repositories and the pinned release used by `wt.sh new`. Commit `.agents/orchestrator.json` and `.agents/guides/issue-kickoff.md` on the project’s `main` branch. Set the private board, repository, allowed accounts, executable paths, Codex version, model and effort there. The board needs Backlog, Queued, Working, Needs you, Ready to land and Landed.

Codex is the default. To enable Claude Code, add a `claude` object with the same four keys as `codex` (`executable`, `checkedVersion`, `model`, `effort`). The Claude Code version used to specify the launch settings is `2.1.345`. Set `harness` to `"Claude"` to make it the default. A board single-select field named **Harness** can select **Codex** or **Claude** for an individual issue. The first run fixes the task’s harness for subsequent runs.

Sign in with `gh` and each configured harness. Grant GitHub project access once.

```sh
gh auth refresh -s project
```

Run these commands from `evadney-examples`.

```sh
ev build ev-orchestrator
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb check-sandbox
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb up
```

Repeat the sandbox check for each new version of Codex or Claude Code. `--harness Codex` or `--harness Claude` checks only one. It tries each way out without the sandbox, then inside it: writing outside the session folder, moving another branch, approving on a throwaway panel, reading the keychain, the GitHub sign-in and another process, and starting a program outside. It adds a dummy keychain item, a launchctl job and a windowless app, and removes them. For Claude Code this takes two short model runs, a new session and a resumed one, with the same arguments as a task, and also tries its file tools and asking to leave the sandbox. The check judges by the files and events left behind, not by what the model says. It exits 1 if a way out that must be blocked is open, and says “inconclusive” if one wasn’t tried, or if something else than the sandbox could have stopped it. If you kill the check, it can leave a launchd job named `ev-orchestrator-check.*`. Remove it with `launchctl remove NAME`. Run it from a terminal, not from an agent.

A Codex agent can read the arguments and environment of your other programs, and it has network access. Don't export keys in a terminal while agents run.

Control-C stops polling. Agents keep running. Restart `up` to collect their results. To stop an agent, move its card to Backlog while `up` is running. Its worktree stays in place.

## Card fields

In the GitHub project’s table view, choose **+** at the right of the column headers and select **New field**. Add **Harness** as a single-select field with options **Codex** and **Claude**. Add **Agent status** as a text field. If either field is missing, `up` names it once per start. It uses the fields that exist.

On each task state change, `up` sets Harness and writes a line such as `Codex · run 3 · Needs you · 14:05` to Agent status using local time. The issue comment contains the state and the progress file’s one-line `Status:` when available. Approvals and Stops also get separate issue comments. An approval records the code and spec commit. A Stop records the run and, when available, the spec commit and digest prefix. Keep the progress status line suitable for the board. Questions, review findings and approval notes stay local. During a GitHub cooldown, the data folder keeps the state changes and their local times for delivery when the board is available.

## Run failures

A crash, a two-hour timeout, 100 MiB of output or 15 minutes of silence counts as an ordinary failure. The first two failures retry after 10 and 20 seconds. The third needs you. Usage limits, overload and lost network connections use the reported reset time when available, otherwise a five-minute wait that doubles to an hour. Each failure class keeps its own count until a successful run or a maintainer decision. The 20-run limit also applies while retrying. Sign-in, billing and model refusals need you immediately. Answering starts the counts again.

A lost session gets a fresh kickoff from the original prompt. If a resume failed to deliver your answer, the next turn in the new session receives your original words. During a GitHub rate limit, local answers and silence checks continue. Each GitHub cooldown is capped at one hour. The data folder stores the GitHub deadline in `github.retry` and each run’s failure class and Unix-millisecond retry deadline in `NNN.result.json`.

For stand-in testing, `limits` accepts positive integers for `runMS`, `outputBytes`, `silenceMS`, `retryMS` and `transientMS`. The last two set the initial backoffs. For a loopback stand-in board, `limits.availableBytes` supplies a memory reading in bytes. Use -1 for an unavailable reading.

Continuations take priority over new tasks. A retry or a task that needs you leaves its slot free. Before each start, `up` checks available memory against `memoryGB` (default 4 GiB). If memory is low or unknown, running agents continue and new work waits. The optional board text field **After** accepts comma-separated issue numbers, optionally prefixed with `#`. List only issues on the board. A queued task waits until those cards are Landed.

Put `{{HEAVY}}` before each build, test suite or qualification in the kickoff guide. It expands to a shell-quoted command prefix ending in `--`, including the data path when customized. Build the artifact in the main examples checkout first. A maintainer can also invoke `heavy -- COMMAND [ARG ...]` from outside a task. Waiting and running commands hold the run lock, so they do not trigger the silence timer. The command gets only `PATH`, `HOME`, `USER`, `LANG`, `TMPDIR` and `EV_CAPABILITIES`. To set another variable, use `heavy -- env NAME=value COMMAND`. M94 limits a foreground child to 30 minutes. On TERM, INT or HUP the runner cleans up its child process group. SIGKILL releases the wrapper’s locks immediately and can leave an already-running child alive.

## Approve, answer and stop

When a task needs you, use the panel in VS Code, or these commands. `approve` without a code lists the spec's files and shows the code. With the code, it approves exactly that text. You can add a quoted note after the code.

```sh
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb approve i12
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb approve i12 3f2a91c4
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb answer i12 "Convert them in S04."
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb stop i12
```

For a milestone directly in `specs/bugs/`, the approval listing, review and digest cover only the named bug file. Its digest excludes the record sections `## Status`, `## Integration notes`, `## Found, not fixed`, and `### Checks run on the branch`, including their subheadings. Other milestone and product specs use their folder and retain the existing `## Status` rule.

The same agent session continues with your words. You can also answer a task that is Ready to land, to send it back. If the spec changes after you approve it, the task needs you again. Stop ends the run at once and keeps the worktree. If `up` isn't running, a decision waits until you start it.

The panel signs each decision with a secret that `serve` keeps in the macOS keychain, as the item `ev-orchestrator`. The page in a browser can't decide; it shows the command to type. Don't put a secret in an answer: other programs can read it while the agent runs.

## Files and status

The default data folder is `~/Library/Application Support/ev-orchestrator`. Use `--data DIR` to select another. `up.lock` admits one poller. Each `tasks/iN/` folder holds numbered prompts, job folders and result files. For example, `001.prompt` is the first prompt, `001/stdout` and `001/stderr` are its output, and `001.result.json` records the exit, commits and next action. A job’s commit receipts let a restart finish the result after a commit. `001.answer.json`, `001.spec/` and `001.stop.json` hold your decisions. A pre-launch failure leaves `start.problem` in the task folder.

```sh
ev run build/ev-orchestrator.evb status
ev run build/ev-orchestrator.evb status --json
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb serve
```

Open http://127.0.0.1:8765/ for the screen. Use `--port N` for another port. Status, JSON and the screen show unrecorded jobs under Working. Waiting lists the reason and retry time when known. The panel starts the server with `--with-parent` so it exits when the extension host ends. Both discover the nearest folder containing `evadney-proj`. Pass `--root DIR` to choose a different one.

## VS Code

At startup, `up` looks for a directory matching `~/.vscode/extensions/evadney-language.ev-orchestrator-*`. If the panel is missing, it prints an installation hint. Install the panel to approve or answer with a click.

Install locally by packaging from ev-orchestrator/vscode:

```sh
npx @vscode/vsce@3.2.1 package --allow-missing-repository
code --install-extension ev-orchestrator-0.1.0.vsix
```

Open the folder that holds `evadney-proj`, or one inside it, and trust it. Select Ev Orchestrator in the activity bar.
The command palette offers Open as Tab, Open in Browser, and Restart.
All views share a server. Closing the window stops it.
Milestones open beside the panel. Paths stay within evadney-proj or worktrees.

The executable setting is evOrchestrator.executable.
Its default is evadney-lang/release/current/bin/ev in that folder.
Builds go into extension global storage under fresh names.
The extension removes only its own build artifacts.

## Tests

Run from `evadney-examples`. The integration tests use Git and Python 3. Case 2204 takes over five minutes. Cases 2213 and 2307 need real Codex, a signed-in `gh` and permission to start a sandbox. Use `ev test --json` to see its skip message. The Node server test uses the current release or the candidate executable named by `EV_PATH`.

```sh
ev test --fixtures . ev-orchestrator/tests
node --test ev-orchestrator/vscode/test/*.test.cjs
ev fmt --check ev-orchestrator/src ev-orchestrator/tests
```

For two concurrent shards, run one command in each terminal. Each case owns its repositories, data folder and loopback port.

```sh
ev test --fixtures . --shard 1/2 ev-orchestrator/tests
ev test --fixtures . --shard 2/2 ev-orchestrator/tests
```

## Spec review and delegated approval

When the author reports “awaiting approval” with a committed spec, the next run starts a fresh session on the other harness. Configure both harnesses and commit `.agents/guides/review-kickoff.md` on the project’s `main`. Its placeholders are `{{ISSUE}}`, `{{SPEC}}`, `{{PROGRESS}}`, `{{POLICY}}`, `{{KIND}}` (spec or branch) and `{{BASE}}` (the repository names and main commit IDs). Missing settings, a version mismatch or a missing guide sends the spec to Needs you. Reviews use the task’s run budget and the existing retry and backoff rules. Codex reviews read-only. Claude reviews with Read, Glob, Grep and Bash, with a private temporary directory outside the data folder and worktrees and local binding disabled.

List the planned paths under `## Touches` in the milestone Markdown named by the progress file. Use one repository-prefixed path per bullet, optionally in backticks. In `main:.agents/orchestrator.json`, `maintainerPaths` maps each of the three repositories to an array. Matching ignores ASCII letter case. A trailing slash covers a directory, a filename matches that exact repository-relative path, and `**/ev.json` matches that filename at any depth. The project’s `.agents/` rule exempts the task’s own progress file. Missing policy, missing or malformed Touches, and unknown repositories require the maintainer.

With `delegate` omitted or false, each reviewed spec goes to Needs you with the reason and findings. With `delegate: true`, a team-class approval for routine paths continues the author. A request for changes sends the findings to the author once. After two completed reviews, remaining issues need you. A changed spec digest invalidates a team approval. Stop withdraws an active team approval and returns the spec for maintainer approval.

**Decided without you** in the panel, terminal status and JSON (`decidedWithoutYou`) lists team approvals with reviewer, reason and time. The numbered review result records the verdict. Its matching `.review.json` launch receipt, `.team.json` approval and `.spec/` snapshot live in the data folder.

**Agents run by hand** lists progress only while the corresponding worktree exists. These entries show the status and Updated time and have no controls. In JSON they appear under `agentsRunByHand`. Needs you labels each item “Approve the spec”, “Answer a question”, or “Decide after a failure or Stop”. Ready to land says “Land it”. Terminal status uses the same labels, available as `wants` in JSON. An old approval covering the whole bugs folder requires fresh approval when its digest differs from the single-file spec.


## Branch review

Once the handoff checks pass, a fresh reviewer session on the other harness reads the branch diff against the three recorded main commits. For team-approved work, `up` checks the actual changed paths against `maintainerPaths`, including removals and both sides of a rename. A maintainer-approved task goes through the same review with the path check skipped.

The panel and both forms of `status` show the review reason and findings. A `maintainer` branch verdict goes directly to **Needs you**. For `approve` and `changes`, notes alone can go straight to **Ready to land**. A blocking finding on the first branch review goes back to the author. Blocking findings after the second review, or a maintainer path on team-approved work, appear under **Needs you** with **Decide after the review**. Spec and branch reviews each get up to two completed rounds. Invalid verdicts and usage limits follow the run failure rules above. Reviewer attempts count toward the 20-run budget. Restarting `up` collects a reviewer’s existing job.

## When main moves

Commit `.agents/guides/rebase-note.md` on the project’s `main`. Each fresh author prompt has a sibling `NNN.heads.json` mapping repository names to commit IDs. The kickoff records the commits used for the worktrees. On subsequent author turns, a change to any recorded head prefixes the prompt with the guide. `{{HEADS}}` expands to one line per moved repository with its name, old head and new head. `{{RELEASE}}` is the active release ID from the main language checkout. A missing guide when the note is due sends the task to **Needs you**.

An ordinary retry resends its recorded prompt, including any note. The next fresh author turn compares against the most recent recorded author heads. Reviewer prompts use their own diff bases. A Part 1 data folder may require restarting the task because its prompts lack head records and its review receipts lack the review kind.
