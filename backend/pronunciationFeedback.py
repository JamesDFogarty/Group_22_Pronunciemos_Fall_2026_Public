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
        "mouth for the rolled 'r'{word_clause}, like a little motor. Use "
        "just the tip of your tongue, not your throat."
    ),
    "tap_r": (
        "The soft 'r'{word_clause} is a single quick tap of your tongue "
        "against the roof of your mouth, like the 'dd' in the English "
        "word 'ladder'. Don't roll it or hold it out."
    ),
    "enye": (
        "For the 'ñ'{word_clause}, press the middle of your tongue "
        "against the roof of your mouth, like the 'ny' in 'canyon'. It's "
        "one single sound, not 'n' plus 'y'."
    ),
    "jota": (
        "The Spanish 'j'{word_clause} is made by pushing air through "
        "friction at the back of your throat, stronger than the English "
        "'h'."
    ),
    "ceceo": (
        "In this dialect, 'c'/'z'{word_clause} sounds like the English "
        "'th' in 'think', with your tongue between your teeth."
    ),
    "sheismo": (
        "In this dialect, 'll'/'y'{word_clause} sounds like the English "
        "'sh' in 'shoe'."
    ),
    "ch_sound": (
        "The 'ch'{word_clause} is one quick burst of air, like in the "
        "English word 'chip', not a soft 's' or 'sh'."
    ),
    "yeismo": (
        "The 'll'/'y'{word_clause} sounds like the English 'y' in 'yes', "
        "a short, soft sound."
    ),
    "stop_consonant": (
        "Between vowels, 'b'/'d'/'g'{word_clause} softens: don't fully "
        "close your lips or tongue, let a little air through, like a "
        "relaxed version of the sound."
    ),
    "stop_consonant_initial": (
        "At the start of a word, 'b'/'d'/'g'{word_clause} does close "
        "fully, but without the puff of air English uses. Keep it soft "
        "and direct."
    ),
    "unaspirated_stop": (
        "In Spanish, 'p'/'t'/'k'{word_clause} doesn't carry the puff of "
        "air it does in English. Try saying it in front of your hand and "
        "notice that almost no air comes out, unlike in English."
    ),
    "l_sound": (
        "The 'l'{word_clause} is made with the tip of your tongue "
        "touching just behind your upper front teeth, a clear, light "
        "sound - not the darker, heavier 'l' English uses at the end of "
        "words."
    ),
    "m_sound": (
        "The 'm'{word_clause} is made by closing your lips fully and "
        "letting the sound out through your nose, like a short hum."
    ),
    "n_sound": (
        "The 'n'{word_clause} is made with the tip of your tongue "
        "touching just behind your upper front teeth, not in the middle "
        "of the roof of your mouth."
    ),
    "f_sound": (
        "The 'f'{word_clause} is made with your lower lip touching your "
        "upper teeth, letting air out without using your voice, like a "
        "soft puff of air."
    ),
    "x_ks_sound": (
        "The 'x'{word_clause} sounds like 'ks': a quick 'k' immediately "
        "followed by an 's', without aspirating the 'k'."
    ),
    "vowel_purity": (
        "Spanish vowels{word_clause} are pure and short: don't stretch "
        "them out or turn them into a diphthong the way English does "
        "(for example, 'o' isn't 'oh-oo')."
    ),
    "glide": (
        "The glide{word_clause} (like 'ue' or 'ia') should be said "
        "quickly, blending the two vowels into a single syllable."
    ),
    "sibilant_s": (
        "The 's'{word_clause} should be a clear, steady hiss - don't "
        "breathe it into an 'h' sound."
    ),
    "general": (
        "Repeat the word{word_clause} slowly, sounding out each letter "
        "before saying it again at normal speed."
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
# 3. Helpers to find the word an error occurred in, for the {word} clause.
# ---------------------------------------------------------------------------
def _word_containing(entries, i):
    start = i
    while start > 0 and entries[start - 1][0].strip() and entries[start - 1][0].isalpha():
        start -= 1
    end = i
    while end + 1 < len(entries) and entries[end + 1][0].isalpha():
        end += 1
    word = "".join(e[0] for e in entries[start:end + 1] if e[0].isalpha())
    return word or None


def _word_clause(word):
    return f" in '{word}'" if word else ""


# ---------------------------------------------------------------------------
# 4. Main entry point.
# ---------------------------------------------------------------------------
def generate_feedback(output, sentence="", dialect="latam"):
    """
    output: the list returned by pronunciationChecking.py
            ([ortho, "True"/"False", "True"/"False", ipa_letter] tuples).
            The 4th element is optional for backward compatibility; if
            missing, every error falls into the "general" category.
    Returns a dict:
        {
            "coach_tip": str,            # deterministic feedback message
            "category": str,             # winning category name
            "error_counts": {cat: n},    # full tally, for analytics/tests
            "stress_error": bool,
        }
    """
    entries = []
    for item in output:
        item = list(item) + [""] * (4 - len(item))  # pad missing ipa_letter
        ortho, correct_str, stressed_str, ipa_letter = item[0], item[1], item[2], item[3]
        entries.append((
            ortho,
            str(correct_str).strip().lower() != "false",
            str(stressed_str).strip().lower() != "false",
            ipa_letter,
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
            "category": "perfect",
            "error_counts": {},
            "stress_error": False,
        }

    if not error_indices and stress_error_indices:
        word = _word_containing(entries, stress_error_indices[0])
        tip = CATEGORY_TIPS["stress"].format(word_clause=_word_clause(word))
        return {
            "coach_tip": tip,
            "category": "stress",
            "error_counts": {"stress": len(stress_error_indices)},
            "stress_error": True,
        }

    categories = [classify_position(entries, i, dialect) for i in error_indices]
    counts = Counter(categories)
    top_category, _ = counts.most_common(1)[0]

    # Use the first error matching the winning category for the {word} clause.
    example_index = next(
        i for i, cat in zip(error_indices, categories) if cat == top_category
    )
    word = _word_containing(entries, example_index)

    tip = CATEGORY_TIPS.get(top_category, CATEGORY_TIPS["general"]).format(
        word_clause=_word_clause(word)
    )

    return {
        "coach_tip": tip,
        "category": top_category,
        "error_counts": dict(counts),
        "stress_error": bool(stress_error_indices),
    }
