"""
Pipeline de generation d'images avec images de reference pour les vips (OpenAI uniquement).
- Cartes AVEC vip : OpenAI images.edit (gpt-image-1) avec image ref + input_fidelity=high -> visage preserve.
- Cartes SANS vip : DALL-E 3 (texte seul).
- Ref images : UNIQUEMENT photos VIP/{VIP}/ (pas Valides ni set qualite -> evite copie de poses).

Usage:
  export OPENAI_API_KEY=sk-...
  python scripts/generate_images_with_refs.py --jobs exports/jobs_test_5_vip.csv --output-dir images/Test_5_VIP
"""

import os
import base64
import time
import re
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from openai import OpenAI
from tqdm import tqdm

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv()
VIP_DIR = PROJECT_ROOT / "VIP"
VALIDATED_DIR = PROJECT_ROOT / "images" / "Valides"
QUALITY_SET_DIR = PROJECT_ROOT / "exports" / "Première Edition (VF)"
LOGS_DIR = PROJECT_ROOT / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY non defini (fichier .env)")

DELAY_BETWEEN_REQUESTS = 8.0
MAX_RETRIES = 3

# Model pour edit avec reference image (preserve le visage)
GPT_IMAGE_EDIT_MODEL = "gpt-image-1"
EDIT_SIZE = "1536x1024"  # paysage carte Magic


def _extract_priority_block(prompt_final: str, priority_name: str) -> str:
    """Extrait le contenu d'un bloc PRIORITY X - NAME (jusqu'au prochain PRIORITY ou fin)."""
    pattern = rf"PRIORITY \d+ - {re.escape(priority_name)}\s*\([^)]*\):\s*\n([\s\S]*?)(?=PRIORITY \d+|$)"
    m = re.search(pattern, prompt_final, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _prompt_to_edit_scene(prompt_final: str) -> str:
    """Construit un prompt d'édition pour gpt-image-1 : transformer la ref en illustration carte Magic.
    Identité = image ref. On garde MALE explicite, et on met CARD CONTEXT (titre + scène) en tête pour qu'il ne soit pas tronqué."""
    # Extraire le contexte carte (titre, scène, texte) en premier pour qu'il soit toujours envoyé
    card_context = _extract_priority_block(prompt_final, "CARD CONTEXT")
    color_block = _extract_priority_block(prompt_final, "COLOR ATMOSPHERE")
    if not card_context:
        m = re.search(r"PRIORITY 2[\s\S]*?:\s*\n([\s\S]*?)(?=PRIORITY \d+|$)", prompt_final, re.IGNORECASE)
        card_context = m.group(1).strip() if m else ""

    # Supprimer le bloc CHARACTER (l'image ref porte l'identité)
    rest = re.sub(
        r"PRIORITY 1 - CHARACTER RECOGNITION[\s\S]*?(?=PRIORITY 2|$)",
        "",
        prompt_final,
        flags=re.IGNORECASE,
    )
    rest = re.sub(r"\n{3,}", "\n\n", rest).strip()

    # Préfixe: artwork seul, JAMAIS de carte ni de texte + style 90s + identité MALE
    prefix = (
        "Output MUST be a single painted illustration only. NOT a card. NO card frame, NO borders, NO title bar, NO text box, NO mana symbols. ZERO text in the image: no letters, numbers, words, logos. Pure painting edge to edge. "
        "Transform this person into a 1990s-2000s Magic-style illustration: traditional painted look, visible brushwork, dark moody atmosphere, muted colors. No plastic skin, no oversaturation. "
        "The reference is MALE. Keep masculine only. Reference is for FACE only; create a new pose and scene for this card. "
        "Respect card colors; no flames unless Red; no wings unless angel/flying. "
    )
    # Corps: CARD CONTEXT en premier (titre + scène + texte), puis couleurs, puis le reste (tronqué)
    body_parts = []
    if card_context:
        body_parts.append("SCENE (from card name and text): " + card_context[:600])
    if color_block:
        body_parts.append("COLORS: " + color_block[:280])
    # Ajouter le reste (sans répéter P2/P3) en tronquant les contraintes longues
    rest_clean = re.sub(r"PRIORITY 2[\s\S]*?(?=PRIORITY \d+|$)", "", rest, flags=re.IGNORECASE)
    rest_clean = re.sub(r"PRIORITY 3[\s\S]*?(?=PRIORITY \d+|$)", "", rest_clean, flags=re.IGNORECASE)
    rest_clean = re.sub(r"\n{3,}", "\n\n", rest_clean).strip()[:400]
    if rest_clean:
        body_parts.append(rest_clean)
    body = " ".join(body_parts) if body_parts else "Fantasy illustration matching the card theme, dramatic lighting."
    if len(prefix + body) > 1500:
        body = body[: 1500 - len(prefix) - 20] + "..."
    return prefix + body


def _get_valides_image_for_vip(vip_name: str, card_number: int = None) -> Path | None:
    """
    Trouve une image Valides pour ce vip (PRIORITÉ).
    Si card_number est fourni, cherche d'abord cette carte spécifique.
    Sinon, cherche n'importe quelle carte Valides de ce vip.
    """
    if not VALIDATED_DIR.exists():
        return None
    
    import pandas as pd
    cards_index_path = PROJECT_ROOT / "data" / "cards_index.csv"
    if not cards_index_path.exists():
        return None
    
    try:
        df = pd.read_csv(cards_index_path, encoding="utf-8-sig")
        
        # Trouver la colonne vip
        vip_col = None
        for col in df.columns:
            if "vip" in col.lower() and "présent" in col.lower():
                vip_col = col
                break
            elif col.lower() == "vip_name":
                vip_col = col
                break
        
        if not vip_col:
            return None
        
        # Filtrer les cartes de ce vip
        vip_cards = df[df[vip_col].str.strip().str.lower() == vip_name.lower()]
        
        # Si card_number fourni, chercher cette carte spécifique d'abord
        if card_number:
            specific_card = vip_cards[vip_cards['number'] == card_number]
            if len(specific_card) > 0:
                for ext in ['.jpg', '.png', '.jpeg']:
                    img_path = VALIDATED_DIR / f"{card_number:03d}{ext}"
                    if img_path.exists():
                        return img_path
                    img_path = VALIDATED_DIR / f"{card_number}{ext}"
                    if img_path.exists():
                        return img_path
        
        # Sinon, chercher n'importe quelle carte Valides de ce vip
        for _, row in vip_cards.iterrows():
            card_num = int(row['number'])
            for ext in ['.jpg', '.png', '.jpeg']:
                img_path = VALIDATED_DIR / f"{card_num:03d}{ext}"
                if img_path.exists():
                    return img_path
                img_path = VALIDATED_DIR / f"{card_num}{ext}"
                if img_path.exists():
                    return img_path
        
        return None
    except Exception as e:
        print(f"  [WARN] Erreur recherche Valides: {e}")
        return None


def _get_reference_image_path(vip_name: str) -> Path | None:
    """Retourne le chemin de la premiere image de reference pour ce vip depuis VIP/ (fallback)."""
    cap_dir = VIP_DIR / vip_name
    if not cap_dir.exists():
        return None
    for ext in ("*.png", "*.jpg", "*.jpeg"):
        refs = sorted(cap_dir.glob(ext))
        if refs:
            return refs[0]
    return None


def _list_quality_set_images_for_vip(vip_name: str) -> list[Path]:
    """Liste les images du set qualité (Première Edition VF) pour ce vip."""
    if not QUALITY_SET_DIR.exists():
        return []
    try:
        df = pd.read_csv(PROJECT_ROOT / "data" / "cards_index.csv", encoding="utf-8-sig")
        vip_col = next(
            (c for c in df.columns if "vip" in c.lower() and "présent" in c.lower()),
            None,
        )
        if not vip_col:
            vip_col = "vip_name" if "vip_name" in df.columns else None
        if not vip_col:
            return []
        vip_cards = df[df[vip_col].astype(str).str.strip().str.lower() == vip_name.lower()]
        out: list[Path] = []
        for _, row in vip_cards.iterrows():
            card_num = int(row["number"])
            for ext in (".jpg", ".png", ".jpeg"):
                for fmt in (f"{card_num:03d}{ext}", f"{card_num}{ext}"):
                    p = QUALITY_SET_DIR / fmt
                    if p.exists() and p not in out:
                        out.append(p)
        return out
    except Exception:
        return []


def _get_all_reference_images_for_vip(vip_name: str, card_number: int | None) -> list[Path]:
    """
    Retourne UNIQUEMENT les photos VIP/ pour ce vip (portraits).
    On n'utilise PAS Valides ni set qualité comme ref: ces images sont des cartes Magic
    déjà composées -> le modèle tend à copier la même pose/scène.
    Les portraits VIP/ donnent l'identité du visage sans imposer de pose.
    """
    paths: list[Path] = []
    cap_dir = VIP_DIR / vip_name
    if cap_dir.exists():
        for ext in ("*.png", "*.jpg", "*.jpeg"):
            paths.extend(sorted(cap_dir.glob(ext)))
    return paths


def _list_valides_images_for_vip(vip_name: str) -> list[Path]:
    """Liste toutes les images Valides pour ce vip."""
    if not VALIDATED_DIR.exists():
        return []
    import pandas as pd
    cards_index_path = PROJECT_ROOT / "data" / "cards_index.csv"
    if not cards_index_path.exists():
        return []
    try:
        df = pd.read_csv(cards_index_path, encoding="utf-8-sig")
        vip_col = None
        for col in df.columns:
            if "vip" in col.lower() and "présent" in col.lower():
                vip_col = col
                break
            elif col.lower() == "vip_name":
                vip_col = col
                break
        if not vip_col:
            return []
        vip_cards = df[df[vip_col].str.strip().str.lower() == vip_name.lower()]
        out: list[Path] = []
        for _, row in vip_cards.iterrows():
            card_num = int(row["number"])
            for ext in [".jpg", ".png", ".jpeg"]:
                for fmt in (f"{card_num:03d}{ext}", f"{card_num}{ext}"):
                    p = VALIDATED_DIR / fmt
                    if p.exists() and p not in out:
                        out.append(p)
        return out
    except Exception:
        return []


def _pick_reference_image_for_job(
    vip_name: str, card_number: int | None, job_index: int
) -> tuple[Path | None, str]:
    """
    Choisit une photo de reference (VIP/ uniquement) pour varier entre cartes.
    Retourne (path, source_label).
    """
    all_refs = _get_all_reference_images_for_vip(vip_name, card_number)
    if not all_refs:
        return None, ""
    idx = (card_number or 0) * 7 + job_index
    path = all_refs[idx % len(all_refs)]
    return path, "VIP"


def generate_with_openai_edit(
    image_path: Path,
    prompt: str,
    size: str = EDIT_SIZE,
) -> bytes:
    """Genere une image via OpenAI images.edit (gpt-image-1) avec image de reference.
    input_fidelity=high preserve le visage (recommandé pour les vips)."""
    client = OpenAI(api_key=OPENAI_API_KEY)
    with open(image_path, "rb") as f:
        # Parametres minimaux pour compatibilite API (certains backends n'acceptent pas quality/output_format)
        result = client.images.edit(
            model=GPT_IMAGE_EDIT_MODEL,
            image=f,
            prompt=prompt,
            size=size,
        )
    data = result.data[0]
    if hasattr(data, "b64_json") and data.b64_json:
        return base64.b64decode(data.b64_json)
    if hasattr(data, "url") and data.url:
        r = requests.get(data.url, timeout=60)
        r.raise_for_status()
        return r.content
    raise ValueError("No image data in OpenAI edit response")


# Préfixe DALL-E : rappel fort = artwork seul, JAMAIS de carte ni de texte
DALLE_PREFIX = (
    "Output MUST be a single painted illustration only. NOT a card. NOT a photo of a card. NO card frame, NO borders, NO title bar, NO text box, NO mana symbols, NO Magic card layout. "
    "The image must contain ZERO text: no letters, no numbers, no words, no logos, no signs with writing. Pure painting only, edge to edge. "
)


DALLE_MAX_PROMPT_LENGTH = 4000  # limite API DALL-E 3


def generate_with_dall_e(prompt: str, size: str = "1792x1024") -> bytes:
    """Fallback DALL-E 3 (sans image de reference)."""
    from openai import OpenAI, RateLimitError, APIError

    client = OpenAI(api_key=OPENAI_API_KEY)
    full_prompt = DALLE_PREFIX + " " + prompt
    if len(full_prompt) > DALLE_MAX_PROMPT_LENGTH:
        full_prompt = full_prompt[: DALLE_MAX_PROMPT_LENGTH - 3] + "..."
    resp = client.images.generate(
        model="dall-e-3",
        prompt=full_prompt,
        size=size,
        quality="hd",
        response_format="b64_json",
    )
    data = resp.data[0]
    if hasattr(data, "b64_json") and data.b64_json:
        return base64.b64decode(data.b64_json)
    if hasattr(data, "url") and data.url:
        r = requests.get(data.url, timeout=30)
        r.raise_for_status()
        return r.content
    raise ValueError("No image data in DALL-E response")


def main():
    import argparse

    p = argparse.ArgumentParser(description="Generate images; use reference images for vips (OpenAI images.edit).")
    p.add_argument("--jobs", required=True, help="Jobs CSV (e.g. exports/jobs_vips_only.csv)")
    p.add_argument("--output-dir", required=True, help="Output directory (e.g. images/VIP_WithRef_Generated)")
    p.add_argument("--force", action="store_true", help="Regenerate even if file exists")
    p.add_argument("--dalle-only", action="store_true", help="Use only DALL-E 3 (no reference image edit)")
    p.add_argument("--limit", type=int, default=None, help="Process only first N jobs (for testing)")
    args = p.parse_args()

    jobs_path = Path(args.jobs)
    if not jobs_path.is_absolute():
        jobs_path = PROJECT_ROOT / args.jobs
    if not jobs_path.exists():
        raise FileNotFoundError(f"Jobs not found: {jobs_path}")

    out_dir = Path(args.output_dir)
    if not out_dir.is_absolute():
        out_dir = PROJECT_ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(jobs_path, dtype={"filename": str})
    if args.limit:
        df = df.head(args.limit)
        print(f"[REF-IMAGES] Limite: {args.limit} job(s)")
    required = {"out_subdir", "filename", "prompt_final"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(f"Jobs CSV missing columns: {missing}")

    log_path = LOGS_DIR / f"run_refs_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.csv"
    wrote_header = [False]

    def log(row_dict):
        pd.DataFrame([row_dict]).to_csv(
            log_path, mode="a", index=False, header=not wrote_header[0], encoding="utf-8"
        )
        wrote_header[0] = True

    # Exclure les cartes du set qualite (deja OK)
    quality_numbers: set[int] = set()
    if QUALITY_SET_DIR.exists():
        for f in list(QUALITY_SET_DIR.glob("*.png")) + list(QUALITY_SET_DIR.glob("*.jpg")):
            m = re.match(r"^(\d+)", f.stem)
            if m:
                quality_numbers.add(int(m.group(1)))
    if quality_numbers:
        before = len(df)
        num_col = "card_number" if "card_number" in df.columns else "number"
        if num_col in df.columns:
            df = df[~df[num_col].isin(quality_numbers)]
        skipped = before - len(df)
        if skipped > 0:
            print(f"[REF-IMAGES] Exclus {skipped} carte(s) du set qualite (deja OK)")

    no_cap_count = (df["out_subdir"].astype(str).str.strip() == "no_vip").sum()
    cap_count = len(df) - no_cap_count
    print(f"[REF-IMAGES] Output: {out_dir}")
    print(f"[REF-IMAGES] Jobs: {len(df)} total ({no_cap_count} no_vip -> DALL-E, {cap_count} vip -> ref+edit)")
    print(f"[REF-IMAGES] Log: {log_path}")
    print(f"[REF-IMAGES] OpenAI images.edit (ref) for vips: {not args.dalle_only}")
    print()

    for idx, row in tqdm(df.iterrows(), total=len(df)):
        out_subdir = str(row["out_subdir"]).strip() or "no_vip"
        filename = str(row["filename"]).strip()
        if filename.isdigit():
            filename = f"{int(filename):03d}"
        prompt_final = str(row["prompt_final"])
        target_dir = out_dir / out_subdir
        target_dir.mkdir(parents=True, exist_ok=True)
        out_path = target_dir / f"{filename}.png"

        if out_path.exists() and not args.force:
            log({**row.to_dict(), "status": "skipped_exists", "image_path": str(out_path)})
            continue

        try:
            if not args.dalle_only and out_subdir != "no_vip":
                card_number = None
                try:
                    card_number = int(row.get("number", 0)) if "number" in row else None
                except Exception:
                    pass
                # Varier la ref: melange photos VIP/ + Valides, choix par (carte, job)
                ref_path, ref_source = _pick_reference_image_for_job(out_subdir, card_number, idx)
                if ref_path is not None:
                    ref_path = ref_path if ref_path.exists() else None
                if ref_path is None:
                    ref_path = _get_reference_image_path(out_subdir)
                    ref_source = "VIP"
                if ref_path and ref_path.exists():
                    # Pipeline OpenAI images.edit avec image de reference (visage preserve)
                    edit_prompt = _prompt_to_edit_scene(prompt_final)
                    print(f"  [REF] Image reference ({ref_source}) -> OpenAI edit: {ref_path.name} ({out_subdir}) -> {filename}.png")
                    png = generate_with_openai_edit(ref_path, edit_prompt)
                    out_path.write_bytes(png)
                    log({**row.to_dict(), "status": "ok_openai_edit", "ref_image": str(ref_path), "ref_source": ref_source, "image_path": str(out_path)})
                else:
                    if not OPENAI_API_KEY:
                        log({**row.to_dict(), "status": "error", "error": "No ref image and no OPENAI_API_KEY"})
                        continue
                    print(f"  [WARN] Pas d'image reference trouvee pour {out_subdir}, fallback DALL-E")
                    png = generate_with_dall_e(prompt_final)
                    out_path.write_bytes(png)
                    log({**row.to_dict(), "status": "ok_dalle_fallback", "image_path": str(out_path)})
            else:
                if not OPENAI_API_KEY:
                    log({**row.to_dict(), "status": "error", "error": "OPENAI_API_KEY not set"})
                    continue
                png = generate_with_dall_e(prompt_final)
                out_path.write_bytes(png)
                log({**row.to_dict(), "status": "ok_dalle", "image_path": str(out_path)})
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            print(f"  [ERROR] {filename}: {err}")
            log({**row.to_dict(), "status": "error", "error": err, "image_path": ""})

        if idx < len(df) - 1:
            time.sleep(DELAY_BETWEEN_REQUESTS)

    print(f"[REF-IMAGES] Done. Log: {log_path}")


if __name__ == "__main__":
    main()
