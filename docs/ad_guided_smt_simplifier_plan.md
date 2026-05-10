# Implementation Plan: AD-Guided SMT Simplifier and Case Manager

## 1. Goal

Implement a simplification and case-management engine for logical formulas over arithmetic and finite-domain predicates.

The near-term target is **case splitting and principled simplification** for ATS-style validation workloads. The engine should first provide a clean partition language, DNF/cube expansion, abstract-domain pruning, and guarded simplification. More ambitious solver orchestration, lemma persistence, and proof machinery can grow from that core once the workflow is useful.

The engine should:

- aggressively split formulas using user-provided and heuristic predicates;
- propagate case assumptions through an abstract domain, initially intervals plus equality/copy facts;
- simplify formulas under concrete case guards using abstract-domain facts as justified consequences;
- enumerate feasible cases efficiently for solving and test generation;
- optionally manage learned blockers within one run;
- send residual formulas to SMT solvers such as Z3 or CVC5 via SMT-LIB when concrete SAT/UNSAT/model answers are needed;
- optionally use Z3 as a supplemental simplifier;
- expose a usable Python API.

The system is **not intended to replace SMT solvers**. It should sit in front of them as a controllable, proof-aware, abstract-domain-guided preprocessing and case-analysis layer.

---

## 2. High-Level Architecture

```text
Python API / CLI
    |
    v
Core Engine
    |
    +-- Parser / SMT-LIB frontend
    +-- Canonical AST / hash-consing
    +-- Partition / split predicate manager
    +-- Abstract-domain manager
    +-- Formula simplifier
    +-- Case enumerator
    +-- Lemma database
    +-- Proof/provenance recorder
    +-- SMT-LIB backend
    |
    +-- Optional Z3 simplifier bridge
    |
    v
External solvers
    - Z3
    - CVC5
    - other SMT-LIB solvers
```

The core engine owns formula normalization, simplification, case splitting, abstract-domain pruning, and provenance. SMT solvers are used as residual oracles. OCaml is a good candidate for this core, but the first deliverable should optimize for getting the partition and simplification semantics right rather than committing every advanced component upfront.

---

## 3. Core Concepts

### 3.1 Formula Under Concrete Guard

The central simplification judgment is:

```text
G, A |- phi ~ phi'
```

where:

- `G` is the concrete guard formula for the current case;
- `A` is an abstract-domain element;
- `phi` is the original formula;
- `phi'` is the simplified formula;
- soundness condition:

```text
forall sigma. sigma |= G => (sigma |= phi iff sigma |= phi')
```

The abstract-domain element `A` is an implementation aid derived from `G` and from supported conjunctive facts. It may justify rewrites only when those rewrites are also valid under the concrete guard/provenance. Validation and audit obligations should always be stated over concrete formulas, not over `A` alone.

### 3.2 Partition Formula

Case splitting should be represented as logic formulas over equality atoms:

```text
partition_formula :=
  true | false
  | var = const
  | not partition_formula
  | and(partition_formula*)
  | or(partition_formula*)
```

The simplifier should normalize positive partition formulas to DNF when useful:

```text
DNF  = cube_1 or cube_2 or ...
cube = (var_1 = const_1) and ... and (var_n = const_n)
```

This is the main split representation for the first implementation. Positive cubes are intentionally solver- and simplifier-friendly because they expose constants directly. Negated or non-cube predicates are allowed as guards, but they should not be treated as substitution-producing cube atoms.

### 3.3 Case

Represent a case as:

```ocaml
type case = {
  id              : Case_id.t;
  guard           : Formula.t;
  cube            : EqAtom.t list;
  ad_state        : Abstract_domain.element;
  residual        : Formula.t;
  provenance      : Provenance.t list;
  status          : case_status;
}
```

`guard` is the full concrete condition for the case. `cube` is the positive equality-cube projection of that guard, when available, and is used for fast substitution, indexing, and subsumption.

Possible statuses:

```ocaml
type case_status =
  | Pending
  | AD_unsat
  | Simplified_true
  | Simplified_false
  | SMT_sat
  | SMT_unsat
  | SMT_unknown
```

### 3.4 Literal Classes

Supported literal classes should include:

```text
Finite/equality:
  x = c
  x != c
  x = y
  x = y + c

Intervals:
  x <= c
  x >= c

Difference logic:
  x - y <= c
  x - y < c
  x - y = c

UTVPI / Octagon:
  x + y <= c
  x - y <= c
  -x + y <= c
  -x - y <= c

Residual:
  arbitrary linear arithmetic
  nonlinear arithmetic
  uninterpreted functions
  arrays
  bitvectors
```

The first implementation should fully support finite-domain partitioning, equality/copy propagation, and intervals. Difference logic and UTVPI/octagonal constraints are valuable next steps, but they are not required for the first usable version. Everything else remains residual.
Quantifiers are intentionally out of scope and should be rejected by the parser/frontend rather than accepted as residual formulas.

---

## 4. Language and Binding Strategy

### 4.1 Core Implementation

Use OCaml, or an equivalently typed core, for:

- canonical formula representation;
- recursive rewriting;
- pattern matching over terms;
- persistent maps/sets;
- proof/provenance data;
- abstract-domain interface;
- case search and lemma management.

### 4.2 Python Binding

Expose the core engine to Python through an SMT-LIB-centered protocol first:

1. command-line protocol using SMT-LIB for formulas and JSON/YAML for hints/config/results;
2. a thin Python package that shells out to the CLI and manages temporary artifacts;
3. only later, if needed, `ctypes`/`cffi` or another native binding for performance.

Recommended staged approach:

```text
Phase 1: CLI protocol using files/stdin/stdout
Phase 2: ergonomic Python wrapper around the CLI protocol
Phase 3: optional native binding if SMT-LIB process boundaries become too expensive
```

### 4.3 SMT-LIB Interoperability

SMT-LIB should be the primary interchange format and simplifier boundary for:

- importing formulas;
- exporting simplified formulas;
- passing residual cases to external solvers;
- saving benchmark artifacts;
- comparing solver behavior.

The ATS-to-SMT-LIB translation should be tested against the existing direct Z3/cvc5 backends so SMT-LIB does not introduce semantic surprises. Internally, avoid repeated SMT-LIB string round-trips. Parse once into a canonical core AST, transform internally, then emit SMT-LIB at boundaries.

---

## 5. Repository Layout

Suggested repository structure:

```text
ad-smt-simplifier/
  dune-project
  README.md
  docs/
    architecture.md
    soundness.md
    smtlib-subset.md
    python-api.md
  lib/
    ast/
      sort.ml
      symbol.ml
      term.ml
      formula.ml
      hashcons.ml
    smtlib/
      lexer.mll
      parser.mly
      printer.ml
      env.ml
    literals/
      literal.ml
      normalize.ml
      classify.ml
      extract.ml
    domains/
      abstract_domain.ml
      interval_domain.ml
      octagon_domain.ml
      apron_domain.ml
      elina_domain.ml
      explanations.ml
    simplify/
      context.ml
      rewrite.ml
      fixed_point.ml
      substitutions.ml
      z3_simplifier.ml
    splitting/
      predicate.ml
      hints.ml
      ranking.ml
      cube.ml
      enumerator.ml
      decision_diagram.ml
    lemmas/
      lemma.ml
      database.ml
      generalize.ml
    proof/
      provenance.ml
      certificate.ml
      checker.ml
    solver/
      smtlib_backend.ml
      z3_backend.ml
      cvc5_backend.ml
      result.ml
    api/
      engine.ml
      config.ml
      json_protocol.ml
  bin/
    ad_simplify.ml
    ad_enumerate.ml
    ad_solve.ml
  python/
    ad_smt_simplifier/
      __init__.py
      engine.py
      smtlib.py
      cases.py
  test/
    unit/
    regression/
    smtlib/
    property/
  examples/
    opcode_cases/
    utvpi/
    test_generation/
```

---

## 6. OCaml Module Plan

### 6.1 AST

Implement a canonical typed AST.

Required features:

- unique symbol IDs;
- sort information;
- hash-consed terms and formulas;
- structural sharing;
- stable serialization IDs;
- source spans when imported from SMT-LIB.

Example types:

```ocaml
type sort =
  | Bool
  | Int
  | Real
  | BitVec of int
  | Uninterpreted of string

module Term : sig
  type t
  val var : Symbol.t -> sort -> t
  val int : Z.t -> t
  val add : t list -> t
  val sub : t -> t -> t
  val mul : t -> t -> t
end

module Formula : sig
  type t
  val true_  : t
  val false_ : t
  val and_   : t list -> t
  val or_    : t list -> t
  val not_   : t -> t
  val eq     : Term.t -> Term.t -> t
  val le     : Term.t -> Term.t -> t
end
```

Normalize associative/commutative operators where safe:

```text
and/or: flatten, sort children, remove duplicates
linear arithmetic: normalize to coefficient maps where possible
comparisons: normalize to lhs <= c or lhs = c
```

### 6.2 Literal Normalization and Classification

Convert atoms into normalized literals.

Example:

```ocaml
type linear_term = {
  coeffs : Q.t Symbol.Map.t;
  const  : Q.t;
}

type literal_kind =
  | Eq_const of Symbol.t * Q.t
  | Neq_const of Symbol.t * Q.t
  | Eq_var_offset of Symbol.t * Symbol.t * Q.t
  | Interval_le of Symbol.t * Q.t
  | Interval_ge of Symbol.t * Q.t
  | DL_le of Symbol.t * Symbol.t * Q.t
  | Oct_le of int * Symbol.t * int * Symbol.t * Q.t
  | General_linear of linear_term * comparison * Q.t
  | Unsupported of Formula.t
```

Classification should answer:

```ocaml
type support =
  | Supported_by_interval
  | Supported_by_dl
  | Supported_by_octagon
  | Supported_by_polyhedra
  | Unsupported
```

### 6.3 Abstract Domain Interface

Define a generic interface, but optimize first for equality/copy and interval facts. Octagon/UTVPI should plug into the same interface later.

```ocaml
module type ABSTRACT_DOMAIN = sig
  type t
  type atom
  type explanation

  val top       : unit -> t
  val bottom    : unit -> t
  val is_bottom : t -> bool

  val assume    : t -> atom -> (t, explanation) result
  val assume_all: t -> atom list -> (t, explanation) result

  val entails   : t -> atom -> bool
  val refutes   : t -> atom -> bool

  val meet      : t -> t -> t
  val join      : t -> t -> t
  val project   : t -> Symbol.Set.t -> t

  val extract_equalities : t -> Equality.t list
  val extract_bounds     : t -> Bound.t list
  val explain_entails    : t -> atom -> explanation option
  val explain_bottom     : t -> explanation option
end
```

Initial implementations:

1. `Interval_domain`
2. `Equality_domain` or lightweight copy/constant propagation
3. `Reduced_product(Equality, Interval)` if useful
4. `Octagon_domain` later
5. APRON/ELINA-backed domain wrappers later

### 6.4 Octagon / UTVPI Domain

Start with one of two approaches:

#### Option A: Use APRON/ELINA first

Pros:

- faster to get correct functionality;
- less implementation risk;
- can compare domains.

Cons:

- explanations may be harder;
- FFI complexity;
- less control over closure internals.

#### Option B: Native OCaml octagon/DBM core

Pros:

- full control;
- easier explanation generation;
- better integration with cube pruning.

Cons:

- more implementation work;
- risk of numerical corner cases.

Recommended staged plan:

```text
Phase 1: interval + equality/copy domain
Phase 2: add UTVPI/octagon once partition-driven simplification is useful
Phase 3: decide between APRON/ELINA and native DBM/octagon based on explanation needs
```

### 6.5 Formula Simplifier

Main API:

```ocaml
type simplify_result = {
  formula      : Formula.t;
  ad_state     : Domain.t;
  substitutions: Substitution.t;
  provenance   : Provenance.t list;
  changed      : bool;
}

val simplify_under :
  Config.t -> Domain.t -> Formula.t -> simplify_result
```

Core rules:

```text
If AD entails atom A:       A ==> true
If AD refutes atom A:       A ==> false
If AD entails x = c:        substitute x := c where profitable
If AD entails x = y + c:    rewrite/canonicalize where profitable
If conjunction exposes L:   assume L into AD and simplify remaining conjuncts
If branch condition known:  reduce ite/or/and branches
```

Fixed-point loop:

```ocaml
let rec fixed_point config domain formula =
  let r = simplify_once config domain formula in
  if not r.changed || budget_exceeded config then r
  else fixed_point config r.ad_state r.formula
```

Budget controls:

```text
max iterations
max formula growth
max extracted literals
max substitutions
max AD closure time
```

### 6.6 Literal Pulling

Implement a recursive extractor that finds candidate literals from the formula.

Sources:

```text
user hints
atoms in formula
atoms near disjunctions
atoms appearing in guards / ite conditions
atoms appearing in failed SMT cores
atoms frequently recurring across cases
```

Candidate ranking:

```text
+ user priority
+ finite domain / small domain size
+ syntactic frequency
+ appears near Boolean branching
+ known high pruning rate
+ tight bound
+ shared variables with many constraints
- nonlinear residual dependence
- expensive classification
```

API:

```ocaml
type candidate = {
  literal      : Literal.t;
  source       : candidate_source;
  score        : float;
  support      : support;
  explanation  : string option;
}

val extract_candidates : Config.t -> Formula.t -> candidate list
val rank_candidates    : Stats.t -> candidate list -> candidate list
val select_budgeted    : Config.t -> candidate list -> candidate list
```

### 6.7 Case Enumeration

Implement lazy enumeration over partition formulas and split hints.

Initial simple implementation:

```text
DFS/BFS over partition predicates
AD pruning at every partial cube
learned blockers checked before expansion
SMT residual check before reporting concrete SAT/model results
```

Later optimization:

```text
BDD/MDD-like shared case structure
incremental cache by normalized cube key
partial-cube generalization
```

API:

```ocaml
type enumeration_mode =
  | First_sat
  | All_sat
  | Test_generation of int option
  | Prove_unsat
  | Simplify_only

val enumerate :
  Config.t -> Formula.t -> Split_hint.t list -> case Seq.t
```

Partial-cube pruning:

```text
if AD bottom: prune subtree
if AD entails split predicate: force true edge
if AD refutes split predicate: force false edge
if learned blocker subsumes cube: prune subtree
```

### 6.8 Blocker / Lemma Database

For the first implementation, focus on blockers learned within one run. More general lemmas can come later.

Represent learned facts:

```ocaml
type lemma_conclusion =
  | Contradiction
  | Implies_literal of Literal.t
  | Formula_equiv of Formula.t * Formula.t
  | Residual_unsat of Formula.t

type lemma = {
  id          : Lemma_id.t;
  guard       : Formula.t;
  cube        : EqAtom.Set.t option;
  conclusion  : lemma_conclusion;
  proof       : Provenance.t list;
  source      : lemma_source;
  hit_count   : int;
  created_at  : int;
}
```

Sources:

```text
AD bottom explanation
AD entailment explanation
SMT unsat core over named assumptions
trusted syntactic rewrite
user-provided lemma
```

When learning from SMT unsat cores, cube/split assumptions must be asserted as named assumptions distinct from permanent formula assertions. Generalizing a blocker is sound only if the generalized concrete guard is validated or reconstructed from the core assumptions.

Operations:

```ocaml
val add              : db -> lemma -> db
val query_applicable : db -> cube -> lemma list
val subsumes         : lemma -> cube -> bool
val generalize       : Config.t -> lemma -> lemma
val serialize        : db -> Yojson.Safe.t
val deserialize      : Yojson.Safe.t -> db
```

### 6.9 Proof and Provenance

Every nontrivial rewrite should produce provenance.

```ocaml
type provenance =
  | Syntactic_rewrite of rewrite_rule * Formula.t * Formula.t
  | AD_entails of Domain.explanation * Literal.t
  | AD_refutes of Domain.explanation * Literal.t
  | AD_bottom of Domain.explanation
  | SMT_unsat_core of Smt_core.t
  | User_hint of string
```

The first proof target is not a fully formal proof certificate. It is a replayable, checkable audit trail.

Minimum checker:

```text
For every rewrite phi ~ phi' under guard G:
  emit SMT-LIB obligation:
    G => (phi <=> phi')

For every blocker G:
  emit SMT-LIB obligation:
    G => false
```

Optional later:

```text
LFSC/Alethe/DRAT-like solver certificates where available
native octagon certificates for AD entailments
```

### 6.10 SMT Backend

Represent solver calls as explicit jobs.

```ocaml
type smt_job = {
  logic       : string option;
  declarations: Declaration.t list;
  assertions  : Formula.t list;
  check_sat    : bool;
  get_model    : bool;
  get_core     : bool;
  timeout_ms   : int option;
}
```

Backends:

```text
SMT-LIB file/stdin backend as the primary path
Z3 command-line backend via SMT-LIB
CVC5 command-line backend via SMT-LIB
optional native solver bindings later, as performance accelerators only
```

Direct solver APIs must not define a different semantics from emitted SMT-LIB. If a native API path is added later, it should be covered by differential tests against the SMT-LIB path.

For residual solving:

```text
assert cube literals
assert useful AD consequences
assert simplified residual
check-sat
```

For proof checking:

```text
assert guard
assert xor(original, simplified)
check-sat must be unsat
```

### 6.11 Optional Z3 Simplifier Bridge

Treat Z3 simplification as advisory, not foundational.

Pipeline option:

```text
custom AD simplifier
  -> optional Z3 simplify / propagate-values / ctx-solver-simplify through SMT-LIB or native Z3 API
  -> import simplified result into the canonical core AST
  -> validate equivalence under guard if proof mode enabled
```

Configuration:

```text
z3_simplifier.enabled = true/false
z3_simplifier.tactics = ["simplify", "propagate-values", "ctx-solver-simplify"]
z3_simplifier.validate = true
```

Do not depend on Z3-specific simplification semantics for soundness unless validated.
Using the native Z3 API for this supplemental simplifier is acceptable because it is an internal optimization path, not the interchange contract. The resulting formula must still be imported into the canonical core representation, and proof/audit mode should validate equivalence under the concrete guard.

---

## 7. Python API

Target Python usage:

```python
from ad_smt_simplifier import Engine, SplitHint

engine = Engine(
    domain="interval",
    solver="cvc5",
    use_z3_simplifier=True,
    proof_mode="audit"
)

problem = engine.load_smtlib("input.smt2")

hints = [
    SplitHint.enum("INST", ["ADD", "SUB", "SHL", "MUL"]),
    SplitHint.range_cases("arg2", values=list(range(33)), rest=True),
]

result = engine.simplify(problem, hints=hints)
print(result.smtlib())

for case in engine.enumerate_cases(problem, hints=hints, mode="test_generation"):
    print(case.status, case.cube)
    if case.model:
        print(case.model)
```

Python objects:

```text
Engine
Problem
Formula
SplitHint
Case
Lemma
SimplificationResult
SolverResult
```

Minimum CLI equivalents:

```bash
ad-simplify --domain interval --input input.smt2 --output simplified.smt2
ad-enumerate --domain interval --hints hints.json --input input.smt2
ad-solve --solver cvc5 --domain interval --input input.smt2
```

---

## 8. Configuration Format

Use JSON/YAML for engine configuration.

Example:

```json
{
  "domain": "interval",
  "case_enumeration": {
    "mode": "test_generation",
    "max_cases": 1000,
    "strategy": "dfs",
    "prune_partial_cubes": true
  },
  "simplification": {
    "max_iterations": 10,
    "substitute_constants": true,
    "substitute_copies": true,
    "pull_literals": true,
    "max_pulled_literals": 256
  },
  "z3_simplifier": {
    "enabled": true,
    "tactics": ["simplify", "propagate-values"],
    "validate": true
  },
  "solver": {
    "default": "cvc5",
    "timeout_ms": 5000,
    "produce_models": true,
    "produce_unsat_cores": true
  },
  "proof": {
    "mode": "audit",
    "emit_obligations": true
  }
}
```

---

## 9. Algorithmic Flow

### 9.1 Simplification Only

```text
input SMT-LIB formula
  -> parse to canonical AST
  -> normalize atoms
  -> apply user assumptions/cube
  -> initialize AD state
  -> repeat:
       extract supported literals
       assume supported conjunctive facts into AD
       close AD
       derive consequences
       rewrite formula under AD
       optionally call Z3 simplifier
       validate optional rewrites if needed
     until fixed point or budget
  -> emit simplified SMT-LIB
```

### 9.2 Case Enumeration / Test Generation

```text
input formula + split hints
  -> extract/rank split predicates
  -> initialize root case
  -> while frontier nonempty:
       pop partial cube
       apply learned blockers
       close AD
       if bottom:
          learn blocker
          continue
       simplify residual
       if residual true:
          emit simplified case
          ask SMT for model before reporting SAT/test data
          block model/case if enumerating
          continue
       if residual false:
          learn blocker
          continue
       if should split more:
          choose next predicate
          create child cubes
          continue
       call SMT on residual
       if sat:
          emit model/test
          add model blocker if needed
       if unsat:
          learn blocker from named-assumption core
       if unknown:
          refine predicates or report unknown
```

### 9.3 CEGAR/PDR-Inspired Refinement

For later phases:

```text
if SMT says UNSAT:
  extract unsat core
  generalize to smaller guard
  add blocker lemma

if SMT says SAT but violates intended abstraction property:
  extract missing predicates from model/core
  add to predicate set

if many cases time out:
  rank literals near timeout residuals higher
```

---

## 10. Soundness Requirements

### 10.1 Required Invariants

1. AST rewriting must preserve sorts.
2. Literal normalization must preserve semantics.
3. AD-guided simplification is only allowed under the current concrete guard.
4. `AD entails L` may rewrite `L` to `true` only when the entailment is justified by concrete guard/provenance.
5. `AD refutes L` may rewrite `L` to `false` only when the refutation is justified by concrete guard/provenance.
6. Substitution `x := t` is allowed only if AD/provenance proves `x = t` under the current concrete guard.
7. Unsupported formulas must remain residual, not approximated away.
8. Optional external simplifier rewrites must either be trusted explicitly or validated.
9. Learned blockers must be justified by AD bottom, SMT unsat over named assumptions, or user-trusted lemma.
10. Case enumeration must not discard a feasible case unless a sound blocker applies.

### 10.2 Validation Mode

Implement a slow but reliable validation mode:

```text
For each simplification under guard G:
  check unsat of:
    G and xor(phi, phi')
```

For blockers:

```text
check unsat of:
  G
```

For consequences:

```text
check unsat of:
  G and not L
```

Use this extensively in tests and debugging.

---

## 11. Milestones

### Milestone 0: Skeleton

Deliverables:

- OCaml dune project;
- basic SMT-LIB parser/printer for a small subset;
- canonical AST;
- CLI that parses and reprints SMT-LIB.

Acceptance criteria:

- round-trip simple QF_LIA formulas;
- preserve declarations/assertions/check-sat;
- unit tests for AST construction and printing.

### Milestone 1: Literal Normalization

Deliverables:

- linear-term normalization;
- literal classifier;
- support detection for equality and interval literals;
- classify DL/UTVPI literals as recognized-but-deferred when they are not yet supported.

Acceptance criteria:

- classify representative atoms correctly;
- unsupported nonlinear atoms remain residual;
- tests for sign normalization and strict inequalities.

### Milestone 2: Interval Domain

Deliverables:

- interval abstract domain;
- assume/entails/refutes;
- constant substitution.

Acceptance criteria:

- simplify formulas using known bounds;
- detect obvious contradictions;
- validate rewrites with SMT.

### Milestone 3: Partition-Aware Simplification

Deliverables:

- recursive simplifier under concrete case guards;
- conjunction-aware AD strengthening;
- constant/copy substitution from positive cubes;
- branch simplification;
- fixed-point budget controls.

Acceptance criteria:

- simplify nested `and/or/ite` formulas;
- repeated propagation exposes additional simplifications;
- unsupported residuals are preserved;
- validate rewrites with SMT in test mode.

### Milestone 4: Optional UTVPI / Octagon Domain

Deliverables:

- APRON/ELINA-backed or native octagon wrapper;
- support for UTVPI assumptions;
- entailment checks;
- bound/equality extraction where possible.

Acceptance criteria:

- prove simple DL/UTVPI consequences;
- prune inconsistent cubes beyond interval precision;
- validate AD entailments against SMT in test mode.

### Milestone 5: Split Hints and Case Enumeration

Deliverables:

- split hint representation;
- finite-domain splitting;
- lazy DFS/BFS enumerator;
- AD pruning for partial cubes.

Acceptance criteria:

- enumerate opcode-style cases;
- prune impossible partial cubes before full expansion;
- emit per-case SMT-LIB residuals.

### Milestone 6: SMT Backend

Deliverables:

- SMT-LIB backend for Z3/CVC5;
- residual solving;
- model parsing enough for test generation;
- unsat-core parsing where available.

Acceptance criteria:

- solve residual cases using Z3/CVC5;
- return SAT/UNSAT/UNKNOWN;
- block already-emitted models or cubes.

### Milestone 7: Lemma Database

Deliverables:

- blocker lemmas;
- consequence lemmas;
- subsumption checking;
- serialization.

Acceptance criteria:

- learned AD-unsat blockers prune future cases;
- SMT-unsat cores generate reusable blockers;
- lemma hit counts and statistics are exposed.

### Milestone 8: Python API

Deliverables:

- initial Python wrapper, probably CLI-backed;
- ergonomic `Engine` object;
- result/case objects;
- examples.

Acceptance criteria:

- Python can load SMT-LIB, simplify, enumerate cases, and call solvers;
- examples run in CI.

### Milestone 9: Optional Z3 Simplifier

Deliverables:

- Z3 simplifier pipeline hook;
- configurable tactics;
- validation mode for Z3-produced rewrites.

Acceptance criteria:

- Z3 simplification can be enabled/disabled;
- no soundness dependency on unvalidated rewrites in proof mode.

### Milestone 10: Proof/Provenance Audit

Deliverables:

- provenance recording;
- SMT-LIB proof obligations;
- checker CLI.

Acceptance criteria:

- simplification results emit audit trail;
- checker validates rewrite obligations on regression suite.

---

## 12. Testing Strategy

### 12.1 Unit Tests

Test:

- AST normalization;
- SMT-LIB parsing/printing;
- literal classification;
- interval assumptions;
- entailment/refutation;
- rewriting rules;
- split selection;
- lemma subsumption.

### 12.2 Property Tests

Generate random small formulas in supported fragments.

For each simplification:

```text
check unsat of guard and xor(original, simplified)
```

For each AD bottom result:

```text
check unsat of guard
```

### 12.3 Differential Tests

Compare residual solving across:

```text
Z3
CVC5
custom simplifier + Z3
custom simplifier + CVC5
```

Expected:

- same SAT/UNSAT result where solvers agree;
- simplified residuals are equisatisfiable under guards;
- models from simplified formulas validate against originals.
- ATS direct-backend and ATS-to-SMT-LIB solver runs agree on representative formulas.

### 12.4 Benchmark Suites

Create benchmark categories:

```text
opcode finite splits
arg range splits
DL-heavy formulas
UTVPI-heavy formulas once the optional octagon domain exists
mixed nonlinear residuals
test-generation enumeration
lemma reuse across related formulas
```

Track metrics:

```text
formula size before/after
number of cases explored
number of cases pruned by AD
number of SMT calls
SMT time
AD time
lemma hits
models/tests generated
validation failures
```

---

## 13. Performance Guidelines

Key hot paths:

```text
AST traversal
literal normalization
AD entailment checks
formula reconstruction
cube subsumption
SMT-LIB emission
```

Required optimizations:

- hash-cons terms and formulas;
- memoize simplification by `(AD summary, formula node)` where feasible;
- cache literal classification;
- cache AD entailment checks;
- avoid full formula reconstruction when unchanged;
- keep AD states persistent or cheaply cloneable;
- prune partial cubes early;
- cap pulled predicates and fixed-point iterations.

Important anti-patterns:

- repeated SMT-LIB parsing inside the core loop;
- eagerly materializing full DNF;
- calling SMT for every trivial cube;
- overusing polyhedra by default;
- trusting external simplifier rewrites without validation in proof mode.

---

## 14. Initial Supported SMT-LIB Fragment

Start with a conservative subset:

```text
Logic:
  QF_LIA, QF_LRA subset if rationals are supported

Commands:
  set-logic
  declare-const
  declare-fun for constants only initially
  assert
  check-sat
  get-model

Terms:
  variables
  integer/rational constants
  +, -, unary -, *, only constant multiplication initially

Formulas:
  and, or, not, =>, ite
  =, distinct
  <=, <, >=, >
```

Later extensions:

```text
bitvectors
uninterpreted functions
arrays
nonlinear arithmetic as residual only
```

Quantifiers are not part of the supported language. The parser/frontend should reject quantified formulas explicitly.

---

## 15. Open Design Questions

1. Once interval/cube simplification is useful, should the first octagon implementation be APRON/ELINA-backed or native?
2. What exact proof format is needed: audit trail, SMT-checkable obligations, or formal certificates?
3. Should split predicates be represented as Boolean variables in emitted SMT-LIB or inlined as theory atoms?
4. How aggressive should equality substitution be when it may increase formula size?
5. How should rational vs integer strict inequalities be normalized?
6. Should case enumeration use a custom MDD/BDD immediately or start with a simpler lazy tree?
7. Should lemma persistence be global across problem instances or scoped per benchmark suite?

Recommended defaults:

```text
Octagon implementation: defer until interval/cube simplification is useful
Proof format: SMT-checkable audit obligations first
Split predicates: inlined theory atoms first
Substitution: size-budgeted
Enumeration: lazy tree first, MDD later
Lemma persistence: opt-in global cache
```

---

## 16. Definition of Done for First Usable Version

The first usable version should:

1. parse a QF_LIA SMT-LIB file;
2. accept user split hints from JSON/Python;
3. represent split hints as partition formulas over `var = const` atoms;
4. expand positive partition formulas into DNF/cubes;
5. extract and classify equality/interval literals;
6. enumerate finite-domain cases lazily;
7. build an interval AD state per cube;
8. simplify formulas under concrete case guards;
9. prune AD-inconsistent partial cubes;
10. send residual formulas to Z3 or CVC5 when SAT/model/UNSAT answers are needed;
11. emit simplified SMT-LIB per case;
12. expose the workflow from Python;
13. provide validation mode for simplification soundness;
14. include differential tests showing ATS-to-SMT-LIB agrees with the existing direct solver backends on representative formulas.

---

## 17. Minimal End-to-End Example

Input sketch:

```smt2
(set-logic QF_LIA)
(declare-const INST Int)
(declare-const arg2 Int)
(declare-const x Int)
(declare-const y Int)
(declare-const r Int)
(assert (or (= INST 0) (= INST 1) (= INST 2)))
(assert (and (<= (- x y) 3) (<= (+ x y) 10)))
(assert (=> (= INST 0) (= r (+ x y))))
(assert (=> (= INST 1) (= r (- x y))))
(assert (> r 20))
(check-sat)
```

Hints:

```json
{
  "splits": [
    {"kind": "enum", "var": "INST", "values": [0, 1, 2]},
    {"kind": "range_values", "var": "arg2", "values": [0, 1, 2, 3, 4, 5], "rest": true}
  ]
}
```

Expected behavior:

```text
- split on INST cases;
- use interval/equality facts to simplify branch constraints;
- prune impossible cases where possible;
- send only residual hard cases to SMT;
- learn blockers for UNSAT cases;
- emit SAT cases/models for test generation.
```

---

## 18. Recommended First Engineering Sprint

Implement only:

```text
QF_LIA parser/printer
canonical AST
literal classifier
interval domain
simplifier under concrete guards using interval/equality facts
finite enum splitting
SMT-LIB residual export
Z3/CVC5 command-line check-sat
Python CLI wrapper
```

Do not implement yet:

```text
full APRON/ELINA integration
octagon/UTVPI domain
proof certificates
MDD/BDD sharing
global lemma persistence
native Z3 API
polyhedra
bitvectors
quantifiers
```

The objective of the first sprint is to validate the architecture and workflow on opcode-style examples before optimizing the numeric domain.
