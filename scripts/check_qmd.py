#!/usr/bin/env python3
"""Reads the QML that rmobsidian-3.29.qmd inserts the way qmldiff (the reMarkable's xovi loader) reads it.

qmldiff takes "//" anywhere outside a quoted string as the start of a comment to the end of the line, also inside a
JavaScript regular expression, where JavaScript does not. It also ends a property's value where an identifier follows
")" or "}", so "onX: if (a) b()" is cut after the condition; a handler that is a statement needs braces. A "//" there cuts the line, the braces stop matching, and
the reMarkable drops the whole file ("expected Directive keyword, got Identifier"). This finds that, and if qmlformat
is installed, also has Qt parse the inserted QML as qmldiff passes it on.

    python3 scripts/check_qmd.py remarkable/rmobsidian-3.29.qmd
"""
import re
import shutil
import subprocess
import sys
import tempfile


def qmldiff_view(code):
    """The code as qmldiff tokenizes it: strings kept, "//" comments turned into /* */ ones."""
    out, i, n = [], 0, len(code)
    while i < n:
        c = code[i]
        if c in "\"'`":
            j = i + 1
            while j < n and code[j] != c:
                j += 2 if code[j] == "\\" else 1
            out.append(code[i:j + 1])
            i = j + 1
        elif code.startswith("//", i):
            j = code.find("\n", i)
            j = n if j < 0 else j
            out.append("/*" + code[i + 2:j].replace("*/", "* /") + "*/")
            i = j
        elif code.startswith("/*", i):
            j = code.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(code[i:j])
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


TOKEN = re.compile(r"""(?P<ws>[ \t\r]+)|(?P<nl>\n)|(?P<lc>//[^\n]*)|(?P<bc>/\*.*?\*/)|(?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|(?P<num>\d[\d.]*)|(?P<id>[A-Za-z_$][\w$]*)|(?P<sym>.)""", re.S)


def tokens(code):
    return [(m.lastgroup, m.group(), m.start()) for m in TOKEN.finditer(code)]


def group_end(toks, i):
    """Index after the bracket group that starts at toks[i]."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = [pairs[toks[i][1]]]
    i += 1
    while i < len(toks) and stack:
        kind, text, _ = toks[i]
        if kind == "sym" and text in pairs:
            stack.append(pairs[text])
        elif kind == "sym" and text == stack[-1]:
            stack.pop()
        i += 1
    return i


def qmldiff_value_end(toks, i):
    """Where qmldiff's read_value stops reading a property's value that starts at toks[i] (its parser.rs)."""
    blank = ("ws", "nl", "lc", "bc")
    while i < len(toks) and toks[i][0] in blank:
        i += 1
    last = None
    if i < len(toks) and toks[i][1] in "([{" and toks[i][0] == "sym":
        j = group_end(toks, i)
        last, i = ("sym", toks[j - 1][1]), j
    elif i < len(toks) and toks[i][0] == "id":
        while i + 2 < len(toks) and toks[i + 1][1] == "." and toks[i + 2][0] == "id":
            i += 2
        last, i = ("id", toks[i][1]), i + 1
    while i < len(toks):
        while i < len(toks) and toks[i][0] in blank:
            i += 1
        if i >= len(toks):
            return i
        kind, text, _ = toks[i]
        if kind == "id" or (kind == "sym" and text in "};,"):
            if last is not None and not (last[0] == "id" and last[1] in ("new", "instanceof")):
                if last[0] != "sym" or last[1] in "})];":
                    return i
        if kind == "sym" and text in "([{":
            j = group_end(toks, i)
            last, i = ("sym", toks[j - 1][1]), j
            continue
        last, i = (kind, text), i + 1
    return i


def js_value_end(toks, i):
    """Where the value really ends: the first line end outside brackets after a token that can end an expression."""
    blank = ("ws", "lc", "bc")
    last = None
    while i < len(toks):
        kind, text, _ = toks[i]
        if kind == "sym" and text in "([{":
            i = group_end(toks, i)
            last = ("sym", ")")
            continue
        if kind == "nl":
            if last is not None and not (last[0] == "sym" and last[1] in "+-*/%?:&|=!<>,.") and not (last[0] == "id" and last[1] in ("new", "instanceof", "typeof")):
                return i
        elif kind not in blank:
            last = (kind, text)
        i += 1
    return i


def cut_values(block):
    """Property values qmldiff would end before their end."""
    toks = tokens(block)
    cut = []
    for i, (kind, text, pos) in enumerate(toks):
        if kind != "sym" or text != ":" or i == 0:
            continue
        # a property assignment: "name:" at the start of its line ("on...", "a.b", "property type name")
        j = i - 1
        while j >= 0 and toks[j][0] == "ws":
            j -= 1
        line_start = block.rfind("\n", 0, pos) + 1
        head = block[line_start:pos].strip()
        if not re.fullmatch(r"(property\s+\w+\s+)?[A-Za-z_][\w.]*", head) or head in ("case", "default"):
            continue
        a, b = qmldiff_value_end(toks, i + 1), js_value_end(toks, i + 1)
        rest = "".join(t[1] for t in toks[a:b] if t[0] not in ("ws", "nl", "lc", "bc"))
        if a < b and rest:
            cut.append((block[:pos].count("\n"), head, rest))
    return cut


def main(path):
    text = open(path, encoding="utf-8").read()
    problems = []
    for start in [m.end() for m in re.finditer(r"INSERT \{", text)]:
        depth, i = 1, start
        view = qmldiff_view(text[start:])
        # the block as qmldiff sees it ends at the brace that closes it
        for i, c in enumerate(view):
            depth += {"{": 1, "}": -1}.get(c, 0) if not view[:i].endswith("\\") else 0
            if depth == 0:
                break
        block = view[:i]
        stripped = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
        stripped = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`", '""', stripped)
        if stripped.count("{") != stripped.count("}"):
            problems.append("the braces of an INSERT block do not match as qmldiff reads it")
        for n, line in enumerate(text[start:].split("\n"), text[:start].count("\n") + 1):
            # qmldiff ends a property's value where an identifier follows ")" or "}", so a handler that is a bare
            # statement ("onX: if (a) b()") is cut after its condition: a handler that is a statement needs braces
            if re.match(r"\s*[A-Za-z_][\w.]*\s*:\s*(if|for|while|switch|return|var|let|const|try|do)\b", line):
                problems.append(f"line {n}: a handler that is a statement needs braces for qmldiff: {line.strip()}")
            code = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", '""', line)
            k = code.find("//")
            if k > 0 and code[:k].strip() and re.search(r"[\\/]$", code[:k]):
                problems.append(f"line {n}: '//' inside code, read as a comment by qmldiff: {line.strip()}")
        first = text[:start].count("\n") + 1
        for line, head, rest in cut_values(text[start:start + len(block)]):
            problems.append(f"line {first + line}: qmldiff ends the value of {head} early, leaving: {rest[:60]}")
        qmlformat = shutil.which("qmlformat")
        if qmlformat:
            with tempfile.NamedTemporaryFile("w", suffix=".qml", delete=False) as f:
                f.write("import QtQuick\nimport QtQuick.Layouts\nItem {\n ColumnLayout {\n" + block + "\n }\n}\n")
            r = subprocess.run([qmlformat, f.name], capture_output=True, text=True)
            if r.returncode != 0:
                problems.append("qmlformat cannot parse the INSERT block as qmldiff passes it on:\n" + r.stderr.strip())
    for p in problems:
        print(p)
    print("qmd: ok" if not problems else f"qmd: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "remarkable/rmobsidian-3.29.qmd"))
