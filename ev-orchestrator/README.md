# ev-orchestrator

Read agent progress files in a terminal, a browser, or VS Code.
The screen is read-only. Working reflects progress files.

Run these from `evadney-examples`:

```sh
ev build ev-orchestrator
ev run build/ev-orchestrator.evb status --root ..
```

`--root` is the folder that holds `evadney-proj` and `worktrees`. Add `--json` for JSON.

To see the same screen as a web page:

```sh
ev run --manifest ev-orchestrator/ev.json build/ev-orchestrator.evb serve --root ..
```

Open http://127.0.0.1:8765/ and stop it with Control-C. Use `--port` for another port.

The page needs permission to use the network. `ev-orchestrator/ev.json` lists that permission, and
`--manifest` is how you agree to it. `status` needs none.

After a change, run `ev build` again. It replaces the old build.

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

The HTTP probes use /usr/bin/python3. The extension tests use Node.
Run both suites from evadney-examples.

```sh
ev test --fixtures . .
node --test ev-orchestrator/vscode/test/*.test.cjs
ev fmt --check ev-orchestrator/src ev-orchestrator/tests
```

The socket probes use free ports.
The page script also runs against a small DOM test double.
Check layout, focus, themes, and iframe loading by hand in a browser and VS Code.
