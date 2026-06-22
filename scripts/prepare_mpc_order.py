"""
PrÃ©pare une commande MPC (MakePlayingCards) pour MPC Autofill.

GÃ©nÃ¨re un fichier XML que l'outil MPC Autofill peut ouvrir pour envoyer
toutes les images vers MakePlayingCards.com (upload + commande automatique).

Workflow :
  1. Redimensionner les cartes (scripts/resize_for_mpc.py) -> exports_mpc/Premiere_Edition_VF
  2. (Optionnel) Redimensionner le dos comme les cartes : resize_for_mpc sur assets/card_back_... --dpi 600
  3. Lancer ce script pour gÃ©nÃ©rer order.xml (--copy-cardback pour copier le dos dans le dossier)
  4. TÃ©lÃ©charger MPC Autofill : https://mpcautofill.github.io/
  5. Ouvrir le dossier contenant order.xml dans MPC Autofill et lancer lâ€™envoi vers MakePlayingCards

Usage :
  python scripts/prepare_mpc_order.py --cards-dir "exports_mpc/Premiere_Edition_VF" --output order.xml
  python scripts/prepare_mpc_order.py --cards-dir "exports_mpc/Premiere_Edition_VF" --cardback "assets/card_back_custom_edition.png"
"""

from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CARDS_INDEX = PROJECT_ROOT / "data" / "cards_index.csv"

# Paliers MPC typiques (nombre de cartes max par bracket)
BRACKETS = (18, 36, 55, 108, 216, 396, 612, 792, 1008)
# Limite MPC par commande (au-delÃ , on dÃ©coupe en plusieurs batches)
MAX_CARDS_PER_BATCH = 504
DEFAULT_STOCK = "(S33) Superior Smooth"
DEFAULT_CARDBACK = PROJECT_ROOT / "assets" / "card_back_custom_edition.png"

# Duplicateurs par rareté (exemplaires à imprimer par carte unique)
DUPLICATORS = {
    "terrains_de_base": 9,  # 9 exemplaires par terrain de base
    "commune": 4,
    "uncommune": 2,
    "rare": 1,
    "mythique": 1,
}


def get_bracket(quantity: int) -> int:
    """Retourne le palier MPC le plus petit qui contient quantity."""
    for b in BRACKETS:
        if quantity <= b:
            return b
    return BRACKETS[-1]


def load_rarity_map() -> dict[int, tuple[str, bool]]:
    """
    Charge le CSV et retourne number -> (rarity_key, is_basic_land).
    rarity_key : "terrains_de_base" | "commune" | "uncommune" | "rare" | "mythique"
    """
    if not CARDS_INDEX.exists():
        return {}
    df = pd.read_csv(CARDS_INDEX, encoding="utf-8-sig")
    out: dict[int, tuple[str, bool]] = {}
    for _, row in df.iterrows():
        num = row.get("number")
        if pd.isna(num):
            continue
        try:
            n = int(num)
        except (ValueError, TypeError):
            continue
        rarity_raw = str(row.get("rarity", "")).strip().lower()
        type_str = str(row.get("type", "")).strip().lower()
        supertypes = str(row.get("supertypes", "")).strip().lower()
        is_basic = "terrain basique" in type_str or "basique" in supertypes
        if is_basic:
            key = "terrains_de_base"
        elif rarity_raw in ("commune", "common"):
            key = "commune"
        elif rarity_raw in ("uncommune", "uncommon"):
            key = "uncommune"
        elif rarity_raw in ("rare",):
            key = "rare"
        elif rarity_raw in ("mythique", "mythic"):
            key = "mythique"
        else:
            key = "rare"  # dÃ©faut
        out[n] = (key, is_basic)
    return out


def extract_card_number_from_path(path: Path) -> int | None:
    """Extrait le numÃ©ro de carte du nom de fichier (ex: 004_xxx.png -> 4, Copie de 091_xxx -> 91)."""
    name = path.stem + path.suffix
    m = re.search(r"(?:^|[\s_])(\d{1,3})(?=_|\.)", name)
    if m:
        return int(m.group(1))
    return None


def iter_card_images(cards_dir: Path, exts: tuple[str, ...] = ("png", "jpg", "jpeg")) -> list[Path]:
    """Liste les fichiers image du dossier (tri par nom), en excluant le dos de carte."""
    cards_dir = cards_dir.resolve()
    out = []
    for p in sorted(cards_dir.iterdir()):
        if not p.is_file():
            continue
        if p.suffix.lower().lstrip(".") not in exts:
            continue
        name_lower = p.stem.lower()
        if "back" in name_lower or "dos" in name_lower or name_lower == "cardback":
            continue
        out.append(p)
    return out


def expand_cards_by_rarity(
    card_paths: list[Path],
    rarity_map: dict[int, tuple[str, bool]],
) -> list[Path]:
    """
    Ã‰tend la liste de cartes selon les duplicateurs par raretÃ©.
    Retourne une liste de chemins (mÃªme chemin rÃ©pÃ©tÃ© N fois selon la raretÃ©).
    Les cartes sans numÃ©ro ou sans entrÃ©e CSV sont traitÃ©es en 1 exemplaire.
    """
    expanded: list[Path] = []
    # Trier par numÃ©ro de carte pour ordre dÃ©terministe
    def sort_key(p: Path) -> tuple[int, str]:
        n = extract_card_number_from_path(p)
        return (n if n is not None else 9999, p.name)

    for path in sorted(card_paths, key=sort_key):
        num = extract_card_number_from_path(path)
        if num is not None and num in rarity_map:
            key, _ = rarity_map[num]
            copies = DUPLICATORS.get(key, 1)
        else:
            copies = 1
        for _ in range(copies):
            expanded.append(path)
    return expanded


def build_order_xml(
    card_paths: list[Path],
    cardback_path: Path,
    bracket: int | None = None,
    stock: str = DEFAULT_STOCK,
    foil: bool = False,
    output_path: Path | None = None,
) -> str:
    """
    Construit le XML d'ordre MPC Autofill.
    Les id des faces sont les chemins absolus des images (MPC Autofill accepte les chemins locaux).
    """
    quantity = len(card_paths)
    if quantity == 0:
        raise ValueError("Aucune carte trouvÃ©e dans le dossier.")
    if bracket is None:
        bracket = get_bracket(quantity)

    root = ET.Element("order")

    details = ET.SubElement(root, "details")
    ET.SubElement(details, "quantity").text = str(quantity)
    ET.SubElement(details, "bracket").text = str(bracket)
    ET.SubElement(details, "stock").text = stock
    ET.SubElement(details, "foil").text = "true" if foil else "false"

    fronts = ET.SubElement(root, "fronts")
    for slot, path in enumerate(card_paths):
        path_abs = str(path.resolve())
        card_ele = ET.SubElement(fronts, "card")
        ET.SubElement(card_ele, "id").text = path_abs
        ET.SubElement(card_ele, "slots").text = str(slot)
        ET.SubElement(card_ele, "name").text = path.name
        ET.SubElement(card_ele, "query").text = path.stem

    # RÃ©fÃ©rence du dos : chemin absolu (MPC Autofill accepte les chemins locaux absolus)
    ET.SubElement(root, "cardback").text = str(cardback_path.resolve())

    # Pretty-print
    rough = ET.tostring(root, encoding="unicode", default_namespace=None)
    # Indentation manuelle
    from xml.dom import minidom
    try:
        dom = minidom.parseString(rough)
        xml_str = dom.toprettyxml(indent="  ", encoding=None)
    except Exception:
        xml_str = rough
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(xml_str if isinstance(xml_str, str) else xml_str.decode("utf-8"), encoding="utf-8")
    return xml_str if isinstance(xml_str, str) else xml_str.decode("utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="GÃ©nÃ¨re order.xml pour MPC Autofill (envoi des cartes vers MakePlayingCards)."
    )
    ap.add_argument(
        "--cards-dir",
        default="exports_mpc/Premiere_Edition_VF",
        help="Dossier contenant les images de cartes (PNG/JPG) dÃ©jÃ  redimensionnÃ©es.",
    )
    ap.add_argument(
        "--output",
        "-o",
        default="order.xml",
        help="Fichier XML de sortie (dÃ©faut: order.xml dans le dossier des cartes).",
    )
    ap.add_argument(
        "--cardback",
        default=None,
        help=f"Dos de carte (dÃ©faut: {DEFAULT_CARDBACK.relative_to(PROJECT_ROOT)}).",
    )
    ap.add_argument(
        "--bracket",
        type=int,
        default=None,
        help=f"Paler MPC (dÃ©faut: auto selon le nombre de cartes). Valeurs typiques: {BRACKETS}.",
    )
    ap.add_argument(
        "--stock",
        default=DEFAULT_STOCK,
        help=f"Type de finition MPC (dÃ©faut: {DEFAULT_STOCK}).",
    )
    ap.add_argument(
        "--foil",
        action="store_true",
        help="Commander en finition foil.",
    )
    ap.add_argument(
        "--copy-cardback",
        action="store_true",
        help="Copier le dos de carte dans le dossier des cartes (cardback.png) pour tout avoir au mÃªme endroit.",
    )
    ap.add_argument(
        "--by-rarity",
        action="store_true",
        help="Appliquer les duplicateurs par rareté (terrains base x8, communes x4, uncommunes x2, rares/mythiques x1). Utilise data/cards_index.csv.",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Afficher ce qui serait fait sans Ã©crire le XML.",
    )
    args = ap.parse_args()

    cards_dir = Path(args.cards_dir)
    if not cards_dir.is_absolute():
        cards_dir = PROJECT_ROOT / cards_dir
    if not cards_dir.exists() or not cards_dir.is_dir():
        print(f"[ERROR] Dossier des cartes introuvable: {cards_dir}")
        return 1

    cardback = Path(args.cardback) if args.cardback else DEFAULT_CARDBACK
    if not cardback.is_absolute():
        cardback = PROJECT_ROOT / cardback
    if not cardback.exists():
        print(f"[WARN] Dos de carte introuvable: {cardback} (sera mis dans le XML quand mÃªme).")

    card_paths = iter_card_images(cards_dir)
    if not card_paths:
        print(f"[ERROR] Aucune image trouvÃ©e dans {cards_dir}")
        return 2

    if args.by_rarity:
        rarity_map = load_rarity_map()
        if not rarity_map:
            print("[WARN] CSV introuvable ou vide, chaque carte sera en 1 exemplaire.")
        unique_count = len(card_paths)
        card_paths = expand_cards_by_rarity(card_paths, rarity_map)
        if rarity_map:
            from collections import Counter
            by_rarity = Counter()
            for p in iter_card_images(cards_dir):
                n = extract_card_number_from_path(p)
                if n is not None and n in rarity_map:
                    key, _ = rarity_map[n]
                    by_rarity[key] += 1
            print("[INFO] Cartes uniques par raretÃ©:", dict(by_rarity))
            for key in ("terrains_de_base", "commune", "uncommune", "rare", "mythique"):
                c = by_rarity.get(key, 0)
                d = DUPLICATORS.get(key, 1)
                if c:
                    print(f"       {key}: {c} x {d} = {c * d}")
            print(f"[INFO] Total: {unique_count} uniques -> {len(card_paths)} cartes Ã  produire (bracket {get_bracket(len(card_paths))})")

    total = len(card_paths)
    if total > MAX_CARDS_PER_BATCH:
        batches = []
        start = 0
        while start < total:
            end = min(start + MAX_CARDS_PER_BATCH, total)
            batches.append(card_paths[start:end])
            start = end
        print(f"[INFO] Limite MPC {MAX_CARDS_PER_BATCH} cartes/batch -> {len(batches)} commande(s): " + ", ".join(f"batch {i+1} = {len(b)} cartes" for i, b in enumerate(batches)))
    else:
        batches = [card_paths]

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = cards_dir / output_path.name

    print(f"[CFG] Cartes : {cards_dir} ({total} slots)")
    print(f"[CFG] Dos    : {cardback}")
    print(f"[CFG] Stock: {args.stock} | Foil: {args.foil}")

    if args.copy_cardback and cardback.exists() and not args.dry_run:
        dest_back = cards_dir / "cardback.png"
        import shutil
        shutil.copy2(cardback, dest_back)
        cardback = dest_back
        print(f"[OK] Dos de carte copiÃ© : {dest_back}")

    if args.dry_run:
        print("[DRY] Aucun fichier Ã©crit.")
        return 0

    written = []
    for i, batch in enumerate(batches):
        out = cards_dir / f"order_batch{i + 1}.xml" if len(batches) > 1 else output_path
        bracket = args.bracket or get_bracket(len(batch))
        build_order_xml(
            card_paths=batch,
            cardback_path=cardback,
            bracket=bracket,
            stock=args.stock,
            foil=args.foil,
            output_path=out,
        )
        written.append((out, len(batch), bracket))

    for out, n, br in written:
        print(f"[OK] {out.name} : {n} cartes (bracket {br})")
    print("")
    print("Étapes suivantes :")
    print("  1. Télécharge l'outil desktop : https://github.com/chilli-axe/mpc-autofill/releases")
    print("  2. Place l'exe DANS le dossier des cartes (à côté des order_batchN.xml), puis lance-le.")
    print("     (Ne pas glisser-déposer le XML sur l'exe : l'outil détecte les XML dans son dossier.)")
    if len(written) > 1:
        print(f"  3. Passe {len(written)} commandes séparées sur MakePlayingCards (max {MAX_CARDS_PER_BATCH} cartes par commande).")
    else:
        print("  3. Passe la commande depuis MPC Autofill.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
