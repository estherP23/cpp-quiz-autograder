import shutil
from pathlib import Path

import pytest

from autograder.grader import Rubric, grade_all, read_submissions

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "fraction"
pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not installed")


@pytest.fixture(scope="module")
def results():
    rubric = Rubric.load(EXAMPLE / "rubric.json")
    subs = read_submissions(EXAMPLE / "submissions", rubric)
    return {r["student"]: r for r in grade_all(rubric, subs, jobs=4)}


def test_correct_solution_gets_full_marks(results):
    assert results["student01"]["total"] == 10


def test_wrong_sign_handling_loses_only_that_line(results):
    q = results["student02"]["questions"]["q1"]
    assert q["score"] == 8.5
    assert "1/-2" in q["feedback"]


def test_compile_error_is_isolated_to_one_function(results):
    q = results["student03"]["questions"]["q1"]
    assert q["functions"]["recip"] == "compile_error"
    assert q["score"] == 7  # loses reciprocal (1) and the wrong a + b (2)


def test_infinite_loop_does_not_cost_other_functions(results):
    q = results["student04"]["questions"]["q1"]  # HTML answer with line numbers
    assert q["run_status"] == "timeout"
    assert q["score"] == 9


def test_crash_does_not_cost_other_functions(results):
    q = results["student05"]["questions"]["q1"]
    assert q["run_status"] == "crash"
    assert q["score"] == 8  # loses a * b (1) and a == Fraction(2,4) (1)


def test_unchanged_skeleton_scores_zero(results):
    assert results["student06"]["total"] == 0
