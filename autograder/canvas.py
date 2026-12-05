"""Minimal Canvas LMS client for Classic Quizzes (standard library only).

Reading answers and writing scores go through different ids, which is easy to
get wrong:
  * answers come from the *assignment* submissions (submission_history[-1].submission_data)
  * scores are written to the *quiz submission* (quiz_submission_id, not user_id)

The token is read from the CANVAS_TOKEN environment variable and is never
written to disk by this tool.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request


class CanvasError(RuntimeError):
    pass


class Canvas:
    def __init__(self, base_url: str, token: str, timeout: float = 30):
        if not token:
            raise CanvasError("CANVAS_TOKEN is not set")
        self.base = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    # -- HTTP -----------------------------------------------------------------
    def _request(self, method: str, url: str, body: dict | None = None):
        if not url.startswith("http"):
            url = f"{self.base}/api/v1{url}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            **({"Content-Type": "application/json"} if data else {}),
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                text = resp.read().decode("utf-8")
                link = resp.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            raise CanvasError(f"{method} {url} -> HTTP {e.code}: {e.read()[:200]!r}") from None
        if text.startswith("while(1);"):  # Canvas XSSI guard
            text = text[len("while(1);"):]
        return (json.loads(text) if text else None), link

    def get(self, path: str, **params):
        query = urllib.parse.urlencode(params, doseq=True)
        url = path + ("?" + query if query else "")
        items, link = self._request("GET", url)
        if not isinstance(items, list):
            return items
        # follow rel="next" pagination
        while True:
            nxt = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
            if not nxt:
                return items
            more, link = self._request("GET", nxt.group(1))
            items.extend(more)

    def put(self, path: str, body: dict):
        return self._request("PUT", path, body)[0]

    # -- Classic quizzes --------------------------------------------------------
    def quiz_id(self, course: int, assignment: int) -> int:
        a = self.get(f"/courses/{course}/assignments/{assignment}")
        if not a.get("quiz_id"):
            raise CanvasError(f"assignment {assignment} is not a Classic Quiz")
        return a["quiz_id"]

    def questions(self, course: int, quiz: int) -> list[dict]:
        return self.get(f"/courses/{course}/quizzes/{quiz}/questions", per_page=100)

    def answers(self, course: int, assignment: int) -> list[dict]:
        """One dict per submitted student: user, answers {question_id: html}."""
        subs = self.get(f"/courses/{course}/assignments/{assignment}/submissions",
                        **{"include[]": ["submission_history", "user"], "per_page": 100})
        out = []
        for s in subs:
            history = s.get("submission_history") or []
            data = history[-1].get("submission_data") if history else None
            if not data:
                continue  # not submitted
            out.append({"user_id": s["user_id"], "name": (s.get("user") or {}).get("name", ""),
                        "login_id": (s.get("user") or {}).get("login_id", ""),
                        "answers": {str(d["question_id"]): d.get("text") or "" for d in data}})
        return out

    def quiz_submissions(self, course: int, quiz: int) -> list[dict]:
        res = self.get(f"/courses/{course}/quizzes/{quiz}/submissions", per_page=100)
        return res["quiz_submissions"] if isinstance(res, dict) else res

    def set_scores(self, course: int, quiz: int, quiz_submission_id: int, attempt: int,
                   scores: dict[str, tuple[float, str]]) -> dict:
        """scores: {question_id: (score, comment)}; an empty comment clears it."""
        body = {"quiz_submissions": [{"attempt": attempt, "questions": {
            str(qid): {"score": sc, "comment": cm} for qid, (sc, cm) in scores.items()}}]}
        return self.put(f"/courses/{course}/quizzes/{quiz}/submissions/{quiz_submission_id}", body)
