# ATS Architecture

This project contains the frontend-independent core for reasoning about
Arithmetized Transition Systems. It is intentionally independent of Corset,
go-corset, Linea module metadata, and repository-specific catalogs.

## Goals

- provide an explicit ATS IR for modules, columns, row constraints, and terms
- support a small total Scheme-like authoring language that lowers into ATS IR
- keep analysis over normalized and row-specialized ATS terms independent of any source language
- keep solver-facing backends behind a generic ATS interface
- let downstream projects, such as Linea/Corset verification, provide their own frontends, catalogs, constants, and cached modules

## Layers

The package is organized into three main layers.

### IR

`ats.ir` defines the core data model:

- modules
- columns and optional annotations
- range constraints
- row constraints
- expression terms with constants, variables, operators, `let`, and row shifts

This is the boundary that downstream frontends should target.

### Analysis

`ats.analysis` contains reasoning over ATS modules and expressions:

- uniqueness checks
- correctness checks against named specs
- test generation
- pattern recognition
- cube-guided simplification support

Analysis is centered on normalized and row-specialized IR. Module-level
metadata can provide useful structure, but solver obligations should be derived
from explicit ATS terms.

### Backend

`ats.backend` contains solver-facing lowering and simplification:

- ATS-to-Z3 translation
- column range constraint lowering
- row constraint lowering
- Z3-backed simplification helpers

Z3 is currently the implemented backend. The package design leaves room for
additional solver backends later, but the active pipeline is Z3-centric.

## Surface Languages

`ats.scheme` is a small total Scheme-like layer above ATS IR. It supports:

- top-level constants
- non-recursive inline functions
- modules and columns
- `let`
- `if`
- `shift`
- finite reducers such as `(for + ...)` and `(for & ...)`

These constructs elaborate away before analysis. Lower-level ATS IR therefore
does not need user-defined functions or unbounded iteration.

`ats.catalog_dsl` is a YAML metadata language with Scheme-expression mixins. It
is generic: downstream projects can use it to describe implementations, frame
shape, specs, lookup dependencies, constant tables, functional dependencies,
and case splits.

## Downstream Frontends

ATS does not parse Corset directly. A downstream project should own:

- source-language parsing
- source-language library conventions
- source-language boolean/loobean choices
- calls to external tools such as go-corset
- translation into `ats.ir`
- repository-specific catalogs and constants

For example, a Linea/Corset verification project can depend on this package,
translate go-corset output into ATS modules, store cached `.ats.scm` or
`.ats.json` files, and run catalog-based correctness, uniqueness, and test
generation using `ats.analysis`.

## Current Pipeline

A typical downstream pipeline is:

```text
source constraints
  -> frontend-specific module representation
  -> ATS module IR
  -> optional catalog metadata and case splits
  -> row-specialized solver obligations
  -> Z3 solving or model generation
```

The core ATS project starts at ATS module IR. Everything before that belongs to
frontends or downstream repositories.

## Open Questions

- Which richer semantic atoms should be first-class ATS IR extensions versus analysis outputs?
- How much module-level structure should generic analyses consume directly?
- Should additional solver backends be added behind the same backend API, or should Z3 remain the primary executable semantics?
- How should proof/provenance information be represented for simplification and pattern recognition?
