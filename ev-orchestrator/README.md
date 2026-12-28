# ev-orchestrator

The first version reports the agent progress files that need the maintainer's
attention. It is read-only and implements only `status`.

From the `evadney-examples` directory, build it with the pinned Evadney
toolchain and run it against a workspace containing `evadney-proj/`:

```sh
EV=../evadney-lang/release/current/bin/ev
$EV build -o orchestrator.evb ev-orchestrator
$EV run orchestrator.evb -- status --root ..
$EV run orchestrator.evb -- status --root .. --json
```

`ev build` refuses to replace a file, so delete `orchestrator.evb` before
rebuilding. If `--root` is omitted, the current directory is used. Run the conformance
tests from the repository root with:

```sh
$EV test --fixtures "$PWD" ev-orchestrator/tests
```
