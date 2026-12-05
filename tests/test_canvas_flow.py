"""End-to-end fetch -> grade -> upload against a fake Canvas server."""
import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest

from autograder.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "fraction"
TOKEN = "test-token"


class FakeCanvas:
    def __init__(self):
        good = (EXAMPLE / "submissions" / "student01.cpp").read_text()
        bad = (EXAMPLE / "submissions" / "student02.cpp").read_text()
        self.users = {101: ("Kim", good), 102: ("Lee", None), 103: ("Park", bad)}
        self.qsubs = {101: {"id": 901, "user_id": 101, "attempt": 1, "score": None, "workflow_state": "pending_review"},
                      102: {"id": 902, "user_id": 102, "attempt": 1, "score": None, "workflow_state": "untaken"},
                      103: {"id": 903, "user_id": 103, "attempt": 1, "score": None, "workflow_state": "pending_review"}}
        self.puts: list[tuple[int, dict]] = []
        self.dropped_once = False  # simulate a PUT that returns 200 but is not applied

    def submission(self, uid):
        name, answer = self.users[uid]
        history = [{"submission_data": [{"question_id": 11, "text": answer}]}] if answer else [{}]
        return {"user_id": uid, "user": {"name": name, "login_id": f"2026{uid}"}, "submission_history": history}


@pytest.fixture()
def canvas():
    state = FakeCanvas()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, obj, link=None):
            body = ("while(1);" + json.dumps(obj)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            if link:
                self.send_header("Link", link)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            assert self.headers["Authorization"] == f"Bearer {TOKEN}"
            url = urlparse(self.path)
            base = f"http://{self.headers['Host']}"
            if url.path == "/api/v1/courses/1/assignments/2":
                return self.reply({"id": 2, "quiz_id": 3})
            if url.path == "/api/v1/courses/1/quizzes/3/questions":
                return self.reply([{"id": 11, "position": 1}])
            if url.path == "/api/v1/courses/1/assignments/2/submissions":
                if "page=2" in (url.query or ""):
                    return self.reply([state.submission(103)])
                nxt = f'<{base}/api/v1/courses/1/assignments/2/submissions?page=2>; rel="next"'
                return self.reply([state.submission(101), state.submission(102)], link=nxt)
            if url.path == "/api/v1/courses/1/quizzes/3/submissions":
                return self.reply({"quiz_submissions": list(state.qsubs.values())})
            self.send_error(404)

        def do_PUT(self):
            assert self.headers["Authorization"] == f"Bearer {TOKEN}"
            qsid = int(self.path.rstrip("/").rsplit("/", 1)[1])
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state.puts.append((qsid, body))
            sub = next(s for s in state.qsubs.values() if s["id"] == qsid)
            if qsid == 903 and not state.dropped_once:
                state.dropped_once = True
            else:
                sub["score"] = sum(q["score"] for q in body["quiz_submissions"][0]["questions"].values())
                sub["workflow_state"] = "complete"
            self.reply({"quiz_submissions": [sub]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield state, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not installed")
def test_fetch_grade_upload(canvas, tmp_path, monkeypatch, capsys):
    state, url = canvas
    monkeypatch.setenv("CANVAS_TOKEN", TOKEN)
    work = tmp_path / "week"
    main(["fetch", "--base-url", url, "--course", "1", "--assignment", "2", "--out", str(work)])
    files = sorted(p.name for p in (work / "submissions").iterdir())
    assert files == ["101__q1.html", "103__q1.html"]  # 102 never submitted; page 2 was followed
    roster = json.loads((work / "roster.json").read_text())
    assert roster["103"]["quiz_submission_id"] == 903

    rubric = EXAMPLE / "rubric.json"
    main(["grade", "--rubric", str(rubric), "--submissions", str(work / "submissions"),
          "--out", str(work / "results.jsonl")])

    main(["upload", "--results", str(work / "results.jsonl"), "--roster", str(work / "roster.json")])
    assert state.puts == []  # dry run by default
    assert "DRY RUN" in capsys.readouterr().out

    main(["upload", "--results", str(work / "results.jsonl"), "--roster", str(work / "roster.json"), "--yes"])
    assert state.qsubs[101]["score"] == 10 and state.qsubs[103]["score"] == 8.5
    assert all(state.qsubs[u]["workflow_state"] == "complete" for u in (101, 103))
    sent = {qsid: body for qsid, body in state.puts}
    assert sent[901]["quiz_submissions"][0]["questions"]["11"]["comment"] == ""  # full marks -> no comment
    assert "1/-2" in sent[903]["quiz_submissions"][0]["questions"]["11"]["comment"]
    assert [q for q, _ in state.puts].count(903) == 2  # the dropped update was detected and resent
