"""
Filtre les jobs pour ne garder que les cartes avec vip.
"""

import pandas as pd
from pathlib import Path

jobs_file = Path("exports/jobs_vips.csv")
output_file = Path("exports/jobs_vips_only.csv")

df = pd.read_csv(jobs_file)

# Filtrer les cartes avec vip (vip_canon non vide)
vip_jobs = df[df["vip_canon"].notna() & (df["vip_canon"] != "") & (df["vip_canon"] != "no_vip")]

print(f"Total jobs: {len(df)}")
print(f"Jobs avec vip: {len(vip_jobs)}")
print(f"\nVIPs uniques: {sorted(vip_jobs['vip_canon'].unique())}")
print(f"\nRépartition par vip:")
print(vip_jobs["vip_canon"].value_counts())

# Sauvegarder
vip_jobs.to_csv(output_file, index=False, encoding="utf-8")
print(f"\n[OK] Jobs filtres sauvegardes: {output_file}")
