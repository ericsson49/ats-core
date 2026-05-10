# Pattern Recognition for Polynomial Constraint Systems

## Goal

Detect high-level **semantic atoms** from low-level **polynomial / SMT-style constraints**.

These atoms:

* Simplify reasoning (PDR, invariant inference)
* Enable compact proof export (Isabelle/HOL, Lean)
* Replace brittle syntactic matching with semantic structure

---

# Overall Pipeline

```text
Input constraints
  ↓
Normalization
  ↓
Boolean detection
  ↓
Algebraic factoring (esp. wrt booleans)
  ↓
Pattern matching (schema-based)
  ↓
Validation (SMT/APRON)
  ↓
Replace with semantic atoms + certificates
```

---

# Core Design Principles

### 1. Sound but Incomplete

* Only recognize patterns when **provably correct**
* Otherwise fall back to raw constraints

### 2. Boolean-first strategy

* Most patterns hinge on:

  ```text
  b ∈ {0,1}
  ```
* Factor expressions as:

  ```text
  P = P0 + b * P1
  ```

### 3. Branch semantics over syntax

Instead of matching exact formulas:

```text
match behavior under b = 0 and b = 1
```

### 4. Normalize aggressively

* Canonical polynomial form
* Inline trivial equalities

Note: incoming constraints are polynomial equalities, or more generally
logical formulas over polynomial equalities. Higher-level arithmetic notions
such as `div`, `mod`, bit extraction, and chunk extraction are not assumed to
be present in the input syntax. Instead, they are inferred semantically from
polynomial structure when possible.

---

# Pattern Schema Format

Each pattern consists of:

```text
Name
Variables
Requirements (constraints to match)
Derived Semantics
Validation condition
```

---

# Supported Patterns

---

## 1. DivMod (Radix Decomposition)

### Pattern

```text
a = K*b + c
0 ≤ c < K
```

### Semantics

```text
a div K = b
a mod K = c
```

### Special Case

```text
K = 2^n
```

→ bit/byte decomposition

---

## 2. ExtractBits

### Pattern

```text
(x mod 2^(l+w)) - (x mod 2^l)
```

### Semantics

```text
ExtractBits(x, l, w)
```

---

## 3. Byte Decomposition

### Pattern

```text
x = b0 + 256*b1 + 256^2*b2 + ...
0 ≤ bi < 256
```

### Semantics

```text
ByteOf(x, i, bi)
```

---

## 4. LessThanExtract (Boolean-controlled inequality)

### Pattern

```text
lt ∈ {0,1}
tmp = (1 - 2*lt)*(a - b) - lt
0 ≤ tmp
```

### Branch Semantics

```text
lt = 0 ⇒ tmp = a - b ≥ 0 ⇒ a ≥ b
lt = 1 ⇒ tmp = b - a - 1 ≥ 0 ⇒ a < b
```

### Conclusion

```text
lt = 1 ⇔ a < b
```

---

## 5. Boolean Affine (ITE pattern)

### Pattern

```text
b ∈ {0,1}
P = E0 + b*(E1 - E0)
```

### Semantics

```text
b = 0 ⇒ P = E0
b = 1 ⇒ P = E1
```

---

## 6. OneHot + Mux

### Pattern

```text
∀i. bi ∈ {0,1}
Σ bi = 1
Σ Ei * bi = P
```

### Semantics

```text
∀i. bi ∈ {0,1}
Σ bi = 1
∀i. bi = 1 ⇒ P = Ei
```

### Special Case (2 variables)

```text
a + b = 1
C1*a + C2*b = P
```

→

```text
P = ite(a = 1, C1, C2)
```

---

## 7. Table Lookup

### Pattern

```text
P = ite(x = v1, r1,
     ite(x = v2, r2,
     ...
```

### Semantics

```text
P = Table(x)
with distinct table keys and explicit coverage / default semantics
```

---

## 8. Shift / Chunk Extraction

### Pattern

```text
(out mod 2^(l+w)) - (out mod 2^l)
=
2^k * ((in mod ...) - ...)
```

### Semantics

```text
ExtractBits(out, l, w) = ExtractBits(in, l', w)
```

---

# Recognition Algorithm

---

## Step 1: Normalize Constraints

Convert all constraints into:

```text
Σ ci * xi + constant = 0
or
Σ ci * xi ≤ c
```

---

## Step 2: Detect Boolean Variables

```text
b ∈ {0,1} if:
  annotated OR
  inferred from constraints
```

---

## Step 3: Factor Expressions

For each boolean `b`:

```text
P = P0 + b * P1
```

Generalization:

```text
P = Σ c_S * Π b∈S b
```

---

## Step 4: Branch Evaluation

Evaluate:

```text
P[b := 0]
P[b := 1]
```

Use this to detect:

```text
if b = 0 then F0
if b = 1 then F1
```

---

## Step 5: Pattern Matching

Try matching patterns in order:

1. DivMod
2. ExtractBits
3. LessThanExtract
4. BooleanAffine
5. OneHotMux
6. TableLookup
7. ShiftChunks

---

## Step 6: Validation

Check:

```text
constraints ⇒ pattern semantics
```

Using:

* SMT solver (Z3/CVC5)
* APRON (for bounds/linear reasoning)

---

## Step 7: Replacement

Replace matched constraints with:

```text
SemanticAtom(parameters)
```

Store:

```text
certificate:
  original constraints ⇒ atom semantics
```

---

# Internal Representation

Suggested OCaml-style types:

```ocaml
type atom =
  | DivModPow2 of { x; q; r; n }
  | ExtractBits of { x; lo; width; out }
  | LessThanExtract of { a; b; lt; tmp }
  | BoolAffine of { b; e0; e1; out }
  | OneHotMux of { bs; es; out }
  | ByteDecomp of { x; bytes }
  | TableLookup of { table; inputs; output }
  | ShiftChunks of { input; output; in_lo; out_lo; width; scale }
```

---

# Validation Strategy

Each match must satisfy:

```text
UsedConstraints ⇒ AtomSemantics
```

If the goal is semantics-preserving replacement, implication alone is not
sufficient. Replacement is sound only when one of the following holds:

```text
UsedConstraints ⇔ AtomSemantics
```

or

```text
the atom is added as a derived lemma/abstraction while the original
constraints are retained or otherwise recoverable from the certificate
```

If neither condition holds:

* Reject match
* Keep original constraints

---

# Extensions

Future patterns may include:

```text
Carry/Borrow bits
Equality flags
Range membership flags
Multi-bit comparisons
```

---

# Summary

This system is:

```text
pattern-driven
boolean-aware
algebraic
validated (not heuristic)
```

It converts:

```text
low-level arithmetic constraints
```

into:

```text
high-level semantic atoms
```

which are:

* easier for PDR
* easier for proofs
* easier to maintain
