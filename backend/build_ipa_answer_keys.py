"""
build_ipa_answer_keys.py

One-time (re-runnable) migration script that walks question_bank.json and
converts every plaintext question from a bare string into an object that
carries both the plaintext and its phonetic alphabet (IPA) answer key:

    "Ana lava la taza."
        becomes
    {
        "text": "Ana lava la taza.",
        "ipa": {
            "latam_stressed": "ˈanalˈabalatˈasa",   <- canonical answer key, shown to students
            "latam": "analabalatasa",                <- what /checkPronunciation grades against for latam/mexico
            "spain": "analabalataθa",
            "argentina": "analabalatasa",
            "puerto_rico": "analabalatasa"
        }
    }

Why precompute instead of transliterating at request time (as
pronunciationChecking.py already does)?
  - The plaintext + IPA pair becomes reviewable/auditable data instead of a
    hidden side effect of code.
  - The frontend can show students the "answer key" without a round trip.
  - The grading path in pronunciationChecking.py is UNCHANGED: it still
    transliterates live per-dialect for alignment against Azure's per-phoneme
    output, since it needs the full ipaMapping object graph (ortho_letter,
    syllable boundaries, etc.), not just a flat IPA string. The stored "ipa"
    field here is a parallel, human-facing answer key + a convenience cache
    for the decision-tree feedback module.

Run:
    python3 build_ipa_answer_keys.py question_bank.json question_bank.json
    (in place is safe - it's idempotent; re-running on an already-migrated
    file leaves already-migrated entries untouched)
"""

import json
import sys
from pathlib import Path

import ipaTransliteration as epi

DIALECTS = ("latam", "spain", "argentina", "puerto_rico")


def ipa_for_dialect(text: str, dialect: str) -> str:
    sm = epi.sentenceMapping(text)
    if dialect == "spain":
        sm.transliterate_eu()
    elif dialect == "argentina":
        sm.transliterate_rio()
    elif dialect == "puerto_rico":
        sm.transliterate_pr()
    else:
        sm.transliterate_latam()
    return sm.get_ipa()


def ipa_stressed_latam(text: str) -> str:
    sm = epi.sentenceMapping(text)
    sm.transliterate_stress()
    return sm.get_ipa()


def build_answer_key(text: str) -> dict:
    key = {"latam_stressed": ipa_stressed_latam(text)}
    for dialect in DIALECTS:
        key[dialect] = ipa_for_dialect(text, dialect)
    return key


def migrate_question(question):
    """Turn a bare string into {"text", "ipa"}. Leave already-migrated
    entries (already a dict with "text") alone, but backfill "ipa" if it's
    missing so re-running the script is safe."""
    if isinstance(question, dict):
        if "ipa" not in question and "text" in question:
            question["ipa"] = try_build_answer_key(question["text"])
        return question

    text = question.strip()
    return {"text": text, "ipa": try_build_answer_key(text)}


def try_build_answer_key(text: str):
    try:
        return build_answer_key(text)
    except Exception as exc:  # noqa: BLE001 - report and continue
        print(f"WARNING: could not build IPA answer key for: {text!r} ({exc})")
        return None


def migrate(node):
    """Recursively walk the question bank. A "leaf" list is one whose items
    are strings or already-migrated question dicts (as opposed to a list of
    dicts representing nested categories, which doesn't occur in this file,
    but we guard for it anyway)."""
    if isinstance(node, dict):
        return {k: migrate(v) for k, v in node.items()}

    if isinstance(node, list):
        if not node:
            return node
        if isinstance(node[0], str) or (
            isinstance(node[0], dict) and "text" in node[0]
        ):
            return [migrate_question(q) for q in node]
        return [migrate(item) for item in node]

    return node


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("question_bank.json")
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src

    with src.open("r", encoding="utf-8") as f:
        bank = json.load(f)

    migrated = migrate(bank)

    with dst.open("w", encoding="utf-8") as f:
        json.dump(migrated, f, ensure_ascii=False, indent=2)

    print(f"Migrated question bank written to {dst}")


if __name__ == "__main__":
    main()
