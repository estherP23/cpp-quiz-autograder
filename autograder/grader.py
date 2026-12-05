"""Compile-and-run grading engine.

The answer key is a complete C++ program in which every function students
must write is wrapped in markers::

    // @grade:add
    Fraction Fraction::operator+(const Fraction& o) const { ... }
    // @end

For each student the engine swaps the key's version of a function for the
student's version, compiles with g++, runs the key's main(), and awards the
points of every output line (a "check") that matches the expected value.

Grading is deliberately forgiving, the way a TA grades by hand:
  * a function that does not compile is reported and replaced by the key's
    version, so one typo does not zero the whole program;
  * a check that fails in the full run is re-run with only the functions it
    needs, so a crash or infinite loop in one function cannot take points
    away from another;
  * output is compared after collapsing whitespace, and extra debug output
    on the same line is ignored.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .extract import clean_answer, find_definitions

_BLOCK = re.compile(r"^[ \t]*//\s*@grade:(\w+)[^\n]*\n(.*?)^[ \t]*//\s*@end[^\n]*\n", re.M | re.S)
# Headers students commonly forget; the key program adds whatever else it needs.
_PRELUDE = "".join(f"#include <{h}>\n" for h in ("iostream", "cstring", "cstdlib", "cmath", "string", "algorithm")) + "using namespace std;\n"


@dataclass
class Check:
    id: str
    label: str
    line_prefix: str
    points: float
    requires: list[str]
    expect: str | None = None
    expect_regex: str | None = None
    ignore_case: bool = False

    def evaluate(self, output: str) -> tuple[bool, str | None]:
        """Return (passed, actual value printed after the prefix or None)."""
        prefix = " ".join(self.line_prefix.split())
        for raw in output.splitlines():
            line = " ".join(raw.split())
            at = line.find(prefix)
            if at < 0:
                continue
            actual = line[at + len(prefix):].strip()
            if self.expect_regex is not None:
                flags = re.I if self.ignore_case else 0
                return bool(re.fullmatch(self.expect_regex, actual, flags)), actual
            expected = " ".join((self.expect or "").split())
            if self.ignore_case:
                return actual.lower() == expected.lower(), actual
            return actual == expected, actual
        return False, None


@dataclass
class Function:
    id: str
    match: str
    name: str = ""
    member: bool = True


@dataclass
class Question:
    id: str
    title: str
    key_source: str
    class_name: str | None
    functions: list[Function]
    checks: list[Check]
    canvas_question_id: int | None = None

    @property
    def max_points(self) -> float:
        return sum(c.points for c in self.checks)


@dataclass
class Rubric:
    title: str
    questions: list[Question]
    compile_cmd: list[str] = field(default_factory=lambda: ["g++", "-std=c++17", "-w", "-fpermissive"])
    compile_timeout: float = 30
    run_timeout: float = 3

    @classmethod
    def load(cls, path: str | Path) -> "Rubric":
        path = Path(path)
        spec = json.loads(path.read_text(encoding="utf-8"))
        questions = []
        for q in spec["questions"]:
            key = (path.parent / q["key"]).read_text(encoding="utf-8")
            funcs = [Function(id=f["id"], match=f["match"], name=f.get("name", f["id"]),
                              member=f.get("member", True)) for f in q["functions"]]
            checks = [Check(id=c["id"], label=c.get("label", c["id"]), line_prefix=c["line_prefix"],
                            points=float(c["points"]), requires=c.get("requires", []),
                            expect=c.get("expect"), expect_regex=c.get("expect_regex"),
                            ignore_case=c.get("ignore_case", False)) for c in q["checks"]]
            known = {f.id for f in funcs}
            for c in checks:
                unknown = set(c.requires) - known
                if unknown:
                    raise ValueError(f"check {c.id!r} requires unknown function(s) {sorted(unknown)}")
            blocks = {m.group(1) for m in _BLOCK.finditer(key)}
            if blocks != known:
                raise ValueError(f"{q['key']}: @grade blocks {sorted(blocks)} != functions {sorted(known)}")
            questions.append(Question(id=q["id"], title=q.get("title", q["id"]), key_source=key,
                                      class_name=q.get("class"), functions=funcs, checks=checks,
                                      canvas_question_id=q.get("canvas_question_id")))
        compile_spec = spec.get("compile", {})
        return cls(title=spec.get("title", path.stem), questions=questions,
                   compile_cmd=compile_spec.get("cmd", ["g++", "-std=c++17", "-w", "-fpermissive"]),
                   compile_timeout=compile_spec.get("timeout", 30),
                   run_timeout=spec.get("run_timeout", 3))


@dataclass
class RunResult:
    compiled: bool
    stdout: str = ""
    status: str = "ok"  # ok | timeout | crash | compile_error
    compile_error: str = ""


class Sandbox:
    """Compiles and runs programs in a private temp dir, caching by source hash."""

    def __init__(self, rubric: Rubric):
        if shutil.which(rubric.compile_cmd[0]) is None:
            raise RuntimeError(f"compiler {rubric.compile_cmd[0]!r} not found on PATH")
        self.rubric = rubric
        self.dir = Path(tempfile.mkdtemp(prefix="autograder-"))
        self._cache: dict[str, RunResult] = {}
        self._compiled: dict[str, tuple[bool, str]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def close(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def compile_only(self, source: str) -> tuple[bool, str, Path]:
        digest = hashlib.sha1(source.encode()).hexdigest()[:16]
        src, exe = self.dir / f"{digest}.cpp", self.dir / digest
        with self._lock("c" + digest):
            if digest not in self._compiled:
                src.write_text(source, encoding="utf-8")
                try:
                    proc = subprocess.run([*self.rubric.compile_cmd, str(src), "-o", str(exe)],
                                          capture_output=True, text=True, timeout=self.rubric.compile_timeout)
                    self._compiled[digest] = (proc.returncode == 0, proc.stderr)
                except subprocess.TimeoutExpired:
                    self._compiled[digest] = (False, "compile timed out")
            ok, err = self._compiled[digest]
        return ok, err, exe

    def run(self, source: str) -> RunResult:
        digest = hashlib.sha1(source.encode()).hexdigest()
        with self._lock("r" + digest):
            if digest not in self._cache:
                self._cache[digest] = self._run_uncached(source)
            return self._cache[digest]

    def _run_uncached(self, source: str) -> RunResult:
        ok, err, exe = self.compile_only(source)
        if not ok:
            result = RunResult(compiled=False, status="compile_error", compile_error=err)
        else:
            try:
                proc = subprocess.run([str(exe)], capture_output=True, timeout=self.rubric.run_timeout,
                                      cwd=self.dir, stdin=subprocess.DEVNULL)
                out = proc.stdout.decode("utf-8", "replace")
                result = RunResult(True, out, "ok" if proc.returncode == 0 else "crash")
            except subprocess.TimeoutExpired as e:
                out = (e.stdout or b"").decode("utf-8", "replace")
                result = RunResult(True, out, "timeout")
        return result


def build_program(question: Question, student: dict[str, str]) -> str:
    """Key program with the given function ids replaced by student code."""
    def swap(m: re.Match) -> str:
        fid = m.group(1)
        return (student[fid] + "\n") if fid in student else m.group(2)
    return _PRELUDE + _BLOCK.sub(swap, question.key_source)


def _first_error(stderr: str) -> str:
    for line in stderr.splitlines():
        if "error" in line:
            return line.split("error:", 1)[-1].strip()[:120]
    return stderr.strip().splitlines()[0][:120] if stderr.strip() else "unknown error"


def grade_question(question: Question, answer: str, box: Sandbox) -> dict:
    code = clean_answer(answer)
    student: dict[str, str] = {}
    status: dict[str, str] = {}
    errors: dict[str, str] = {}
    for f in question.functions:
        defs = find_definitions(code, f.match, question.class_name, f.member)
        if defs:
            student[f.id] = "\n".join(d.text for d in defs)
            status[f.id] = "ok"
        else:
            status[f.id] = "missing"

    # Compile everything together; on failure, find which functions are to blame.
    if student and not box.compile_only(build_program(question, student))[0]:
        for fid in list(student):
            ok, err, _ = box.compile_only(build_program(question, {fid: student[fid]}))
            if not ok:
                status[fid] = "compile_error"
                errors[fid] = _first_error(err)
                del student[fid]

    full = box.run(build_program(question, student))
    checks, score = [], 0.0
    for c in question.checks:
        blocked = [fid for fid in c.requires if status[fid] != "ok"]
        if blocked:
            checks.append({"id": c.id, "label": c.label, "passed": False, "actual": None, "points": 0.0,
                           "reason": "+".join(blocked) + " " + status[blocked[0]]})
            continue
        passed, actual = c.evaluate(full.stdout)
        note = "ok" if passed else full.status
        if not passed and len(student) > len(c.requires):
            isolated = box.run(build_program(question, {fid: student[fid] for fid in c.requires}))
            iso_passed, iso_actual = c.evaluate(isolated.stdout)
            if iso_passed:
                passed, actual, note = True, iso_actual, "passed in isolation"
            elif actual is None:
                actual, note = iso_actual, isolated.status
        pts = c.points if passed else 0.0
        score += pts
        checks.append({"id": c.id, "label": c.label, "passed": passed, "actual": actual, "points": pts,
                       "reason": note})

    return {
        "score": round(score, 2),
        "max": question.max_points,
        "functions": status,
        "compile_errors": errors,
        "checks": checks,
        "run_status": full.status,
        "feedback": feedback(question, status, errors, checks),
    }


def feedback(question: Question, status: dict, errors: dict, checks: list[dict]) -> str:
    """Short, plain-language feedback for the student (Korean, '~함' style)."""
    names = {f.id: f.name for f in question.functions}
    parts = []
    missing = [names[f] for f, s in status.items() if s == "missing"]
    if missing:
        parts.append(f"{'·'.join(missing)}: 구현하지 않음")
    for fid, err in errors.items():
        parts.append(f"{names[fid]}: 컴파일 오류({err})")
    by_id = {c.id: c for c in question.checks}
    for r in checks:
        c = by_id[r["id"]]
        if r["passed"] or any(status[f] != "ok" for f in c.requires):
            continue
        want = c.expect if c.expect is not None else f"/{c.expect_regex}/"
        if r["actual"] is None:
            why = "시간 초과로 출력 없음" if r["reason"] == "timeout" else "출력 없음(실행 중 오류)"
            parts.append(f"{c.label}: {why}")
        else:
            parts.append(f"{c.label}: {want} 대신 {r['actual'][:40]} 출력")
    return ". ".join(parts)


def read_submissions(folder: str | Path, rubric: Rubric) -> dict[str, dict[str, str]]:
    """Read <student>.cpp (all questions) or <student>__<qid>.cpp (one question)."""
    subs: dict[str, dict[str, str]] = {}
    qids = [q.id for q in rubric.questions]
    for path in sorted(Path(folder).glob("*")):
        if path.suffix not in (".cpp", ".cc", ".txt", ".html"):
            continue
        stem = path.stem
        student, _, qid = stem.partition("__")
        text = path.read_text(encoding="utf-8", errors="replace")
        targets = [qid] if qid else qids
        for q in targets:
            subs.setdefault(student, {})[q] = text
    return subs


def grade_all(rubric: Rubric, submissions: dict[str, dict[str, str]], jobs: int = 4) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor

    box = Sandbox(rubric)
    try:
        def one(student: str) -> dict:
            answers = submissions[student]
            per_q = {}
            for q in rubric.questions:
                if q.id in answers and answers[q.id].strip():
                    per_q[q.id] = grade_question(q, answers[q.id], box)
                else:
                    per_q[q.id] = {"score": 0.0, "max": q.max_points, "functions": {}, "compile_errors": {},
                                   "checks": [], "run_status": "no_answer", "feedback": "답안 없음"}
            return {"student": student, "total": round(sum(r["score"] for r in per_q.values()), 2),
                    "max": sum(q.max_points for q in rubric.questions), "questions": per_q}
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            return list(pool.map(one, sorted(submissions)))
    finally:
        box.close()
