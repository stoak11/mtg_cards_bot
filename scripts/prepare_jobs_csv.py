import argparse
import json
from pathlib import Path
import pandas as pd

def normalize(s: str) -> str:
    return (
        str(s).strip().lower()
        .replace("é","e").replace("è","e").replace("ê","e")
        .replace("à","a").replace("â","a")
        .replace("î","i").replace("ï","i")
        .replace("ô","o")
        .replace("ù","u")
        .replace("ç","c")
    )

def build_alias_map(vips: dict) -> dict:
    alias_map = {}
    for canon, meta in vips.items():
        alias_map[normalize(canon)] = canon
        for a in meta.get("aliases", []):
            alias_map[normalize(a)] = canon
    return alias_map

def resolve_vip(raw: str, alias_map: dict) -> str:
    if raw is None:
        return ""
    raw = str(raw).strip()
    if raw == "" or raw.lower() in {"nan", "none"}:
        return ""
    # Multi: "Maxime+Stan" -> on garde le 1er pour le dossier de sortie
    first = raw.split("+")[0].strip()
    return alias_map.get(normalize(first), first)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prompts_source", default="data/prompts_source_v2.csv")
    p.add_argument("--vips_json", default="data/vip.json")
    p.add_argument("--out_jobs", default="exports/jobs_images.csv")
    p.add_argument("--size", default="1792x1024", help="Image size (default: 1792x1024 - LANDSCAPE format DALL-E 3, ratio 1.75 pour cartes Magic)")
    p.add_argument("--size-square", action="store_true", help="Generate square images (1024x1024)")
    p.add_argument("--size-portrait", action="store_true", help="Generate portrait images (1024x1792) - NON RECOMMANDÉ")
    p.add_argument("--model", default="dall-e-3")
    p.add_argument("--variants", type=int, default=1, help="1=v1 only; 3=v1..v3")
    p.add_argument("--limit", type=int, default=0, help="Limit number of cards (0 = all)")
    args = p.parse_args()

    src = Path(args.prompts_source)
    cap = Path(args.vips_json)
    out = Path(args.out_jobs)

    if not src.exists():
        raise FileNotFoundError(f"Missing prompts_source: {src}")
    if not cap.exists():
        raise FileNotFoundError(f"Missing vips_json: {cap}")

    df = pd.read_csv(src)
    required = {"number", "name", "prompt_final", "filename"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(f"Source CSV missing columns: {missing}")

    cap_col = "vip_name" if "vip_name" in df.columns else None

    vips = json.loads(cap.read_text(encoding="utf-8"))
    alias_map = build_alias_map(vips)
    
    # Gérer les options de taille
    # DALL-E 3 supporte seulement: 1024x1024, 1024x1792, 1792x1024
    # Pour cartes Magic: PAYSAGE (1792x1024) est le format correct
    if args.size_square:
        args.size = "1024x1024"
    elif args.size_portrait:
        args.size = "1024x1792"  # ANCIEN FORMAT - NON RECOMMANDÉ
    # Sinon garder le défaut 1792x1024 (PAYSAGE - format correct pour cartes Magic)

    jobs = []
    count = 0
    for _, row in df.iterrows():
        if args.limit > 0 and count >= args.limit:
            break
        card_number = int(row["number"])
        name = str(row["name"])
        prompt_final = str(row["prompt_final"])
        base_filename = str(row["filename"]).strip()
        # S'assurer que le filename est bien formaté avec 3 chiffres (001, 002, etc.)
        if base_filename.isdigit():
            base_filename = f"{int(base_filename):03d}"

        vip_raw = ""
        if cap_col:
            v = row.get(cap_col, "")
            if pd.notna(v):
                vip_raw = str(v).strip()

        vip_canon = resolve_vip(vip_raw, alias_map)
        out_subdir = vip_canon if vip_canon else "no_vip"

        for v in range(1, args.variants + 1):
            variant = f"v{v}"
            job_id = f"{card_number:04d}_{variant}"
            # S'assurer que le filename est toujours formaté avec 3 chiffres
            if args.variants > 1:
                filename = f"{base_filename}_{variant}"
            else:
                filename = base_filename  # Déjà formaté avec 3 chiffres plus haut

            jobs.append({
                "job_id": job_id,
                "card_number": card_number,
                "name": name,
                "variant": variant,
                "vip_raw": vip_raw,
                "vip_canon": vip_canon,
                "out_subdir": out_subdir,
                "filename": str(filename),  # Forcer en string pour éviter la conversion en nombre
                "size": args.size,
                "model": args.model,
                "prompt_final": prompt_final
            })
        count += 1

    out.parent.mkdir(parents=True, exist_ok=True)
    df_jobs = pd.DataFrame(jobs)
    # Forcer le filename en string avec padding pour éviter la conversion en nombre
    df_jobs['filename'] = df_jobs['filename'].astype(str)
    # S'assurer que les filenames numériques sont bien formatés avec 3 chiffres
    df_jobs['filename'] = df_jobs['filename'].apply(lambda x: f"{int(x):03d}" if str(x).isdigit() else str(x))
    # Écrire avec quoting pour forcer les strings (évite que pandas les relise comme nombres)
    df_jobs.to_csv(out, index=False, encoding="utf-8", quoting=1)  # quoting=1 = QUOTE_ALL
    print(f"Wrote: {out} ({len(jobs)} rows)")

if __name__ == "__main__":
    main()
