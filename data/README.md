# Data directory

**Public repo** ships only sample files:

| File | Purpose |
|------|---------|
| `cards.sample.csv` | Example card catalog (copy to `cards_index.csv` locally) |
| `vip.sample.json` | Example VIP registry (copy to `vip.json` locally) |

Your edition CSV, prompts, and `vip.json` stay **local** (see root `.gitignore`).

```bash
cp data/cards.sample.csv data/cards_index.csv
cp data/vip.sample.json data/vip.json
```
