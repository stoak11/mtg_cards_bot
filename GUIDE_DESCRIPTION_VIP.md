# Guide pour décrire les vips dans vip.json

## Problème identifié

Pour obtenir une **vraie ressemblance** avec DALL-E 3, il est **CRITICAL** de remplir le champ `identity_notes` dans `data/vip.json` avec une description très détaillée des traits faciaux et caractéristiques physiques de chaque vip.

**DALL-E 3 ne peut pas lire directement les images de référence** - il faut donc décrire précisément les caractéristiques visuelles dans le prompt.

## Format recommandé

Pour chaque vip dans `vip.json`, remplissez `identity_notes` avec une description détaillée :

```json
{
  "ExampleVIP": {
    "aliases": ["example", "demo"],
    "refs": [
      "VIP/ExampleVIP/ref1.png",
      "VIP/ExampleVIP/ref2.png",
      "VIP/ExampleVIP/ref3.png"
    ],
    "identity_notes": "Face shape: oval to slightly round. Eyes: shape (almond/round), color (brown/blue/green), spacing (close-set/wide-set). Nose: shape (straight/curved), size (prominent/moderate). Mouth: shape (wide/narrow), lip fullness. Cheekbones: high/prominent or moderate. Jawline: strong/defined or softer. Hair: color (brown/black/blonde), style (curly/straight/wavy), length (short/medium/long), texture. Facial hair: beard style or clean-shaven. Skin tone: (fair/medium/olive). Distinctive features: (glasses, tattoos, moles, specific expression characteristics).",
    "wardrobe_anchor": "",
    "props": []
  }
}
```

## Checklist pour décrire un vip

Regardez les photos de référence dans `VIP/{VIPName}/` et décrivez :

### Visage
- [ ] **Forme du visage** : rond, ovale, carré, rectangulaire, triangulaire, cœur
- [ ] **Cheekbones** : hautes/prominentes, modérées, discrètes
- [ ] **Mâchoire** : définie/carrée, douce/ronde, pointue

### Yeux
- [ ] **Forme** : ronds, en amande, étroits, larges
- [ ] **Couleur** : marron, bleu, vert, noisette, etc.
- [ ] **Espacement** : rapprochés, normaux, écartés
- [ ] **Expression caractéristique** : regard souriant, sérieux, intense, etc.

### Nez
- [ ] **Forme** : droit, courbé, retroussé, proéminent
- [ ] **Taille** : grand, moyen, petit
- [ ] **Largeur** : étroit, moyen, large

### Bouche
- [ ] **Forme** : large, étroite, moyenne
- [ ] **Lèvres** : fines, moyennes, charnues
- [ ] **Expression caractéristique** : sourire fréquent, lèvres serrées, etc.

### Cheveux
- [ ] **Couleur** : brun, noir, blond, roux, gris, etc.
- [ ] **Style** : raides, ondulés, bouclés, frisés
- [ ] **Longueur** : court, moyen, long
- [ ] **Texture** : fin, épais, crépu
- [ ] **Coupe** : style spécifique (dégradé, frange, etc.)

### Pilosité faciale
- [ ] **Barbe** : style (pleine, courte, pointe, moustache seule), couleur si différente des cheveux
- [ ] **Ou** : rasé de près

### Peau
- [ ] **Teint** : pâle, moyen, olivâtre, foncé
- [ ] **Texture** : lisse, avec imperfections, grain

### Caractéristiques distinctives
- [ ] **Lunettes** : oui/non, style si oui
- [ ] **Tatouages visibles** : localisation et description
- [ ] **Grains de beauté/taches** : localisation
- [ ] **Asymétries** caractéristiques (ex: sourcil arqué, fossette)
- [ ] **Expression récurrente** : sourire caractéristique, froncement de sourcils, etc.

### Taille et corpulence (si visible dans les refs)
- [ ] **Build** : mince, moyen, musclé, robuste
- [ ] **Hauteur apparente** : petit, moyen, grand

## Exemple complet

En regardant les photos dans `VIP/<name>/`, créez une description comme :

```json
"identity_notes": "Face shape: oval with slightly rounded jawline. Eyes: almond-shaped, medium to dark brown, moderately spaced, expressive with a characteristic alert or friendly expression. Nose: straight bridge, moderate size, well-proportioned. Mouth: medium width, lips of moderate fullness, often shown with a slight smile or neutral expression. Cheekbones: moderately prominent. Jawline: defined but not angular. Hair: [color and style based on photos], [texture], [length]. Facial hair: [description based on photos]. Skin tone: [fair/medium/olive based on photos]. Distinctive features: [any notable characteristics like glasses, specific expression, etc.]."
```

## Important

1. **Regardez TOUTES les photos de référence** pour chaque vip
2. **Notez les caractéristiques communes** à toutes les photos
3. **Soyez précis** : "yeux marron" vaut mieux que "yeux bruns", "cheveux bruns ondulés de longueur moyenne" vaut mieux que "cheveux bruns"
4. **Incluez les détails distinctifs** qui permettent de reconnaître le vip
5. **Mettez à jour le fichier** : éditez `data/vip.json` directement

## Après avoir rempli les descriptions

Regénérez les prompts avec :
```bash
python scripts/build_better_prompts_v3.py --limit 10
```

Puis régénérez les images. La ressemblance devrait être **considérablement améliorée**.
