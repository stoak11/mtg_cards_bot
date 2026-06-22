# Symbols

The renderer can stamp a **rarity symbol** on each card. These images are
edition-specific art, so the public repo ships **none** — provide your own.

Expected layout (all optional; missing files are skipped gracefully):

```
symbols/
  raw/
    0.Logo commune.png     # common
    0.Logo unco.png        # uncommon
    0.Logo Rare.png        # rare
    0.Logo mythique.png    # mythic
```

The filename → rarity mapping lives in `RARITY_TO_SYMBOL` in
`bot_funcardmaker.py`. Drop transparent PNGs (square, ~512px) into `symbols/raw/`
and they'll be uploaded to the set-symbol slot during rendering. If a rarity has
no matching file, the card simply renders without a set symbol.
