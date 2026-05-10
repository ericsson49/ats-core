"""Small end-to-end ATS example.

Run from the repository root:

    uv run python examples/basic.py
"""

from __future__ import annotations

from ats.analysis import bounded_model_check, prove_inductive
from ats.scheme import parse_expr, parse_module


MODULE_SOURCE = """
(module counter
  (columns
    (X (range 0 none)))
  (constraint start-at-zero
    (domain first_row)
    (= X 0))
  (constraint increment
    (= (shift X 1) (+ X 1))))
"""


def main() -> None:
    module = parse_module(MODULE_SOURCE)
    property = parse_expr("(>= X 0)")

    bounded_results = bounded_model_check(
        module,
        property,
        max_rows=4,
        raise_on_counterexample=False,
    )
    counterexamples = [result for result in bounded_results if result.counterexample is not None]
    if counterexamples:
        raise AssertionError("bounded counterexample found")

    proof = prove_inductive(
        module,
        property,
        direction="forward",
        raise_on_counterexample=False,
    )
    if not proof.proved:
        raise AssertionError("inductive proof failed")

    print(f"module: {module.name}")
    print(f"bounded trace lengths checked: {len(bounded_results)}")
    print(f"inductive proof direction: {proof.direction}")
    print(f"inductive proof k: {proof.k}")
    print(f"property proved: {proof.proved}")


if __name__ == "__main__":
    main()
