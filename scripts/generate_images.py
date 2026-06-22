import os
import base64
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from tqdm import tqdm
from openai import OpenAI, RateLimitError, APIError, BadRequestError

load_dotenv()
API_KEY = os.getenv("OPENAI_API_KEY")
if not API_KEY:
    raise RuntimeError("OPENAI_API_KEY not found in .env")

client = OpenAI(api_key=API_KEY)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
IMAGES_DIR = PROJECT_ROOT / "images"
LOGS_DIR = PROJECT_ROOT / "logs"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Configuration: délai fixe entre requêtes (en secondes)
DELAY_BETWEEN_REQUESTS = 6.0  # 6 secondes entre chaque image (augmenté pour éviter rate limiting)
MAX_RETRIES = 5  # Plus de tentatives
RETRY_DELAY = 10.0  # 10 secondes fixe entre retries (augmenté pour laisser l'API se stabiliser)

# DALL-E 3 hard prompt limit.
MAX_PROMPT_LENGTH = 4000

# Anti-garbage guard: force a single full-frame painting with ZERO text and no
# card layout. Prepended to every prompt so the model never renders a card
# mock-up, borders, or gibberish "fantasy" lettering inside the art.
ART_ONLY_PREFIX = (
    "Output MUST be a single painted illustration only. NOT a card. NOT a photo of a card. "
    "NO card frame, NO borders, NO title bar, NO text box, NO mana symbols, NO Magic card layout. "
    "The image must contain ZERO text: no letters, no numbers, no words, no logos, no signs with writing. "
    "Pure painting only, edge to edge. "
)


def build_full_prompt(prompt_final: str) -> str:
    """Prefix the anti-garbage guard and clamp to the DALL-E length limit."""
    full = ART_ONLY_PREFIX + "\n\n" + (prompt_final or "").strip()
    if len(full) > MAX_PROMPT_LENGTH:
        full = full[: MAX_PROMPT_LENGTH - 3] + "..."
    return full


def quality_for_model(model: str) -> str:
    """Return a valid quality value for the given image model.

    gpt-image-1 accepts high|medium|low|auto; dall-e-3 accepts hd|standard.
    """
    if (model or "").lower().startswith("gpt-image"):
        return "high"
    return "hd"

def generate_png(model: str, prompt: str, size: str, retry_count: int = 0, quality: str = "hd") -> bytes:
    """
    Génère une image PNG via DALL-E avec retry fixe (pas exponentiel).
    PROPOSITION 3 : Qualité HD activée par défaut.
    """
    try:
        resp = client.images.generate(
            model=model,
            prompt=prompt,
            size=size,
            quality=quality,  # PROPOSITION 3 : Qualité HD pour meilleure qualité
        )
        image_data = resp.data[0]
        if hasattr(image_data, 'b64_json') and image_data.b64_json:
            return base64.b64decode(image_data.b64_json)
        elif hasattr(image_data, 'url') and image_data.url:
            # Fallback: download from URL if b64_json not available
            img_resp = requests.get(image_data.url, timeout=30)
            img_resp.raise_for_status()
            return img_resp.content
        else:
            raise ValueError("No image data found in response")
    
    except BadRequestError as e:
        # 400 = invalid request (bad param, rejected prompt). Not transient -> fail fast.
        raise Exception(f"Bad request (not retried): {e}")

    except RateLimitError as e:
        # Rate limiting: attendre plus longtemps
        if retry_count < MAX_RETRIES:
            wait_time = RETRY_DELAY * (retry_count + 1) * 2  # 20s, 40s, 60s, 80s, 100s
            print(f"  [WARN] Rate limit hit, waiting {wait_time}s before retry {retry_count + 1}/{MAX_RETRIES}...")
            time.sleep(wait_time)
            return generate_png(model, prompt, size, retry_count + 1, quality)
        else:
            raise Exception(f"Rate limit error after {MAX_RETRIES} retries: {e}")
    
    except APIError as e:
        # Erreur API temporaire: retry avec délai progressif
        if retry_count < MAX_RETRIES:
            wait_time = RETRY_DELAY * (retry_count + 1)  # 10s, 20s, 30s, 40s, 50s
            print(f"  [WARN] API error, waiting {wait_time}s before retry {retry_count + 1}/{MAX_RETRIES}...")
            time.sleep(wait_time)
            return generate_png(model, prompt, size, retry_count + 1, quality)
        else:
            raise Exception(f"API error after {MAX_RETRIES} retries: {e}")
    
    except requests.exceptions.Timeout:
        # Timeout réseau: retry
        if retry_count < MAX_RETRIES:
            print(f"  [WARN] Network timeout, waiting {RETRY_DELAY}s before retry {retry_count + 1}/{MAX_RETRIES}...")
            time.sleep(RETRY_DELAY)
            return generate_png(model, prompt, size, retry_count + 1, quality)
        else:
            raise Exception(f"Network timeout after {MAX_RETRIES} retries")

def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--jobs", default="exports/jobs_images.csv")
    p.add_argument("--force", action="store_true", help="Force regeneration even if image exists")
    p.add_argument("--output-dir", help="Override output directory (default: images/YYYYMMDD_HHMMSS/)")
    args = p.parse_args()

    jobs_path = PROJECT_ROOT / args.jobs if not Path(args.jobs).is_absolute() else Path(args.jobs)
    if not jobs_path.exists():
        raise FileNotFoundError(f"Jobs CSV not found: {jobs_path}")

    # Lire le CSV en forçant filename en string pour éviter la conversion en nombre
    df = pd.read_csv(jobs_path, dtype={'filename': str})
    required = {"job_id", "out_subdir", "filename", "prompt_final", "model", "size"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(f"Jobs CSV missing columns: {missing}")

    # Créer un dossier daté pour cette exécution
    if args.output_dir:
        timestamp_dir = Path(args.output_dir)
    else:
        timestamp_str = pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')
        timestamp_dir = IMAGES_DIR / timestamp_str
    
    timestamp_dir.mkdir(parents=True, exist_ok=True)
    print(f"[IMAGES] Output directory: {timestamp_dir}")

    log_path = LOGS_DIR / f"run_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.csv"
    wrote_header = False

    def append_log(row_dict: dict):
        nonlocal wrote_header
        pd.DataFrame([row_dict]).to_csv(
            log_path, mode="a", index=False, header=not wrote_header, encoding="utf-8"
        )
        wrote_header = True

    print(f"[IMAGES] Logging to: {log_path}")
    print(f"[IMAGES] Delay between requests: {DELAY_BETWEEN_REQUESTS}s")
    print(f"[IMAGES] Max retries: {MAX_RETRIES} (delay: {RETRY_DELAY}s fixed)")

    for idx, row in tqdm(df.iterrows(), total=len(df)):
        out_subdir = str(row["out_subdir"]).strip() or "no_vip"
        filename = str(row["filename"]).strip()
        
        # S'assurer que le filename est bien formaté avec 3 chiffres (001, 002, etc.)
        # Le filename peut être "4" ou "004" - on normalise
        if filename.isdigit():
            filename = f"{int(filename):03d}"
        # Si le filename contient des variantes (ex: "004_v1"), on garde tel quel
        # mais on s'assure que la partie numérique est bien formatée
        elif "_" in filename:
            parts = filename.split("_")
            if parts[0].isdigit():
                parts[0] = f"{int(parts[0]):03d}"
                filename = "_".join(parts)
        
        prompt = build_full_prompt(str(row["prompt_final"]))
        model = str(row["model"])
        size = str(row["size"])

        # Utiliser le dossier daté comme base
        out_dir = timestamp_dir / out_subdir
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{filename}.png"

        if out_path.exists() and not args.force:
            append_log({**row.to_dict(), "status": "skipped_exists", "image_path": str(out_path)})
            continue

        try:
            png = generate_png(model=model, prompt=prompt, size=size, quality=quality_for_model(model))
            out_path.write_bytes(png)
            append_log({**row.to_dict(), "status": "ok", "image_path": str(out_path)})
        except Exception as e:
            error_msg = f"{type(e).__name__}: {str(e)}"
            print(f"  [ERROR] Failed to generate {filename}: {error_msg}")
            append_log({**row.to_dict(), "status": f"error:{type(e).__name__}", "error": error_msg, "image_path": ""})
        
        # Délai fixe entre chaque requête pour éviter le rate limiting
        if idx < len(df) - 1:  # Pas de délai après la dernière image
            time.sleep(DELAY_BETWEEN_REQUESTS)

    print(f"[IMAGES] Done. Images saved to: {timestamp_dir}")
    print(f"[IMAGES] Use --images-dir '{timestamp_dir.name}' or '--images-dir {timestamp_dir}' with bot_funcardmaker.py")

if __name__ == "__main__":
    main()
