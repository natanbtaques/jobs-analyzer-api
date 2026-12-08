"""Compile JavaScript regex sources with JavaScript (non-`u` flag) semantics.

The scoring rules are ported verbatim from TypeScript. Python and JS disagree on a few escapes:
- JS `\\b`, `\\w`, `\\d` are ASCII-only, so `á` is not a word character ("bogotá\\b" never matches before a space).
- JS `\\s` is a fixed Unicode set (NBSP included); Python's differs on a few control characters.
- JS `$` without the `m` flag is end of input; Python's `$` also matches before a trailing newline.
- JS `.` excludes \\n, \\r, \\u2028, \\u2029; Python's only excludes \\n.
- Variable-length lookbehind (used by the years-of-experience rule) needs the `regex` package.
"""

import regex

_WORD = "A-Za-z0-9_"
_JS_SPACE = "\\t\\n\\x0b\\x0c\\r \\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
# (?-i:...) keeps case-insensitive matching from folding non-ASCII letters (e.g. the Kelvin sign) into [A-Za-z]
_BOUNDARY = f"(?-i:(?:(?<=[{_WORD}])(?![{_WORD}])|(?<![{_WORD}])(?=[{_WORD}])))"
_NON_BOUNDARY = f"(?-i:(?:(?<=[{_WORD}])(?=[{_WORD}])|(?<![{_WORD}])(?![{_WORD}])))"

_OUTSIDE_CLASS = {
    "b": _BOUNDARY,
    "B": _NON_BOUNDARY,
    "d": "[0-9]",
    "D": "[^0-9]",
    "w": f"(?-i:[{_WORD}])",
    "W": f"(?-i:[^{_WORD}])",
    "s": f"[{_JS_SPACE}]",
    "S": f"[^{_JS_SPACE}]",
}
_INSIDE_CLASS = {"d": "0-9", "w": _WORD, "s": _JS_SPACE}


def translate(source: str) -> str:
    out: list[str] = []
    in_class = False
    i = 0
    while i < len(source):
        char = source[i]
        if char == "\\" and i + 1 < len(source):
            escaped = source[i + 1]
            table = _INSIDE_CLASS if in_class else _OUTSIDE_CLASS
            out.append(table.get(escaped, char + escaped))
            i += 2
            continue
        if in_class:
            if char == "]":
                in_class = False
            out.append(char)
        elif char == "[":
            in_class = True
            out.append(char)
            if source.startswith("^", i + 1):
                out.append("^")
                i += 1
        elif char == "$":
            out.append("\\Z")
        elif char == ".":
            out.append("[^\\n\\r\\u2028\\u2029]")
        else:
            out.append(char)
        i += 1
    return "".join(out)


def js_re(source: str, flags: str = "i") -> regex.Pattern[str]:
    """Compile a JS regex source (the text between the slashes) with the given JS flags."""
    unsupported = set(flags) - {"i"}
    if unsupported:
        raise ValueError(f"Unsupported JS regex flags: {sorted(unsupported)}")
    py_flags = regex.V0 | (regex.IGNORECASE if "i" in flags else 0)
    return regex.compile(translate(source), py_flags)
