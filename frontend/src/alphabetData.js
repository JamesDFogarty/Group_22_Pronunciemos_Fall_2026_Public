export const vowels = [
    {
        value: "a",
        phonetic: "ah",
        example: "casa",
        mouthPosition: "Mouth open wide, jaw relaxed, tongue low and flat.",
        pronunciation: 'Like the "a" in "father," but shorter and crisper.',
    },
    {
        value: "e",
        phonetic: "eh",
        example: "mesa",
        mouthPosition: "Mouth slightly open, corners relaxed, tongue mid-height near the front.",
        pronunciation: 'Like the "e" in "they" but without the y-glide at the end.',
    },
    {
        value: "i",
        phonetic: "ee",
        example: "isla",
        mouthPosition: "Lips spread slightly, tongue high and forward, close to the teeth.",
        pronunciation: 'Similar to the "ee" in "see," but short and without a glide.',
    },
    {
        value: "o",
        phonetic: "oh",
        example: "sol",
        mouthPosition: "Lips rounded into a small circle, tongue pulled back and mid-high.",
        pronunciation: 'Like the "o" in "note," but shorter, without the "oo" glide at the end.',
    },
    {
        value: "u",
        phonetic: "oo",
        example: "luna",
        mouthPosition: "Lips rounded tightly and pushed forward, tongue high and back.",
        pronunciation: 'Like the "oo" in "moon," but shorter and more tense.',
    },
    {
        value: "á",
        phonetic: "ah (stressed)",
        example: "papá",
        mouthPosition: 'Same wide-open jaw as "a," with extra emphasis.',
        pronunciation: 'Same "ah" sound, but louder and held slightly longer to mark the stress.',
    },
    {
        value: "é",
        phonetic: "eh (stressed)",
        example: "café",
        mouthPosition: 'Same slightly-open mouth as "e," with added energy on the stressed syllable.',
        pronunciation: 'Same "eh" sound, emphasized.',
    },
    {
        value: "í",
        phonetic: "ee (stressed)",
        example: "así",
        mouthPosition: 'Same lip/tongue position as "i," held with more emphasis.',
        pronunciation: 'Same short "ee" sound, stressed to break what would otherwise be a diphthong.',
    },
    {
        value: "ó",
        phonetic: "oh (stressed)",
        example: "salió",
        mouthPosition: 'Same rounded lips as "o," with added stress.',
        pronunciation: 'Same "oh" sound, emphasized.',
    },
    {
        value: "ú",
        phonetic: "oo (stressed)",
        example: "menú",
        mouthPosition: 'Same tight, forward-rounded lips as "u," with added stress.',
        pronunciation: 'Same "oo" sound, emphasized.',
    },
];


export const consonants = [
  {
    value: "b", phonetic: "Beh", example: "bueno",
    mouthPosition: 'Lips pressed together then released, similar to English "b."',
    pronunciation: 'Softens toward a light "v/b" blend between vowels.',
  },
  {
    value: "c", phonetic: "Seh", example: "casa",
    mouthPosition: "Back of tongue touches soft palate, quick puff of air.",
    pronunciation: 'Before a/o/u it\'s like English "k"; before e/i it softens to "s" (or "th" in Spain).',
  },
  {
    value: "d", phonetic: "Deh", example: "dedo",
    mouthPosition: "Tongue tip touches the back of the upper front teeth, not the ridge.",
    pronunciation: 'Softer than English "d" — closer to "th" in "this" between vowels.',
  },
  {
    value: "f", phonetic: "Efe", example: "flor",
    mouthPosition: "Upper teeth rest lightly on the lower lip, air pushed through the gap.",
    pronunciation: 'Same as English "f."',
  },
  {
    value: "g", phonetic: "Heh", example: "gato",
    mouthPosition: 'Back of tongue touches soft palate, like hard English "g."',
    pronunciation: "Before e/i it becomes a harsh, throaty \"h\" sound.",
  },
  {
    value: "h", phonetic: "Ah-Cheh", example: "hola",
    mouthPosition: "No special position — mouth moves straight into the following vowel.",
    pronunciation: "Always silent.",
  },
  {
    value: "j", phonetic: "Ho-Tah", example: "jugo",
    mouthPosition: "Back of tongue raised near the soft palate, air forced through with friction.",
    pronunciation: 'A raspy, throaty "h" sound — stronger than English "h."',
  },
  {
    value: "k", phonetic: "Ka", example: "kilo",
    mouthPosition: "Back of tongue touches soft palate, quick puff of air.",
    pronunciation: 'Same as English "k."',
  },
  {
    value: "l", phonetic: "El-Eh", example: "luna",
    mouthPosition: "Tongue tip touches just behind the upper front teeth.",
    pronunciation: 'Lighter and crisper than English "l," never a "dark l."',
  },
  {
    value: "m", phonetic: "Eh-Meh", example: "mano",
    mouthPosition: "Lips pressed together, sound resonating through the nose.",
    pronunciation: 'Same as English "m."',
  },
  {
    value: "n", phonetic: "Eh-Neh", example: "nube",
    mouthPosition: "Tongue tip touches the ridge behind the upper front teeth, resonating through the nose.",
    pronunciation: 'Same as English "n."',
  },
  {
    value: "ñ", phonetic: "En-Yay", example: "niño",
    mouthPosition: "Middle of tongue presses against the hard palate.",
    pronunciation: 'Like "ny" in "canyon," one blended sound.',
  },
  {
    value: "p", phonetic: "Peh", example: "perro",
    mouthPosition: "Lips pressed together then released, no puff of air.",
    pronunciation: 'Unaspirated, unlike English "p."',
  },
  {
    value: "q", phonetic: "Koo", example: "queso",
    mouthPosition: 'Back of tongue touches soft palate, same as "k"; the "u" is silent.',
    pronunciation: 'Always pronounced "k."',
  },
  {
    value: "r", phonetic: "Eh-Reh", example: "pero",
    mouthPosition: "Tongue tip taps once against the ridge behind the upper front teeth.",
    pronunciation: 'Like the "tt" in American "butter."',
  },
  {
    value: "s", phonetic: "Es-Seh", example: "sopa",
    mouthPosition: "Tongue close to the roof of the mouth, air through a narrow channel.",
    pronunciation: 'Same as English "s."',
  },
  {
    value: "t", phonetic: "Teh", example: "taza",
    mouthPosition: "Tongue tip touches the back of the upper front teeth.",
    pronunciation: 'Softer than English "t," no puff of air.',
  },
  {
    value: "v", phonetic: "Uve", example: "vaso",
    mouthPosition: "Lips come together, not teeth-on-lip.",
    pronunciation: 'Pronounced the same as Spanish "b" — between English "b" and "v."',
  },
  {
    value: "w", phonetic: "Oo Veh Doh Bleh", example: "kiwi",
    mouthPosition: 'Lips rounded, like English "w."',
    pronunciation: "Rare in Spanish, mostly loanwords.",
  },
  {
    value: "x", phonetic: "Eh-Kees", example: "examen",
    mouthPosition: 'Combination of "k" and "s" positions in quick succession.',
    pronunciation: 'Usually "ks," sometimes like Spanish "j" (e.g., México).',
  },
  {
    value: "y", phonetic: "Ee-Gri-Eh-Gah", example: "yo",
    mouthPosition: "Middle of tongue raised near the hard palate, stronger than English \"y.\"",
    pronunciation: 'Like "y" in "yes," often more like "j" in "jam."',
  },
  {
    value: "z", phonetic: "Seh-Tah", example: "zapato",
    mouthPosition: "Tongue tip near the upper front teeth, air through a narrow gap.",
    pronunciation: 'Like "s" in Latin America; like "th" in "think" in Spain.',
  },
];

export const specialSounds = [
    {
        value: "ch", phonetic: "chey", example: "chico",
        mouthPosition: "Tongue tip touches the roof of the mouth then releases quickly, lips slightly forward.",
        pronunciation: 'Same as "ch" in "chair."',
    },
    {
        value: "ll", phonetic: "eh-jeh", example: "llave",
        mouthPosition: "Middle of tongue raised toward the hard palate.",
        pronunciation: 'Like "y" in "yes" in most regions; like "sh" in some areas (e.g., Argentina).',
    },
    {
        value: "rr", phonetic: "err-reh", example: "perro",
        mouthPosition: "Tongue tip relaxed near the ridge, vibrating rapidly as air passes over it.",
        pronunciation: 'A strong rolled/trilled "r."',
    },
    {
        value: "qu", phonetic: "koo", example: "queso",
        mouthPosition: 'Same as "k"; the "u" is silent.',
        pronunciation: 'Pronounced "keh," not "kweh."',
    },
    {
        value: "gu", phonetic: "goo", example: "guerra",
        mouthPosition: 'Back of tongue touches soft palate, same as hard "g"; "u" stays silent before e/i.',
        pronunciation: 'Pronounced as hard "g."',
    },
    {
        value: "ñ", phonetic: "en-nieh", example: "muñeca",
        mouthPosition: "Middle of tongue presses against the hard palate.",
        pronunciation: 'Like "ny" in "canyon."',
    },
];
