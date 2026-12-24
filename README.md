# Axiom examples

Larger programs written in [Axiom](../axiom-lang/README.md), kept apart
from the toolchain. Each project is a complete Axiom package that you can
build, run and test with an installed Axiom release.

Small, single-purpose examples of one language feature stay in the
toolchain repository under
[`axiom-lang/lang-examples`](../axiom-lang/lang-examples/).

## Projects

| Project | What it shows | Spec |
| --- | --- | --- |
| [`html-views`](html-views/) | A bounded HTML template renderer with layouts, named slots and partials, strict view data, context-aware escaping, and `check` and `preview` commands. | [P002 · HTML views](../specs/product-completed/p002-html-views/milestone.md) |

The `ax-*` products planned in
[`specs/product-planned`](../specs/product-planned/README.md), such as
P020 · ax-adr and P022 · ax-hub, will be built here unless a product's
spec chooses its own repository.

## Layout

- One folder per project, each with its own `axiom.json`. The folder name
  is the project's name, such as `html-views`; its package name uses `_`,
  such as `axiom.local/html_views`.
- `test/` holds one test file per project, named `<project>_test.ax`, and
  `test/fixtures/` holds the extra sources those tests stage.

## Build and run

Use the active release from the toolchain checkout. From this folder:

```sh
AXIOM=../axiom-lang/release/current/bin/axiom
$AXIOM build -o views.axb html-views
$AXIOM run views.axb -- check html-views/examples/templates index
$AXIOM run views.axb -- preview html-views/examples/templates index html-views/examples/posts.json
```

## Test

```sh
$AXIOM test --fixtures "$PWD" test
```

These tests are not part of the toolchain's release qualification. When a
language or standard-library change lands, run them with the candidate
toolchain as well, so the examples move with the language.
