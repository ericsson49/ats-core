import z3

from ats.backend import parse_copy, simplify_z3_constraints, subst


def assert_equiv(before, after):
    solver = z3.Solver()
    solver.add(z3.Xor(z3.And(*before), z3.And(*after)))
    assert solver.check() == z3.unsat


def test_ats_simplifier_substitutes_modulo_terms():
    a, b, c = z3.Ints("a b c")

    assert z3.eq(subst(a % 5 == c, {a: b}), b % 5 == c)


def test_ats_parse_copy_ignores_unsupported_equalities():
    a, b = z3.Ints("a b")
    p, q = z3.Bools("p q")

    assert parse_copy(a % 5 == b) is None
    assert parse_copy(p == q) is None


def test_ats_simplifier_propagates_copy_components():
    a, b, c, x = z3.Ints("a b c x")
    before = [a == b, b == c, x == a + 1]
    after = simplify_z3_constraints(before)

    assert_equiv(before, after)
    assert any(parse_copy(clause) is not None for clause in after)
