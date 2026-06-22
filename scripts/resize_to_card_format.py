"""
Script pour redimensionner les images DALL-E 3 (1792x1024) vers le format carte parfait (1536x1024).

Usage:
    python scripts/resize_to_card_format.py --input "images/Generated" --output "images/Ready"
    python scripts/resize_to_card_format.py --input "images/Generated/016.jpg" --output "images/Ready/016.jpg"
"""

import argparse
from pathlib import Path
from PIL import Image


def resize_image_to_card_format(input_path: Path, output_path: Path):
    """
    Redimensionne une image vers 1536x1024 (format carte parfait).
    - Si l'image est 1792x1024 (DALL-E 3 landscape): crop horizontal centré
    - Si l'image est autre chose: redimensionne intelligemment
    """
    TARGET_WIDTH = 1536
    TARGET_HEIGHT = 1024
    TARGET_RATIO = TARGET_WIDTH / TARGET_HEIGHT  # 1.5
    
    img = Image.open(input_path)
    source_width, source_height = img.size
    source_ratio = source_width / source_height
    
    print(f"  Source: {source_width}x{source_height} (ratio {source_ratio:.3f})")
    
    # Cas DALL-E 3 landscape (1792x1024) -> crop horizontal centré
    if source_width == 1792 and source_height == 1024:
        # Crop horizontal: garder le centre
        crop_x = (source_width - TARGET_WIDTH) // 2  # (1792-1536)/2 = 128
        cropped = img.crop((crop_x, 0, crop_x + TARGET_WIDTH, TARGET_HEIGHT))
        print(f"  Crop horizontal: x={crop_x}, largeur={TARGET_WIDTH}")
        
    # Image déjà au bon format
    elif source_width == TARGET_WIDTH and source_height == TARGET_HEIGHT:
        cropped = img
        print(f"  Déjà au bon format")
        
    # Autres cas: redimensionner intelligemment
    else:
        if source_ratio > TARGET_RATIO:
            # Image trop large: crop horizontal
            scale = TARGET_HEIGHT / source_height
            new_width = int(source_width * scale)
            resized = img.resize((new_width, TARGET_HEIGHT), Image.Resampling.LANCZOS)
            crop_x = (new_width - TARGET_WIDTH) // 2
            cropped = resized.crop((crop_x, 0, crop_x + TARGET_WIDTH, TARGET_HEIGHT))
            print(f"  Resize + crop horizontal: {source_width}x{source_height} -> {new_width}x{TARGET_HEIGHT} -> crop x={crop_x}")
        else:
            # Image trop haute: crop vertical (centré)
            scale = TARGET_WIDTH / source_width
            new_height = int(source_height * scale)
            resized = img.resize((TARGET_WIDTH, new_height), Image.Resampling.LANCZOS)
            crop_y = (new_height - TARGET_HEIGHT) // 2
            cropped = resized.crop((0, crop_y, TARGET_WIDTH, crop_y + TARGET_HEIGHT))
            print(f"  Resize + crop vertical: {source_width}x{source_height} -> {TARGET_WIDTH}x{new_height} -> crop y={crop_y}")
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cropped.save(output_path, quality=95)
    print(f"  -> {output_path} (1536x1024)")


def main():
    parser = argparse.ArgumentParser(description="Redimensionner les images vers le format carte parfait (1536x1024)")
    parser.add_argument("--input", required=True, help="Fichier image ou dossier d'entrée")
    parser.add_argument("--output", required=True, help="Fichier image ou dossier de sortie")
    args = parser.parse_args()
    
    input_path = Path(args.input)
    output_path = Path(args.output)
    
    if not input_path.exists():
        print(f"Erreur: {input_path} n'existe pas")
        return
    
    # Traitement d'un seul fichier
    if input_path.is_file():
        print(f"Redimensionnement de {input_path.name}...")
        resize_image_to_card_format(input_path, output_path)
        print(f"\nTerminé!")
        return
    
    # Traitement d'un dossier
    if input_path.is_dir():
        # Trouver toutes les images
        extensions = {".jpg", ".jpeg", ".png", ".webp"}
        images = [f for f in input_path.rglob("*") if f.suffix.lower() in extensions]
        
        if not images:
            print(f"Aucune image trouvée dans {input_path}")
            return
        
        print(f"Trouvé {len(images)} image(s) dans {input_path}")
        print(f"Sortie vers {output_path}\n")
        
        for i, img_path in enumerate(images, 1):
            # Construire le chemin de sortie en préservant la structure
            rel_path = img_path.relative_to(input_path)
            out_path = output_path / rel_path
            
            print(f"[{i}/{len(images)}] {img_path.name}")
            try:
                resize_image_to_card_format(img_path, out_path)
            except Exception as e:
                print(f"  ERREUR: {e}")
        
        print(f"\nTerminé! {len(images)} image(s) redimensionnée(s)")


if __name__ == "__main__":
    main()
