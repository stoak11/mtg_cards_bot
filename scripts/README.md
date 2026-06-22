# Scripts (engine)

The art-generation and print-export pipeline. Run from the project root.

| Script | Role |
|--------|------|
| `build_better_prompts_v3.py` | Card CSV → DALL-E prompts (`prompt_final` per card) |
| `prepare_jobs_csv.py` | Prompts CSV → jobs file (one row per image to generate) |
| `generate_images.py` | DALL-E 3 text-to-image from a jobs file |
| `generate_images_with_refs.py` | VIP cards via OpenAI `images.edit` (face-preserving); non-VIP via DALL-E 3 |
| `resize_to_card_format.py` | Crop/resize art to the card window |
| `resize_for_mpc.py` | Upscale exported cards to print DPI for MakePlayingCards |
| `prepare_mpc_order.py` | Build the MPC Autofill `order.xml` |
| `analyze_vip_refs.py` | Vision pass over `VIP/<name>/` photos → `identity_notes` in `vip.json` |

Typical flow:

```bash
python scripts/build_better_prompts_v3.py --source data/cards_index.csv --out data/prompts.csv
python scripts/prepare_jobs_csv.py --prompts_source data/prompts.csv --out_jobs exports/jobs.csv
python scripts/generate_images_with_refs.py --jobs exports/jobs.csv --output-dir images/generated
python scripts/resize_to_card_format.py --input images/generated --output images/ready
# ... render with bot_funcardmaker.py, then:
python scripts/resize_for_mpc.py --input-dir exports/latest --output-dir exports_mpc/cards
python scripts/prepare_mpc_order.py --cards-dir exports_mpc/cards
```

Edition-specific batch/orchestration scripts are kept local only (not in this public repo).
