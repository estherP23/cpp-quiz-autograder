"""Command line entry point:  python -m autograder <command> ...

  hwp      extract the text of a .hwp answer key
  fetch    download quiz answers from Canvas into a work folder
  grade    compile, run and score every submission against a rubric
  report   write results.csv and report.html for review (applies overrides)
  upload   send scores and feedback to Canvas (dry run unless --yes), then verify
  sections print the sections listed in a config file (used by scripts/grade_week.sh)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import report
from .grader import Rubric, grade_all, read_submissions


def _roster(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}


def cmd_hwp(args) -> None:
    from .hwp import extract_text
    text = extract_text(args.file)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")


def cmd_fetch(args) -> None:
    from .canvas import Canvas
    cv = Canvas(args.base_url, os.environ.get("CANVAS_TOKEN", ""))
    out = Path(args.out)
    (out / "submissions").mkdir(parents=True, exist_ok=True)
    quiz = cv.quiz_id(args.course, args.assignment)
    questions = sorted(cv.questions(args.course, quiz), key=lambda q: q.get("position") or 0)
    position = {str(q["id"]): f"q{i}" for i, q in enumerate(questions, 1)}
    qsubs = {qs["user_id"]: qs for qs in cv.quiz_submissions(args.course, quiz)}
    roster = {"_meta": {"base_url": args.base_url, "course": args.course, "assignment": args.assignment,
                        "quiz": quiz, "questions": {v: int(k) for k, v in position.items()}}}
    count = 0
    for s in cv.answers(args.course, args.assignment):
        key = str(s["user_id"])
        qs = qsubs.get(s["user_id"], {})
        roster[key] = {"name": s["name"], "login_id": s["login_id"],
                       "quiz_submission_id": qs.get("id"), "attempt": qs.get("attempt", 1)}
        for qid, text in s["answers"].items():
            if qid in position:
                (out / "submissions" / f"{key}__{position[qid]}.html").write_text(text, encoding="utf-8")
        count += 1
    (out / "roster.json").write_text(json.dumps(roster, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"fetched {count} submissions, {len(questions)} question(s) -> {out}")


def cmd_grade(args) -> None:
    rubric = Rubric.load(args.rubric)
    subs = read_submissions(args.submissions, rubric)
    if not subs:
        sys.exit(f"no submissions found in {args.submissions}")
    results = grade_all(rubric, subs, jobs=args.jobs)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    report.write_jsonl(results, args.out)
    avg = sum(r["total"] for r in results) / len(results)
    print(f"graded {len(results)} students, average {avg:.2f} / {results[0]['max']:g} -> {args.out}")


def cmd_report(args) -> None:
    results = report.apply_overrides(report.load_jsonl(args.results), args.overrides)
    roster = _roster(Path(args.roster)) if args.roster else {}
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report.write_csv(results, out / "results.csv", roster)
    report.write_html(results, out / "report.html", args.title, roster)
    print(f"wrote {out / 'results.csv'} and {out / 'report.html'}")


def cmd_upload(args) -> None:
    from .canvas import Canvas
    roster = _roster(Path(args.roster))
    meta = roster.get("_meta") or sys.exit("roster.json has no _meta section; run fetch first")
    results = report.apply_overrides(report.load_jsonl(args.results), args.overrides)
    plan = []
    for r in results:
        who = roster.get(r["student"])
        if not who or not who.get("quiz_submission_id"):
            print(f"skip {r['student']}: no quiz submission id")
            continue
        scores = {meta["questions"][qid]: (q["score"], q["feedback"] if q["score"] < q["max"] else "")
                  for qid, q in r["questions"].items() if qid in meta["questions"]}
        plan.append((r, who, scores))
    for r, who, _ in plan:
        print(f"{who['name'] or r['student']:<20} {r['total']:>5g}")
    if not args.yes:
        print(f"\nDRY RUN: {len(plan)} students. Re-run with --yes to send these scores to Canvas.")
        return
    cv = Canvas(meta["base_url"], os.environ.get("CANVAS_TOKEN", ""))
    for r, who, scores in plan:
        cv.set_scores(meta["course"], meta["quiz"], who["quiz_submission_id"], who.get("attempt") or 1, scores)
    # A 200 response does not guarantee the score was applied: verify and retry once.
    expected = {who["quiz_submission_id"]: r["total"] for r, who, _ in plan}
    for attempt in (1, 2):
        state = {q["id"]: q for q in cv.quiz_submissions(meta["course"], meta["quiz"])}
        wrong = [qsid for qsid, total in expected.items()
                 if abs((state.get(qsid, {}).get("score") or 0) - total) > 1e-6
                 or state.get(qsid, {}).get("workflow_state") != "complete"]
        if not wrong or attempt == 2:
            break
        for r, who, scores in plan:
            if who["quiz_submission_id"] in wrong:
                cv.set_scores(meta["course"], meta["quiz"], who["quiz_submission_id"],
                              who.get("attempt") or 1, scores)
    print(f"uploaded {len(plan)} students; verified {len(plan) - len(wrong)} OK"
          + (f", MISMATCH: {wrong}" if wrong else ""))
    if wrong:
        sys.exit(1)


def cmd_sections(args) -> None:
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    for s in cfg["sections"]:
        print(s["name"], s["course"], s["assignment"])


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="autograder", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("hwp", help="extract text from a .hwp answer key")
    s.add_argument("file")
    s.add_argument("-o", "--out")
    s.set_defaults(func=cmd_hwp)

    s = sub.add_parser("fetch", help="download answers from Canvas (needs CANVAS_TOKEN)")
    s.add_argument("--base-url", required=True)
    s.add_argument("--course", type=int, required=True)
    s.add_argument("--assignment", type=int, required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_fetch)

    s = sub.add_parser("grade", help="compile, run and score submissions")
    s.add_argument("--rubric", required=True)
    s.add_argument("--submissions", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--jobs", type=int, default=4)
    s.set_defaults(func=cmd_grade)

    s = sub.add_parser("report", help="write results.csv and report.html")
    s.add_argument("--results", required=True)
    s.add_argument("--out-dir", required=True)
    s.add_argument("--roster")
    s.add_argument("--overrides")
    s.add_argument("--title", default="퀴즈 채점 결과")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("upload", help="send scores to Canvas (dry run unless --yes)")
    s.add_argument("--results", required=True)
    s.add_argument("--roster", required=True)
    s.add_argument("--overrides")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(func=cmd_upload)

    s = sub.add_parser("sections", help="list sections from a config file")
    s.add_argument("--config", required=True)
    s.set_defaults(func=cmd_sections)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
