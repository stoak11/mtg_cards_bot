"""
Redimensionne une image aux dimensions EXACTES d'une illustration Magic.
Dimensions physiques : 3.8 cm (largeur) x 5.1 cm (hauteur)
"""
from pathlib import Path
from PIL import Image

# Dimensions EXACTES utilisées par FuncardMaker (basé sur l'analyse du site)
# Ces dimensions correspondent au format d'upload qui évite tout redimensionnement supplémentaire
TARGET_WIDTH = 488  # pixels
TARGET_HEIGHT = 680  # pixels
TARGET_RATIO = TARGET_WIDTH / TARGET_HEIGHT  # 0.718

def resize_to_exact_magic_size(source_path: Path, output_path: Path = None):
    """
    Redimensionne une image aux dimensions EXACTES d'une illustration Magic.
    Crop intelligent pour préserver le sujet.
    """
    if output_path is None:
        output_path = source_path.parent / f"{source_path.stem}_exact_magic.png"
    
    img = Image.open(source_path)
    source_width, source_height = img.size
    source_ratio = source_width / source_height
    
    print(f"[SOURCE] {source_width}x{source_height} (ratio {source_ratio:.3f})")
    print(f"[CIBLE] {TARGET_WIDTH}x{TARGET_HEIGHT} (ratio {TARGET_RATIO:.3f})")
    print(f"[FORMAT FUNCARDMAKER] {TARGET_WIDTH}x{TARGET_HEIGHT} pixels")
    
    # Crop intelligent pour obtenir le bon ratio
    if source_ratio > TARGET_RATIO:
        # Image trop large : crop les côtés
        crop_height = source_height
        crop_width = int(crop_height * TARGET_RATIO)
        crop_x = (source_width - crop_width) // 2
        crop_y = 0
        print(f"[CROP] Horizontal (centré) : {crop_width}x{crop_height}")
    else:
        # Image trop haute : crop verticalement
        # STRATÉGIE : Crop depuis le haut (y=0) pour préserver le visage
        crop_width = source_width
        crop_height = int(crop_width / TARGET_RATIO)
        crop_x = 0
        crop_y = 0  # Partir du haut
        print(f"[CROP] Vertical (from top) : {crop_width}x{crop_height}")
        print(f"[CROP] Pixels supprimés du bas : {source_height - crop_height}px")
    
    # Vérifier les limites
    if crop_y + crop_height > source_height:
        crop_y = max(0, source_height - crop_height)
    
    crop_x2 = crop_x + crop_width
    crop_y2 = crop_y + crop_height
    
    print(f"[CROP] Coordonnées : ({crop_x}, {crop_y}, {crop_x2}, {crop_y2})")
    
    # Crop
    cropped = img.crop((crop_x, crop_y, crop_x2, crop_y2))
    cropped_width, cropped_height = cropped.size
    print(f"[APRÈS CROP] {cropped_width}x{cropped_height} (ratio {cropped_width/cropped_height:.3f})")
    
    # Resize aux dimensions exactes
    resized = cropped.resize((TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
    
    # Sauvegarder avec haute qualité
    resized.save(output_path, quality=95, optimize=True)
    print(f"[SAUVEGARDÉ] {output_path}")
    print(f"[FINAL] {TARGET_WIDTH}x{TARGET_HEIGHT} (ratio {TARGET_RATIO:.3f})")
    
    return output_path

if __name__ == "__main__":
    source = Path("images/Valides/016.jpg")
    output = Path("images/Valides/016_exact_magic_size.png")
    resize_to_exact_magic_size(source, output)
