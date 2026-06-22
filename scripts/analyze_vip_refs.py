"""
Script pour analyser les images de référence des vips et générer des identity_notes
en utilisant l'API Vision d'OpenAI pour décrire les caractéristiques faciales.
"""

import json
import os
import base64
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
API_KEY = os.getenv("OPENAI_API_KEY")
if not API_KEY:
    raise RuntimeError("OPENAI_API_KEY not found in .env")

client = OpenAI(api_key=API_KEY)
PROJECT_ROOT = Path(__file__).resolve().parents[1]

def analyze_image_with_vision(image_path: Path) -> str:
    """
    Analyse une image avec l'API Vision d'OpenAI pour décrire les caractéristiques faciales.
    """
    try:
        with open(image_path, "rb") as image_file:
            response = client.chat.completions.create(
                model="gpt-4o",  # ou "gpt-4-vision-preview" selon disponibilité
                messages=[
                    {
                        "role": "system",
                        "content": "You are a professional portrait artist who can describe facial features in detail. Your descriptions are used to help an AI image generator create accurate portraits of people. Focus on specific, objective characteristics: face shape, eye shape and color, nose shape and size, mouth shape and lip fullness, cheekbones prominence, jawline definition, hair color and style, facial hair if any, skin tone, and any distinctive features. Be precise and objective."
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Analyze this portrait photo and describe the person's facial features in detail. Include: face shape, eye shape and color, nose shape and size, mouth shape and lip fullness, cheekbones prominence, jawline definition, hair color style and length, facial hair if any, skin tone, and any distinctive features like glasses, tattoos, or unique characteristics. Format as a concise descriptive text suitable for an AI image generation prompt."
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/{image_path.suffix[1:]};base64,{base64.b64encode(image_path.read_bytes()).decode('utf-8')}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=500
            )
            return response.choices[0].message.content
    except Exception as e:
        return f"Error analyzing image: {e}"

def main():
    vips_json_path = PROJECT_ROOT / "data" / "vip.json"
    references_dir = PROJECT_ROOT / "VIP"
    
    if not vips_json_path.exists():
        print(f"Fichier {vips_json_path} introuvable")
        return
    
    if not references_dir.exists():
        print(f"Dossier {references_dir} introuvable")
        return
    
    # Charger les vips
    with open(vips_json_path, "r", encoding="utf-8") as f:
        vips = json.load(f)
    
    print("=" * 80)
    print("ANALYSE DES IMAGES DE RÉFÉRENCE POUR GÉNÉRER LES IDENTITY_NOTES")
    print("=" * 80)
    print()
    
    # Analyser chaque vip
    for vip_name, vip_data in vips.items():
        vip_refs_dir = references_dir / vip_name
        
        if not vip_refs_dir.exists():
            print(f"ATTENTION - {vip_name}: Dossier non trouve: {vip_refs_dir}")
            continue
        
        print(f"\n{'='*80}")
        print(f"VIP: {vip_name}")
        print(f"{'='*80}")
        
        # Trouver toutes les images de référence
        refs = sorted(vip_refs_dir.glob("ref*.jpg")) + \
               sorted(vip_refs_dir.glob("ref*.jpeg")) + \
               sorted(vip_refs_dir.glob("ref*.png"))
        
        if not refs:
            print(f"ATTENTION - Aucune image de reference trouvee")
            continue
        
        print(f"Images trouvees: {len(refs)}")
        
        # Analyser chaque image
        descriptions = []
        for ref in refs:
            print(f"   - Analysant {ref.name}...")
            desc = analyze_image_with_vision(ref)
            descriptions.append(desc)
            print(f"     OK - Analyse terminee")
        
        # Combiner les descriptions pour créer une description consolidée
        if descriptions:
            print(f"\nGeneration de la description consolidatee...")
            
            # Demander à GPT de consolider les descriptions
            consolidation_prompt = f"""Analyze these multiple descriptions of the same person from different photos:
{chr(10).join(f"Photo {i+1}: {desc}" for i, desc in enumerate(descriptions))}

Create a single, comprehensive description that captures the consistent facial features across all photos. Focus on:
- Face shape
- Eye shape and color
- Nose shape and size
- Mouth shape and lip fullness
- Cheekbones prominence
- Jawline definition
- Hair color, style, length, and texture
- Facial hair if any
- Skin tone
- Any distinctive features

CRITICAL: Start the description with "MALE CHARACTER. Adult man. " and emphasize masculine features so an AI image generator never depicts this person as female. Format as a concise descriptive text suitable for an AI image generation prompt, emphasizing the most distinctive and consistent characteristics."""
            
            try:
                response = client.chat.completions.create(
                    model="gpt-4o",
                    messages=[
                        {"role": "system", "content": "You are a professional portrait artist who creates detailed descriptions for AI image generation. Focus on objective, specific characteristics."},
                        {"role": "user", "content": consolidation_prompt}
                    ],
                    max_tokens=300
                )
                consolidated_desc = response.choices[0].message.content
                
                print(f"\nDescription generee:")
                print(f"   {consolidated_desc}")
                
                # Ne pas écraser si GPT a refusé (I'm sorry, I can't...)
                if consolidated_desc.strip().lower().startswith("i'm sorry") or "i cannot" in consolidated_desc.lower() or "i can't" in consolidated_desc.lower():
                    print(f"   [SKIP] Refus GPT detecte - on garde l'identity_notes existante.")
                else:
                    vips[vip_name]["identity_notes"] = consolidated_desc
                
            except Exception as e:
                print(f"ERREUR lors de la consolidation: {e}")
    
    # Sauvegarder les modifications
    print(f"\n{'='*80}")
    print("SAUVEGARDE...")
    
    # Créer une sauvegarde (sans écraser si on n'a pas modifié)
    backup_path = vips_json_path.with_suffix(".json.backup")
    if vips_json_path.exists():
        import shutil
        shutil.copy2(vips_json_path, backup_path)
        print(f"   Sauvegarde creee: {backup_path}")
    
    # Sauvegarder le nouveau fichier
    with open(vips_json_path, "w", encoding="utf-8") as f:
        json.dump(vips, f, indent=2, ensure_ascii=False)
    
    print(f"   OK - Fichier mis a jour: {vips_json_path}")
    print(f"{'='*80}")

if __name__ == "__main__":
    main()
