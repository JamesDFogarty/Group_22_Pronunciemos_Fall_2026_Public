# Mouth position GIFs

Drop GIF files directly in this folder. The Alphabet lesson page looks each one
up by filename at `/mouth-gifs/<value>.gif` — no code changes needed once a
file is added. Tiles without a matching file show a placeholder automatically.

Expected filenames (from `frontend/src/alphabetData.js`):

- **Vowels:** a, e, i, o, u
- **Consonants:** b, c, ch, d, f, g, j, l, ll, m, n, ñ, p, q, r, rr, s, t, v, y, z
- **Combinations:** every consonant above + every vowel, e.g. ba, be, bi, bo, bu, ca, ce, ci, co, cu, ...

So `b.gif`, `ba.gif`, `be.gif`, `bi.gif`, `bo.gif`, `bu.gif`, etc.
