# Evadney examples

Larger programs written in [Evadney](https://github.com/haroldcampbell/evadney-lang), kept apart
from the toolchain. Each project is a complete Evadney package that you can
build, run and test with an installed Evadney release.

Evadney was called Axiom until `m76-d627bc6`; this repository was `axiom-examples`.

Small, single-purpose examples of one language feature stay in the
toolchain repository under
[`evadney-lang/lang-examples`](https://github.com/haroldcampbell/evadney-lang/tree/main/lang-examples).

## Projects

| Project | What it shows | Spec |
| --- | --- | --- |
| [`html-views`](html-views/) | A bounded HTML template renderer with layouts, named slots and partials, strict view data, context-aware escaping, and `check` and `preview` commands. | P002 · HTML views |
| [`ev-orchestrator`](ev-orchestrator/) | Runs coding agents on GitHub issues, with a live screen in the terminal, a web page and a VS Code panel. | P055 |

The planned `ev-*` products, such as P020 · ev-adr and P022 · ev-hub, will
be built here unless a product's spec chooses its own repository.

## Layout

Each project is one folder, an Evadney package with its tests beside its
source:

```text
evadney-examples/
  html-views/
    ev.json
    src/
    tests/
      html_views_test.ev
      fixtures/
  ev-<name>/
    ev.json
    src/
    tests/
```

- The folder name is the project's name, such as `html-views`; its package
  name uses `_`, such as `ev.local/html_views`.
- `tests/` holds the project's `*_test.ev` files, and `tests/fixtures/`
  the extra sources they stage. Tests stage files by their path from this
  repository's root, such as `html-views/tests/fixtures/limits.ev`.
- `ev.json` names `src` as the source folder, so `tests/` is not part of
  the package.

## Build and run

Use an installed Evadney release. With `evadney-lang` checked out next to this
repository, its active release is `../evadney-lang/release/current/bin/ev`.
From this folder:

```sh
EV=../evadney-lang/release/current/bin/ev
$EV build -o views.evb html-views
$EV run views.evb -- check html-views/examples/templates index
$EV run views.evb -- preview html-views/examples/templates index html-views/examples/posts.json
```

## Test

From this folder, run every project's tests, or one project's:

```sh
$EV test --fixtures "$PWD" .
$EV test --fixtures "$PWD" html-views/tests
```

These tests are not part of the toolchain's release qualification. When a
language or standard-library change lands, run them with the candidate
toolchain as well, so the examples move with the language.
