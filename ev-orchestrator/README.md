# ev-orchestrator

Read agent progress files in a terminal, a browser, or VS Code.
The screen is read-only. Working reflects progress files.

Run these commands from evadney-examples. Use release bug022-41a8853 or later.
ROOT is the folder containing evadney-proj and worktrees.

```sh
EV="$PWD/../evadney-lang/release/current/bin/ev"
WORK=$(mktemp -d /private/tmp/ev-orchestrator.XXXXXX)
"$EV" build -o "$WORK/orchestrator.evb" ev-orchestrator
"$EV" run "$WORK/orchestrator.evb" -- status --root ..
"$EV" run "$WORK/orchestrator.evb" -- status --root .. --json
EV_CAPABILITIES=network "$EV" run "$WORK/orchestrator.evb" -- serve --root .. --port 8765
```

Open http://127.0.0.1:8765/. Stop with Control-C.
The default root is the current folder. The default port is 8765.
Use a fresh output path for each build.

## VS Code

Install locally by packaging from ev-orchestrator/vscode:

```sh
npx @vscode/vsce package --allow-missing-repository --out /private/tmp/ev-orchestrator-0.1.0.vsix
code --install-extension /private/tmp/ev-orchestrator-0.1.0.vsix
```

Or link the extension from evadney-examples, then reload VS Code:

```sh
ln -s "$PWD/ev-orchestrator/vscode" "$HOME/.vscode/extensions/evadney-language.ev-orchestrator-0.1.0"
```

Open a trusted workspace within ROOT. Select Ev Orchestrator in the activity bar.
The command palette offers Open as Tab, Open in Browser, and Restart.
All views share a server. Closing the window stops it.
Milestones open beside the panel. Paths stay within evadney-proj or worktrees.

The executable setting is evOrchestrator.executable.
Its default is ROOT/evadney-lang/release/current/bin/ev.
Builds go into extension global storage under fresh names.
The extension removes only its own build artifacts.

## Tests

The HTTP probes use /usr/bin/python3. The extension tests use Node.
Run both suites from evadney-examples.

```sh
EV="$PWD/../evadney-lang/release/current/bin/ev"
"$EV" test --fixtures "$PWD" .
node --test ev-orchestrator/vscode/test/*.test.cjs
"$EV" fmt --check ev-orchestrator/src ev-orchestrator/tests
```

The socket probes use free ports.
The page script also runs against a small DOM test double.
Check layout, focus, themes, and iframe loading by hand in a browser and VS Code.
