"""
Generate card art; use reference photos for VIP cards (OpenAI only).
- VIP cards: OpenAI images.edit (gpt-image-1) with a reference photo -> face preserved.
- Non-VIP cards: DALL-E 3 (text only).
- References: only photos from VIP/<name>/ (portraits give identity without imposing a pose).

Usage:
  export OPENAI_API_KEY=sk-...
  python scripts/generate_images_with_refs.py --jobs exports/jobs.csv --output-dir images/generated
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


def _get_all_reference_images_for_vip(vip_name: str) -> list[Path]:
    """Return the VIP/<name>/ portrait photos for this VIP.

    Only portraits are used as references: composed card art tends to make the
    model copy the same pose/scene, whereas a portrait carries the face identity
    without imposing a pose.
    """
    paths: list[Path] = []
    cap_dir = VIP_DIR / vip_name
    if cap_dir.exists():
        for ext in ("*.png", "*.jpg", "*.jpeg"):
            paths.extend(sorted(cap_dir.glob(ext)))
    return paths


def _pick_reference_image_for_job(
    vip_name: str, card_number: int | None, job_index: int
) -> tuple[Path | None, str]:
    """Pick a VIP/ reference photo, rotating across cards for variety."""
    all_refs = _get_all_reference_images_for_vip(vip_name)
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
