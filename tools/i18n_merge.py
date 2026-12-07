"""
Merge new translations into the program and the launcher.

    python tools/i18n_merge.py <code> <file.json> [<code> <file.json> ...]

<file.json> is a flat {key: text} object with keys of src/translations/en.json
and/or launcher/translations/en.json. Each value must keep the English
{placeholders} (and {{name}} variable syntax) exactly; a language that
fails is not written. Writes src/translations/<code>.json and
launcher/translations/<code>.json in en.json's key order (the launcher file
holds only the launcher's keys, taken from the program's file where shared).
A new language code creates both files.
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "translations")
LAUNCHER = os.path.join(ROOT, "launcher", "translations")
PLACEHOLDER = re.compile(r"\{(?:[A-Za-z_][A-Za-z0-9_]*|\d+)(?:![rsa])?(?::[^{}]*)?\}")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _write(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def check(new, ref):
    problems = []
    for k, v in new.items():
        if k not in ref:
            problems.append(f"unknown key {k}")
            continue
        if not isinstance(v, str) or not v.strip():
            problems.append(f"{k}: empty")
            continue
        if sorted(PLACEHOLDER.findall(ref[k])) != sorted(PLACEHOLDER.findall(v)):
            problems.append(f"{k}: placeholders {PLACEHOLDER.findall(ref[k])} != {PLACEHOLDER.findall(v)}")
        if ref[k].count("{{") != v.count("{{"):
            problems.append(f"{k}: {{{{ }}}} count differs")
    return problems


def merge(code, new):
    src_en, l_en = _load(os.path.join(SRC, "en.json")), _load(os.path.join(LAUNCHER, "en.json"))
    ref = dict(src_en, **l_en)
    problems = check(new, ref)
    if problems:
        return problems
    src_path, l_path = os.path.join(SRC, f"{code}.json"), os.path.join(LAUNCHER, f"{code}.json")
    src_cur, l_cur = _load(src_path), _load(l_path)
    pool = dict(l_cur, **src_cur)
    pool.update(new)
    # Keys the file already has but en.json lacks are kept (after the en keys)
    # and reported: dropping them silently loses translations the code may use.
    stray = [k for k in src_cur if k not in src_en]
    if stray:
        print(f"WARN {code}: kept keys missing from en.json: {', '.join(stray)}")
    out = {k: pool[k] for k in src_en if k in pool}
    out.update((k, src_cur[k]) for k in stray)
    _write(src_path, out)
    l_stray = [k for k in l_cur if k not in l_en]
    l_out = {k: pool[k] for k in l_en if k in pool}
    l_out.update((k, l_cur[k]) for k in l_stray)
    _write(l_path, l_out)
    return []


def main(argv):
    failed = False
    for code, path in zip(argv[::2], argv[1::2]):
        with open(path, encoding="utf-8") as f:
            new = json.load(f)
        problems = merge(code, new)
        if problems:
            failed = True
            print(f"ERR {code}: " + "; ".join(problems[:10]))
        else:
            print(f"OK  {code}: {len(new)} strings")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
