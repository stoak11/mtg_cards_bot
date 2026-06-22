# Guide: image sizing for cards

Generated art rarely matches the card art window, so resizing must **crop to the
target ratio, then scale** — never stretch.

## Sizes in play

| Stage | Size | Ratio | Notes |
|-------|------|-------|-------|
| DALL-E 3 output | `1792x1024` (landscape) | 1.75 | Default in `prepare_jobs_csv.py`. DALL-E 3 only supports `1024x1024`, `1024x1792`, `1792x1024`. |
| Card art window | `1816x1213` | ~1.5 | Target the bot crops/scales to before upload. |

`prepare_jobs_csv.py` exposes `--size-square` (1024x1024) and `--size-portrait`
(1024x1792) if you need them, but landscape is the default for this pipeline.

## How cropping works

`bot_funcardmaker.py::resize_image_to_card_format` and
`scripts/resize_to_card_format.py` both crop to the target ratio first, then
resize with LANCZOS:

- Source **wider** than target ratio → crop the sides (centered horizontally).
- Source **taller** than target ratio → crop vertically (centered).

The crop always matches the target ratio exactly before the resize, so there is
no stretching.

## Where it happens

- During rendering: the bot resizes each illustration to the card window on
  upload (unless you pass `--no-resize`).
- Batch (optional): `python scripts/resize_to_card_format.py --input images/generated --output images/ready`

## Troubleshooting

- **Stretched art** → confirm the upload path runs the resize (don't pass
  `--no-resize` unless your art is already at the card ratio).
- **Heads cut off** → frame subjects in the upper-center; bias prompts toward
  "main subject in the upper two-thirds".
- **DALL-E rejects a size** → only the three sizes above are valid for DALL-E 3.
