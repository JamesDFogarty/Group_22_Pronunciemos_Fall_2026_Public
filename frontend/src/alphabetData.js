export const vowels = [
    { value: "a", phonetic: "ah" },
    { value: "e", phonetic: "eh" },
    { value: "i", phonetic: "ee" },
    { value: "o", phonetic: "oh" },
    { value: "u", phonetic: "oo" },
];


export const consonants = [
  { value: "b", phonetic: "Beh" },
  { value: "c", phonetic: "Seh" },
  { value: "d", phonetic: "Deh" },
  { value: "f", phonetic: "Efe" },
  { value: "g", phonetic: "Heh" },
  { value: "h", phonetic: "Ah-Cheh" },
  { value: "j", phonetic: "Ho-Tah" },
  { value: "k", phonetic: "Ka" },
  { value: "l", phonetic: "El-Eh" },
  { value: "m", phonetic: "Eh-Meh" },
  { value: "n", phonetic: "Eh-Neh" },
  { value: "ñ", phonetic: "En-Yay" },
  { value: "p", phonetic: "Peh" },
  { value: "q", phonetic: "Koo" },
  { value: "r", phonetic: "Eh-Reh" },
  { value: "s", phonetic: "Es-Seh" },
  { value: "t", phonetic: "Teh" },
  { value: "v", phonetic: "Uve" },
  { value: "w", phonetic: "Oo Veh Doh Bleh" },
  { value: "x", phonetic: "Eh-Kees" },
  { value: "y", phonetic: "Ee-Gri-Eh-Gah" },
  { value: "z", phonetic: "Seh-Tah" }
];

// "q" only ever pairs with "ue"/"ui" in Spanish (que, qui) — every other
// consonant pairs freely with all five vowels.
const allowedVowels = (consonant) =>
    consonant === "q" ? vowels.filter((v) => v.value === "e" || v.value === "i") : vowels;

// Soft c/g before e or i change sound entirely (ce/ci, ge/gi) — every
// other pairing can be derived by dropping the "uh" off the consonant's sound
// and appending the vowel's sound (b:"buh" + a:"ah" -> "bah").
const phoneticOverrides = {
    ce: "seh",
    ci: "see",
    ge: "heh",
    gi: "hee",
};

export const combinations = consonants.flatMap((consonant) =>
    allowedVowels(consonant).map((vowel) => {
        const value = `${consonant.value}${vowel.value}`;
        return {
            value,
            consonant: consonant.value,
            vowel: vowel.value,
            phonetic:
                phoneticOverrides[value] ??
                `${consonant.phonetic.replace(/uh$/, "")}${vowel.phonetic}`,
        };
    })
);
