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

Each project is one folder, an Axiom package with its tests beside its
source:

```text
axiom-examples/
  html-views/
    axiom.json
    src/
    tests/
      html_views_test.ax
      fixtures/
  ax-<name>/
    axiom.json
    src/
    tests/
```

- The folder name is the project's name, such as `html-views`; its package
  name uses `_`, such as `axiom.local/html_views`.
- `tests/` holds the project's `*_test.ax` files, and `tests/fixtures/`
  the extra sources they stage. Tests stage files by their path from this
  repository's root, such as `html-views/tests/fixtures/limits.ax`.
- `axiom.json` names `src` as the source folder, so `tests/` is not part of
  the package.

## Build and run

Use the active release from the toolchain checkout. From this folder:

```sh
AXIOM=../axiom-lang/release/current/bin/axiom
$AXIOM build -o views.axb html-views
$AXIOM run views.axb -- check html-views/examples/templates index
$AXIOM run views.axb -- preview html-views/examples/templates index html-views/examples/posts.json
```

## Test

From this folder, run every project's tests, or one project's:

```sh
$AXIOM test --fixtures "$PWD" .
$AXIOM test --fixtures "$PWD" html-views/tests
```

These tests are not part of the toolchain's release qualification. When a
language or standard-library change lands, run them with the candidate
toolchain as well, so the examples move with the language.
