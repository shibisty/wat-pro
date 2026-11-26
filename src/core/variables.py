"""
String variables in scenarios, Postman-style: {{name}} anywhere in a step
(its JS, the expected result, the selector to wait for, the values of a
Chrome Recorder step) and in the start URL is replaced with the value from
the active variable group before the step runs.

    {{name}}        the value as is            location.href = '{{base_url}}/login'
    {{json:name}}   a JS/JSON string literal   input.value = {{json:password}}
                    (quotes and escapes done — safe for any value)

A name not defined in the group is left untouched (and reported), so a
page's own "{{ }}" templates aren't damaged. Names: letters, digits, _ . -
A step can also store its result into a variable ("save_as"), visible to
the following steps of the same run only.
"""

import json
import re

NAME = r"[A-Za-z_][A-Za-z0-9_.\-]*"
PATTERN = re.compile(r"\{\{\s*(json:)?\s*(" + NAME + r")\s*\}\}")
NAME_RE = re.compile(r"^" + NAME + r"$")


def is_valid_name(name: str) -> bool:
    return bool(name) and bool(NAME_RE.match(name))


def substitute(text, values: dict, missing: set = None):
    """Returns text with {{...}} replaced; names not in `values` are added to
    `missing` (when given) and left as they are."""
    if not isinstance(text, str) or "{{" not in text:
        return text

    def repl(m):
        as_json, name = m.group(1), m.group(2)
        if name not in values:
            if missing is not None:
                missing.add(name)
            return m.group(0)
        value = "" if values[name] is None else str(values[name])
        return json.dumps(value, ensure_ascii=False) if as_json else value

    return PATTERN.sub(repl, text)


def substitute_deep(obj, values: dict, missing: set = None):
    """substitute() in every string of a JSON-like structure (copies it)."""
    if isinstance(obj, str):
        return substitute(obj, values, missing)
    if isinstance(obj, list):
        return [substitute_deep(x, values, missing) for x in obj]
    if isinstance(obj, dict):
        return {k: substitute_deep(v, values, missing) for k, v in obj.items()}
    return obj


def names_in(text) -> set:
    """Variable names a text refers to."""
    if not isinstance(text, str):
        return set()
    return {m.group(2) for m in PATTERN.finditer(text)}


STEP_FIELDS = ("js", "expected", "wait_for_selector", "recorder_steps")


def resolve_step(step: dict, values: dict, missing: set = None) -> dict:
    """A copy of the step with variables substituted in the fields that run."""
    out = dict(step)
    for field in STEP_FIELDS:
        if field in out:
            out[field] = substitute_deep(out[field], values, missing)
    return out
