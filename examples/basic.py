"""Small end-to-end ATS example.

Run from the repository root:

    uv run python examples/basic.py
"""

from __future__ import annotations

from ats.analysis import check_correctness, check_uniqueness, generate_tests
from ats.scheme import parse_expr, parse_module


MODULE_SOURCE = """
(module increment
  (columns
    (STAMP)
    (CT)
    (X (range 0 4))
    (Y (range 1 5)))
  (constraint increment-step
    (= Y (+ X 1))))
"""


def main() -> None:
    module = parse_module(MODULE_SOURCE)
    spec = parse_expr("(= Y (+ X 1))")

    correctness = check_correctness(
        module,
        spec=spec,
        frame_start=parse_expr("true"),
        frame_stop=parse_expr("true"),
        row_limit=1,
        raise_on_counterexample=False,
        verbose=False,
    )
    counterexamples = [result for result in correctness if result.counterexample is not None]
    if counterexamples:
        raise AssertionError("correctness counterexample found")

    uniqueness = check_uniqueness(
        module,
        max_rows=1,
        stamp_col="STAMP",
        counter_col="CT",
        input_cols=("X",),
        output_cols=("Y",),
        frame_start=parse_expr("true"),
        frame_stop=parse_expr("true"),
        raise_on_counterexample=False,
        verbose=False,
    )
    counterexamples = [result for result in uniqueness if result.counterexample is not None]
    if counterexamples:
        raise AssertionError("uniqueness counterexample found")

    traces = generate_tests(
        module,
        stamp_col="STAMP",
        counter_col="CT",
        max_rows=1,
        frame_start=parse_expr("true"),
        frame_stop=parse_expr("true"),
        verbose=False,
    )

    print(f"module: {module.name}")
    print(f"correctness frames checked: {len(correctness)}")
    print(f"uniqueness queries checked: {len(uniqueness)}")
    print(f"generated traces: {len(traces)}")
    if traces:
        first_trace = dict(sorted(traces[0]))
        print("first trace:")
        for column, values in first_trace.items():
            print(f"  {column}: {list(values)}")


if __name__ == "__main__":
    main()
