"""
Redimensionne les cartes PNG/JPG pour impression (MPC ou autre) :
- Conserve toujours les proportions d'origine (scale to fit + padding si besoin, pas d'étirement).
- Taille cible : 822x1122 px @ 300 DPI ou 1644x2244 px @ 600 DPI (même taille physique).
- Option --dpi 300 ou 600 (défaut: 600).

Exemple Première Edition VF :
  python scripts/resize_for_mpc.py --input-dir "exports/Première Edition (VF)" --output-dir "exports_mpc/Premiere_Edition_VF" --dpi 600
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_size(s: str) -> Tuple[int, int]:
    try:
        w_s, h_s = s.lower().split("x")
        w, h = int(w_s), int(h_s)
        if w <= 0 or h <= 0:
            raise ValueError
        return w, h
    except Exception:
        raise argparse.ArgumentTypeError(f"Taille invalide (attendu WIDTHxHEIGHT, ex: 822x1122), reçu: {s!r}")


@dataclass
class ResizeConfig:
    input_dir: Path
    output_dir: Path
    target_size: Tuple[int, int]
    dpi: int
    formats: Tuple[str, ...]
    dry_run: bool


def iter_images(input_dir: Path, exts: Iterable[str]) -> Iterable[Path]:
    exts = tuple(e.lower() for e in exts)
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower().lstrip(".") in exts:
            yield p


def get_image_info(path: Path) -> Tuple[Tuple[int, int], Tuple[int, int] | None]:
    from PIL import Image

    with Image.open(path) as im:
        size = im.size
        dpi = im.info.get("dpi")
    return size, dpi


def resize_image(
    src: Path,
    dst: Path,
    target_size: Tuple[int, int],
    dpi: int,
    dry_run: bool,
) -> None:
    """Redimensionne en conservant les proportions (fit inside + padding centré), puis enregistre avec DPI."""
    from PIL import Image

    tw, th = target_size
    if dry_run:
        size, old_dpi = get_image_info(src)
        print(
            f"[DRY] {src.name}: {size[0]}x{size[1]} px -> {tw}x{th} px (proportions conservées), DPI={dpi} -> {dst}"
        )
        return

    dst.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(src) as im:
        im = im.convert("RGB")
        iw, ih = im.size
        # Conserver les proportions : scale to fit dans (tw, th)
        ratio = min(tw / iw, th / ih)
        new_w = max(1, round(iw * ratio))
        new_h = max(1, round(ih * ratio))
        im_scaled = im.resize((new_w, new_h), resample=Image.LANCZOS)
        # Canvas final à la taille cible, image centrée (padding si ratio source ≠ cible)
        canvas = Image.new("RGB", (tw, th), (0, 0, 0))
        x = (tw - new_w) // 2
        y = (th - new_h) // 2
        canvas.paste(im_scaled, (x, y))
        canvas.save(dst, format="PNG", dpi=(dpi, dpi))

    print(f"[OK] {src.name} -> {dst} ({tw}x{th} px, proportions conservées @ {dpi} DPI)")


def main() -> int:
    ap = argparse.ArgumentParser(description="Redimensionner les cartes pour MakePlayingCards (822x1122 @300DPI).")
    ap.add_argument(
        "--input-dir",
        required=True,
        help="Dossier source contenant les cartes (ex: exports/Derniere_ligne_droite)",
    )
    ap.add_argument(
        "--output-dir",
        help="Dossier de sortie. Par défaut: exports_mpc/<nom_input_dir>. Utilise --in-place pour écraser.",
    )
    ap.add_argument(
        "--in-place",
        action="store_true",
        help="Écraser les fichiers existants dans le dossier d'entrée (danger : pas de sauvegarde).",
    )
    ap.add_argument(
        "--dpi",
        type=int,
        default=600,
        choices=(300, 600),
        help="DPI de sortie (défaut: 600). À 600 DPI la taille en pixels est 1644x2244 (même taille physique qu'en 822x1122 @300).",
    )
    ap.add_argument(
        "--target-size",
        type=parse_size,
        default=None,
        help="Taille cible WIDTHxHEIGHT. Par défaut: 822x1122 si --dpi 300, 1644x2244 si --dpi 600.",
    )
    ap.add_argument(
        "--formats",
        default="png,jpg,jpeg",
        help="Extensions à traiter, séparées par des virgules (défaut: png,jpg,jpeg).",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Ne rien écrire, afficher seulement ce qui serait fait.",
    )
    args = ap.parse_args()

    input_dir = Path(args.input_dir)
    if not input_dir.is_absolute():
        input_dir = PROJECT_ROOT / input_dir
    if not input_dir.exists() or not input_dir.is_dir():
        print(f"[ERROR] Dossier d'entrée introuvable: {input_dir}")
        return 1

    if args.in_place and args.output_dir:
        print("[ERROR] --in-place et --output-dir sont mutuellement exclusifs.")
        return 2

    if args.in_place:
        output_dir = input_dir
    else:
        if args.output_dir:
            output_dir = Path(args.output_dir)
            if not output_dir.is_absolute():
                output_dir = PROJECT_ROOT / output_dir
        else:
            # exports_mpc/<nom_input_dir>
            rel_name = input_dir.name
            output_dir = PROJECT_ROOT / "exports_mpc" / rel_name

    formats = tuple(f.strip().lstrip(".").lower() for f in args.formats.split(",") if f.strip())
    if not formats:
        print("[ERROR] Aucun format valide dans --formats.")
        return 3

    dpi = args.dpi
    target_size = args.target_size
    if target_size is None:
        target_size = (1644, 2244) if dpi == 600 else (822, 1122)

    cfg = ResizeConfig(
        input_dir=input_dir,
        output_dir=output_dir,
        target_size=target_size,
        dpi=dpi,
        formats=formats,
        dry_run=args.dry_run,
    )

    print(f"[CFG] input : {cfg.input_dir}")
    print(f"[CFG] output: {cfg.output_dir} ({'in-place' if cfg.input_dir == cfg.output_dir else 'copy'})")
    print(f"[CFG] size  : {cfg.target_size[0]}x{cfg.target_size[1]} px @ {cfg.dpi} DPI (proportions conservées)")
    print(f"[CFG] formats: {', '.join(cfg.formats)}")
    print(f"[CFG] dry-run: {cfg.dry_run}")

    try:
        import PIL  # noqa: F401
    except ImportError:
        print("[ERROR] Le module Pillow n'est pas installé. Installe-le avec :")
        print("  pip install pillow")
        return 4

    files = list(iter_images(cfg.input_dir, cfg.formats))
    if not files:
        print("[WARN] Aucun fichier image trouvé dans le dossier source.")
        return 0

    print(f"[INFO] {len(files)} fichier(s) à traiter.")
    for src in files:
        if cfg.input_dir == cfg.output_dir:
            dst = src  # in-place
        else:
            rel = src.relative_to(cfg.input_dir)
            dst = cfg.output_dir / rel.with_suffix(".png")
        resize_image(src, dst, cfg.target_size, cfg.dpi, dry_run=cfg.dry_run)

    print("[DONE] Terminé.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

