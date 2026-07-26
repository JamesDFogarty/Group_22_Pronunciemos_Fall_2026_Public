export const vowels = ["a", "e", "i", "o", "u"].map((value) => ({ value }));

export const consonants = [
    "b", "c", "ch", "d", "f", "g", "j", "l", "ll", "m",
    "n", "ñ", "p", "q", "r", "rr", "s", "t", "v", "y", "z",
].map((value) => ({ value }));

// "q" only ever pairs with "ue"/"ui" in Spanish (que, qui) — every other
// consonant pairs freely with all five vowels.
const allowedVowels = (consonant) =>
    consonant === "q" ? vowels.filter((v) => v.value === "e" || v.value === "i") : vowels;

export const combinations = consonants.flatMap((consonant) =>
    allowedVowels(consonant).map((vowel) => ({
        value: `${consonant.value}${vowel.value}`,
        consonant: consonant.value,
        vowel: vowel.value,
    }))
);
