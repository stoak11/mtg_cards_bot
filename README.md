# MTG Funcard Engine

Open-source tooling to build custom Magic-style cards with [FuncardMaker](https://funcardmaker.thaledric.fr/), AI art generation, and MakePlayingCards export.

This repository is **only the engine**. Your card catalog, prompts, VIP photos, and rendered assets stay on your machine (gitignored).

## Features

- **FuncardMaker bot** — Playwright automation (Modern Basic, hybrid frames, art crop)
- **Image generation** — DALL-E 3 + OpenAI `images.edit` for VIP face-preserving art
- **MPC export** — Resize to print DPI + Autofill XML

## Quick start

```bash
git clone https://github.com/stoak11/mtg_cards_bot.git
cd mtg_cards_bot
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env   # add OPENAI_API_KEY
cp data/cards.sample.csv data/cards_index.csv
```

### Render cards (FuncardMaker)

```bash
python bot_funcardmaker.py --csv data/cards_index.csv --images-dir images/ready --headful
```

Place art as `images/ready/001.png` (or `images/no_vip/`, `images/<VIP>/`).

### Generate art (optional)

```bash
python scripts/build_better_prompts_v3.py --source data/cards_index.csv --out data/prompts.csv
python scripts/prepare_jobs_csv.py --prompts_source data/prompts.csv --out_jobs exports/jobs.csv
python scripts/generate_images_with_refs.py --jobs exports/jobs.csv --output-dir images/generated
python scripts/resize_to_card_format.py --input images/generated --output images/ready
```

### Print (MPC)

```bash
python scripts/resize_for_mpc.py --input-dir exports/latest --output-dir exports_mpc/cards
python scripts/prepare_mpc_order.py --cards-dir exports_mpc/cards
```

## Layout

```
bot_funcardmaker.py       # Main render bot
scripts/                  # Engine scripts only (see scripts/README.md)
data/cards.sample.csv     # Template catalog
data/vip.sample.json      # Template VIP registry
symbols/raw/              # Rarity logos (provide your own — see symbols/README.md)
VIP/                      # Reference photos (local, gitignored)
images/ exports/ logs/    # Local outputs (gitignored)
```

## VIP characters

Cards with **VIP présent** in the CSV use reference photos in `VIP/<name>/` for face-consistent AI art. See `GUIDE_DESCRIPTION_VIP.md`.

## License

Apache 2.0 — fan project, not affiliated with Wizards of the Coast.
