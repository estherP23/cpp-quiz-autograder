"""Review artefacts: CSV for spreadsheets, a self-contained HTML page for the
TA to skim before anything is sent to the LMS, and manual overrides."""
from __future__ import annotations

import csv
import html
import json
from collections import Counter
from pathlib import Path


def load_jsonl(path: str | Path) -> list[dict]:
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def write_jsonl(rows: list[dict], path: str | Path) -> None:
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def apply_overrides(results: list[dict], overrides_path: str | Path | None) -> list[dict]:
    """overrides.json: {"student": {"q1": {"score": 7, "feedback": "..."}}}.

    The TA's manual decision always wins over the automatic score; the
    automatic value is kept under "auto_score" for the record.
    """
    if not overrides_path or not Path(overrides_path).exists():
        return results
    overrides = json.loads(Path(overrides_path).read_text(encoding="utf-8"))
    for r in results:
        for qid, ov in overrides.get(r["student"], {}).items():
            q = r["questions"].get(qid)
            if q is None:
                continue
            if "score" in ov:
                q.setdefault("auto_score", q["score"])
                q["score"] = float(ov["score"])
            if "feedback" in ov:
                q["feedback"] = ov["feedback"]
            q["overridden"] = True
        r["total"] = round(sum(q["score"] for q in r["questions"].values()), 2)
    return results


def write_csv(results: list[dict], path: str | Path, roster: dict | None = None) -> None:
    roster = roster or {}
    qids = list(results[0]["questions"]) if results else []
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel reads Korean
        w = csv.writer(f)
        w.writerow(["student", "name", *qids, "total", "feedback"])
        for r in results:
            name = roster.get(r["student"], {}).get("name", "")
            fb = " / ".join(f"{q}: {v['feedback']}" for q, v in r["questions"].items() if v["feedback"])
            w.writerow([r["student"], name, *[r["questions"][q]["score"] for q in qids], r["total"], fb])


def common_mistakes(results: list[dict]) -> list[tuple[str, int]]:
    counter: Counter = Counter()
    for r in results:
        for qid, q in r["questions"].items():
            for fid, st in q.get("functions", {}).items():
                if st != "ok":
                    counter[f"{qid} · {fid} {'미구현' if st == 'missing' else '컴파일 오류'}"] += 1
            for c in q.get("checks", []):
                # checks blocked by a missing / non-compiling function are counted above
                if not c["passed"] and not c["reason"].endswith(("missing", "compile_error")):
                    counter[f"{qid} · {c.get('label', c['id'])} 출력 틀림"] += 1
    return counter.most_common(8)


_CSS = """
:root{--bg:#f5f6f8;--card:#fff;--ink:#1c2330;--mute:#5b6676;--line:#dde2ea;--ok:#1d7a4c;--okbg:#e4f4eb;
--part:#8f5600;--partbg:#fdf0d8;--bad:#b3261e;--badbg:#fbe6e4;--acc:#2f5fd0}
@media (prefers-color-scheme:dark){:root{--bg:#12151b;--card:#1a1f27;--ink:#e4e8ef;--mute:#98a3b3;--line:#2c3440;
--ok:#6fd3a0;--okbg:#173126;--part:#f0b960;--partbg:#33270f;--bad:#ff8a80;--badbg:#3a1a18;--acc:#7da2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.6 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;padding:24px 16px}
main{max-width:960px;margin:auto;display:grid;gap:20px}h1{margin:0;font-size:22px}
.sub,.miss{color:var(--mute);margin:0}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.stats{display:flex;flex-wrap:wrap;gap:18px}.stats b{font-size:20px}
.tw{overflow-x:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12px;color:var(--mute);letter-spacing:.03em}td.n{text-align:center;font-family:ui-monospace,monospace}
.full{color:var(--ok)}.part{background:var(--partbg);color:var(--part);font-weight:600}
.zero{background:var(--badbg);color:var(--bad);font-weight:600}td.fb{font-size:14px;min-width:280px}
.ov{font-size:11px;color:var(--acc);margin-left:4px}ol{margin:0;padding-left:20px}
"""


def write_html(results: list[dict], path: str | Path, title: str, roster: dict | None = None) -> None:
    roster = roster or {}
    qids = list(results[0]["questions"]) if results else []
    totals = [r["total"] for r in results]
    max_total = results[0]["max"] if results else 0
    avg = sum(totals) / len(totals) if totals else 0
    full = sum(1 for t in totals if t == max_total)

    def cls(score: float, mx: float) -> str:
        return "full" if score == mx else ("zero" if score == 0 else "part")

    rows = []
    for r in sorted(results, key=lambda r: roster.get(r["student"], {}).get("name", r["student"])):
        name = roster.get(r["student"], {}).get("name") or r["student"]
        cells = "".join(
            f'<td class="n {cls(q["score"], q["max"])}">{q["score"]:g}'
            f'{"<span class=ov>수정</span>" if q.get("overridden") else ""}</td>'
            for q in (r["questions"][qid] for qid in qids))
        fb = "<br>".join(html.escape(f"{qid}: {q['feedback']}") for qid, q in r["questions"].items() if q["feedback"])
        rows.append(f'<tr><td>{html.escape(name)}</td>{cells}'
                    f'<td class="n {cls(r["total"], r["max"])}">{r["total"]:g}</td><td class="fb">{fb}</td></tr>')
    mistakes = "".join(f"<li>{html.escape(k)} — {v}명</li>" for k, v in common_mistakes(results))
    head = "".join(f"<th>{html.escape(q)}</th>" for q in qids)
    page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>{_CSS}</style></head><body><main>
<header><h1>{html.escape(title)}</h1><p class="sub">자동 채점 결과 · LMS에 입력하기 전 검토용</p></header>
<section class="card stats"><span>채점 <b>{len(results)}</b>명</span><span>평균 <b>{avg:.2f}</b> / {max_total:g}</span>
<span>만점 <b>{full}</b>명</span></section>
<section class="card"><h2 style="margin:0 0 8px;font-size:16px">자주 틀린 항목</h2><ol>{mistakes or "<li>없음</li>"}</ol></section>
<section class="card tw"><table><thead><tr><th>학생</th>{head}<th>합계</th><th>피드백</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></section></main></body></html>"""
    Path(path).write_text(page, encoding="utf-8")
