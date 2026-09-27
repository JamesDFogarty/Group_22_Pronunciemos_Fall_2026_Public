"""
pronunciationFeedback.py

Deterministic decision tree that turns the per-phoneme output already
produced by pronunciationChecking.py (correct_pronunciation_azure /
compare_strings) into a coaching tip, with NO LLM call involved.

INPUT SHAPE
-----------
`output` is the list pronunciationChecking.py already returns:

    [ortho_letter, "True"/"False" (pronounced_correctly),
     "True"/"False" (stressed_correctly), ipa_letter]

The 4th field (ipa_letter) is the EXPECTED IPA symbol for that position
(added alongside the existing 3 fields so any older caller reading
indices 0-2 keeps working unchanged). Azure's Pronunciation Assessment API
only returns an accuracy score per reference phoneme - it does not tell us
what the student actually produced instead - so the decision tree reasons
about *which expected sound* was missed, using the orthographic letter and
surrounding context (previous/next phoneme) as tie-breakers, rather than
trying to guess the substituted sound.

HOW IT WORKS
------------
1. Parse the flat list back into per-position error/stress flags.
2. Classify every mispronounced position into one fixed phonetic category
   (trilled r, tapped r, ene, jota, ceceo, sheismo, stop/fricative b-d-g,
   vowel purity, glide, sibilant s, generic) using ipa symbol + context.
3. Tally categories, pick the most frequent as the "headline" issue.
4. Look up a canned, editable feedback template for that category.
5. If there are no phoneme errors but there are stress errors, give a
   stress-specific tip instead.
6. If nothing is wrong, return the perfect-score tip.

Every step is deterministic: same input always produces the same output,
which is what you need for tests / analytics, unlike an LLM call.

EXTENDING THE TREE
------------------
Add or edit entries in CATEGORY_TIPS to change wording. Add branches to
classify_position() to recognize new phoneme categories.
"""

from collections import Counter

try:
    from pronunciationChecking import is_vowel_ipa
except ImportError:  # pragma: no cover - fallback if imported standalone
    def is_vowel_ipa(ipa_char):
        vowels = {
            "i", "y", "ɨ", "ʉ", "ɯ", "u", "ɪ", "ʏ", "ʊ", "e", "ø", "ɘ", "ɵ",
            "ɤ", "o", "e̞", "ø̞", "ə", "ɤ̞", "o̞", "ɛ", "œ", "ɜ", "ɞ", "ʌ",
            "ɔ", "æ", "ɐ", "a", "ɶ", "ä", "ɑ", "ɒ",
        }
        return ipa_char in vowels


# ---------------------------------------------------------------------------
# 1. Canned feedback templates, one per phonetic category.
#    {word} is filled in with the orthographic word the error occurred in,
#    when it can be determined; otherwise the {word} clause is dropped.
# ---------------------------------------------------------------------------
CATEGORY_TIPS = {
    "trilled_r": (
        "Try vibrating the tip of your tongue against the roof of your "
        "mouth for the rolled '{sound}'{word_clause}, like a little motor. "
        "Use just the tip of your tongue, not your throat."
    ),
    "tap_r": (
        "The soft '{sound}'{word_clause} is a single quick tap of your "
        "tongue against the roof of your mouth, like the 'dd' in the "
        "English word 'ladder'. Don't roll it or hold it out."
    ),
    "enye": (
        "For the '{sound}'{word_clause}, press the middle of your tongue "
        "against the roof of your mouth, like the 'ny' in 'canyon'. It's "
        "one single sound, not 'n' plus 'y'."
    ),
    "jota": (
        "The '{sound}'{word_clause} is made by pushing air through "
        "friction at the back of your throat, stronger than the English "
        "'h'."
    ),
    "ceceo": (
        "In this dialect, the '{sound}'{word_clause} sounds like the "
        "English 'th' in 'think', with your tongue between your teeth."
    ),
    "sheismo": (
        "In this dialect, the '{sound}'{word_clause} sounds like the "
        "English 'sh' in 'shoe'."
    ),
    "ch_sound": (
        "The '{sound}'{word_clause} is one quick burst of air, like in "
        "the English word 'chip', not a soft 's' or 'sh'."
    ),
    "yeismo": (
        "The '{sound}'{word_clause} sounds like the English 'y' in "
        "'yes', a short, soft sound."
    ),
    "stop_consonant": (
        "Between vowels, the '{sound}'{word_clause} softens: don't fully "
        "close your lips or tongue, let a little air through, like a "
        "relaxed version of the sound."
    ),
    "stop_consonant_initial": (
        "The '{sound}'{word_clause} does close fully at the start of a "
        "word, but without the puff of air English uses. Keep it soft "
        "and direct."
    ),
    "unaspirated_stop": (
        "The '{sound}'{word_clause} shouldn't carry the puff of air it "
        "would in English. Try saying it in front of your hand and "
        "notice that almost no air comes out, unlike in English."
    ),
    "l_sound": (
        "The '{sound}'{word_clause} is made with the tip of your tongue "
        "touching just behind your upper front teeth, a clear, light "
        "sound - not the darker, heavier 'l' English uses at the end of "
        "words."
    ),
    "m_sound": (
        "The '{sound}'{word_clause} is made by closing your lips fully "
        "and letting the sound out through your nose, like a short hum."
    ),
    "n_sound": (
        "The '{sound}'{word_clause} is made with the tip of your tongue "
        "touching just behind your upper front teeth, not in the middle "
        "of the roof of your mouth."
    ),
    "f_sound": (
        "The '{sound}'{word_clause} is made with your lower lip touching "
        "your upper teeth, letting air out without using your voice, "
        "like a soft puff of air."
    ),
    "x_ks_sound": (
        "The '{sound}'{word_clause} sounds like 'ks': a quick 'k' "
        "immediately followed by an 's', without aspirating the 'k'."
    ),
    "vowel_purity": (
        "The '{sound}'{word_clause} should be pure and short: don't "
        "stretch it out or turn it into a diphthong the way English does "
        "(for example, 'o' isn't 'oh-oo')."
    ),
    "glide": (
        "The '{sound}'{word_clause} should be said quickly, blending "
        "into a single syllable rather than two separate sounds."
    ),
    "sibilant_s": (
        "The '{sound}'{word_clause} should be a clear, steady hiss - "
        "don't breathe it into an 'h' sound."
    ),
    "general": (
        "The '{sound}'{word_clause} wasn't quite right. Repeat the word "
        "slowly, sounding out each letter before saying it again at "
        "normal speed."
    ),
    "stress": (
        "Check the stress on the word{word_clause}: make sure you're "
        "emphasizing the correct syllable instead of the one you said."
    ),
    "perfect": "Perfect!",
}


# ---------------------------------------------------------------------------
# 2. Classification rules: expected ipa symbol (+ context) -> category.
# ---------------------------------------------------------------------------
def _is_intervocalic(entries, i):
    prev_ipa = entries[i - 1][3] if i > 0 else ""
    next_ipa = entries[i + 1][3] if i + 1 < len(entries) else ""
    return bool(prev_ipa) and bool(next_ipa) and is_vowel_ipa(prev_ipa[0]) and is_vowel_ipa(next_ipa[0])


def classify_position(entries, i, dialect):
    ortho = entries[i][0].lower()
    ipa_symbol = entries[i][3]

    if not ipa_symbol:
        return "general"

    first = ipa_symbol[0]

    if ipa_symbol == "r":
        return "trilled_r"
    if ipa_symbol == "ɾ":
        return "tap_r"
    if ipa_symbol == "ɲ":
        return "enye"
    if first == "x":
        return "jota"
    if first == "θ":
        return "ceceo"
    if first == "ʃ":
        return "ch_sound" if ortho == "ch" else "sheismo"
    if ortho in {"ll", "y"} and first == "j":
        return "yeismo"
    if first in {"b", "d", "g"} and ortho in {"b", "v", "d", "g", "gu", "gü"}:
        if _is_intervocalic(entries, i):
            return "stop_consonant"
        return "stop_consonant_initial"
    if first in {"p", "t", "k"} and ortho in {"p", "t", "k", "c", "qu", "q"}:
        return "unaspirated_stop"
    if ipa_symbol == "ks" and ortho == "x":
        return "x_ks_sound"
    if first == "l" and ortho == "l":
        return "l_sound"
    if first == "m" and ortho == "m":
        return "m_sound"
    if first == "n" and ortho == "n":
        return "n_sound"
    if first == "f" and ortho == "f":
        return "f_sound"
    if is_vowel_ipa(first) and ortho in {"a", "e", "i", "o", "u", "y", "á", "é", "í", "ó", "ú"}:
        return "vowel_purity"
    if first in {"j", "w"}:
        return "glide"
    if first in {"s", "z"} and ortho in {"s", "z", "c", "x"}:
        return "sibilant_s"

    return "general"


# ---------------------------------------------------------------------------
# 3. Helpers to pinpoint exactly which letters failed, where in the word,
#    for a precise "the final 'e' in 'elefante'" style clause.
# ---------------------------------------------------------------------------
def _word_bounds(entries, i):
    """Return (start_index, end_index, word_text) for the word containing
    position i, using the same contiguous-alphabetic-run definition as
    before, but also handing back the start/end indices so callers can
    tell where within the word a given chunk sits."""
    start = i
    while start > 0 and entries[start - 1][0].strip() and entries[start - 1][0].isalpha():
        start -= 1
    end = i
    while end + 1 < len(entries) and entries[end + 1][0].isalpha():
        end += 1
    word = "".join(e[0] for e in entries[start:end + 1] if e[0].isalpha())
    return start, end, (word or None)


def _word_containing(entries, i):
    _, _, word = _word_bounds(entries, i)
    return word


def _word_clause(word):
    return f" in '{word}'" if word else ""


def _locate(entries, chunk):
    """Build (sound, clause) for a chunk of failed positions: `sound` is
    the exact letters that failed (e.g. 'e', 'rr'), and `clause` pinpoints
    where in the word they are, e.g. " at the end of 'elefante'" instead
    of the old generic " in 'elefante'"."""
    start, end, word = _word_bounds(entries, chunk[0])
    sound = "".join(entries[i][0] for i in chunk)

    if word is None:
        return sound, ""
    if chunk[0] == start and chunk[-1] == end:
        # the chunk covers the entire word - no finer position to give
        clause = f" in '{word}'"
    elif chunk[0] == start:
        clause = f" at the start of '{word}'"
    elif chunk[-1] == end:
        clause = f" at the end of '{word}'"
    else:
        clause = f" in the middle of '{word}'"
    return sound, clause


# ---------------------------------------------------------------------------
# 4. Main entry point.
# ---------------------------------------------------------------------------
def _group_into_chunks(indices):
    """Group a sorted list of position indices into runs of consecutive
    positions - e.g. error positions [2,3,4,9,10,15] -> [[2,3,4],[9,10],[15]].
    Each run typically corresponds to one mispronounced sound cluster
    (e.g. both letters of 'rr', or a single wrong vowel)."""
    if not indices:
        return []
    chunks = [[indices[0]]]
    for idx in indices[1:]:
        if idx == chunks[-1][-1] + 1:
            chunks[-1].append(idx)
        else:
            chunks.append([idx])
    return chunks


def _chunk_category(entries, chunk, dialect):
    """A chunk's category is whichever category is most common among its
    positions (almost always all positions in a chunk share one category,
    e.g. both letters of 'rr' classify as trilled_r; ties break to the
    first position)."""
    cats = [classify_position(entries, i, dialect) for i in chunk]
    return Counter(cats).most_common(1)[0][0]


def _chunk_heard(entries, chunk):
    """Return what Whisper heard for this chunk, or None if no Whisper
    data was recorded for any position in it. Usually all positions in a
    chunk share the same heard text (same diff span)."""
    for i in chunk:
        heard = entries[i][4]
        if heard is not None:
            return heard
    return None


# ---------------------------------------------------------------------------
# 4. Main entry point.
# ---------------------------------------------------------------------------
def generate_feedback(output, sentence="", dialect="latam"):
    """
    output: the list returned by pronunciationChecking.py
            ([ortho, "True"/"False", "True"/"False", ipa_letter, heard_ipa]
            tuples). The 4th (ipa_letter) and 5th (heard_ipa) elements are
            optional for backward compatibility. heard_ipa is None when no
            Whisper data is available for that position, "" when Whisper's
            transcript appears to be missing the sound entirely, or the
            actual heard text for a genuine substitution.
    Returns a dict:
        {
            "coach_tip": str,            # all per-chunk tips joined, ready
                                          # to drop straight into the
                                          # existing frontend HTML block
            "tips": [                    # structured, one entry per
                {                        # distinct mispronounced chunk
                    "category": str,
                    "word": str | None,
                    "sound": str,
                    "heard": str | None,
                    "tip": str,
                }, ...
            ],
            "category": str,             # category of the first chunk,
                                          # kept for backward-compat logging
            "error_counts": {cat: n},    # full tally, for analytics/tests
            "stress_error": bool,
        }
    """
    entries = []
    for item in output:
        item = list(item)
        while len(item) < 5:
            item.append(None)
        ortho, correct_str, stressed_str, ipa_letter, heard_ipa = item[0], item[1], item[2], item[3], item[4]
        entries.append((
            ortho,
            str(correct_str).strip().lower() != "false",
            str(stressed_str).strip().lower() != "false",
            ipa_letter or "",
            heard_ipa,
        ))

    error_indices = [
        i for i, e in enumerate(entries)
        if not e[1] and e[0].strip() and e[0].isalpha()
    ]
    stress_error_indices = [
        i for i, e in enumerate(entries)
        if not e[2] and e[0].strip() and e[0].isalpha()
    ]

    if not error_indices and not stress_error_indices:
        return {
            "coach_tip": CATEGORY_TIPS["perfect"],
            "tips": [],
            "category": "perfect",
            "error_counts": {},
            "stress_error": False,
        }

    if not error_indices and stress_error_indices:
        word = _word_containing(entries, stress_error_indices[0])
        tip = CATEGORY_TIPS["stress"].format(word_clause=_word_clause(word))
        return {
            "coach_tip": tip,
            "tips": [{"category": "stress", "word": word, "tip": tip}],
            "category": "stress",
            "error_counts": {"stress": len(stress_error_indices)},
            "stress_error": True,
        }

    chunks = _group_into_chunks(error_indices)

    tips = []
    seen = set()  # dedupe identical (category, sound, clause) across chunks
    counts = Counter()

    for chunk in chunks:
        category = _chunk_category(entries, chunk, dialect)
        counts[category] += 1
        sound, clause = _locate(entries, chunk)
        word = _word_containing(entries, chunk[0])
        heard = _chunk_heard(entries, chunk)

        key = (category, sound, clause, heard)
        if key in seen:
            continue
        seen.add(key)

        base_tip = CATEGORY_TIPS.get(category, CATEGORY_TIPS["general"]).format(
            sound=sound, word_clause=clause
        )

        if heard is not None and heard != sound:
            if heard == "":
                contrast = f"You didn't pronounce the '{sound}'{clause} at all. "
            else:
                contrast = f"You said '{heard}' instead of '{sound}'{clause}. "
            tip_text = contrast + base_tip
        else:
            tip_text = base_tip

        tips.append({"category": category, "word": word, "sound": sound, "heard": heard, "tip": tip_text})

    coach_tip = "<br><br>".join(t["tip"] for t in tips)

    return {
        "coach_tip": coach_tip,
        "tips": tips,
        "category": tips[0]["category"] if tips else "general",
        "error_counts": dict(counts),
        "stress_error": bool(stress_error_indices),
    }