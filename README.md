# ATS

Generic Arithmetized Transition System tooling extracted from the Linea/Corset
experiments.

This project contains the frontend-independent core:

- `ats.ir`: explicit module, column, constraint, and expression IR
- `ats.scheme`: small total Scheme-like authoring layer for ATS expressions and modules
- `ats.partition`: case-splitting formulas over equality atoms
- `ats.analysis`: bounded model checking, induction, pattern recognition, and simplification helpers
- `ats.backend`: Z3 lowering and Z3-based simplification

It intentionally does not depend on Corset, go-corset, or Linea-specific
catalog data. Frontend-specific translators and repository-specific catalogs
should live in downstream projects.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the intended layering. Generic
research notes live under [docs/](docs/).

## Examples

Runnable examples live under [examples/](examples/). To run the basic
end-to-end example:

```bash
uv run python examples/basic.py
```

## Development

```bash
uv sync --group dev
uv run pytest
```
