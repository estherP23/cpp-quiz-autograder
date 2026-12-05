"""Turn a raw student answer (often HTML pasted into an LMS text box) into
compilable C++ function definitions.

Real answers are messy: HTML entities, line numbers copied from an editor,
whole files including main(), member functions written inline inside the
class body. The helpers here normalise all of that so a definition can be
dropped into the answer-key program.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

_TAG_BREAKS = re.compile(r"<br\s*/?>|</(?:p|div|li|pre|h\d)>", re.I)
_TAGS = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*)?/?>")
_LOOKS_HTML = re.compile(r"</?(?:p|br|div|span|pre|code|li|ul|ol)\b[^<>]*>|&(?:lt|gt|amp|nbsp);", re.I)
_LINE_NO = re.compile(r"^\s*\d{1,4}(?:[ \t]|$)")
_ACCESS = re.compile(r"^\s*(?:public|private|protected)\s*:\s*")


def html_to_text(answer: str) -> str:
    """Strip HTML tags/entities and normalise newlines and non-breaking spaces.

    Plain code is left alone: `a < b && c > d` must not be mistaken for a tag,
    so tags are only removed when the answer actually looks like HTML.
    """
    text = answer or ""
    if _LOOKS_HTML.search(text):
        text = _TAG_BREAKS.sub("\n", text)
        text = _TAGS.sub("", text)
        text = html.unescape(text)
    return text.replace("\u00a0", " ").replace("\r", "")


def strip_line_numbers(code: str) -> str:
    """Remove editor line numbers ("34 void f() {") if most lines carry one."""
    lines = code.split("\n")
    non_empty = [ln for ln in lines if ln.strip()]
    if not non_empty:
        return code
    numbered = sum(1 for ln in non_empty if _LINE_NO.match(ln))
    if numbered / len(non_empty) < 0.6:
        return code
    return "\n".join(_LINE_NO.sub("", ln, count=1) for ln in lines)


def strip_comments(code: str) -> str:
    """Remove // and /* */ comments while leaving string/char literals intact."""
    out, i, n = [], 0, len(code)
    while i < n:
        c = code[i]
        if c in "\"'":
            j = i + 1
            while j < n and code[j] != c and code[j] != "\n":
                j += 2 if code[j] == "\\" else 1
            out.append(code[i:j + 1])
            i = j + 1
        elif code.startswith("//", i):
            while i < n and code[i] != "\n":
                i += 1
        elif code.startswith("/*", i):
            end = code.find("*/", i + 2)
            i = n if end < 0 else end + 2
            out.append(" ")
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _match_brace(code: str, open_pos: int) -> int:
    """Index just past the '}' matching the '{' at open_pos (or len(code))."""
    depth, i, n = 0, open_pos, len(code)
    while i < n:
        c = code[i]
        if c in "\"'":
            j = i + 1
            while j < n and code[j] != c and code[j] != "\n":
                j += 2 if code[j] == "\\" else 1
            i = j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def remove_main(code: str) -> str:
    """Drop the body of int main() so only the student's own functions remain."""
    m = re.search(r"\bint\s+main\s*\([^)]*\)\s*\{", code)
    if not m:
        return code
    end = _match_brace(code, m.end() - 1)
    return code[:m.start()] + code[end:]


def clean_answer(answer: str) -> str:
    """HTML -> text, then drop line numbers, comments and main()."""
    code = strip_line_numbers(html_to_text(answer))
    return remove_main(strip_comments(code))


@dataclass
class Definition:
    header: str  # e.g. "int String::length() const"
    body: str    # "{ ... }"

    @property
    def text(self) -> str:
        return f"{self.header}\n{self.body}"


def find_definitions(code: str, name_pattern: str, class_name: str | None = None,
                     member: bool = True) -> list[Definition]:
    """Find every function *definition* whose name matches name_pattern.

    name_pattern is a regex for the function name only, e.g. r"length" or
    r"operator\\s*\\[\\s*\\]". Calls such as ``a.length()`` and declarations
    ending in ``;`` are ignored. When the definition was written inline inside
    the class body (no ``Class::`` prefix) and ``member`` is true, the
    qualifier is added so the definition can live outside the class.
    """
    pattern = re.compile(r"(?<![\w.>])(?:(\w+)\s*::\s*)?(" + name_pattern + r")\s*\(")
    found: list[Definition] = []
    pos = 0
    while True:
        m = pattern.search(code, pos)
        if not m:
            break
        pos = m.end()
        # balanced parameter list
        depth, i = 1, m.end()
        while i < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[i], 0)
            i += 1
        tail = re.match(r"\s*(const)?\s*(noexcept)?\s*(?::[^{;]*)?\{", code[i:])
        if not tail:
            continue
        open_brace = i + tail.end() - 1
        # header starts after the previous statement / block boundary
        start = max(code.rfind(ch, 0, m.start()) for ch in ";{}") + 1
        header = code[start:open_brace].strip()
        header = _ACCESS.sub("", header)
        header = re.sub(r"^(?:inline|virtual|friend)\s+", "", header)
        if not header or header.startswith(("if", "while", "for", "switch", "return")):
            continue
        name_at = header.rfind(m.group(2))
        before = re.sub(r"\w+\s*::\s*$", "", header[:name_at]).strip()
        if not before:
            # nothing in front of the name -> not a function definition with a return type
            continue
        if member and class_name and not m.group(1):
            header = header[:name_at] + f"{class_name}::" + header[name_at:]
        paren = header.find("(", header.rfind(m.group(2)) + len(m.group(2)))
        if paren >= 0:  # default arguments are not allowed on an out-of-class definition
            header = header[:paren] + re.sub(r"\s*=\s*[^,)]+(?=[,)])", "", header[paren:])
        end = _match_brace(code, open_brace)
        found.append(Definition(header=" ".join(header.split()), body=code[open_brace:end]))
        pos = end
    return found
