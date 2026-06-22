"""
Script pour inspecter le système de crop d'image du site FuncardMaker
en analysant directement la page web
"""
from playwright.sync_api import sync_playwright
import time

def inspect_image_crop_system():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        
        print("[INSPECTION] Chargement du site...")
        page.goto("https://funcardmaker.thaledric.fr/")
        time.sleep(2)
        
        # Sélectionner Modern Basic
        print("[INSPECTION] Sélection du template Modern Basic...")
        page.click('img[src="resource/templateThumb/modernBasic.png"]')
        time.sleep(1)
        
        # Cliquer sur Illustration
        print("[INSPECTION] Ouverture du panel Illustration...")
        page.click('a[data-panel="illustration"]')
        time.sleep(1)
        
        # Extraire tous les scripts JavaScript
        print("\n[EXTRACTION] Scripts JavaScript utilisés par le site:")
        scripts = page.evaluate("""
            () => {
                const scripts = Array.from(document.querySelectorAll('script[src]'));
                return scripts.map(s => s.src);
            }
        """)
        
        for script in scripts:
            print(f"  - {script}")
        
        # Chercher les éléments liés au crop d'image
        print("\n[ANALYSE] Éléments liés au crop d'image:")
        
        # Inspecter imgAreaSelect
        img_area_info = page.evaluate("""
            () => {
                // Chercher les éléments imgAreaSelect
                const imgAreaElements = document.querySelectorAll('.imgareaselect-selection, .imgareaselect-outer');
                const info = {
                    hasImgAreaSelect: imgAreaElements.length > 0,
                    imgElements: []
                };
                
                // Chercher toutes les images dans le panel illustration
                const images = document.querySelectorAll('#fcm-panel-illustration img');
                images.forEach(img => {
                    info.imgElements.push({
                        src: img.src,
                        width: img.width,
                        height: img.height,
                        naturalWidth: img.naturalWidth,
                        naturalHeight: img.naturalHeight,
                        id: img.id,
                        className: img.className
                    });
                });
                
                return info;
            }
        """)
        
        print(f"  hasImgAreaSelect: {img_area_info['hasImgAreaSelect']}")
        print(f"  Images trouvées: {len(img_area_info['imgElements'])}")
        for img in img_area_info['imgElements']:
            print(f"    - {img}")
        
        # Extraire les champs cachés liés à l'illustration
        print("\n[CHAMPS CACHÉS] Champs liés à l'illustration:")
        hidden_fields = page.evaluate("""
            () => {
                const fields = document.querySelectorAll('#fcm-panel-illustration input[type="hidden"]');
                return Array.from(fields).map(f => ({
                    id: f.id,
                    name: f.name,
                    value: f.value
                }));
            }
        """)
        
        for field in hidden_fields:
            print(f"  - {field['id'] or field['name']}: {field['value']}")
        
        # Attendre que l'utilisateur inspecte
        print("\n[ATTENTE] Inspectez le site manuellement...")
        print("Uploadez une image et observez le système de crop.")
        print("Appuyez sur Entrée pour extraire le code JavaScript du crop...")
        input()
        
        # Extraire le code JavaScript lié à imgAreaSelect
        print("\n[CODE] Extraction du code imgAreaSelect:")
        img_area_code = page.evaluate("""
            () => {
                // Chercher dans tous les scripts inline
                const scripts = Array.from(document.querySelectorAll('script:not([src])'));
                let code = '';
                scripts.forEach(s => {
                    if (s.textContent.includes('imgAreaSelect') || s.textContent.includes('imgareaselect')) {
                        code += s.textContent + '\\n---\\n';
                    }
                });
                return code;
            }
        """)
        
        if img_area_code:
            print(img_area_code[:2000])  # Premiers 2000 caractères
            
            # Sauvegarder dans un fichier
            with open("funcardmaker_imgareaselect_code.txt", "w", encoding="utf-8") as f:
                f.write(img_area_code)
            print("\n[SAUVEGARDÉ] Code complet sauvegardé dans funcardmaker_imgareaselect_code.txt")
        else:
            print("  Aucun code imgAreaSelect trouvé dans les scripts inline")
        
        print("\n[FIN] Inspection terminée. Fermez le navigateur.")
        input("Appuyez sur Entrée pour fermer...")
        browser.close()

if __name__ == "__main__":
    inspect_image_crop_system()
