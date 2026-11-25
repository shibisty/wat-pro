"""
Check src/translations/*.json against en.json (the reference):
missing keys, extra keys, mismatched {placeholders}, and values that are
identical to English (probably untranslated).

    python tools/check_translations.py            # summary for every language
    python tools/check_translations.py ru de -v   # details for selected languages

Exit code 1 if any language has missing keys or placeholder mismatches.
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TR_DIR = os.path.join(ROOT, "src", "translations")
# str.format fields only: {name}, {count:d}, {0} — not literal JSON like {"a": 1}
PLACEHOLDER = re.compile(r"\{(?:[A-Za-z_][A-Za-z0-9_]*|\d+)(?:![rsa])?(?::[^{}]*)?\}")
# keys whose English value is legitimately reused as-is (brand names, tech terms)
SAME_OK = {"tab_localstorage"}


def load(code):
    with open(os.path.join(TR_DIR, f"{code}.json"), encoding="utf-8") as f:
        return json.load(f)


def main(argv):
    verbose = "-v" in argv
    codes = [a for a in argv if not a.startswith("-")]
    ref = load("en")
    if not codes:
        codes = sorted(f[:-5] for f in os.listdir(TR_DIR) if f.endswith(".json") and f != "en.json")
    failed = False
    for code in codes:
        data = load(code)
        missing = [k for k in ref if k not in data]
        extra = [k for k in data if k not in ref]
        bad_ph = [k for k in ref if k in data
                  and sorted(PLACEHOLDER.findall(str(ref[k]))) != sorted(PLACEHOLDER.findall(str(data[k])))]
        same = [k for k in ref if k in data and k not in SAME_OK
                and data[k] == ref[k] and re.search(r"[A-Za-z]{3,}", str(ref[k]))]
        status = "OK " if not (missing or bad_ph) else "ERR"
        failed |= bool(missing or bad_ph)
        print(f"{status} {code:5} missing={len(missing):3} extra={len(extra):3} "
              f"placeholders={len(bad_ph):3} same_as_en={len(same):3}")
        if verbose:
            for title, items in (("missing", missing), ("extra", extra),
                                 ("placeholders", bad_ph), ("same_as_en", same)):
                for k in items:
                    print(f"      {title}: {k} = {data.get(k, ref.get(k))!r}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
