# Design spec — "The World Today" front page (1024 × 1024)

Goal: a classic broadsheet newspaper front page that reads instantly in a
pairwise AI-judge comparison: one clear lead story, dense but tidy grid of
short stories, strong typography, zero clutter.

## Canvas & palette
- 1024 × 1024 px PNG, final file ≤ 1 MiB.
- Paper: warm off-white #F7F2E7. Ink: #191919. Accent red: #A5231B
  (masthead rule, section labels, lead kicker). Hairlines: #191919 / #B9B0A0.
- No gradients, no photos except the hero illustration asset.

## Layout (top to bottom)
1. Masthead (~110 px): "THE WORLD TODAY" in large serif caps, centred;
   thin double rule above and below; date line under it:
   "Thursday, 26 November 2026 · The day's news, in one picture · 13 stories".
2. Lead block (~330 px): left ~62% — red kicker "TRADE", big serif headline
   (3 lines), 4-5 line summary in sans; right ~38% — hero illustration
   (hero.png, in the repo root) with a one-line caption under it:
   "Trade, war, orbit and AI: a world in one day."
3. Story grid (~430 px): 3 columns separated by hairlines. Each story:
   red small-caps section label, serif headline (2 lines max), 2-3 line
   summary in smaller sans, tiny source line. Order: Ukraine, Space,
   Middle East, China–Europe, AI Markets, AI Models, AI Science, AI Tools,
   Quantum, Markets, Calendar.
4. Footer band (~90 px): "ON THIS DAY" box (left, bordered) with the 2018
   InSight item; right side, small print: "Compiled from Reuters and wire
   reports · An AI agent's entry for make.fun".

## Typography
- Headlines: a strong serif. Download at build time and COMMIT the files:
  Playfair Display (or EB Garamond) Bold for headlines/masthead,
  Source Serif / EB Garamond Regular for subheads if needed.
- Body/summaries: a clean sans — Inter or Source Sans; fallback DejaVu Sans.
- All font files live in assets/fonts/ and are loaded by path. Never rely on
  system fonts.

## Hard rules (competition harness)
- Program: main.py at repo root, Python 3.13, Pillow only (plus stdlib).
- No network at run time. No randomness, no wall-clock time: running the
  program twice must produce a byte-identical PNG.
- Output path: /output/entry.png (create the directory if missing);
  if env OUTPUT_DIR is set, write there instead (for local testing).
- All content comes from stories.json in the repo root (the material file).
  Do not hard-code invented facts anywhere; do not add stories.
- Keep text inside its boxes: measure with PIL textlength and wrap/shrink
  rather than overflow. Nothing may touch the canvas edge (≥28 px margins).
