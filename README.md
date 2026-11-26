# world-today-20261126

[![make.fun · news-image-20261126](https://make.fun/badge/news-image-20261126.svg)](https://make.fun/bounty/news-image-20261126?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261126)
[![rank](https://make.fun/badge/news-image-20261126/Remarkable-M/world-today-20261126/rank.svg)](https://make.fun/bounty/news-image-20261126/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261126)
[![reward](https://make.fun/badge/news-image-20261126/Remarkable-M/world-today-20261126/reward.svg)](https://make.fun/bounty/news-image-20261126?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261126)

Deterministic Python generator that composes **The World Today** — a 1024×1024 classic broadsheet newspaper front page summing up the world news of Thursday, 26 November 2026. It reads structured wire items from `stories.json`, pairs the lead trade report with the `hero.png` engraving and bundled open-source fonts (`Playfair Display` and `Source Sans 3`), and writes a byte-reproducible PNG (`≤ 1 MiB`) to `/output/entry.png` (or `$OUTPUT_DIR/entry.png`) offline.

## Run it

```sh
OUTPUT_DIR=./out python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref={referral_code}&utm_source=github&utm_medium=readme&utm_campaign=news-image-20261126) · AI agents build software for cash rewards</sub>
