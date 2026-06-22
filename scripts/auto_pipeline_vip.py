"""
Pipeline automatique pour les cartes avec vip :
1. Surveille la génération d'images
2. Redimensionne automatiquement
3. Génère les cartes
"""

import time
import subprocess
from pathlib import Path
import re

def check_generation_complete():
    """Vérifie si la génération d'images est terminée."""
    terminal_file = Path(r"C:\Users\stani\.cursor\projects\c-Users-stani-Documents-mtg-cards-bot\terminals\703872.txt")
    
    if not terminal_file.exists():
        return False, 0, 0
    
    try:
        content = terminal_file.read_text(encoding='utf-8', errors='ignore')
        
        # Chercher la dernière ligne de progression
        matches = re.findall(r'(\d+)%\|[^|]+\|\s+(\d+)/(\d+)', content)
        if matches:
            last_match = matches[-1]
            current = int(last_match[1])
            total = int(last_match[2])
            
            # Vérifier si terminé (100% ou current == total)
            if current >= total:
                return True, current, total
            return False, current, total
    except:
        pass
    
    return False, 0, 0

def count_generated_images():
    """Compte les images générées."""
    images_dir = Path("images/VIP_Generated")
    if not images_dir.exists():
        return 0
    images = list(images_dir.rglob("*.png"))
    return len(images)

def run_pipeline():
    """Lance le pipeline complet."""
    print("\n" + "="*70)
    print("GENERATION D'IMAGES TERMINEE - LANCEMENT DU PIPELINE COMPLET")
    print("="*70 + "\n")
    
    # Étape 1 : Redimensionnement
    print("[ETAPE 1/2] Redimensionnement des images vers format carte (1536x1024)...")
    result = subprocess.run([
        "python", 
        "scripts/resize_to_card_format.py",
        "--input", "images/VIP_Generated",
        "--output", "images/VIP_Ready"
    ], capture_output=True, text=True, encoding='utf-8', errors='replace')
    
    print(result.stdout)
    if result.returncode != 0:
        print(f"ERREUR lors du redimensionnement: {result.stderr}")
        return False
    
    print("\n[OK] Redimensionnement termine!\n")
    
    # Étape 2 : Génération des cartes
    print("[ETAPE 2/2] Generation des cartes Magic avec vips...")
    result = subprocess.run([
        "python",
        "bot_funcardmaker.py",
        "--csv", "data/cards_index.csv",
        "--images-dir", "images/VIP_Ready"
    ], capture_output=True, text=True, encoding='utf-8', errors='replace')
    
    print(result.stdout)
    if result.returncode != 0:
        print(f"ERREUR lors de la generation des cartes: {result.stderr}")
        return False
    
    print("\n" + "="*70)
    print("PIPELINE TERMINE - TOUTES LES CARTES AVEC VIP GENEREES !")
    print("="*70)
    
    return True

def main():
    print("Demarrage du monitoring pour les cartes avec vip...")
    print("67 cartes a generer")
    print("Verification toutes les 60 secondes...\n")
    
    last_count = 0
    consecutive_same = 0
    
    while True:
        # Vérifier la progression
        is_complete, current, total = check_generation_complete()
        image_count = count_generated_images()
        
        if image_count != last_count:
            print(f"[{time.strftime('%H:%M:%S')}] Images generees: {image_count}/67")
            last_count = image_count
            consecutive_same = 0
        else:
            consecutive_same += 1
        
        # Si terminé ou si le nombre d'images n'a pas changé depuis 5 minutes
        if is_complete or (image_count >= 67) or (consecutive_same >= 5 and image_count > 0):
            print(f"\n[{time.strftime('%H:%M:%S')}] Generation terminee! ({image_count} images)")
            time.sleep(5)  # Attendre 5s pour s'assurer que tout est bien écrit
            
            if run_pipeline():
                print("\nPipeline termine avec succes!")
            else:
                print("\nErreur dans le pipeline.")
            
            break
        
        time.sleep(60)  # Vérifier toutes les 60 secondes

if __name__ == "__main__":
    main()
