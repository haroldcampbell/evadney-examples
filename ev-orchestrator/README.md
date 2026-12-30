# ev-orchestrator

Move an issue to **Queued** on your private GitHub project. `up` checks the board every 30 seconds. It starts one Codex agent at a time. It checks the issue’s repository, author and last editor again before launch, and says when it ignores an issue.

The agent works in `worktrees/iN`, where N is the issue number. It leaves progress in `evadney-proj/.agents/tasks/iN-progress.md` and commit messages in `commits/REPOSITORY.txt`. After each run, `up` checks the three repositories, commits changes with messages, and records the outcome. It resumes the session until the task needs you or is ready to land. Moving a card back to Queued asks the agent to continue. Landing is manual.

## Setup

Use a toolchain release that includes M91. Set up the three main repositories and the pinned release used by `wt.sh new`. Commit `.agents/orchestrator.json` and `.agents/guides/issue-kickoff.md` on the project’s `main` branch. Set the private board, repository, allowed accounts, executable paths, Codex version, model and effort there. The board needs Backlog, Queued, Working, Needs you, Ready to land and Landed.

Sign in with `gh` and Codex. Grant GitHub project access once.

```sh
gh auth refresh -s project
```

Run these commands from `evadney-examples`.

```sh
ev build ev-orchestrator
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb check-sandbox
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb up
```

Repeat the sandbox check for each Codex version. It tries each way out without the sandbox, then inside it: writing outside the session folder, moving another branch, approving on a throwaway panel, reading the keychain, the GitHub sign-in and another process, and starting a program outside. It adds a dummy keychain item, a launchctl job and a windowless app, and removes them. It exits 1 if a way out that must be blocked is open. Run it from a terminal, not from an agent.

An agent can read the arguments and environment of your other programs, and it has network access. Don't export keys in a terminal while agents run.

Control-C stops polling. Agents keep running. Restart `up` to collect their results. To stop an agent, move its card to Backlog while `up` is running. Its worktree stays in place.

## Approve, answer and stop

When a task needs you, use the panel in VS Code, or these commands. `approve` without a code lists the spec's files and shows the code. With the code, it approves exactly that text. You can add a quoted note after the code.

```sh
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb approve i12
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb approve i12 3f2a91c4
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb answer i12 "Convert them in S04."
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb stop i12
```

The same agent session continues with your words. You can also answer a task that is Ready to land, to send it back. If the spec changes after you approve it, the task needs you again. Stop ends the run at once and keeps the worktree. If `up` isn't running, a decision waits until you start it.

The panel signs each decision with a secret that `serve` keeps in the macOS keychain, as the item `ev-orchestrator`. The page in a browser can't decide; it shows the command to type. Don't put a secret in an answer: other programs can read it while the agent runs.

## Files and status

The default data folder is `~/Library/Application Support/ev-orchestrator`. Use `--data DIR` to select another. `up.lock` admits one poller. Each `tasks/iN/` folder holds numbered prompts, job folders and result files. For example, `001.prompt` is the first prompt, `001/stdout` and `001/stderr` are its output, and `001.result.json` records the exit, commits and next action. A job’s commit receipts let a restart finish the result after a commit. `001.answer.json`, `001.spec/` and `001.stop.json` hold your decisions. A pre-launch failure leaves `start.problem` in the task folder.

```sh
ev run build/ev-orchestrator.evb status
ev run build/ev-orchestrator.evb status --json
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb serve
```

Open http://127.0.0.1:8765/ for the screen. Use `--port N` for another port. Status and the screen include unrecorded jobs as Working. Both discover the nearest folder containing `evadney-proj`. Pass `--root DIR` to choose a different one.

## VS Code

Install locally by packaging from ev-orchestrator/vscode:

```sh
npx @vscode/vsce package --allow-missing-repository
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
