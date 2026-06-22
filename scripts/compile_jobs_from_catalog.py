import argparse
import json
import re
from pathlib import Path
import pandas as pd


# -----------------------
# Helpers
# -----------------------
def normalize(s: str) -> str:
    return (
        str(s).strip().lower()
        .replace("é", "e").replace("è", "e").replace("ê", "e")
        .replace("à", "a").replace("â", "a")
        .replace("î", "i").replace("ï", "i")
        .replace("ô", "o")
        .replace("ù", "u")
        .replace("ç", "c")
    )


def slugify(s: str) -> str:
    s = normalize(s)
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "card"


def find_col(df: pd.DataFrame, candidates):
    cols = {c.lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in cols:
            return cols[cand.lower()]
    return None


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
    first = raw.split("+")[0].strip()
    return alias_map.get(normalize(first), first)


# -----------------------
# Prompt engine
# -----------------------
DEFAULT_STYLE_BLOCK = (
    "Epic oil painting fantasy illustration, cinematic composition, dramatic lighting, "
    "volumetric god rays, rich textures, high detail, strong focal point, readable at small size."
)

DEFAULT_CONSTRAINTS = (
    "No text, no subtitles, no watermark, no UI, no frame. "
    "Avoid random modern brands unless explicitly mentioned in the card name / prompt / flavor. "
    "Single clear subject, uncluttered background. "
    "Vertical portrait format, tight framing around the main subject with appropriate negative space "
    "for card text overlay. Main subject should occupy 60-70% of the frame, centered or slightly "
    "off-center. Background should be visually interesting but not distracting, with depth and atmosphere."
)


def build_weighted_prompt(row, col_name, col_flavor, col_scene,
                          col_type, col_guild, col_city,
                          vip_canon,
                          style_block, constraints_block):

    name = str(row.get(col_name, "")).strip()
    flavor = str(row.get(col_flavor, "")).strip() if col_flavor else ""
    scene = str(row.get(col_scene, "")).strip() if col_scene else ""
    card_type = str(row.get(col_type, "")).strip() if col_type else ""
    guild = str(row.get(col_guild, "")).strip() if col_guild else ""
    city = str(row.get(col_city, "")).strip() if col_city else ""

    core_story = (
        f"This trading card illustration MUST clearly depict the concept of: \"{name}\".\n"
        + (f"Flavor text (tone + intent): {flavor}\n" if flavor else "")
        + (f"Scene notes: {scene}\n" if scene else "")
    )

    char_block = ""
    if vip_canon:
        char_block = f"Main character: a fantasy version of {vip_canon}.\n"

    anchors = []
    if card_type:
        anchors.append(f"Card type vibe: {card_type}")
    if guild:
        anchors.append(f"Guild/Faction vibe: {guild}")
    if city:
        anchors.append(f"Location vibe: {city}")

    anchors_block = "\n".join(anchors)

    prompt = f"""
CORE STORY (highest priority)
{core_story}

CHARACTER & STAGING
{char_block}Use a single strong focal point, readable silhouette.
Show an action that tells the story (not a static pose).
Vertical portrait composition optimized for trading card format.
Main subject prominently featured in the center or upper center (60-70% of frame).
Tight, focused framing that emphasizes the character or key element.
Leave appropriate negative space in lower portion for card text overlay.

COMPOSITION & FRAMING
Trading card art format: vertical portrait orientation.
Centered or slightly off-center composition with strong focal point.
Subject positioned to avoid text overlay areas (typically lower 1/4 to 1/3 of frame).
Background should provide depth and atmosphere without competing with the main subject.
Balanced composition with visual weight toward the upper 2/3 of the image.
Professional Magic: The Gathering card art aesthetic.

WORLD & ANCHORS
{anchors_block}

ART DIRECTION
{style_block}

QUALITY & CONSTRAINTS
{constraints_block}
""".strip()

    return prompt


# -----------------------
# Main
# -----------------------
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="exports/prompt_catalog.csv")
    p.add_argument("--vips_json", default="data/vip.json")
    p.add_argument("--out_jobs", default="exports/jobs_images.csv")
    p.add_argument("--size", default="1024x1536")
    p.add_argument("--model", default="dall-e-3")
    p.add_argument("--variants", type=int, default=1)
    p.add_argument("--force", action="store_true",
                   help="Always rebuild prompt_final even if already present.")
    args = p.parse_args()

    df = pd.read_csv(args.catalog)
    vips = json.loads(Path(args.vips_json).read_text(encoding="utf-8"))

    alias_map = build_alias_map(vips)

    col_num = find_col(df, ["_number_norm", "number", "num", "id"])
    col_name = find_col(df, ["name", "nom"])
    col_filename = find_col(df, ["filename"])
    col_vip = find_col(df, ["vip"])
    col_prompt_final = find_col(df, ["prompt_final"])
    col_scene = find_col(df, ["prompt", "scene"])
    col_flavor = find_col(df, ["flavor", "flavor_text"])
    col_type = find_col(df, ["type"])
    col_guild = find_col(df, ["guild", "guilde"])
    col_city = find_col(df, ["city", "lieu"])

    jobs = []

    for _, row in df.iterrows():
        try:
            card_number = int(str(row[col_num]).split(".")[0])
        except Exception:
            continue

        name = str(row.get(col_name, "")).strip()
        base_filename = str(row.get(col_filename, "")).strip() if col_filename else ""
        if not base_filename:
            base_filename = f"{card_number:04d}_{slugify(name)}"

        vip_raw = str(row.get(col_vip, "")).strip() if col_vip else ""
        vip_canon = resolve_vip(vip_raw, alias_map)
        out_subdir = vip_canon if vip_canon else "no_vip"

        existing = str(row.get(col_prompt_final, "")).strip() if col_prompt_final else ""
        if existing and not args.force:
            prompt_final = existing
        else:
            style_block = DEFAULT_STYLE_BLOCK
            constraints_block = DEFAULT_CONSTRAINTS
            prompt_final = build_weighted_prompt(
                row, col_name, col_flavor, col_scene,
                col_type, col_guild, col_city,
                vip_canon,
                style_block, constraints_block
            )

        for v in range(1, args.variants + 1):
            variant = f"v{v}"
            filename = base_filename if args.variants == 1 else f"{base_filename}_{variant}"

            jobs.append({
                "job_id": f"{card_number:04d}_{variant}",
                "card_number": card_number,
                "name": name,
                "variant": variant,
                "vip": vip_canon,
                "out_subdir": out_subdir,
                "filename": filename,
                "size": args.size,
                "model": args.model,
                "prompt_final": prompt_final
            })

    Path(args.out_jobs).parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(jobs).to_csv(args.out_jobs, index=False, encoding="utf-8")
    print(f"Wrote: {args.out_jobs} ({len(jobs)} rows)")


if __name__ == "__main__":
    main()
