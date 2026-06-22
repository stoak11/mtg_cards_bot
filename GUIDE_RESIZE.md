# Guide : Redimensionnement des Images pour Cartes Magic

## Problème identifié

Les images étaient **étirées** au lieu d'être **cropées** lors du redimensionnement au format carte (488x680 pixels).

**Cause** : Le ratio des images générées (1024x1792 = 0.571) ne correspondait pas au ratio cible des cartes Magic (488x680 = 0.717), ce qui causait un étirement lors du resize.

## Solutions implémentées

### Solution 1 : Génération au format DALL-E 3 optimal

**Taille par défaut : 1024x1792** (format portrait natif DALL-E 3)
- Ratio: 0.571 (nécessite crop vertical du bas)
- Format natif DALL-E 3 (pas de refus API)
- Laisse de la marge verticale pour le crop "from the top"
- Préserve les détails

**IMPORTANT** : DALL-E 3 ne supporte que 3 tailles fixes :
- `1024x1024` (carré)
- `1024x1792` (portrait) ← **RECOMMANDÉ**
- `1792x1024` (paysage)

**Comment l'utiliser :**
```bash
# Génération de prompts avec la taille par défaut (1024x1792)
python scripts/prepare_jobs_csv.py --prompts_source data/prompts_source.csv --out_jobs exports/jobs_images.csv

# Ou format carré (plus de crop nécessaire)
python scripts/prepare_jobs_csv.py --size-square

# Ou format paysage (non recommandé pour cartes Magic)
python scripts/prepare_jobs_csv.py --size-landscape
```

### Solution 2 : Crop intelligent "from the top"

Le script `resize_image_to_card_format()` a été amélioré pour :
1. **Analyser le ratio de l'image source**
2. **Cropper intelligemment selon le cas** :
   - Si l'image est trop **large** (ratio > 0.717) : crop les côtés (centré horizontalement)
   - Si l'image est trop **haute** (ratio < 0.717) : crop le **bas** (préserve y=0)
3. **JAMAIS d'étirement** : on crop d'abord au bon ratio, puis on resize
4. **Toujours depuis le haut** : y=0 reste fixe, garantit que les têtes ne sont pas coupées

## Comparaison des formats

| Format | Dimensions | Ratio | Crop nécessaire | Usage |
|--------|-----------|-------|-----------------|-------|
| **DALL-E 3 Portrait (défaut)** | 1024x1792 | 0.571 | Crop vertical (bas) | Format optimal - natif DALL-E 3 |
| Carte Magic (cible) | 488x680 | 0.717 | - | Format final sur Funcard Maker |
| DALL-E 3 Carré | 1024x1024 | 1.000 | Crop horizontal + vertical | Plus de crop, pas recommandé |
| DALL-E 3 Paysage | 1792x1024 | 1.750 | Crop horizontal important | Non recommandé pour cartes |

**Note** : DALL-E 3 ne supporte PAS de dimensions personnalisées. Seuls ces 3 formats sont disponibles.

## Test du redimensionnement

Un script de test permet de visualiser le crop avant/après :

```bash
# Tester une seule image
python scripts/test_resize_images.py path/to/image.png

# Tester toutes les images d'un dossier
python scripts/test_resize_images.py images/Valides

# Spécifier un dossier de sortie
python scripts/test_resize_images.py images/Valides --output exports/test_resize_valides
```

Le script affiche :
- Dimensions et ratio de l'image source
- Calcul du crop (coordonnées, dimensions)
- Dimensions et ratio de l'image finale
- Vérification de l'absence d'étirement

## Workflow complet

### 1. Génération des prompts
```bash
python scripts/build_better_prompts.py --csv data/cards_index.csv --out data/prompts_source.csv
```

### 2. Préparation des jobs avec format DALL-E 3
```bash
# Format optimal (1024x1792 - portrait natif DALL-E 3)
python scripts/prepare_jobs_csv.py --prompts_source data/prompts_source.csv --out_jobs exports/jobs_images.csv

# OU format carré (requiert plus de crop)
python scripts/prepare_jobs_csv.py --prompts_source data/prompts_source.csv --out_jobs exports/jobs_images.csv --size-square
```

### 3. Génération des images
```bash
python scripts/generate_images.py --jobs exports/jobs_images.csv
```

### 4. Test du redimensionnement (optionnel)
```bash
python scripts/test_resize_images.py images/YYYYMMDD_HHMMSS
```

### 5. Génération des cartes (avec redimensionnement automatique)
```bash
python bot_funcardmaker.py --csv data/cards_index.csv --images-dir images/YYYYMMDD_HHMMSS --limit 5 --headful
```

Le bot redimensionne automatiquement chaque image au format 488x680 **AVANT** l'upload sur Funcard Maker.

## Détails techniques

### Algorithme de crop "from the top"

```python
# Si l'image est trop large (ratio > 0.717)
if source_ratio > TARGET_RATIO:
    # Garder toute la hauteur, crop les côtés (centré horizontalement)
    crop_height = source_height
    crop_width = int(crop_height * TARGET_RATIO)
    crop_x = (source_width - crop_width) // 2
    crop_y = 0  # Toujours depuis le haut

# Si l'image est trop haute (ratio < 0.717)
else:
    # Garder toute la largeur, crop le bas (y=0 fixe)
    crop_width = source_width
    crop_height = int(crop_width / TARGET_RATIO)
    crop_x = 0
    crop_y = 0  # Toujours depuis le haut

# Crop puis resize (sans étirement)
cropped_img = img.crop((crop_x, crop_y, crop_x + crop_width, crop_y + crop_height))
resized_img = cropped_img.resize((488, 680), Image.Resampling.LANCZOS)
```

### Formats supportés par DALL-E 3

DALL-E 3 supporte **UNIQUEMENT** les formats suivants :
- `1024x1024` (carré)
- `1024x1792` (portrait) ← **RECOMMANDÉ pour cartes Magic**
- `1792x1024` (paysage)

**Note importante** : Contrairement à DALL-E 2, DALL-E 3 ne supporte pas de dimensions personnalisées. Le format `1024x1792` (portrait) est le plus adapté car il laisse de la marge verticale pour le crop "from the top".

## Vérification de l'absence d'étirement

Pour vérifier qu'une image n'est pas étirée :
1. Ratio source ≠ ratio cible (0.717) → crop nécessaire
2. Après crop : ratio = 0.717 exactement
3. Après resize : dimensions = 488x680 exactement
4. Différence de ratio < 0.001 → pas d'étirement

Le script `test_resize_images.py` effectue ces vérifications automatiquement.

## Recommandations

1. **Pour la production** : Utilisez le format par défaut (1024x1792) qui est natif DALL-E 3
2. **Évitez le format carré** : `--size-square` (1024x1024) nécessite trop de crop
3. **Évitez le format paysage** : `--size-landscape` (1792x1024) n'est pas adapté aux cartes Magic
4. **Testez toujours** : Utilisez `test_resize_images.py` pour vérifier vos images avant génération en masse
5. **Prompts adaptés** : Les prompts incluent déjà "CRITICAL FRAMING: Frame the image FROM THE TOP" pour optimiser la composition

## Résolution des problèmes

### "Images still stretched"
- Vérifiez que `bot_funcardmaker.py` utilise bien `is_illustration=True` lors de l'upload
- Testez avec `test_resize_images.py` pour voir le crop avant/après
- Vérifiez les logs de redimensionnement dans la console

### "DALL-E refuses 1024x1472"
- **Solution** : Ce format n'existe pas pour DALL-E 3. Le script utilise maintenant `1024x1792` par défaut (format natif)
- Le crop intelligent compense automatiquement la différence de ratio

### "Heads are cut off"
- Vérifiez que les prompts incluent "Frame FROM THE TOP"
- Le format 1024x1792 offre beaucoup de marge verticale
- Ajustez les prompts pour positionner les sujets dans le tiers supérieur de l'image
- Utilisez `test_resize_images.py` pour visualiser le crop avant génération des cartes

## Mise à jour

**Date** : 2026-01-23  
**Version** : 2.0 - Crop intelligent sans étirement + formats natifs DALL-E 3
