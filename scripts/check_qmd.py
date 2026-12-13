#!/usr/bin/env python3
"""Reads the QML that rmobsidian-3.29.qmd inserts the way qmldiff (the reMarkable's xovi loader) reads it.

qmldiff takes "//" anywhere outside a quoted string as the start of a comment to the end of the line, also inside a
JavaScript regular expression, where JavaScript does not. A "//" there cuts the line, the braces stop matching, and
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
            code = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", '""', line)
            k = code.find("//")
            if k > 0 and code[:k].strip() and re.search(r"[\\/]$", code[:k]):
                problems.append(f"line {n}: '//' inside code, read as a comment by qmldiff: {line.strip()}")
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
