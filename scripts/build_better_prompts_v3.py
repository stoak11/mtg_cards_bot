"""
Générateur de prompts amélioré V3 avec les 3 propositions d'amélioration intégrées.
- PROPOSITION 1 : Mapping couleurs + traduction française
- PROPOSITION 2 : Style anchors basés sur images validées
- PROPOSITION 3 : Structure en blocs prioritaires + qualité HD
"""

import argparse
import json
import re
import os
from pathlib import Path
from typing import List, Dict, Optional
import pandas as pd
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STYLE_REF_PATH = PROJECT_ROOT / "data" / "validated_style_reference.json"

# Initialiser client OpenAI pour traduction
OPENAI_CLIENT = None
if os.getenv("OPENAI_API_KEY"):
    OPENAI_CLIENT = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# ============================================================================
# PROPOSITION 1 : Mapping couleurs Magic → ambiances visuelles
# ============================================================================

COLOR_ATMOSPHERE = {
    'W': "Bright, ethereal, divine atmosphere. Soft golden and white light. Clean, pure, hopeful mood. White marble, gold accents, celestial themes. Warm, inviting illumination.",
    'U': "Cool, mysterious, intellectual atmosphere. Blue and teal tones, water themes, magical energy, scholarly settings. Deep blues, purples, mystical fog. Calm, contemplative mood.",
    'B': "Dark, sinister, gothic atmosphere. Black, deep purples, shadows, decay, necromantic themes. Moody, ominous, death-related imagery. Dramatic chiaroscuro, foreboding mood.",
    'R': "Fiery, passionate, chaotic atmosphere. Red, orange, yellow flames, volcanic themes, intense energy, battle scenes. Warm, aggressive lighting. Dynamic, energetic mood.",
    'G': "Natural, organic, primal atmosphere. Green forests, brown earth tones, nature, growth, wild settings. Earthy, vibrant, life-affirming mood. Natural lighting, organic textures.",
    # Hybrides
    'WU': "Ethereal blue-white, mystical and divine. Celestial water, magical purity. Cool but bright, intellectual divinity.",
    'WB': "Gothic white-black contrast, undead divine themes, dark angels. Sacred darkness, corrupted purity.",
    'WR': "Divine fire, holy warriors, radiant battle. Bright flames with golden light, righteous fury.",
    'WG': "Divine nature, sacred groves, blessed growth. Golden-green, natural divinity, life and light.",
    'UB': "Dark mysteries, shadow magic, arcane secrets. Deep blues and purples, intellectual darkness.",
    'UR': "Storm magic, chaotic intellect, lightning. Electric blues and reds, dynamic magical energy.",
    'UG': "Primal knowledge, natural magic, wild wisdom. Blue-green, organic intelligence.",
    'BR': "Violent darkness, destructive chaos, demonic fire. Black-red, aggressive shadows.",
    'BG': "Decay and growth, death and life, natural corruption. Black-green, organic darkness.",
    'RG': "Primal chaos, wild fire, untamed nature. Red-green, chaotic life force.",
}

def get_color_atmosphere(colors: List[str]) -> str:
    """Retourne l'ambiance visuelle basée sur les couleurs Magic."""
    if not colors:
        return "Neutral fantasy atmosphere with balanced lighting and colors."
    color_key = ''.join(sorted(colors))
    if color_key in COLOR_ATMOSPHERE:
        return COLOR_ATMOSPHERE[color_key]
    # Fallback : combiner les ambiances individuelles
    if len(colors) == 1:
        return COLOR_ATMOSPHERE.get(colors[0], "Neutral fantasy atmosphere.")
    else:
        individual_atmospheres = [COLOR_ATMOSPHERE.get(c, "") for c in colors if c in COLOR_ATMOSPHERE]
        if individual_atmospheres:
            return f"Combined atmosphere: {'. '.join(individual_atmospheres)}"
    return "Neutral fantasy atmosphere with balanced lighting and colors."


def translate_french_to_visual_context(french_text: str) -> Optional[str]:
    """Traduit et extrait le contexte visuel du texte français pour DALL-E 3."""
    if not french_text or french_text.lower() in ("nan", "none", ""):
        return None
    
    if not OPENAI_CLIENT:
        return f"Context from French text: {french_text[:200]}"
    
    try:
        response = OPENAI_CLIENT.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system",
                    "content": "You are a visual context extractor for AI image generation. Translate French Magic card text to English and extract visual elements: actions, emotions, objects, locations, character relationships. Output concise visual context for DALL-E 3 image generation."
                },
                {
                    "role": "user",
                    "content": f"""Translate this French Magic card text and extract visual context for image generation:

"{french_text}"

Extract and translate:
- Actions (what is happening)
- Emotions (mood, feelings)
- Objects (items, props)
- Locations (settings, places)
- Character relationships (interactions)

Output as concise English visual context (max 150 words) suitable for DALL-E 3 prompt."""
                }
            ],
            max_tokens=200,
            temperature=0.3
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"[WARN] Erreur traduction GPT-4o: {e}, fallback sur texte brut")
        return f"Context from French text: {french_text[:200]}"


# ============================================================================
# PROPOSITION 2 : Style anchors basés sur images validées
# ============================================================================

def get_style_anchor_for_vip(vip_name: str, vip_info: dict) -> str:
    """Retourne le style anchor pour un vip basé sur ses images validées."""
    style_anchor = vip_info.get("style_anchor", "")
    best_references = vip_info.get("best_references", [])
    
    if style_anchor:
        return style_anchor
    
    if best_references:
        refs_str = ", ".join([Path(r).stem for r in best_references[:2]])
        return f"Reference style from validated images ({refs_str}): Match the visual quality and recognition level of these validated cards."
    
    return ""


# ============================================================================
# Fonctions utilitaires existantes
# ============================================================================

def extract_modern_elements(card_name: str) -> dict:
    """Extrait les éléments modernes/anachroniques du nom de carte."""
    name_lower = card_name.lower()
    elements = {
        "dominant_concept": "",
        "modern_element": "",
        "profession": "",
        "integrated_concept": ""
    }
    integrated_parts = []
    
    if "dominos" in name_lower or "domino" in name_lower:
        elements["modern_element"] = "Domino's Pizza"
        integrated_parts.append(
            "The character clearly wears or carries Domino's Pizza elements: "
            "a Domino's uniform (blue shirt, baseball cap with logo) or a Domino's pizza box, "
            "but integrated into a fantasy-medieval context. "
            "The pizza box can be ornate or magical-looking, the uniform medievalized with fantasy armor elements, "
            "but the Domino's branding should still be recognizable."
        )
    
    if "livreur" in name_lower or "delivery" in name_lower:
        elements["profession"] = "delivery person"
        if "dominos" not in name_lower and "domino" not in name_lower:
            integrated_parts.append(
                "A delivery person or courier in medieval-fantasy clothing, "
                "carrying packages, scrolls, or messages"
            )
    
    if integrated_parts:
        elements["integrated_concept"] = " ".join(integrated_parts)
    
    return elements


def load_validated_style_reference() -> dict:
    """Charge le style de référence basé sur les images validées."""
    if not STYLE_REF_PATH.exists():
        return None
    try:
        with open(STYLE_REF_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[WARN] Impossible de charger le style de référence: {e}")
        return None


def get_style_block() -> str:
    """Génère le bloc de style pour les prompts."""
    style_ref = load_validated_style_reference()
    
    if style_ref and style_ref.get("consolidated_analysis"):
        consolidated = style_ref["consolidated_analysis"]
        source_count = style_ref.get("source_images_count", 0)
        style_block = f"""
ART STYLE (based on {source_count} validated reference images):
{consolidated}

IMPORTANT: Match the style characteristics identified in the validated references above. 
These patterns have been proven to work well for card art generation.
""".strip()
        
        if len(style_block) > 1000:
            style_block = style_block[:800] + "...\n[Style reference truncated - see validated_style_reference.json for full details]"
        
        return style_block
    else:
        return """
ART STYLE: Early Magic: The Gathering (Alpha/Beta 1993-1994). Oil painting with visible brushstrokes. Dark, moody atmosphere, dramatic chiaroscuro. Muted earth tones (deep browns, dark blues, muted greens, dark grays, sepia). Avoid: bright colors, god rays, modern CGI. Emphasize: hand-painted feel, atmospheric depth, grounded realism, natural shadows.
""".strip()


def resolve_vip_name(vip_name_raw: str, vips_data: dict) -> tuple:
    """Résout le nom du vip depuis la colonne vip_name."""
    if not vip_name_raw or vip_name_raw.lower() in ("nan", "none", ""):
        return None, None
    
    vip_name_raw = vip_name_raw.strip()
    vip_name_lower = vip_name_raw.lower()
    
    if vip_name_raw in vips_data:
        return vip_name_raw, {"name": vip_name_raw, **vips_data[vip_name_raw]}
    
    for canon_name, vip_data in vips_data.items():
        aliases = vip_data.get("aliases", [])
        if vip_name_lower in [a.lower() for a in aliases] or vip_name_lower == canon_name.lower():
            return canon_name, {"name": canon_name, **vip_data}
    
    return vip_name_raw, {"name": vip_name_raw, "description": "", "refs": []}


# ============================================================================
# PROPOSITION 3 : Prompt structuré en blocs prioritaires
# ============================================================================

def build_magic_early_edition_prompt(row: dict, vip_info: dict = None) -> str:
    """
    Construit un prompt amélioré avec structure en blocs prioritaires.
    Intègre les 3 propositions d'amélioration.
    """
    name = str(row.get("name", "")).strip()
    card_type = str(row.get("type", "")).strip()
    flavor = str(row.get("flavorText", "")).strip()
    text = str(row.get("text", "")).strip()
    prompt_hint = str(row.get("Prompt", "")).strip()
    
    # PROPOSITION 1 : Extraire les couleurs pour l'ambiance
    color_column = str(row.get("color (Carte)", "")).strip()
    colors = []
    if color_column:
        color_column = color_column.strip("[]'\"")
        for part in color_column.split(","):
            part = part.strip().strip("'\"")
            if part and part.upper() in ["W", "U", "B", "R", "G"]:
                colors.append(part.upper())
    
    # PROPOSITION 1 : Traduire les textes français en contexte visuel
    french_text_combined = f"{flavor} {text}".strip()
    visual_context = translate_french_to_visual_context(french_text_combined) if french_text_combined else None
    
    # Extraire les éléments du nom
    modern_elements = extract_modern_elements(name)
    
    # ============================================================================
    # STRUCTURE EN BLOCS PRIORITAIRES (PROPOSITION 3)
    # ============================================================================
    
    priority_blocks = []
    
    # PRIORITY 1 - CHARACTER RECOGNITION (MOST CRITICAL)
    if vip_info:
        vip_name = vip_info.get("name", "the vip")
        identity_notes = vip_info.get("identity_notes", "")
        style_anchor = get_style_anchor_for_vip(vip_name, vip_info)
        
        character_parts = [f"CHARACTER: {vip_name}. Must be instantly recognizable. Reproduce facial features accurately:"]
        
        if identity_notes:
            character_parts.append(identity_notes)
        
        if identity_notes and ("MALE" in identity_notes.upper() or "man" in identity_notes.lower()):
            character_parts.append("CRITICAL: This character is MALE. Ensure masculine features, clearly a man, not feminine.")
        
        if style_anchor:
            character_parts.append(f"STYLE REFERENCE: {style_anchor}")
        
        refs = vip_info.get("refs", [])
        if refs:
            character_parts.append("Match reference photos closely - exact facial structure and proportions.")
        
        character_block = " ".join(character_parts)
        priority_blocks.append(f"PRIORITY 1 - CHARACTER RECOGNITION (MOST CRITICAL):\n{character_block}")
    
    # PRIORITY 2 - CARD CONTEXT (HIGH)
    context_parts = [f'Card: "{name}"']
    
    if modern_elements["integrated_concept"]:
        context_parts.append(modern_elements["integrated_concept"])
    
    if prompt_hint and prompt_hint.lower() not in ("nan", "none", ""):
        hint_short = prompt_hint[:200] + "..." if len(prompt_hint) > 200 else prompt_hint
        context_parts.append(f"Additional context: {hint_short}")
    
    if visual_context:
        context_parts.append(f"VISUAL CONTEXT (from French text): {visual_context}")
    
    if card_type:
        if "Créature" in card_type or "Creature" in card_type:
            context_parts.append("Character or creature as main subject.")
            if "Humain" in card_type or "Human" in card_type:
                context_parts.append("Human figure prominently featured.")
    
    context_block = ". ".join([p for p in context_parts if p]) + "."
    priority_blocks.append(f"PRIORITY 2 - CARD CONTEXT (HIGH):\n{context_block}")
    
    # PRIORITY 3 - COLOR ATMOSPHERE (MEDIUM)
    if colors:
        color_atmosphere = get_color_atmosphere(colors)
        priority_blocks.append(f"PRIORITY 3 - COLOR ATMOSPHERE (MEDIUM):\n{color_atmosphere}")
    
    # PRIORITY 4 - COMPOSITION & STYLE (MEDIUM)
    composition_parts = []
    
    if vip_info:
        vip_name = vip_info.get("name", "the vip")
        composition_parts.append(f"{vip_name} is PRIMARY subject, positioned in center-left or center (subject in left-center 30-50% of width). Subject occupies 50-65% of frame width. Subject must NOT extend into right 20% of frame.")
        composition_parts.append("TIGHT framing: mid-chest to full body, positioned left-center. Face clearly visible, well-lit, forward or slight angle (max 30°). Eyes visible.")
    else:
        composition_parts.append("Main subject centered horizontally, positioned in center-left or center (subject in left-center 30-50% of width). Subject occupies 50-65% of frame width.")
    
    composition_parts.append("Horizontal landscape (3:2 ratio). Perfectly horizontal, no tilt.")
    composition_parts.append("Right 1/4 to 1/3 MUST be clear or contain subtle background. NO important elements, NO faces, NO parts of subject in this area.")
    composition_parts.append("Background: Minimal, atmospheric depth. Darker tones, subtle textures. Simple, especially in right portion. Single clear focal point with strong visual impact.")
    
    composition_block = "\n".join(composition_parts)
    priority_blocks.append(f"PRIORITY 4 - COMPOSITION & STYLE (MEDIUM):\n{composition_block}")
    
    # PRIORITY 5 - DETAILS (LOW)
    details_parts = []
    
    if flavor and flavor.lower() not in ("nan", "none", ""):
        flavor_clean = flavor.replace('"""', '"').replace('""', '"').strip('"')
        if len(flavor_clean) > 100:
            flavor_clean = flavor_clean[:100] + "..."
        details_parts.append(f"MOOD: Flavor text: \"{flavor_clean}\". Express this mood through facial expression, body language, and atmosphere.")
    
    # Extraire des indices d'action du texte
    if text and text.lower() not in ("nan", "none", ""):
        action_hints = []
        text_lower = text.lower()
        if "arrive en jeu" in text_lower or "enters the battlefield" in text_lower:
            action_hints.append("showing a moment of arrival or appearance")
        if "attaque" in text_lower or "attack" in text_lower:
            action_hints.append("depicting action or combat pose")
        if "cherchez" in text_lower or "search" in text_lower:
            action_hints.append("showing the character searching or looking for something")
        if action_hints:
            details_parts.append(f"ACTION: {', '.join(action_hints[:2])}.")
    
    if details_parts:
        details_block = "\n".join(details_parts)
        priority_blocks.append(f"PRIORITY 5 - DETAILS (LOW):\n{details_block}")
    
    # Contraintes techniques (toujours en premier)
    constraints_block = """
CRITICAL FORMAT REQUIREMENTS (MUST FOLLOW):
This is a FULL IMAGE ARTWORK - a complete standalone illustration. NOT a card template, NOT a card design, NOT a card mockup, NOT a partial card layout. Generate a FULL IMAGE that fills the entire frame from edge to edge.

FORBIDDEN ELEMENTS (DO NOT INCLUDE):
- No text, no letters, no numbers, no words, no typography
- No borders, no frames, no card edges, no rectangular borders around the image
- No card layout elements, no Magic card template structure, no card design elements
- No white borders, no black borders, no decorative borders of any kind
- No card name text, no mana cost symbols, no card type text, no flavor text
- No card frame structure, no text boxes, no illustration boxes
- The image must be a COMPLETE, FULL-FRAME illustration with NO card design elements

IMAGE FORMAT:
- Horizontal landscape orientation (3:2 aspect ratio, width > height)
- Perfectly horizontal: zero rotation, zero tilt, horizontal composition
- All vertical structures perfectly vertical, horizon lines perfectly horizontal, wide angle view
- Full image from edge to edge - no borders or frames

QUALITY:
- High resolution professional illustration
- Sharp focus on main subject, high contrast for readability
- Background can be slightly softer but not blurry
- No distortion, no warping, no perspective errors
- Clean, crisp, professional artwork suitable for card printing
""".strip()
    
    # Style block
    style_block = get_style_block()
    
    # Assemblage final
    all_blocks = [constraints_block] + priority_blocks + [style_block]
    final_prompt = "\n\n".join([b.strip() for b in all_blocks if b.strip()])
    
    if len(final_prompt) > 3800:
        print(f"WARNING: Prompt length {len(final_prompt)} chars (DALL-E 3 limit ~4000)")
    
    return final_prompt


def main():
    parser = argparse.ArgumentParser(
        description="Génère des prompts améliorés V3 depuis cards_index.csv"
    )
    parser.add_argument("--source", default="data/cards_index.csv", help="Source CSV")
    parser.add_argument("--vips", default="data/vip.json", help="VIPs JSON")
    parser.add_argument("--out", default="data/prompts_source_v3.csv", help="Output CSV")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of cards (0 = all)")
    args = parser.parse_args()
    
    df = pd.read_csv(args.source, encoding="utf-8-sig", low_memory=False)
    
    col_map = {}
    for col in df.columns:
        if "vip" in col.lower() and "name" in col.lower():
            col_map[col] = "vip_name"
        elif "alis" in col.lower() and "par" in col.lower() and "vip" not in col.lower():
            col_map[col] = "Réalisée par"
    if col_map:
        df = df.rename(columns=col_map)
    
    vips_data = {}
    if Path(args.vips).exists():
        with open(args.vips, "r", encoding="utf-8") as f:
            vips_json = json.load(f)
            for key, value in vips_json.items():
                vips_data[key] = value
    
    prompts = []
    count = 0
    
    for idx, row in df.iterrows():
        if args.limit > 0 and count >= args.limit:
            break
        
        try:
            card_number = int(row.get("number", idx + 1))
        except (ValueError, TypeError):
            card_number = idx + 1
            
        name = str(row.get("name", "")).strip()
        
        if not name or name.lower() in ("nan", "none", ""):
            continue
        
        vip_name_raw = str(row.get("vip_name", "")).strip()
        vip_key, vip_info = resolve_vip_name(vip_name_raw, vips_data)
        
        prompt = build_magic_early_edition_prompt(row.to_dict(), vip_info)
        
        filename = f"{card_number:03d}"
        vip_display = vip_key if vip_key else ""
        
        prompts.append({
            "number": card_number,
            "name": name,
            "variant": 1,
            "guild_color_id": str(row.get("color (Carte)", "")).strip(),
            "prompt_final": prompt,
            "filename": str(filename),
            "vip_name": vip_display,
            "vip_matches": ""
        })
        
        count += 1
    
    out_df = pd.DataFrame(prompts)
    out_df['filename'] = out_df['filename'].astype(str)
    out_df['filename'] = out_df['filename'].apply(lambda x: str(x).zfill(3) if str(x).isdigit() else str(x))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(args.out, index=False, encoding="utf-8")
    
    print(f"Generated {len(prompts)} prompts -> {args.out}")
    print(f"VIP cards: {sum(1 for p in prompts if p['vip_name'])}")


if __name__ == "__main__":
    main()
