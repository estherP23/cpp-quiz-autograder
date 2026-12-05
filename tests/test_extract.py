from autograder.extract import clean_answer, find_definitions, html_to_text, strip_line_numbers


def test_plain_code_comparisons_are_not_treated_as_html():
    code = "if (a < 0 && b > 1) { x = 1; }"
    assert html_to_text(code) == code


def test_html_answer_is_unescaped():
    assert html_to_text("<p>if (a &lt; b)</p><p>x++;</p>").strip() == "if (a < b)\nx++;"


def test_line_numbers_from_editor_are_removed():
    assert strip_line_numbers(" 1 int f() {\n 2   return 1;\n 3 }") == "int f() {\n  return 1;\n}"


def test_member_definition_is_found_and_main_is_ignored():
    code = clean_answer("""
    int String::length() const { return len - 1; }   // the answer
    int main() { String s("hi"); cout << s.length(); if (s.length()) { } }
    """)
    defs = find_definitions(code, "length", "String")
    assert len(defs) == 1
    assert defs[0].header == "int String::length() const"


def test_inline_definition_gets_class_qualifier_and_loses_default_args():
    code = clean_answer("""
    class Fraction {
    public:
        Fraction add(const Fraction& o, int k = 1) const { return Fraction(); }
    };""")
    (d,) = find_definitions(code, "add", "Fraction")
    assert d.header == "Fraction Fraction::add(const Fraction& o, int k) const"


def test_operator_assignment_keeps_its_name():
    code = "String& String::operator= (const String& s) { return *this; }"
    (d,) = find_definitions(code, r"operator\s*=(?!=)", "String")
    assert d.header.startswith("String& String::operator=")
    assert "(const String& s)" in d.header


def test_declarations_and_calls_are_not_definitions():
    code = "class A { int size() const; };\nvoid g() { a.size(); b->size(); }"
    assert find_definitions(code, "size", "A") == []
