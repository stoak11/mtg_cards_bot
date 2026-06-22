"""
Config du set de cartes considérées comme qualité suffisante (ex: Première Edition VF).
Utilisé pour: exclure ces cartes de la génération, et les utiliser comme refs pour affiner les prompts.
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Dossier contenant les images des cartes "qualité suffisante" (ne pas régénérer, utiliser comme refs)
QUALITY_SET_DIR = PROJECT_ROOT / "exports" / "Première Edition (VF)"
