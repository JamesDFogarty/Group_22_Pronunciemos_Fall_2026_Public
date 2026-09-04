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
        "Trata de vibrar la punta de la lengua contra el paladar para la 'r' "
        "fuerte{word_clause}, como un pequeño motor. No uses la garganta, "
        "solo la punta de la lengua."
    ),
    "tap_r": (
        "La 'r' suave{word_clause} es un solo toque rápido de la lengua "
        "contra el paladar, como la 'dd' en 'ladder' en inglés. No la "
        "alargues ni la vibres."
    ),
    "enye": (
        "Para la 'ñ'{word_clause}, presiona el medio de la lengua contra el "
        "paladar, como la 'ny' en 'canyon'. Es un solo sonido, no 'n' + 'i'."
    ),
    "jota": (
        "El sonido de la 'j'{word_clause} se hace friccionando aire en la "
        "parte de atrás de la garganta, más fuerte que la 'h' del inglés."
    ),
    "ceceo": (
        "En este dialecto, la 'c'/'z'{word_clause} suena como la 'th' del "
        "inglés en 'think', con la lengua entre los dientes."
    ),
    "sheismo": (
        "En este dialecto, la 'll'/'y'{word_clause} suena como la 'sh' del "
        "inglés en 'shoe'."
    ),
    "ch_sound": (
        "La 'ch'{word_clause} es un solo golpe de aire, como en la palabra "
        "inglesa 'chip', no una 's' o 'sh' suave."
    ),
    "yeismo": (
        "La 'll'/'y'{word_clause} suena como la 'y' del inglés en 'yes', un "
        "sonido corto y suave."
    ),
    "stop_consonant": (
        "Entre vocales, la 'b'/'d'/'g'{word_clause} se suaviza: no cierres "
        "los labios o la lengua por completo, deja pasar un poco de aire, "
        "como una versión relajada del sonido."
    ),
    "stop_consonant_initial": (
        "Al principio de palabra, la 'b'/'d'/'g'{word_clause} sí se cierra "
        "por completo, pero sin el golpe de aire que se usa en inglés: "
        "hazlo suave y directo."
    ),
    "unaspirated_stop": (
        "En español, la 'p'/'t'/'k'{word_clause} no lleva el golpe de aire "
        "que tienen en inglés. Prueba a decirla frente a una mano y notar "
        "que casi no sale aire, a diferencia del inglés."
    ),
    "l_sound": (
        "La 'l'{word_clause} se hace con la punta de la lengua tocando "
        "justo detrás de los dientes de arriba, un sonido claro y ligero, "
        "no la 'l' oscura y gruesa del inglés al final de palabra."
    ),
    "m_sound": (
        "La 'm'{word_clause} se hace cerrando bien los labios y dejando "
        "salir el sonido por la nariz, como un zumbido corto."
    ),
    "n_sound": (
        "La 'n'{word_clause} se hace con la punta de la lengua tocando "
        "justo detrás de los dientes de arriba, no en el medio del paladar."
    ),
    "f_sound": (
        "La 'f'{word_clause} se hace con el labio inferior tocando los "
        "dientes de arriba, dejando salir aire sin usar la voz, como un "
        "soplido suave."
    ),
    "x_ks_sound": (
        "La 'x'{word_clause} suena como 'ks': un golpe de 'k' seguido "
        "inmediatamente por una 's', sin aspirar la 'k'."
    ),
    "vowel_purity": (
        "Las vocales en español{word_clause} son puras y cortas: no las "
        "alargues ni las conviertas en diptongo como en inglés (por "
        "ejemplo, 'o' no es 'ou')."
    ),
    "glide": (
        "El deslizamiento{word_clause} (como 'ue' o 'ia') debe pronunciarse "
        "rápido, uniendo las dos vocales en una sola sílaba."
    ),
    "sibilant_s": (
        "La 's'{word_clause} debe ser un silbido claro y constante, sin "
        "aspirarla ni convertirla en 'h'."
    ),
    "general": (
        "Repite la palabra{word_clause} despacio, separando cada sonido "
        "antes de volver a decirla a velocidad normal."
    ),
    "stress": (
        "Revisa el acento de la palabra{word_clause}: asegúrate de dar más "
        "fuerza a la sílaba correcta en vez de la que dijiste."
    ),
    "perfect": "¡Perfecto!",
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
    return f" en '{word}'" if word else ""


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
