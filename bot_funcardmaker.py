import argparse
import csv
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, List, Dict, Tuple
from PIL import Image

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError


# -----------------------------
# PATHS
# -----------------------------
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
IMAGES_BASE_DIR = ROOT / "images"
SYMBOLS_DIR = ROOT / "symbols" / "raw"
EXPORTS_DIR = ROOT / "exports"
LOGS_DIR = ROOT / "logs"

# IMAGES_DIR sera défini dynamiquement selon --images-dir
IMAGES_DIR = IMAGES_BASE_DIR  # Par défaut, utiliser le dossier images/ racine

EXPORTS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)


# -----------------------------
# SITE CONFIG (validé via dump)
# -----------------------------
BASE_URL = "https://funcardmaker.thaledric.fr/"

# Menu gauche -> data-panel (dumps)
# Pour Modern Basic template
P_TEMPLATE = "template"
P_BACKGROUND = "background"  # Modern Basic utilise "background", Old Basic utilise "oldbasicbackground"
P_ILLUSTRATION = "illustration"
P_TITRE_TYPE = "titre-type"
P_MANA = "cm"
P_CAPA = "capa"
P_FE = "fe"
P_SET_SYMBOL = "se"
P_ILLUS_COPY = "illus-copy"
P_DONE = "done"

# Background grids + hidden fields (dumps)
GRID_BASE = "#fcm-background-base-grid"
GRID_CAPABOX = "#fcm-background-capabox-grid"
GRID_CAPABORDER = "#fcm-background-capaborder-grid"

FIELD_BASE = "#fcm-field-background-base"
FIELD_CAPABOX = "#fcm-field-background-capabox"
FIELD_CAPABORDER = "#fcm-field-background-capaborder"


# -----------------------------
# SYMBOLS
# -----------------------------
RARITY_TO_SYMBOL = {
    "common": "0.Logo commune.png",
    "commune": "0.Logo commune.png",
    "c": "0.Logo commune.png",
    "uncommon": "0.Logo unco.png",
    "uncommune": "0.Logo unco.png",  # Variante française
    "unco": "0.Logo unco.png",
    "u": "0.Logo unco.png",
    "rare": "0.Logo Rare.png",
    "r": "0.Logo Rare.png",
    "mythic": "0.Logo mythique.png",
    "mythique": "0.Logo mythique.png",
    "m": "0.Logo mythique.png",
}


# -----------------------------
# DATA MODEL
# -----------------------------
@dataclass
class CardRow:
    card_id: str
    name: str
    type_line: str
    mana_cost: str
    text: str
    flavor: str
    power: str
    toughness: str
    rarity: str
    vip: str  # vip_name : qui est représenté sur la carte
    creator: str  # "Réalisée par" : créateur de la carte (pour Copyright)
    illustrator: str  # "Illustrateur" : illustrateur de la carte (pour champ Illustrateur)
    bg: str  # w/u/b/r/g/m/a (déduit du mana_cost) ou tuple/list pour dual-color
    power_toughness: str = ""  # Format "3/3" (concaténation de power/toughness)
    is_dual_color: bool = False  # True si la carte a exactement 2 couleurs
    dual_colors: Optional[List[str]] = None  # Liste des 2 couleurs pour cartes bicolores


# -----------------------------
# UTIL
# -----------------------------
def now_stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def safe_name(s: str, max_len: int = 90) -> str:
    # Windows safe + pas de point final
    s = (s or "").strip()
    s = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.rstrip(". ").strip()
    if len(s) > max_len:
        s = s[:max_len].rstrip(". ").strip()
    return s or "card"


def normalize_bg(bg: str) -> str:
    bg = (bg or "").strip().lower()
    mapping = {
        "blanc": "w", "white": "w",
        "bleu": "u", "blue": "u",
        "noir": "b", "black": "b",
        "rouge": "r", "red": "r",
        "vert": "g", "green": "g",
        "multicolore": "m", "multi": "m",
        "artefact": "a", "artifact": "a",
    }
    return mapping.get(bg, bg)


def to_land(bg: str) -> str:
    bg = normalize_bg(bg)
    if bg in ("lw", "lu", "lb", "lr", "lg", "lm"):
        return bg
    if bg in ("w", "u", "b", "r", "g"):
        return "l" + bg
    return "lm"


def symbol_path(rarity: str) -> Optional[Path]:
    r = (rarity or "").strip().lower()
    fn = RARITY_TO_SYMBOL.get(r)
    if not fn:
        return None
    p = SYMBOLS_DIR / fn
    return p if p.exists() else None


def resolve_image(card_id: str, vip: str) -> Optional[Path]:
    """
    Résout le chemin de l'image en cherchant plusieurs formats :
    - images/<vip>/001.png (format simple)
    - images/<vip>/001_*.png (format avec nom, ex: 001_livreur_dominos.png)
    - images/no_vip/001.png (fallback)
    - images/no_vip/001_*.png (fallback avec nom)
    - Si IMAGES_DIR pointe vers un dossier racine (ex: "Cartes Validées"), cherche directement dedans
    
    Le card_id peut être au format "001" ou "1" - on normalise à 3 chiffres.
    """
    cid = (card_id or "").strip()
    if not cid:
        return None
    
    # Normaliser le card_id à 3 chiffres (001, 002, etc.)
    if cid.isdigit():
        cid = f"{int(cid):03d}"

    cap = (vip or "").strip()
    candidates = []
    
    # Si IMAGES_DIR est un dossier racine (pas dans images/), chercher directement dedans
    if IMAGES_DIR.exists() and IMAGES_DIR.is_dir():
        # Chercher directement dans le dossier racine (ex: "Validées")
        # Format: 001.png, 001.jpg, 016.png, 016.jpg, etc. (avec ou sans zéro initial)
        # Essayer avec le format 3 chiffres (prioriser *_resized.* si présent)
        candidates.append(IMAGES_DIR / f"{cid}_resized.png")
        candidates.append(IMAGES_DIR / f"{cid}_resized.jpg")
        candidates.append(IMAGES_DIR / f"{cid}.png")
        candidates.append(IMAGES_DIR / f"{cid}.jpg")
        # Essayer aussi sans le zéro initial si cid commence par 0 (ex: 016 -> 16)
        if cid.startswith("0") and len(cid) == 3:
            cid_no_zero = cid.lstrip("0") or "0"  # Garder au moins "0" si cid = "000"
            candidates.append(IMAGES_DIR / f"{cid_no_zero}.png")
            candidates.append(IMAGES_DIR / f"{cid_no_zero}.jpg")
        # Patterns avec underscore, espace ou tiret après l'ID
        pattern_file_png = list(IMAGES_DIR.glob(f"{cid}_*.png")) + list(IMAGES_DIR.glob(f"{cid} *.png")) + list(IMAGES_DIR.glob(f"{cid}-*.png"))
        pattern_file_jpg = list(IMAGES_DIR.glob(f"{cid}_*.jpg")) + list(IMAGES_DIR.glob(f"{cid} *.jpg")) + list(IMAGES_DIR.glob(f"{cid}-*.jpg"))
        candidates.extend(pattern_file_png)
        candidates.extend(pattern_file_jpg)
        # Chercher aussi tous les fichiers qui commencent par le numéro (pour gérer 016.jpg, 022.png, 291 - Ile.png, etc.)
        if cid.startswith("0") and len(cid) == 3:
            cid_no_zero = cid.lstrip("0") or "0"
            all_files = list(IMAGES_DIR.glob(f"{cid_no_zero}.*"))
            candidates.extend(all_files)
    
    # Chercher dans le dossier du vip d'abord (multi "Maxime+Stan" -> essayer "Maxime" puis "Stan")
    if cap:
        cap_folders = [cap]
        if "+" in cap:
            cap_folders = [c.strip() for c in cap.split("+") if c.strip()] + [cap]
        for cap_name in cap_folders:
            cap_dir = IMAGES_DIR / cap_name
            if cap_dir.exists():
                candidates.append(cap_dir / f"{cid}_resized.png")
                candidates.append(cap_dir / f"{cid}_resized.jpg")
                candidates.append(cap_dir / f"{cid}.png")
                candidates.append(cap_dir / f"{cid}.jpg")
                pattern_file = list(cap_dir.glob(f"{cid}_*.png")) + list(cap_dir.glob(f"{cid}_*.jpg"))
                candidates.extend(pattern_file)
    
    # Fallback sur no_vip
    no_cap_dir = IMAGES_DIR / "no_vip"
    if no_cap_dir.exists():
        candidates.append(no_cap_dir / f"{cid}_resized.png")
        candidates.append(no_cap_dir / f"{cid}_resized.jpg")
        # Format simple: 001.png
        candidates.append(no_cap_dir / f"{cid}.png")
        # Format avec nom: 001_*.png
        pattern_file = no_cap_dir.glob(f"{cid}_*.png")
        candidates.extend(list(pattern_file))

    # Retourner le premier fichier trouvé
    for p in candidates:
        if p.exists():
            return p
    return None


# -----------------------------
# CSV
# -----------------------------
def sniff_delimiter(sample: str) -> str:
    # simple, efficace FR/EN
    return ";" if sample.count(";") > sample.count(",") else ","


def parse_mana_colors(mana: str) -> List[str]:
    """
    Extrait les couleurs Magic du coût de mana (ex: {5}{W} -> ['W']).
    """
    mana = mana or ""
    tokens = re.findall(r"\{([^}]+)\}", mana.upper())
    colors: List[str] = []
    for t in tokens:
        # Ignorer les chiffres et symboles génériques
        if t in ["W", "U", "B", "R", "G"] and t not in colors:
            colors.append(t)
        # Gérer les mana hybride (ex: {W/U})
        if "/" in t:
            for c in ["W", "U", "B", "R", "G"]:
                if c in t and c not in colors:
                    colors.append(c)
    return colors


def parse_color_column(color_str: str) -> List[str]:
    """
    Parse la colonne "Couleur" du CSV qui contient des valeurs comme "['W']" ou "['R', 'W']".
    Retourne une liste des couleurs (ex: ['W', 'R']).
    """
    if not color_str:
        return []
    
    # Nettoyer la chaîne et extraire les couleurs
    color_str = color_str.strip()
    # Enlever les crochets et guillemets
    color_str = color_str.strip("[]'\"")
    # Séparer par virgule
    colors = []
    for part in color_str.split(","):
        part = part.strip().strip("'\"")
        if part and part.upper() in ["W", "U", "B", "R", "G"]:
            colors.append(part.upper())
    
    return colors


def _fold_ascii(s: str) -> str:
    import unicodedata

    s = (s or "").strip().lower()
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def infer_basic_land_color(name: str, type_line: str, rules_text: str) -> Optional[str]:
    """
    Pour les terrains de base sans coût/couleur dans le CSV, infère la couleur de fond.
    Retourne 'w','u','b','r','g' ou None.
    """
    blob = " ".join([name or "", type_line or "", rules_text or ""])
    blob = _fold_ascii(blob)

    # FR / EN
    if "plaine" in blob or "plains" in blob:
        return "w"
    if "ile" in blob or "island" in blob:
        return "u"
    if "marais" in blob or "swamp" in blob:
        return "b"
    if "montagne" in blob or "mountain" in blob:
        return "r"
    if "foret" in blob or "forest" in blob:
        return "g"
    return None


def guess_background_from_mana(
    mana_cost: str,
    type_line: str = "",
    color_column: str = "",
    name: str = "",
    rules_text: str = "",
) -> Tuple[str, bool, Optional[List[str]]]:
    """
    Détermine la couleur de fond de la carte à partir de son coût de mana et/ou colonne Couleur.
    Retourne: (bg, is_dual_color, dual_colors)
    - bg: w/u/b/r/g/m/a (ou lw/lu/lb/lr/lg/lm pour les terrains)
    - is_dual_color: True si exactement 2 couleurs
    - dual_colors: Liste des 2 couleurs si is_dual_color=True, sinon None
    """
    # Priorité à la colonne "Couleur" si disponible
    colors = []
    if color_column:
        colors = parse_color_column(color_column)
    
    # Sinon, utiliser le mana_cost
    if not colors:
        colors = parse_mana_colors(mana_cost)
    
    tline = (type_line or "").lower()
    
    # Terrains
    if "terrain" in tline or "land" in tline:
        # IMPORTANT:
        # - Base/Boîtes attendent w/u/b/r/g/m/a (pas lw/lu/...)
        # - Liseré est calculé via to_land(bg) => lw/lu/.../lm
        if len(colors) == 1:
            return (colors[0].lower(), False, None)
        if len(colors) >= 2:
            return ("m", False, None)

        inferred = infer_basic_land_color(name, type_line, rules_text)
        if inferred:
            return (inferred, False, None)
        return ("a", False, None)  # Terrain incolore par défaut
    
    # Cartes normales
    if len(colors) == 1:
        return (colors[0].lower(), False, None)
    if len(colors) == 2:
        # Carte bicolore: retourner les deux couleurs en minuscules
        dual_colors = [c.lower() for c in colors]
        return ("m", True, dual_colors)  # "m" pour multicolore, mais on a les couleurs exactes
    if len(colors) >= 2:
        return ("m", False, None)  # Multicolore (3+ couleurs)
    
    return ("a", False, None)  # Artefact/incolore par défaut


def read_cards(csv_path: Path, limit: int) -> List[CardRow]:
    raw = csv_path.read_text(encoding="utf-8-sig", errors="ignore")
    delim = sniff_delimiter(raw[:5000])

    def get(row: Dict[str, str], *keys: str) -> str:
        for k in keys:
            if k in row and (row[k] or "").strip():
                return (row[k] or "").strip()
        return ""

    cards: List[CardRow] = []
    with csv_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as f:
        reader = csv.DictReader(f, delimiter=delim)
        for row in reader:
            # Try multiple column names for ID
            cid = get(row, "id", "ID", "card_id", "Index", "index", "num", "numero", "number")
            name = get(row, "name", "Name", "nom", "Titre", "title")
            if not cid or not name:
                continue

            cid = cid.strip()
            if cid.isdigit():
                cid = cid.zfill(3)

            # Extraire les couleurs depuis le coût de mana et/ou la colonne "Couleur"
            mana_cost = get(row, "manaCost", "mana_cost", "Mana", "cost", "manaCost")
            type_line = get(row, "Type", "type", "type_line")
            color_column = get(row, "Couleur", "color", "Color")
            rules_text = get(row, "text", "Text", "rules_text", "Rules")
            bg, is_dual_color, dual_colors = guess_background_from_mana(
                mana_cost, type_line, color_column, name=name, rules_text=rules_text
            )
            
            # Concaténer power et toughness avec "/" pour le format Force/Endurance
            power = get(row, "power", "Power", "force")
            toughness = get(row, "toughness", "Toughness", "endurance")
            power_toughness = None
            if power and toughness:
                power_toughness = f"{power}/{toughness}"

            # ATTENTION: Pour trouver les images, utiliser vip_name (pas "Réalisée par")
            # "Réalisée par" indique qui a créé la carte, pas qui est représenté
            vip_for_image = get(row, "vip_name", "vip", "VIP présent", "S", "artist", "Artist")
            
            # Lire "Réalisée par" pour le champ Copyright
            # Gérer les variations d'encodage et de nom de colonne
            creator = ""
            for col_key in row.keys():
                col_lower = col_key.lower()
                # Chercher les colonnes contenant "alis" et "par" (pour "Réalisée par")
                if "alis" in col_lower and "par" in col_lower and "vip" not in col_lower:
                    creator = get(row, col_key)
                    break
            # Si pas trouvé, essayer directement
            if not creator:
                creator = get(row, "Réalisée par", "realisee par", "realisée par", "created by", "creator")
            
            # Lire "Illustrateur" pour le champ Illustrateur
            illustrator = get(row, "Illustrateur", "illustrateur", "illustrator", "artist")
            
            cards.append(
                CardRow(
                    card_id=cid,
                    name=name,
                    type_line=type_line,
                    mana_cost=mana_cost,
                    text=rules_text,
                    flavor=get(row, "flavor_text", "Flavor", "flavor", "flavorText"),
                    power=power,
                    toughness=toughness,
                    rarity=get(row, "rarity", "Rarity", "rarete", "rareté"),
                    vip=vip_for_image,  # Utiliser vip_name pour les images
                    creator=creator,  # "Réalisée par" pour le Copyright
                    illustrator=illustrator if illustrator else "",  # "Illustrateur" pour le champ Illustrateur
                    bg=bg,
                    power_toughness=power_toughness or "",
                    is_dual_color=is_dual_color,
                    dual_colors=dual_colors,
                )
            )
            if limit > 0 and len(cards) >= limit:
                break

    return cards


# -----------------------------
# PLAYWRIGHT HELPERS
# -----------------------------
def open_panel(page, panel_id: str, timeout: int = 8000):
    """
    Ouvre un panneau en cliquant sur son lien dans le menu latéral,
    puis attend que le panneau soit actif et visible.
    Pour Modern Basic, essaie d'abord avec le data-panel, puis avec le texte du menu.
    """
    # Essayer d'abord avec le data-panel
    link = page.locator(f'nav#fcm-menu a[data-panel="{panel_id}"]').first
    if link.count() == 0:
        # Si le data-panel n'existe pas, essayer de trouver par texte
        # Mapping des panneaux vers leur texte dans le menu
        panel_texts = {
            "background": "Fond de carte",
            "illustration": "Illustration",
            "titre-type": "Titre et type",
            "cm": "Coût de mana",
            "capa": "Capacité",
            "fe": "Force / Endurance",
            "se": "Symbole d'extension",
            "illus-copy": "Illustrateur",  # Peut aussi être "Copyright" ou "Illustrateur"
            "done": "Terminé"
        }
        text = panel_texts.get(panel_id, "")
        if text:
            link = page.locator('nav#fcm-menu').get_by_text(text, exact=False).first
        else:
            raise PWTimeoutError(f"Panneau '{panel_id}' introuvable (ni data-panel ni texte)")
    
    link.wait_for(state="visible", timeout=timeout)
    link.scroll_into_view_if_needed()
    page.wait_for_timeout(50)  # Réduit de 100ms
    link.click()
    page.wait_for_timeout(100)  # Réduit de 150ms
    
    # Attend que le panneau soit actif et visible (timeout réduit)
    panel = page.locator(f"section#fcm-panel-{panel_id}.active").first
    try:
        panel.wait_for(state="visible", timeout=5000)  # Timeout réduit à 5s
    except:
        # Fallback: vérifier si un panneau actif existe
        page.locator("section.fcm-panel.active").first.wait_for(state="visible", timeout=3000)
    
    # Attente minimale pour la stabilité
    page.wait_for_timeout(100)  # Réduit de 250ms


def click_new_card(page, timeout: int = 15000):
    """
    Clique sur le bouton "Nouvelle carte" pour commencer une nouvelle carte.
    """
    btn = page.locator("#fcm-new-card")
    btn.wait_for(state="visible", timeout=timeout)
    btn.scroll_into_view_if_needed()
    page.wait_for_timeout(100)
    btn.click()
    page.wait_for_timeout(2000)  # Attendre que le menu se charge
    page.locator("nav#fcm-menu").wait_for(state="visible", timeout=timeout)


def choose_template_old_basic(page, timeout: int = 20000):
    """
    Sélectionne le template "Old Basic" après avoir cliqué sur "Nouvelle carte".
    """
    open_panel(page, P_TEMPLATE, timeout=timeout)
    panel = page.locator("section#fcm-panel-template.active")
    tile = panel.get_by_text("Old Basic", exact=False).first
    tile.wait_for(state="visible", timeout=timeout)
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(150)
    tile.click()
    page.wait_for_timeout(2000)  # Attendre que le menu se mette à jour
    # Attendre que "Fond de carte" existe dans le menu
    page.locator(f'nav#fcm-menu a[data-panel="{P_BACKGROUND}"]').first.wait_for(state="visible", timeout=timeout)


def choose_template_modern_basic(page, timeout: int = 10000):
    """
    Sélectionne le template "Modern Basic" après avoir cliqué sur "Nouvelle carte".
    """
    open_panel(page, P_TEMPLATE, timeout=5000)
    panel = page.locator("section#fcm-panel-template.active")
    # Utiliser le bouton avec data-value="modern-basic" pour plus de fiabilité
    tile = panel.locator('button.fcm-selector-button[data-value="modern-basic"]').first
    if tile.count() == 0:
        # Fallback sur le texte si le sélecteur data-value ne fonctionne pas
        tile = panel.get_by_text("Modern Basic", exact=False).first
    tile.wait_for(state="visible", timeout=5000)
    tile.scroll_into_view_if_needed()
    page.wait_for_timeout(50)  # Réduit
    tile.click()
    page.wait_for_timeout(1500)  # Réduit de 3000ms à 1500ms
    
    # Attendre que le menu soit visible (timeout réduit)
    page.locator('nav#fcm-menu').first.wait_for(state="visible", timeout=5000)
    page.wait_for_timeout(300)  # Réduit de 1000ms


def wait_hidden_value(page, field_css: str, expected: str, timeout: int = 5000):
    """
    Attend que le champ caché ait la valeur attendue.
    """
    try:
        page.wait_for_function(
            """(sel, exp) => {
                const el = document.querySelector(sel);
                return !!el && (el.value || "") === exp;
            }""",
            arg=(field_css, expected),
            timeout=timeout,
        )
    except Exception:
        # Si le timeout est dépassé, vérifier quand même la valeur
        actual = page.locator(field_css).first.get_attribute("value") or ""
        if actual != expected:
            print(f"    [WARN] Champ {field_css} attendu '{expected}' mais a '{actual}'")
        # Ne pas lever d'exception, continuer quand même


def _expand_panel_section_if_needed(page, section_locator):
    """
    Certaines sections se comportent comme un accordéon. 
    Développe la section si nécessaire en cliquant sur le header.
    """
    try:
        # Le header est souvent un h3 dans la section
        h = section_locator.locator("h3").first
        if h.count() > 0 and not section_locator.is_visible():
            h.scroll_into_view_if_needed()
            page.wait_for_timeout(150)
            h.click()
            page.wait_for_timeout(250)
    except Exception:
        pass


def _set_bg_value_in_grid_modern(page, section_label: str, val: str, timeout: int = 15000):
    """
    Pour Modern Basic: trouve la grille par le label de section ("Base", "Liseré", "Boîtes")
    et clique sur le bouton avec la valeur donnée.
    """
    try:
        panel = page.locator("section.fcm-panel.active")
        
        # Chercher toutes les grilles de couleurs dans le panneau
        all_grids = panel.locator(".fcm-selector-inner, div.fcm-selector-inner")
        
        # Trouver la grille qui correspond à la section en cherchant près du label
        # Approche: trouver le label, puis chercher la grille la plus proche qui contient le bouton
        label = panel.get_by_text(section_label, exact=False).first
        if label.count() == 0:
            print(f"    [DEBUG] Section '{section_label}' introuvable")
            return False
        
        # Chercher la grille qui contient le bouton avec la valeur
        # et qui est dans la même section que le label
        for i in range(all_grids.count()):
            test_grid = all_grids.nth(i)
            btn_test = test_grid.locator(f"button.fcm-selector-button[data-value='{val}']").first
            if btn_test.count() > 0:
                # Vérifier si cette grille est dans la même section que le label
                # En comparant les positions ou en vérifiant le contexte
                grid = test_grid
                break
        else:
            # Si on ne trouve pas, essayer de trouver la grille par ordre (Base=0, Liseré=1, Boîtes=2)
            section_order = {"Base": 0, "Liseré": 1, "Boîtes": 2}
            order = section_order.get(section_label, -1)
            if order >= 0 and all_grids.count() > order:
                grid = all_grids.nth(order)
            else:
                print(f"    [DEBUG] Grille pour '{section_label}' introuvable")
                return False
        
        grid.wait_for(state="visible", timeout=timeout)
        grid.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        
        # Chercher le bouton avec la valeur exacte
        btn = grid.locator(f"button.fcm-selector-button[data-value='{val}']").first
        if btn.count() == 0:
            print(f"    [DEBUG] Bouton data-value='{val}' introuvable dans '{section_label}'")
            return False
        
        btn.wait_for(state="visible", timeout=timeout)
        btn.scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        btn.click()
        page.wait_for_timeout(200)
        return True
    except Exception as e:
        print(f"    [ERROR] Erreur dans _set_bg_value_in_grid_modern('{section_label}', '{val}'): {e}")
        return False


def _set_bg_value_in_grid(page, grid_id: str, val: str, timeout: int = 15000):
    """
    Clique sur le bouton de couleur dans une grille spécifique par son ID.
    grid_id: "fcm-background-base-grid", "fcm-background-capabox-grid", etc.
    Compatible avec Old Basic (par ID) et Modern Basic (fallback par section).
    """
    try:
        panel = page.locator("section.fcm-panel.active")
        
        # Essayer d'abord avec l'ID CSS (Old Basic)
        grid = panel.locator(f"#{grid_id}").first
        if grid.count() == 0:
            # Pour Modern Basic, utiliser les labels de section
            section_map = {
                "fcm-background-base-grid": "Base",
                "fcm-background-capabox-grid": "Boîtes",
                "fcm-background-capaborder-grid": "Liseré"
            }
            section_name = section_map.get(grid_id)
            if section_name:
                return _set_bg_value_in_grid_modern(page, section_name, val, timeout)
            else:
                print(f"    [DEBUG] Grille '{grid_id}' introuvable")
                return False
        
        grid.wait_for(state="visible", timeout=5000)  # Réduit
        grid.scroll_into_view_if_needed()
        page.wait_for_timeout(50)  # Réduit de 150ms
        
        # Chercher le bouton avec la valeur exacte
        btn = grid.locator(f"button.fcm-selector-button[data-value='{val}']").first
        if btn.count() == 0:
            print(f"    [DEBUG] Bouton data-value='{val}' introuvable dans '{grid_id}'")
            return False
        
        btn.wait_for(state="visible", timeout=3000)  # Réduit
        btn.scroll_into_view_if_needed()
        page.wait_for_timeout(50)  # Réduit de 100ms
        btn.click()
        page.wait_for_timeout(100)  # Réduit de 200ms
        return True
    except Exception as e:
        print(f"    [ERROR] Erreur dans _set_bg_value_in_grid('{grid_id}', '{val}'): {e}")
        return False


def _activate_hybrid_mode(page, section_label: str, timeout: int = 5000):
    """
    Active le mode "Hybride" pour une section donnée (Base, Boîtes, Liseré).
    Retourne True si le bouton Hybride a été cliqué avec succès.
    """
    try:
        panel = page.locator("section.fcm-panel.active")
        
        # Trouver la section par son label
        label = panel.get_by_text(section_label, exact=False).first
        if label.count() == 0:
            print(f"    [DEBUG] Section '{section_label}' introuvable pour Hybride")
            return False
        
        # Chercher le bouton "Hybride" dans la toolbar de cette section
        # Le bouton est dans un div.fcm-panel-top-toolbar près du label
        # Structure: h3.has-panel-top > div.fcm-panel-top-toolbar > button.fcm-toggle-duoselector
        section_container = label.locator("xpath=ancestor::div[contains(@class, 'fcm-selector')]").first
        if section_container.count() == 0:
            # Fallback: chercher directement dans le panel
            hybrid_btn = panel.locator(f"button.fcm-toggle-button.fcm-toggle-duoselector:has-text('Hybride')").first
        else:
            hybrid_btn = section_container.locator("button.fcm-toggle-button.fcm-toggle-duoselector").first
        
        if hybrid_btn.count() == 0:
            print(f"    [DEBUG] Bouton Hybride introuvable pour '{section_label}'")
            return False
        
        # Vérifier si déjà actif (classe "active")
        try:
            is_active = "active" in (hybrid_btn.get_attribute("class") or "")
        except:
            is_active = False
            
        if not is_active:
            hybrid_btn.wait_for(state="visible", timeout=timeout)
            hybrid_btn.scroll_into_view_if_needed()
            page.wait_for_timeout(100)
            hybrid_btn.click()
            page.wait_for_timeout(1000)  # PAUSE LONGUE pour que le mode hybride s'active complètement
            print(f"    [BG] Mode Hybride activé pour '{section_label}'")
        else:
            print(f"    [BG] Mode Hybride déjà actif pour '{section_label}'")
        
        return True
    except Exception as e:
        print(f"    [ERROR] Erreur lors de l'activation du mode Hybride pour '{section_label}': {e}")
        return False


def _set_dual_color_in_grid(page, section_label: str, color1: str, color2: str, timeout: int = 8000):
    """
    Définit deux couleurs en mode hybride pour une section donnée.
    color1 sera à gauche (G), color2 à droite (D).
    """
    try:
        # Activer le mode hybride d'abord
        if not _activate_hybrid_mode(page, section_label, timeout):
            return False
        
        panel = page.locator("section.fcm-panel.active")
        
        # Trouver la grille de couleurs pour cette section
        # Pour "Base", utiliser directement l'ID si disponible
        grid = None
        if section_label == "Base":
            # Essayer d'abord avec l'ID spécifique
            grid = panel.locator("#fcm-background-base-grid").first
            if grid.count() == 0:
                # Fallback: chercher par label puis grille suivante
                label = panel.get_by_text("Base", exact=False).first
                if label.count() > 0:
                    grid = label.locator("xpath=following::div[contains(@class, 'fcm-selector-inner')][1]").first
        
        if not grid or grid.count() == 0:
            # Pour les autres sections, utiliser la logique par ordre ou par label
            all_grids = panel.locator(".fcm-selector-inner, div.fcm-selector-inner")
            section_order = {"Base": 0, "Liseré": 1, "Boîtes": 2, "Capabox": 1, "Bordure capabox": 2}
            order = section_order.get(section_label, -1)
            
            if order >= 0 and all_grids.count() > order:
                grid = all_grids.nth(order)
            else:
                # Fallback: chercher par label
                label = panel.get_by_text(section_label, exact=False).first
                if label.count() == 0:
                    print(f"    [DEBUG] Label '{section_label}' introuvable")
                    return False
                # Trouver la grille la plus proche
                grid = label.locator("xpath=following::div[contains(@class, 'fcm-selector-inner')][1]").first
                if grid.count() == 0:
                    print(f"    [DEBUG] Grille pour '{section_label}' introuvable après le label")
                    return False
        
        print(f"    [DEBUG] Recherche de la grille pour '{section_label}'...")
        grid.wait_for(state="visible", timeout=3000)
        grid.scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        
        # Lister tous les boutons disponibles pour debug
        all_buttons = grid.locator("button.fcm-selector-button").all()
        print(f"    [DEBUG] Nombre de boutons trouvés dans la grille: {len(all_buttons)}")
        if len(all_buttons) > 0:
            for i, btn in enumerate(all_buttons[:5]):  # Afficher les 5 premiers
                data_val = btn.get_attribute("data-value") or "N/A"
                print(f"    [DEBUG] Bouton {i}: data-value='{data_val}'")
        
        # APPROCHE ALTERNATIVE POUR LA BASE: utiliser JavaScript pour forcer la sélection
        if section_label == "Base":
            print(f"    [DEBUG] Base: utilisation de JavaScript pour forcer la sélection...")
            try:
                # Récupérer les boutons par data-value
                js_code = f"""
                (function() {{
                    const grid = document.querySelector('#fcm-background-base-grid') || 
                                document.querySelector('.fcm-selector-inner');
                    if (!grid) return false;
                    
                    const btn1 = grid.querySelector('button[data-value="{color1}"]');
                    const btn2 = grid.querySelector('button[data-value="{color2}"]');
                    
                    if (!btn1 || !btn2) return false;
                    
                    // Désélectionner toutes les couleurs actives
                    grid.querySelectorAll('button.active').forEach(btn => {{
                        btn.classList.remove('active');
                    }});
                    
                    // Ajouter active aux deux boutons
                    btn1.classList.add('active');
                    btn2.classList.add('active');
                    
                    // Simuler les événements click pour que le site enregistre
                    btn1.click();
                    setTimeout(() => btn2.click(), 300);
                    
                    return true;
                }})();
                """
                result = page.evaluate(js_code)
                if result:
                    print(f"    [DEBUG] JavaScript a réussi pour Base")
                    page.wait_for_timeout(1000)
                    
                    # Vérifier si ça a fonctionné
                    final_active = grid.locator("button.fcm-selector-button.active").count()
                    if final_active >= 2:
                        print(f"    [BG] OK Base definie a {color1}/{color2} (via JavaScript)")
                        return True
                else:
                    print(f"    [DEBUG] JavaScript a échoué pour Base, fallback sur approche standard")
            except Exception as e:
                print(f"    [DEBUG] Erreur JavaScript: {e}, fallback sur approche standard")
        
        # APPROCHE STANDARD pour toutes les autres sections (et fallback pour Base)
        # IMPORTANT: Désélectionner toutes les couleurs actives avant de sélectionner les nouvelles
        active_buttons = grid.locator("button.fcm-selector-button.active").all()
        if len(active_buttons) > 0:
            print(f"    [DEBUG] Désélection de {len(active_buttons)} couleur(s) déjà sélectionnée(s)...")
            for active_btn in active_buttons:
                try:
                    active_btn.scroll_into_view_if_needed()
                    page.wait_for_timeout(50)
                    active_btn.click(force=True)
                    page.wait_for_timeout(200)
                except Exception as e:
                    print(f"    [DEBUG] Erreur lors de la désélection: {e}")
        
        # Attendre que toutes les désélections soient prises en compte
        page.wait_for_timeout(500)
        
        # Vérifier qu'aucune couleur n'est plus active - si oui, ré-essayer plus agressivement
        remaining_active = grid.locator("button.fcm-selector-button.active").count()
        attempts = 0
        while remaining_active > 0 and attempts < 3:
            print(f"    [WARN] {remaining_active} couleur(s) encore active(s), tentative {attempts+1}/3...")
            active_buttons = grid.locator("button.fcm-selector-button.active").all()
            for active_btn in active_buttons:
                try:
                    active_btn.click(force=True)
                    page.wait_for_timeout(200)
                except:
                    pass
            page.wait_for_timeout(500)
            remaining_active = grid.locator("button.fcm-selector-button.active").count()
            attempts += 1
        
        # Cliquer sur la première couleur (gauche) - CRITIQUE: doit être la première sélection
        print(f"    [DEBUG] Recherche du bouton avec data-value='{color1}'...")
        btn1 = grid.locator(f"button.fcm-selector-button[data-value='{color1}']").first
        if btn1.count() == 0:
            print(f"    [DEBUG] Couleur '{color1}' introuvable dans '{section_label}'")
            print(f"    [DEBUG] Tentative avec sélecteur alternatif...")
            # Essayer de trouver par le titre ou autre attribut
            btn1 = grid.locator(f"button.fcm-selector-button").filter(has_text=color1.upper()).first
            if btn1.count() == 0:
                return False
        
        print(f"    [DEBUG] Bouton '{color1}' trouvé, attente de visibilité...")
        try:
            btn1.wait_for(state="visible", timeout=5000)
            btn1.scroll_into_view_if_needed()
            page.wait_for_timeout(200)
            print(f"    [DEBUG] Clic sur '{color1}' (première couleur, gauche)...")
            btn1.click(force=True)  # Force le clic
            page.wait_for_timeout(800)  # Pause longue pour que le mode hybride s'active
            
            print(f"    [BG] Couleur gauche '{color1}' sélectionnée pour '{section_label}'")
        except Exception as e:
            print(f"    [ERROR] Erreur lors du clic sur '{color1}': {e}")
            return False
        
        # Cliquer sur la deuxième couleur (droite) - CRITIQUE: doit être la deuxième sélection
        print(f"    [DEBUG] Recherche du bouton avec data-value='{color2}'...")
        btn2 = grid.locator(f"button.fcm-selector-button[data-value='{color2}']").first
        if btn2.count() == 0:
            print(f"    [DEBUG] Couleur '{color2}' introuvable dans '{section_label}'")
            return False
        
        print(f"    [DEBUG] Bouton '{color2}' trouvé, attente de visibilité...")
        try:
            btn2.wait_for(state="visible", timeout=5000)
            btn2.scroll_into_view_if_needed()
            page.wait_for_timeout(200)
            print(f"    [DEBUG] Clic sur '{color2}' (deuxième couleur, droite)...")
            btn2.click(force=True)  # Force le clic
            page.wait_for_timeout(800)  # Pause longue
            
            print(f"    [BG] Couleur droite '{color2}' sélectionnée pour '{section_label}'")
        except Exception as e:
            print(f"    [ERROR] Erreur lors du clic sur '{color2}': {e}")
            return False
        
        # Vérification finale: s'assurer que les deux couleurs sont bien sélectionnées
        page.wait_for_timeout(300)  # Pause pour stabilisation
        final_active = grid.locator("button.fcm-selector-button.active").count()
        
        if final_active < 2:
            print(f"    [WARN] Seulement {final_active} couleur(s) active(s), tentative de re-clic...")
            # Tenter de re-cliquer sur les deux boutons dans l'ordre
            try:
                btn1.click(force=True)
                page.wait_for_timeout(400)
                btn2.click(force=True)
                page.wait_for_timeout(400)
                final_active = grid.locator("button.fcm-selector-button.active").count()
            except:
                pass
        
        if final_active >= 2:
            print(f"    [BG] OK {section_label} definie a {color1}/{color2}")
            return True
        else:
            print(f"    [ERROR] Échec de la sélection hybride: {final_active} couleur(s) active(s)")
            # Pour certaines sections, une seule couleur peut être acceptable
            if section_label == "Base" and final_active == 1:
                print(f"    [WARN] Impossible de definir la {section_label} en bicolore")
                return False  # Retourner False mais continuer
            return False
    except Exception as e:
        print(f"    [ERROR] Erreur dans _set_dual_color_in_grid('{section_label}', '{color1}', '{color2}'): {e}")
        return False


def set_background(page, bg: str, is_dual_color: bool = False, dual_colors: Optional[List[str]] = None, is_land: bool = False):
    """
    Définit les couleurs de fond de la carte:
    - Base + Boîtes prennent bg (w/u/b/r/g/m/a) si le bouton existe
    - Liseré (Border) est land-only => on clique lw/lu/.../lm
    - Si is_dual_color=True, active le mode hybride et sélectionne les deux couleurs
    Compatible avec Modern Basic et Old Basic.
    """
    # Ouvrir le panneau background
    try:
        page.locator('nav#fcm-menu').get_by_text("Fond de carte", exact=False).first.click()
        page.wait_for_timeout(500)  # Réduit de 1500ms
    except:
        # Si ça ne marche pas, utiliser open_panel avec le data-panel
        open_panel(page, P_BACKGROUND, timeout=8000)  # Réduit de 20000ms
    
    # Vérifie qu'on est bien sur le panneau background (timeout réduit)
    panel = page.locator("section.fcm-panel.active")
    panel.get_by_text("Le fond de carte", exact=False).first.wait_for(state="visible", timeout=5000)  # Réduit de 15000ms
    
    # Normaliser la couleur (déjà normalisée depuis guess_background_from_mana, mais on s'assure)
    bg = (bg or "").strip().lower()
    if not bg or bg not in ["w", "u", "b", "r", "g", "m", "a", "lw", "lu", "lb", "lr", "lg", "lm"]:
        bg = "w"  # Défaut blanc
    
    # Pour les terrains, on veut un look cohérent avec la couleur principale,
    # pas un liseré "multicolore" doré forcé.
    if is_land:
        land = bg
    else:
        land = to_land(bg)
    
    # Gérer les cartes bicolores
    if is_dual_color and dual_colors and len(dual_colors) == 2:
        # L'ordre dans dual_colors vient du CSV, mais pour l'affichage hybride,
        # on veut généralement l'ordre alphabétique ou l'ordre WUBRG
        # Pour l'instant, on garde l'ordre du CSV mais on s'assure que c'est bien w puis g si c'est w/g
        color1, color2 = dual_colors[0].lower(), dual_colors[1].lower()
        
        # Si les couleurs sont dans le mauvais ordre (ex: g/w au lieu de w/g), les inverser
        # Ordre préféré: W, U, B, R, G (ordre WUBRG)
        color_order = {"w": 0, "u": 1, "b": 2, "r": 3, "g": 4}
        if color_order.get(color1, 99) > color_order.get(color2, 99):
            # Inverser si color1 vient après color2 dans l'ordre WUBRG
            color1, color2 = color2, color1
            print(f"    [DEBUG] Ordre des couleurs inversé pour respecter WUBRG: {color1}/{color2}")
        
        print(f"    [BG] Application couleurs bicolores: Base={color1}/{color2}, Boîtes={color1}/{color2}, Liseré={color1}/{color2}")
        
        # Base - Mode hybride avec deux couleurs
        if _set_dual_color_in_grid(page, "Base", color1, color2, timeout=8000):
            print(f"    [BG] OK Base definie a {color1}/{color2}")
        else:
            print(f"    [WARN] Impossible de definir la Base en bicolore")
        
        # Attendre un peu pour que les changements soient pris en compte
        page.wait_for_timeout(800)
        
        # Boîtes - Mode hybride avec deux couleurs
        if _set_dual_color_in_grid(page, "Boîtes", color1, color2, timeout=8000):
            print(f"    [BG] OK Boîtes definie a {color1}/{color2}")
        else:
            print(f"    [WARN] Impossible de definir les Boîtes en bicolore")
        
        # Attendre un peu pour que les changements soient pris en compte
        page.wait_for_timeout(800)
        
        # Liseré - Mode hybride avec deux couleurs (comme Base et Boîtes)
        try:
            if _set_dual_color_in_grid(page, "Liseré", color1, color2, timeout=8000):
                print(f"    [BG] OK Liseré definie a {color1}/{color2}")
            else:
                print(f"    [WARN] Impossible de definir le Liseré en bicolore")
        except Exception as e:
            print(f"    [ERROR] Erreur lors de la définition du Liseré bicolore: {e}")
            # Continuer même en cas d'erreur
        
        # Attendre un peu pour que tous les changements soient pris en compte
        page.wait_for_timeout(800)
    else:
        # Mode normal (une seule couleur)
        print(f"    [BG] Application couleur: Base={bg}, Boîtes={bg}, Liseré={land}")
        
        # Base - CRITIQUE : c'est la couleur principale de la carte
        if _set_bg_value_in_grid(page, "fcm-background-base-grid", bg):
            # Vérifier le champ caché seulement s'il existe (Old Basic)
            try:
                wait_hidden_value(page, FIELD_BASE, bg, timeout=2000)
            except:
                pass  # Pour Modern Basic, le champ peut ne pas exister
            print(f"    [BG] OK Base definie a {bg}")
        else:
            print(f"    [WARN] Impossible de definir la Base a {bg}")
        
        # Boîtes (Capabox pour Old Basic, Boîtes pour Modern Basic)
        if _set_bg_value_in_grid(page, "fcm-background-capabox-grid", bg):
            # Vérifier le champ caché seulement s'il existe (Old Basic)
            try:
                wait_hidden_value(page, FIELD_CAPABOX, bg, timeout=2000)
            except:
                pass  # Pour Modern Basic, le champ peut ne pas exister
            print(f"    [BG] OK Boîtes definie a {bg}")
        else:
            print(f"    [WARN] Impossible de definir les Boîtes a {bg}")
        
        # Liseré (Bordure capabox pour Old Basic, Liseré pour Modern Basic) - land-only
        if _set_bg_value_in_grid(page, "fcm-background-capaborder-grid", land):
            # Vérifier le champ caché seulement s'il existe (Old Basic)
            try:
                wait_hidden_value(page, FIELD_CAPABORDER, land, timeout=2000)
            except:
                pass  # Pour Modern Basic, le champ peut ne pas exister
            print(f"    [BG] OK Liseré definie a {land}")
        else:
            print(f"    [WARN] Impossible de definir le Liseré a {land}")


def refresh_card_preview(page, timeout: int = 10000):
    """
    Régénère la prévisualisation de la carte en cliquant sur le bouton "Actualiser".
    """
    try:
        # Chercher le bouton "Actualiser" (fcm-preview-reload)
        reload_btn = page.locator("#fcm-preview-reload").first
        if reload_btn.count() == 0:
            print(f"    [WARN] Bouton 'Actualiser' introuvable")
            return False
        
        reload_btn.wait_for(state="visible", timeout=5000)
        reload_btn.scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        
        # Cliquer sur le bouton
        reload_btn.click()
        print(f"    [REFRESH] Carte régénérée")
        
        # Attendre que la régénération soit terminée (attendre que l'indicateur de chargement disparaisse)
        loading_indicator = page.locator(".fcm-preview-loading").first
        if loading_indicator.count() > 0:
            # Attendre que le chargement se termine (l'indicateur devient invisible ou disparaît)
            try:
                loading_indicator.wait_for(state="hidden", timeout=timeout)
            except:
                # Si l'indicateur ne disparaît pas, attendre un délai fixe
                page.wait_for_timeout(2000)
        
        page.wait_for_timeout(500)  # Petite pause supplémentaire pour la stabilité
        return True
    except Exception as e:
        print(f"    [ERROR] Erreur lors de la régénération de la carte: {e}")
        return False


def adjust_image_crop_to_top(page, timeout: int = 20000):
    """
    Ajuste le recadrage de l'image pour que le haut de l'image corresponde au haut du cadre de la carte.
    STRATÉGIE AGRESSIVE: Ne JAMAIS utiliser "Centrer", forcer directement y1=0 avec plusieurs tentatives.
    """
    try:
        print(f"    [CROP] Début du recadrage 'from the top'...")
        
        # Attendre que l'image soit chargée et que imgAreaSelect soit initialisé
        page.wait_for_timeout(3000)  # Attente plus longue pour garantir l'initialisation
        
        # Vérifier que l'image existe
        img = page.locator("section.fcm-panel.active img").first
        if img.count() == 0:
            print(f"    [ERROR] Image introuvable pour recadrage")
            return False
        
        img.wait_for(state="visible", timeout=timeout)
        page.wait_for_timeout(2000)  # Attendre que imgAreaSelect soit complètement initialisé
        
        # IMPORTANT: NE PAS utiliser le bouton "Centrer" qui centre l'image
        # On va directement manipuler la sélection
        
        # Attendre que la zone de sélection apparaisse
        selection_area = page.locator("div.imgareaselect-selection").first
        max_wait = 15
        selection_ready = False
        for i in range(max_wait):
            if selection_area.count() > 0:
                try:
                    selection_area.wait_for(state="visible", timeout=1000)
                    selection_ready = True
                    break
                except:
                    pass
            page.wait_for_timeout(500)
        
        if not selection_ready:
            print(f"    [ERROR] Zone de sélection introuvable après {max_wait*500}ms d'attente")
            return False
        
        page.wait_for_timeout(1000)  # Pause supplémentaire pour la stabilité
        
        # Obtenir les dimensions de l'image source
        img_info = page.evaluate("""
            (function() {
                var img = document.querySelector('section.fcm-panel.active img');
                if (!img) return null;
                return {
                    naturalWidth: img.naturalWidth || img.width,
                    naturalHeight: img.naturalHeight || img.height,
                    offsetWidth: img.offsetWidth,
                    offsetHeight: img.offsetHeight,
                    complete: img.complete
                };
            })();
        """)
        
        if not img_info or not img_info.get('complete'):
            print(f"    [ERROR] Image non chargée ou informations indisponibles")
            return False
        
        img_source_width = img_info['naturalWidth']
        img_source_height = img_info['naturalHeight']
        img_display_width = img_info['offsetWidth']
        img_display_height = img_info['offsetHeight']
        
        print(f"    [DEBUG] Dimensions image source: {img_source_width}x{img_source_height}px")
        print(f"    [DEBUG] Dimensions image affichee: {img_display_width}x{img_display_height}px")
        
        # Calculer le ratio de mise à l'échelle
        scale_x = img_source_width / img_display_width if img_display_width > 0 else 1.0
        scale_y = img_source_height / img_display_height if img_display_height > 0 else 1.0
        print(f"    [DEBUG] Ratio echelle: x={scale_x:.3f}, y={scale_y:.3f}")
        
        # Obtenir la sélection actuelle
        sel_info = page.evaluate("""
            (function() {
                var img = document.querySelector('section.fcm-panel.active img');
                if (!img) return null;
                var $img = window.jQuery ? window.jQuery(img) : null;
                if (!$img) return null;
                var ias = $img.data('imgAreaSelect');
                if (!ias) return null;
                var sel = ias.getSelection();
                return sel;
            })();
        """)
        
        if not sel_info:
            print(f"    [ERROR] Impossible d'obtenir la sélection imgAreaSelect")
            return False
        
        sel_y1 = sel_info['y1']
        sel_y2 = sel_info['y2']
        sel_height = sel_y2 - sel_y1
        sel_x1 = sel_info['x1']
        sel_x2 = sel_info['x2']
        sel_width = sel_x2 - sel_x1
        
        # CRITIQUE: Calculer le ratio d'aspect de l'image source et de la sélection
        img_aspect_ratio = img_source_width / img_source_height if img_source_height > 0 else 1.0
        sel_aspect_ratio = sel_width / sel_height if sel_height > 0 else 1.0
        
        print(f"    [DEBUG] Sélection actuelle: x1={sel_x1}, y1={sel_y1}, x2={sel_x2}, y2={sel_y2}, width={sel_width}, height={sel_height}")
        print(f"    [DEBUG] Ratio image source: {img_aspect_ratio:.3f}, Ratio sélection: {sel_aspect_ratio:.3f}")
        
        # CRITIQUE: Calculer le ratio d'aspect cible pour la carte Magic (environ 2:3 = 0.667)
        # Les cartes Magic ont généralement un ratio d'environ 488x680 pixels pour l'illustration
        # Ratio cible: environ 0.717 (488/680)
        target_aspect_ratio = 0.717  # Ratio typique pour les illustrations de cartes Magic
        
        # STRATÉGIE: Forcer y1=0 ET s'assurer que le ratio d'aspect est correct pour éviter l'étirement
        threshold = 1  # Tolérance très stricte (1 pixel max)
        max_attempts = 5
        
        for attempt in range(1, max_attempts + 1):
            # Re-obtenir la sélection actuelle à chaque tentative
            current_sel = page.evaluate("""
                (function() {
                    var img = document.querySelector('section.fcm-panel.active img');
                    if (!img) return null;
                    var $img = window.jQuery ? window.jQuery(img) : null;
                    if (!$img) return null;
                    var ias = $img.data('imgAreaSelect');
                    if (!ias) return null;
                    return ias.getSelection();
                })();
            """)
            
            if not current_sel:
                print(f"    [ERROR] Tentative {attempt}: Impossible d'obtenir la sélection")
                page.wait_for_timeout(1000)
                continue
            
            current_y1 = current_sel['y1']
            current_y2 = current_sel['y2']
            current_height = current_y2 - current_y1
            current_x1 = current_sel['x1']
            current_x2 = current_sel['x2']
            current_width = current_x2 - current_x1
            current_ratio = current_width / current_height if current_height > 0 else 1.0
            
            print(f"    [DEBUG] Tentative {attempt}: y1={current_y1}, y2={current_y2}, width={current_width}, height={current_height}, ratio={current_ratio:.3f}")
            
            # Si y1 est déjà à 0 (ou très proche), on a réussi
            if current_y1 <= threshold:
                print(f"    [CROP] OK Selection positionnee correctement a y1={current_y1}px (tentative {attempt})")
                # Régénérer pour s'assurer que c'est pris en compte
                refresh_card_preview(page, timeout=timeout)
                return True
            
            # CRITIQUE: Calculer la nouvelle sélection en préservant le ratio d'aspect
            # Le problème: le site web étire l'image si le ratio de la sélection ne correspond pas au ratio de la carte
            # Solution: Calculer la sélection pour qu'elle ait le même ratio que la carte Magic (0.717)
            # ET positionner y1=0 pour cadrer depuis le haut
            
            new_y1 = 0
            
            # Ratio cible pour les cartes Magic (largeur/hauteur de l'illustration)
            # Les illustrations Magic font environ 488x680 pixels = ratio 0.717
            target_aspect_ratio = 0.717
            
            # Calculer la largeur de sélection basée sur la hauteur disponible
            # On veut utiliser toute la hauteur disponible depuis y1=0
            available_height = img_source_height  # Depuis y1=0 jusqu'au bas de l'image
            
            # Calculer la largeur correspondante pour respecter le ratio cible
            target_width = available_height * target_aspect_ratio
            
            # Si la largeur calculée dépasse la largeur de l'image, ajuster
            if target_width > img_source_width:
                target_width = img_source_width
                # Recalculer la hauteur pour respecter le ratio
                available_height = target_width / target_aspect_ratio
            
            # Centrer horizontalement la sélection
            new_x1 = (img_source_width - target_width) / 2
            new_x2 = new_x1 + target_width
            new_y2 = available_height  # Depuis y1=0
            
            print(f"    [DEBUG] Calcul crop: width={target_width:.1f}, height={available_height:.1f}, ratio={target_width/available_height:.3f}")
            
            # S'assurer que la sélection reste dans les limites
            if new_y2 > img_source_height:
                new_y2 = img_source_height
                print(f"    [DEBUG] Ajustement: y2 limité à {new_y2} (hauteur image)")
            
            # Appliquer la nouvelle sélection avec plusieurs méthodes
            result = page.evaluate(f"""
                (function() {{
                    var img = document.querySelector('section.fcm-panel.active img');
                    if (!img) return {{success: false, error: 'Image introuvable'}};
                    var $img = window.jQuery ? window.jQuery(img) : null;
                    if (!$img) return {{success: false, error: 'jQuery introuvable'}};
                    var ias = $img.data('imgAreaSelect');
                    if (!ias) return {{success: false, error: 'imgAreaSelect introuvable'}};
                    
                    // CRITIQUE: Mettre à jour la sélection avec setSelection
                    // IMPORTANT: Calculer la sélection pour qu'elle ait le ratio d'aspect de la carte Magic (0.717)
                    // Cela garantit que l'image sera RECADRÉE et non ÉTIRÉE
                    try {{
                        // Ratio cible pour les cartes Magic (488x680 = 0.717)
                        var targetRatio = 0.717;
                        
                        // Calculer la sélection depuis y1=0 avec le bon ratio
                        var newY1 = 0;
                        var maxHeight = img.naturalHeight;
                        
                        // Calculer la largeur basée sur la hauteur disponible
                        var targetWidth = maxHeight * targetRatio;
                        
                        // Si la largeur dépasse, ajuster
                        if (targetWidth > img.naturalWidth) {{
                            targetWidth = img.naturalWidth;
                            maxHeight = targetWidth / targetRatio;
                        }}
                        
                        // Centrer horizontalement
                        var newX1 = (img.naturalWidth - targetWidth) / 2;
                        var newX2 = newX1 + targetWidth;
                        var newY2 = maxHeight;
                        
                        // S'assurer que tout reste dans les limites
                        if (newX1 < 0) {{
                            newX1 = 0;
                            newX2 = targetWidth;
                        }}
                        if (newX2 > img.naturalWidth) {{
                            newX2 = img.naturalWidth;
                            newX1 = newX2 - targetWidth;
                        }}
                        if (newY2 > img.naturalHeight) {{
                            newY2 = img.naturalHeight;
                        }}
                        
                        // Appliquer la sélection avec le ratio correct
                        ias.setSelection(newX1, newY1, newX2, newY2, true);
                        ias.update();
                        
                        // Vérifier que le ratio est correct après application
                        var verifySel = ias.getSelection();
                        if (verifySel) {{
                            var verifyWidth = verifySel.x2 - verifySel.x1;
                            var verifyHeight = verifySel.y2 - verifySel.y1;
                            var verifyRatio = verifyWidth / verifyHeight;
                            
                            // Si le ratio ne correspond pas, réappliquer avec le bon ratio
                            if (Math.abs(verifyRatio - targetRatio) > 0.01) {{
                                // Recalculer avec le ratio correct
                                var correctHeight = verifyHeight;
                                var correctWidth = correctHeight * targetRatio;
                                
                                // S'assurer que ça reste dans les limites
                                if (correctWidth > img.naturalWidth) {{
                                    correctWidth = img.naturalWidth;
                                    correctHeight = correctWidth / targetRatio;
                                }}
                                
                                // Centrer horizontalement
                                var centerX = (verifySel.x1 + verifySel.x2) / 2;
                                var newX1_fix = centerX - correctWidth / 2;
                                var newX2_fix = centerX + correctWidth / 2;
                                
                                if (newX1_fix < 0) {{
                                    newX1_fix = 0;
                                    newX2_fix = correctWidth;
                                }}
                                if (newX2_fix > img.naturalWidth) {{
                                    newX2_fix = img.naturalWidth;
                                    newX1_fix = img.naturalWidth - correctWidth;
                                }}
                                
                                ias.setSelection(newX1_fix, 0, newX2_fix, correctHeight, true);
                                ias.update();
                                verifySel = ias.getSelection();
                            }}
                        }}
                    }} catch (e) {{
                        return {{success: false, error: 'setSelection failed: ' + e.message}};
                    }}
                    
                    // Vérifier la sélection
                    var newSel = ias.getSelection();
                    if (!newSel) {{
                        return {{success: false, error: 'getSelection returned null after setSelection'}};
                    }}
                    
                    // CRITIQUE: Déclencher manuellement le callback onSelectEnd si il existe
                    // imgAreaSelect appelle généralement onSelectEnd quand la sélection change
                    // Le site web utilise probablement ce callback pour mettre à jour les champs cachés
                    try {{
                        var options = ias.getOptions();
                        if (options && options.onSelectEnd) {{
                            // Appeler le callback avec la nouvelle sélection
                            options.onSelectEnd(img, newSel);
                        }}
                    }} catch (e) {{
                        // Si le callback n'existe pas ou échoue, continuer quand même
                    }}
                    
                    // Mettre à jour manuellement les champs cachés
                    var cropX = document.getElementById('fcm-field-illuscrop-x');
                    var cropY = document.getElementById('fcm-field-illuscrop-y');
                    var cropW = document.getElementById('fcm-field-illuscrop-w');
                    var cropH = document.getElementById('fcm-field-illuscrop-h');
                    
                    var cropYValue = -1;
                    if (cropX && cropY && cropW && cropH) {{
                        // Mettre à jour les valeurs
                        cropX.value = newSel.x1.toString();
                        cropY.value = newSel.y1.toString();  // CRITIQUE: y1 doit être 0
                        cropW.value = (newSel.x2 - newSel.x1).toString();
                        cropH.value = (newSel.y2 - newSel.y1).toString();
                        
                        cropYValue = parseInt(cropY.value) || -1;
                        
                        // Déclencher les événements pour notifier le site web
                        ['change', 'input'].forEach(function(eventType) {{
                            var evt = new Event(eventType, {{ bubbles: true, cancelable: true }});
                            cropX.dispatchEvent(evt);
                            cropY.dispatchEvent(evt);
                            cropW.dispatchEvent(evt);
                            cropH.dispatchEvent(evt);
                        }});
                    }} else {{
                        // Si les champs n'existent pas, essayer de les trouver avec d'autres sélecteurs
                        var allCropFields = document.querySelectorAll('[id*="illuscrop"], [name*="illuscrop"]');
                        console.log('Champs crop trouves:', allCropFields.length);
                    }}
                    
                    return {{
                        success: true,
                        y1: newSel.y1,
                        y2: newSel.y2,
                        cropY_field: cropYValue,
                        applied: true
                    }};
                }})();
            """)
            
            if result and result.get('success'):
                applied_y1 = result.get('y1', -1)
                crop_y_field = result.get('cropY_field', -1)
                print(f"    [DEBUG] Tentative {attempt}: setSelection appliqué, y1={applied_y1}, champ cropY={crop_y_field}")
                
                # Vérifier que le champ caché a bien été mis à jour
                if crop_y_field > 1:
                    print(f"    [WARN] Le champ cropY n'est pas à 0 mais à {crop_y_field}, nouvelle tentative...")
                    page.wait_for_timeout(500)
                    continue
                
                # Attendre et vérifier plusieurs fois que la sélection reste stable à y1=0
                # Le site web peut réinitialiser la sélection, donc on vérifie plusieurs fois
                stable_count = 0
                required_stable = 3  # Nécessite 3 vérifications consécutives à y1=0
                
                for check in range(5):  # Maximum 5 vérifications
                    page.wait_for_timeout(600)  # Attendre entre chaque vérification
                    
                    verify_sel = page.evaluate(f"""
                        (function() {{
                            var img = document.querySelector('section.fcm-panel.active img');
                            if (!img) return null;
                            var $img = window.jQuery ? window.jQuery(img) : null;
                            if (!$img) return null;
                            var ias = $img.data('imgAreaSelect');
                            if (!ias) return null;
                            var sel = ias.getSelection();
                            
                            // CRITIQUE: Toujours forcer y1=0 dans les coordonnées de l'image source
                            if (sel && sel.y1 > 1) {{
                                var height = sel.y2 - sel.y1;
                                // Forcer y1=0 dans les coordonnées de l'image source
                                ias.setSelection(sel.x1, 0, sel.x2, height, true);
                                ias.update();
                                sel = ias.getSelection();
                            }}
                            
                            // CRITIQUE: Mettre à jour les champs cachés avec les coordonnées CORRECTES
                            // Le site web utilise probablement ces champs pour le crop final
                            var cropX = document.getElementById('fcm-field-illuscrop-x');
                            var cropY = document.getElementById('fcm-field-illuscrop-y');
                            var cropW = document.getElementById('fcm-field-illuscrop-w');
                            var cropH = document.getElementById('fcm-field-illuscrop-h');
                            
                            if (cropX && cropY && cropW && cropH && sel) {{
                                // IMPORTANT: Les champs stockent probablement les coordonnées de l'image SOURCE
                                // car c'est ce que imgAreaSelect utilise
                                cropX.value = sel.x1.toString();
                                cropY.value = sel.y1.toString();  // DOIT être 0
                                cropW.value = (sel.x2 - sel.x1).toString();
                                cropH.value = (sel.y2 - sel.y1).toString();
                                
                                // Déclencher les événements pour notifier le site web
                                ['change', 'input'].forEach(function(eventType) {{
                                    var evt = new Event(eventType, {{ bubbles: true, cancelable: true }});
                                    cropX.dispatchEvent(evt);
                                    cropY.dispatchEvent(evt);
                                    cropW.dispatchEvent(evt);
                                    cropH.dispatchEvent(evt);
                                }});
                            }}
                            
                            return sel;
                        }})();
                    """)
                    
                    if verify_sel:
                        verify_y1 = verify_sel['y1']
                        if verify_y1 <= threshold:
                            stable_count += 1
                            print(f"    [DEBUG] Verification {check+1}: y1={verify_y1}px (stable {stable_count}/{required_stable})")
                            if stable_count >= required_stable:
                                print(f"    [CROP] OK Selection stable a y1={verify_y1}px apres {check+1} verifications")
                                # Attendre encore un peu pour être sûr
                                page.wait_for_timeout(1000)
                                # Régénérer la carte
                                print(f"    [CROP] Regeneration de la carte...")
                                refresh_card_preview(page, timeout=timeout)
                                return True
                        else:
                            print(f"    [DEBUG] Verification {check+1}: y1={verify_y1}px (reinitialise, remise a 0)")
                            stable_count = 0  # Réinitialiser le compteur
                    else:
                        print(f"    [DEBUG] Verification {check+1}: Impossible de verifier la selection")
                
                # Si on arrive ici, la sélection n'est pas restée stable
                print(f"    [WARN] Selection non stable apres 5 verifications, regeneration quand meme...")
                refresh_card_preview(page, timeout=timeout)
                return False
            else:
                error_msg = result.get('error', 'Erreur inconnue') if result else 'Pas de résultat'
                print(f"    [DEBUG] Tentative {attempt} échouée: {error_msg}")
                page.wait_for_timeout(1000)
        
        # Si on arrive ici, toutes les tentatives ont échoué
        print(f"    [ERROR] Échec après {max_attempts} tentatives. Régénération quand même...")
        refresh_card_preview(page, timeout=timeout)
        return False
            
    except Exception as e:
        print(f"    [ERROR] Erreur lors du recadrage: {e}")
        import traceback
        print(f"    [ERROR] Traceback: {traceback.format_exc()}")
        return False


def resize_image_to_card_format(source_path: Path, target_path: Optional[Path] = None) -> Path:
    """
    Redimensionne une image au format exact attendu par les cartes Magic: 488x680 pixels.
    STRATÉGIE: Crop intelligent "from the top" pour préserver le haut de l'image.
    - Si l'image est plus large que le ratio cible (0.717): crop les côtés, centrer horizontalement
    - Si l'image est plus haute que le ratio cible: crop le BAS (y=0 reste fixe), préserver toute la largeur
    - JAMAIS d'étirement: on crop puis on resize au ratio exact
    
    Args:
        source_path: Chemin de l'image source
        target_path: Chemin de destination (si None, crée un fichier temporaire)
    
    Returns:
        Chemin de l'image redimensionnée
    """
    # Dimensions cibles basées sur l'analyse du crop FuncardMaker
    # Zone de crop réelle: 1816x1213 px (ratio 1.497 ≈ 1.5 - FORMAT PAYSAGE)
    TARGET_WIDTH = 1816
    TARGET_HEIGHT = 1213
    TARGET_RATIO = TARGET_WIDTH / TARGET_HEIGHT  # 1.497
    
    if target_path is None:
        # Créer un fichier temporaire dans le même dossier que la source
        target_path = source_path.parent / f"{source_path.stem}_resized{source_path.suffix}"
    
    try:
        # Ouvrir l'image source
        img = Image.open(source_path)
        source_width, source_height = img.size
        source_ratio = source_width / source_height
        
        print(f"    [RESIZE] Image source: {source_width}x{source_height} (ratio {source_ratio:.3f})")
        print(f"    [RESIZE] Cible: {TARGET_WIDTH}x{TARGET_HEIGHT} (ratio {TARGET_RATIO:.3f} - PAYSAGE)")
        
        # Calculer le crop pour obtenir le ratio paysage 1.5
        if source_ratio > TARGET_RATIO:
            # Image déjà paysage, mais trop large
            # Garder toute la hauteur, crop les côtés (centrer horizontalement)
            crop_height = source_height
            crop_width = int(crop_height * TARGET_RATIO)
            crop_x = (source_width - crop_width) // 2
            crop_y = 0
            print(f"    [RESIZE] Image paysage trop large: crop horizontal (centré)")
        else:
            # Image portrait ou carrée -> crop vertical CENTRÉ
            # (comme le fait FuncardMaker par défaut avec le bouton "Centrer")
            crop_width = source_width
            crop_height = int(crop_width / TARGET_RATIO)
            crop_x = 0
            crop_y = (source_height - crop_height) // 2  # CENTRÉ
            print(f"    [RESIZE] Image portrait/carrée: crop vertical CENTRÉ")
            print(f"    [RESIZE] Marge haut/bas: {crop_y}px chacune")
        
        # S'assurer que le crop ne dépasse pas les limites de l'image
        crop_x = max(0, crop_x)
        crop_y = max(0, crop_y)
        crop_width = min(crop_width, source_width - crop_x)
        crop_height = min(crop_height, source_height - crop_y)
        
        # Calculer les coordonnées finales du crop
        crop_x2 = crop_x + crop_width
        crop_y2 = crop_y + crop_height
        
        # Vérifier que crop_y2 ne dépasse pas la hauteur de l'image
        if crop_y2 > source_height:
            crop_y2 = source_height
            crop_height = crop_y2 - crop_y
            # Recalculer la largeur pour garder le ratio exact
            crop_width = int(crop_height * TARGET_RATIO)
            crop_x = (source_width - crop_width) // 2
            crop_x2 = crop_x + crop_width
        
        print(f"    [RESIZE] Crop calculé: x={crop_x}, y={crop_y}, x2={crop_x2}, y2={crop_y2}")
        print(f"    [RESIZE] Dimensions crop: {crop_width}x{crop_height} (ratio {crop_width/crop_height:.3f})")
        
        # Crop depuis le haut avec les coordonnées calculées
        # Image.crop prend (left, top, right, bottom)
        cropped_img = img.crop((crop_x, crop_y, crop_x2, crop_y2))
        
        # Vérifier le ratio après crop
        cropped_width, cropped_height = cropped_img.size
        cropped_ratio = cropped_width / cropped_height
        print(f"    [RESIZE] Après crop: {cropped_width}x{cropped_height} (ratio {cropped_ratio:.3f})")
        
        # Redimensionner à la taille exacte (488x680) avec interpolation de haute qualité
        # Pas d'étirement car le crop a déjà le bon ratio
        resized_img = cropped_img.resize((TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
        
        # Sauvegarder avec haute qualité
        resized_img.save(target_path, quality=95, optimize=True)
        print(f"    [RESIZE] Image finale: {TARGET_WIDTH}x{TARGET_HEIGHT} sauvegardée: {target_path}")
        
        return target_path
        
    except Exception as e:
        print(f"    [ERROR] Erreur lors du redimensionnement: {e}")
        import traceback
        print(f"    [ERROR] {traceback.format_exc()}")
        # En cas d'erreur, retourner l'image originale
        return source_path


def upload_file_in_active_panel(page, file_path: Path, timeout: int = 20000, is_illustration: bool = False):
    """
    Upload un fichier dans le panneau actif.
    
    Args:
        page: Page Playwright
        file_path: Chemin du fichier à uploader
        timeout: Timeout pour l'upload
        is_illustration: Si True, redimensionne l'image à 488x680 avant upload
    """
    upload_path = file_path
    
    # Si c'est une illustration, redimensionner au format exact avant upload
    if is_illustration:
        print(f"    [RESIZE] Redimensionnement de l'illustration au format carte (488x680)...")
        upload_path = resize_image_to_card_format(file_path)
    
    inp = page.locator("section.fcm-panel.active input[type='file']").first
    inp.wait_for(state="attached", timeout=timeout)
    inp.set_input_files(str(upload_path))
    page.wait_for_timeout(500)  # Augmenté pour laisser le temps à l'image de se charger
    
    # Nettoyer le fichier temporaire si on a créé une version redimensionnée
    if is_illustration and upload_path != file_path and upload_path.exists():
        try:
            upload_path.unlink()
            print(f"    [RESIZE] Fichier temporaire supprime: {upload_path}")
        except:
            pass  # Ignorer les erreurs de suppression


def fill_inputs_in_active_panel(page, values: List[str], timeout: int = 15000):
    """
    Remplit les inputs visibles dans l'ordre.
    """
    panel = page.locator("section.fcm-panel.active")
    inputs = panel.locator("input:visible")
    if inputs.count() == 0:
        raise PWTimeoutError("Aucun input visible dans le panel actif.")
    for i, val in enumerate(values):
        if val is None:
            continue
        if i >= inputs.count():
            break
        inputs.nth(i).fill(val)


def fill_textareas_in_active_panel(page, values: List[str], timeout: int = 15000):
    """Remplit les 2 premiers textareas (Capacité, Texte d'ambiance). Vide d'abord tous les textareas visibles pour éviter texte résiduel/corrompu."""
    panel = page.locator("section.fcm-panel.active")
    tas = panel.locator("textarea:visible")
    n = tas.count()
    # Vider tous les textareas d'abord (évite qu'un 3e champ citation/quote garde du garbage)
    for i in range(n):
        tas.nth(i).fill("")
    page.wait_for_timeout(80)
    # Remplir uniquement Capacité (0) et Texte d'ambiance (1)
    for i, val in enumerate(values):
        if val is None:
            continue
        if i >= n:
            break
        # Nettoyer: pas de retours à la ligne excessifs ni caractères bizarres
        clean_val = (val or "").strip()
        if len(clean_val) > 2000:
            clean_val = clean_val[:2000]
        tas.nth(i).fill(clean_val)


def download_from_done(page, out_path: Path, timeout: int = 60000):
    """
    Télécharge la carte depuis le panneau "Terminé".
    Essaie plusieurs sélecteurs pour trouver le bouton de téléchargement.
    Plus besoin de vérifier le crop car les images sont déjà redimensionnées au format exact (488x680).
    """
    # Plus besoin de vérifier le crop car les images sont déjà au bon format (488x680)
    # Le site web utilisera l'image telle quelle sans cropping ni étirement
    
    # Clique sur "Terminé" dans le menu
    done_link = page.locator("nav#fcm-menu").get_by_text("Terminé", exact=False).first
    if done_link.count() > 0:
        done_link.wait_for(state="visible", timeout=timeout)
        done_link.click()
        page.wait_for_timeout(2000)  # Attendre que le panneau se charge
    
    # Ouvre explicitement le panneau done
    open_panel(page, P_DONE, timeout=timeout)
    
    # Attendre que le panneau soit actif
    panel = page.locator("section.fcm-panel.active#fcm-panel-done")
    panel.wait_for(state="visible", timeout=timeout)
    
    # Essayer plusieurs sélecteurs pour le bouton de téléchargement
    candidates = [
        page.locator("a:has-text('Télécharger')"),
        page.locator("button:has-text('Télécharger')"),
        page.locator("a[download]"),
        panel.locator("a:has-text('Télécharger')"),
        panel.locator("button:has-text('Télécharger')"),
    ]
    
    target = None
    for c in candidates:
        if c.count() > 0:
            target = c.first
            break
    
    if not target:
        # Essayer de trouver directement dans le panneau actif
        target = panel.get_by_text("Télécharger", exact=False).first
        if target.count() == 0:
            raise PWTimeoutError("Bouton 'Télécharger' introuvable dans le panneau 'Terminé'")
    
    target.wait_for(state="visible", timeout=timeout)
    target.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    
    # Télécharger
    with page.expect_download(timeout=timeout) as dl_info:
        target.click()
    
    dl_info.value.save_as(str(out_path))


# -----------------------------
# MAIN
# -----------------------------
def main():
    global IMAGES_DIR
    
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(DATA_DIR / "cards_index.csv"))
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--images-dir", help="Images directory (relative to images/ or absolute path). Example: '20260118_195341' or full path")
    ap.add_argument("--output-dir", help="Export directory (default: exports/<timestamp>). Example: 'exports/Remaining_20260228_113409'")
    ap.add_argument("--no-resize", action="store_true", help="Utiliser les images telles quelles, sans redimensionnement (488x680)")
    ap.add_argument("--skip-existing", action="store_true", help="Ne pas regénérer les cartes déjà présentes dans le dossier export")
    ap.add_argument("--overwrite-existing", action="store_true", help="Écraser les PNG déjà présents dans le dossier export")
    ap.add_argument("--only-lands", action="store_true", help="Ne générer que les cartes dont le type contient 'Terrain/Land'")
    ap.add_argument("--only-ids", default="", help="Ne générer que ces IDs (csv: 287,288,289) ou plage (287-306).")
    ap.add_argument("--debug", action="store_true", help="Afficher chaque étape avant execution (pour localiser un stall)")
    args = ap.parse_args()

    # Configurer IMAGES_DIR selon --images-dir
    if args.images_dir:
        img_dir_path = Path(args.images_dir)
        if img_dir_path.is_absolute():
            IMAGES_DIR = img_dir_path
        else:
            root = Path(__file__).resolve().parent
            found = False
            
            # PRIORITÉ 1: Si le chemin contient "images/", construire depuis la racine (AVANT la recherche flexible)
            images_dir_normalized = args.images_dir.replace("\\", "/")
            print(f"[DEBUG] args.images_dir: {repr(args.images_dir)}, normalized: {repr(images_dir_normalized)}")
            if "images" in images_dir_normalized:
                parts = args.images_dir.replace("\\", "/").split("/")
                if parts[0] == "images" and len(parts) >= 2:
                    # Construire le chemin jusqu'à images/
                    images_base = root / "images"
                    if images_base.exists():
                        # Chercher le sous-dossier avec normalisation pour gérer l'encodage
                        subdir_name = parts[1]
                        import unicodedata
                        def normalize(s):
                            s = s.lower()
                            s = unicodedata.normalize('NFD', s)
                            return ''.join(c for c in s if unicodedata.category(c) != 'Mn')
                        
                        search_normalized = normalize(subdir_name)
                        for item in images_base.iterdir():
                            if item.is_dir():
                                item_normalized = normalize(item.name)
                                if item_normalized == search_normalized or item.name.lower() == subdir_name.lower():
                                    IMAGES_DIR = item
                                    found = True
                                    print(f"[DEBUG] Trouvé via PRIORITÉ 1 (images/ avec normalisation): {IMAGES_DIR}")
                                    break
                        
                        # Si pas trouvé, essayer le chemin direct quand même
                        if not found:
                            test_path = root / "/".join(parts)
                            if test_path.exists() and test_path.is_dir():
                                IMAGES_DIR = test_path
                                found = True
                                print(f"[DEBUG] Trouvé via PRIORITÉ 1 (chemin direct): {IMAGES_DIR}")
            
            # PRIORITÉ 2: Essayer comme chemin relatif à la racine du projet
            if not found:
                root_path = root / args.images_dir
                if root_path.exists() and root_path.is_dir():
                    IMAGES_DIR = root_path
                    found = True
            
            # PRIORITÉ 3: Essayer avec le chemin tel quel (chemin absolu ou relatif au répertoire courant)
            if not found:
                direct_path = Path(args.images_dir)
                if direct_path.exists() and direct_path.is_dir():
                    IMAGES_DIR = direct_path
                    found = True
            
            # PRIORITÉ 4: Sinon, relatif au dossier images/
            if not found:
                images_rel_path = IMAGES_BASE_DIR / args.images_dir
                if images_rel_path.exists() and images_rel_path.is_dir():
                    IMAGES_DIR = images_rel_path
                    found = True
            
            # PRIORITÉ 5: En dernier recours, chercher dans le dossier racine avec comparaison flexible
            # (pour gérer les problèmes d'encodage Windows/PowerShell)
            if not found:
                def normalize_for_comparison(s):
                    """Normalise une chaîne pour la comparaison (enlève accents, minuscules)"""
                    import unicodedata
                    s = s.lower()
                    # Décomposer les caractères Unicode et enlever les accents
                    s = unicodedata.normalize('NFD', s)
                    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
                    return s
                
                search_normalized = normalize_for_comparison(args.images_dir)
                for item in root.iterdir():
                    if item.is_dir():
                        item_normalized = normalize_for_comparison(item.name)
                        # Comparer les versions normalisées OU les versions originales en minuscules
                        # NE PAS utiliser la recherche flexible si le chemin contient "images/"
                        # car cela pourrait trouver le mauvais dossier (ex: "Cartes Validées" au lieu de "images/Validées")
                        if "images" not in args.images_dir.replace("\\", "/"):
                            if (item_normalized == search_normalized or 
                                item.name.lower() == args.images_dir.lower()):
                                IMAGES_DIR = item
                                found = True
                                break
            
            if not found:
                # PRIORITÉ 1: Si le chemin contient "images/", construire depuis la racine
                if "images" in args.images_dir.replace("\\", "/"):
                    parts = args.images_dir.replace("\\", "/").split("/")
                    if parts[0] == "images":
                        test_path = root / "/".join(parts)
                        if test_path.exists() and test_path.is_dir():
                            IMAGES_DIR = test_path
                            found = True
                
                # PRIORITÉ 2: Essayer comme chemin relatif à la racine du projet
                if not found:
                    root_path = root / args.images_dir
                    if root_path.exists() and root_path.is_dir():
                        IMAGES_DIR = root_path
                        found = True
                
                # PRIORITÉ 3: Essayer avec le chemin tel quel (chemin absolu ou relatif au répertoire courant)
                if not found:
                    direct_path = Path(args.images_dir)
                    if direct_path.exists() and direct_path.is_dir():
                        IMAGES_DIR = direct_path
                        found = True
                
                # PRIORITÉ 4: Sinon, relatif au dossier images/
                if not found:
                    images_rel_path = IMAGES_BASE_DIR / args.images_dir
                    if images_rel_path.exists() and images_rel_path.is_dir():
                        IMAGES_DIR = images_rel_path
                        found = True
            
            if not found:
                IMAGES_DIR = root / args.images_dir  # Pour l'affichage d'erreur
    else:
        # Par défaut, utiliser images/ directement (comportement ancien)
        IMAGES_DIR = IMAGES_BASE_DIR
    
    if not IMAGES_DIR.exists():
        print(f"[FATAL] Dossier d'images introuvable: {IMAGES_DIR}")
        print(f"[DEBUG] Chemin absolu résolu: {IMAGES_DIR.resolve()}")
        print(f"[DEBUG] Dossiers disponibles à la racine:")
        root = Path(__file__).resolve().parent
        for item in root.iterdir():
            if item.is_dir() and ("valid" in item.name.lower() or "cartes" in item.name.lower()):
                print(f"  - {item.name} (encodage: {item.name.encode('utf-8')})")
        sys.exit(1)
    
    print(f"[IMAGES] Using images directory: {IMAGES_DIR}")

    csv_path = Path(args.csv)
    if not csv_path.exists():
        print(f"[FATAL] CSV introuvable: {csv_path}")
        sys.exit(1)

    cards = read_cards(csv_path, args.limit)
    if not cards:
        print("[FATAL] Aucune carte lue depuis le CSV.")
        sys.exit(2)

    def _parse_only_ids(s: str) -> set[str]:
        out: set[str] = set()
        s = (s or "").strip()
        if not s:
            return out
        parts = [p.strip() for p in s.replace(";", ",").split(",") if p.strip()]
        for p in parts:
            if "-" in p:
                a, b = [x.strip() for x in p.split("-", 1)]
                if a.isdigit() and b.isdigit():
                    ia, ib = int(a), int(b)
                    if ia > ib:
                        ia, ib = ib, ia
                    for n in range(ia, ib + 1):
                        out.add(f"{n:03d}")
                continue
            if p.isdigit():
                out.add(f"{int(p):03d}")
            else:
                # Si on reçoit déjà "001"
                m = re.match(r"^\d{1,3}$", p)
                if m:
                    out.add(f"{int(p):03d}")
        return out

    only_ids = _parse_only_ids(args.only_ids)

    # Dossier d'export : --output-dir ou exports/<timestamp>
    if args.output_dir:
        exports_timestamp_dir = Path(args.output_dir)
        if not exports_timestamp_dir.is_absolute():
            exports_timestamp_dir = ROOT / exports_timestamp_dir
    else:
        timestamp_str = now_stamp()
        exports_timestamp_dir = EXPORTS_DIR / timestamp_str
    exports_timestamp_dir.mkdir(parents=True, exist_ok=True)
    timestamp_str = exports_timestamp_dir.name

    run_dir = LOGS_DIR / f"run_{timestamp_str}"
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"[RUN] logs -> {run_dir}")
    print(f"[RUN] CSV  -> {csv_path}")
    print(f"[RUN] IMAGES -> {IMAGES_DIR}")
    print(f"[RUN] EXPORTS -> {exports_timestamp_dir}")
    print(f"[RUN] LIMIT={args.limit} HEADLESS={not args.headful} NO-RESIZE={getattr(args, 'no_resize', False)} SKIP-EXISTING={getattr(args, 'skip_existing', False)}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headful)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        ok = 0

        for idx, c in enumerate(cards, start=1):
            out_file = exports_timestamp_dir / f"{c.card_id}_{safe_name(c.name)}.png"
            if only_ids and c.card_id not in only_ids:
                continue
            if getattr(args, "only_lands", False):
                tl = (c.type_line or "").lower()
                if "terrain" not in tl and "land" not in tl:
                    continue

            if not getattr(args, "overwrite_existing", False) and getattr(args, "skip_existing", False) and out_file.exists():
                print(f"\n[CARD {idx}/{len(cards)}] {c.card_id} | {c.name} -> SKIP (deja exporte)")
                ok += 1
                continue

            card_dir = run_dir / f"{c.card_id}_{safe_name(c.name)}"
            card_dir.mkdir(parents=True, exist_ok=True)

            img = resolve_image(c.card_id, c.vip)
            sym = symbol_path(c.rarity)

            print(f"\n[CARD {idx}/{len(cards)}] {c.card_id} | {c.name}")
            print(f"  MANA -> {c.mana_cost or 'N/A'}")
            if c.is_dual_color and c.dual_colors:
                print(f"  BG   -> {c.dual_colors[0]}/{c.dual_colors[1]} (bicolore)")
            else:
                print(f"  BG   -> {c.bg} (déduit du mana)")
            print(f"  RARITY -> {c.rarity or 'N/A'} -> {sym if sym else 'SYM NOT FOUND'}")
            print(f"  IMG  -> {img if img else 'MISSING'}")
            print(f"  CREATOR -> {c.creator or 'N/A'}")
            if c.power_toughness:
                print(f"  P/T  -> {c.power_toughness}")

            if not img:
                (card_dir / "ERR_missing_image.txt").write_text("Image introuvable\n", encoding="utf-8")
                continue

            success = False
            # Réduire les retries pour accélérer (1 retry au lieu de 2)
            max_attempts = min(args.retries + 1, 2)  # Max 2 tentatives
            for attempt in range(1, max_attempts + 1):
                try:
                    # Vérifier que la page est toujours ouverte
                    try:
                        page.url  # Test si la page est toujours accessible
                    except:
                        # Recréer le contexte si la page est fermée
                        print(f"    [WARN] Page fermée, recréation du contexte...")
                        context.close()
                        context = browser.new_context(accept_downloads=True)
                        page = context.new_page()
                    
                    # reset propre pour éviter état sale
                    if args.debug:
                        print("    [DEBUG] page.goto BASE_URL...")
                    page.goto(BASE_URL, wait_until="domcontentloaded", timeout=30000)
                    if args.debug:
                        print("    [DEBUG] click_new_card...")
                    click_new_card(page)
                    if args.debug:
                        print("    [DEBUG] choose_template_modern_basic...")
                    choose_template_modern_basic(page)

                    # 1) Fond de carte
                    if args.debug:
                        print("    [DEBUG] set_background...")
                    is_land = "terrain" in (c.type_line or "").lower() or "land" in (c.type_line or "").lower()
                    set_background(page, c.bg, c.is_dual_color, c.dual_colors, is_land=is_land)
                    page.screenshot(path=str(card_dir / f"01_background_attempt_{attempt}.png"), full_page=True)

                    # 2) Illustration
                    if args.debug:
                        print("    [DEBUG] open_panel ILLUSTRATION...")
                    open_panel(page, P_ILLUSTRATION)
                    if args.debug:
                        print("    [DEBUG] upload_file_in_active_panel (illustration)...")
                    # Avec --no-resize : image telle quelle. Sinon : redimensionner au format 488x680
                    upload_file_in_active_panel(page, img, is_illustration=not getattr(args, "no_resize", False))
                    # Attendre que l'image soit chargée
                    page.wait_for_timeout(2000)
                    
                    # Plus besoin de adjust_image_crop_to_top car l'image est déjà au bon format (488x680)
                    # Le site web n'aura qu'à utiliser l'image telle quelle, sans cropping ni étirement
                    page.wait_for_timeout(1500)
                    
                    page.screenshot(path=str(card_dir / f"02_illustration_attempt_{attempt}.png"), full_page=True)

                    # 3) Titre et type
                    if args.debug:
                        print("    [DEBUG] open_panel TITRE_TYPE, fill [name, type]...")
                    open_panel(page, P_TITRE_TYPE)
                    fill_inputs_in_active_panel(page, [c.name, c.type_line])
                    page.screenshot(path=str(card_dir / f"03_titre_type_attempt_{attempt}.png"), full_page=True)

                    # 4) Coût de mana
                    if c.mana_cost:
                        if args.debug:
                            print("    [DEBUG] open_panel MANA...")
                        open_panel(page, P_MANA)
                        fill_inputs_in_active_panel(page, [c.mana_cost])
                        page.screenshot(path=str(card_dir / f"04_mana_attempt_{attempt}.png"), full_page=True)

                    # 5) Capacité / Texte d'ambiance
                    if args.debug:
                        print("    [DEBUG] open_panel CAPA, fill textareas...")
                    open_panel(page, P_CAPA)
                    fill_textareas_in_active_panel(page, [c.text, c.flavor])
                    page.screenshot(path=str(card_dir / f"05_capa_attempt_{attempt}.png"), full_page=True)

                    # 6) Force / Endurance (concaténation avec "/")
                    if c.power_toughness:
                        open_panel(page, P_FE)
                        # Le champ attend le format "3/3" dans un seul input
                        fill_inputs_in_active_panel(page, [c.power_toughness])
                        
                        # Si la carte est bicolore, appliquer les couleurs hybrides à la section Force/Endurance
                        if c.is_dual_color and c.dual_colors and len(c.dual_colors) == 2:
                            color1, color2 = c.dual_colors[0].lower(), c.dual_colors[1].lower()
                            # Ordre WUBRG
                            color_order = {"w": 0, "u": 1, "b": 2, "r": 3, "g": 4}
                            if color_order.get(color1, 99) > color_order.get(color2, 99):
                                color1, color2 = color2, color1
                            
                            # La section Force/Endurance peut avoir un sélecteur de couleur
                            # Chercher le label "Couleur" ou similaire dans le panneau
                            try:
                                # Essayer de trouver une section de couleur dans le panneau Force/Endurance
                                # Le label peut être "Couleur", "Couleur de la boîte", etc.
                                fe_panel = page.locator("section.fcm-panel.active")
                                color_section_labels = ["Couleur", "Couleur de la boîte", "Couleur P/T"]
                                
                                color_section_found = False
                                for label_text in color_section_labels:
                                    label = fe_panel.get_by_text(label_text, exact=False).first
                                    if label.count() > 0:
                                        # Trouver la section de couleur et appliquer le mode hybride
                                        if _set_dual_color_in_grid(page, label_text, color1, color2, timeout=8000):
                                            print(f"    [FE] OK Couleur Force/Endurance definie a {color1}/{color2}")
                                            color_section_found = True
                                            break
                                
                                # Fallback: chercher directement un sélecteur de couleur dans le panneau
                                if not color_section_found:
                                    # Chercher un bouton "Hybride" dans le panneau Force/Endurance
                                    hybrid_btn = fe_panel.locator("button.fcm-toggle-button.fcm-toggle-duoselector").first
                                    if hybrid_btn.count() > 0:
                                        # Activer le mode hybride et sélectionner les couleurs
                                        # Utiliser un label générique ou chercher la grille directement
                                        all_grids = fe_panel.locator(".fcm-selector-inner, div.fcm-selector-inner")
                                        if all_grids.count() > 0:
                                            # Prendre la première grille trouvée (généralement la seule dans ce panneau)
                                            grid = all_grids.first
                                            if grid.count() > 0:
                                                # Activer le mode hybride
                                                hybrid_btn.click()
                                                page.wait_for_timeout(300)
                                                
                                                # Désélectionner les couleurs actives
                                                active_buttons = grid.locator("button.fcm-selector-button.active").all()
                                                for active_btn in active_buttons:
                                                    try:
                                                        active_btn.click()
                                                        page.wait_for_timeout(150)
                                                    except:
                                                        pass
                                                page.wait_for_timeout(300)
                                                
                                                # Sélectionner les deux couleurs
                                                btn1 = grid.locator(f"button.fcm-selector-button[data-value='{color1}']").first
                                                btn2 = grid.locator(f"button.fcm-selector-button[data-value='{color2}']").first
                                                
                                                if btn1.count() > 0 and btn2.count() > 0:
                                                    btn1.click()
                                                    page.wait_for_timeout(500)
                                                    btn2.click()
                                                    page.wait_for_timeout(500)
                                                    print(f"    [FE] OK Couleur Force/Endurance definie a {color1}/{color2} (fallback)")
                            except Exception as e:
                                print(f"    [WARN] Impossible d'appliquer les couleurs hybrides à Force/Endurance: {e}")
                                # Continuer même si ça échoue
                        
                        page.screenshot(path=str(card_dir / f"06_fe_attempt_{attempt}.png"), full_page=True)

                    # 7) Symbole d'extension
                    if sym:
                        open_panel(page, P_SET_SYMBOL)
                        upload_file_in_active_panel(page, sym)
                        page.screenshot(path=str(card_dir / f"07_symbol_attempt_{attempt}.png"), full_page=True)

                    # 8) Illustrateur Copyright
                    # Le champ Illustrateur doit contenir "Illustrateur" (artiste de l'image)
                    # Le champ Copyright doit contenir "Réalisée par" (créateur de la carte)
                    # Pas le vip (qui est représenté sur la carte)
                    open_panel(page, P_ILLUS_COPY)
                    # Le panneau a deux champs: illustrateur (premier) et copyright (deuxième)
                    # On remplit avec [illustrateur, copyright]
                    illus_copy_values = []
                    if c.illustrator:
                        illus_copy_values.append(c.illustrator)
                    if c.creator:
                        illus_copy_values.append(c.creator)
                    if illus_copy_values:
                        fill_inputs_in_active_panel(page, illus_copy_values)
                        page.screenshot(path=str(card_dir / f"08_illuscopy_attempt_{attempt}.png"), full_page=True)

                    # Plus besoin de vérifier le crop car l'image est déjà au bon format (488x680)
                    # Le site web utilisera l'image telle quelle sans cropping ni étirement

                    # 9) Download
                    if args.debug:
                        print("    [DEBUG] download_from_done...")
                    out = exports_timestamp_dir / f"{c.card_id}_{safe_name(c.name)}.png"
                    download_from_done(page, out)
                    ok += 1
                    success = True
                    print(f"  OK -> {out}")
                    break

                except PWTimeoutError as e:
                    (card_dir / f"ERR_timeout_attempt_{attempt}.txt").write_text(str(e), encoding="utf-8")
                    page.screenshot(path=str(card_dir / f"ERR_timeout_attempt_{attempt}.png"), full_page=True)
                    print(f"  [TIMEOUT] attempt {attempt}/{args.retries+1}")
                except Exception as e:
                    (card_dir / f"ERR_exception_attempt_{attempt}.txt").write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
                    try:
                        page.screenshot(path=str(card_dir / f"ERR_exception_attempt_{attempt}.png"), full_page=True)
                    except Exception:
                        pass  # La page peut être fermée
                    print(f"  [ERROR] {type(e).__name__}: {e}")
                    break

            if not success:
                print("  -> FAILED")

        context.close()
        browser.close()

    print(f"\n[DONE] Success: {ok}/{len(cards)}")
    print(f"[DONE] Success: {ok}/{len(cards)}")
    print(f"[DONE] exports -> {exports_timestamp_dir}")


if __name__ == "__main__":
    main()
