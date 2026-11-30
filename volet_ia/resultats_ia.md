# Volet IA : qualité de la lecture des prix

Échantillon : 52 annonces de `m5_lecture/reference.csv` (prix relevés à la main).

| Prétraitement | Prix bien lus | Taux | Temps moyen par capture |
|---|---|---|---|
| brut | 46/52 | 88% | 0.29 s |
| aucun | 48/52 | 92% | 0.15 s |
| agrandi | 43/52 | 83% | 0.24 s |
| binarise | 46/52 | 88% | 0.14 s |
| agrandi_binarise **(meilleur ici)** | 50/52 | 96% | 0.16 s |

brut = capture entière ; les autres recadrent d'abord sur le bandeau (ou la colonne du prix), puis : aucun = rien de plus ; agrandi = ×3 ; binarise = noir et blanc ; agrandi_binarise = les deux. Noms identiques à ceux de la M5.

Ce tableau mesure l'OCR simple de `volet_ia/ocr_prix.py`. Le prétraitement utilisé par la Vigie est choisi avec son propre code de lecture : `python volet_ia/comparaison_pretraitements.py`.

## Erreurs de lecture

- **brut** : A0013 (attendu 11500, lu 14500), A0065 (attendu 12000, lu 2000), A0068 (attendu 23000, lu 24000), A0104 (attendu 17500, lu 47500), A0108 (attendu 4000, lu 4500), A0110 (attendu 10500, lu 40500)
- **aucun** : A0013 (attendu 11500, lu 41500), A0038 (attendu 18500, lu 48500), A0043 (attendu 7500, lu None), A0110 (attendu 10500, lu 40500)
- **agrandi** : A0013 (attendu 11500, lu 41500), A0024 (attendu 8500, lu 2500), A0031 (attendu 5000, lu 9000), A0043 (attendu 7500, lu 500), A0065 (attendu 12000, lu None), A0104 (attendu 17500, lu 47500), A0110 (attendu 10500, lu 40500), A0122 (attendu 22000, lu 72000), A0131 (attendu 21000, lu 2000)
- **binarise** : A0013 (attendu 11500, lu 41500), A0038 (attendu 18500, lu 48500), A0065 (attendu 12000, lu None), A0104 (attendu 17500, lu 417500), A0110 (attendu 10500, lu 40500), A0120 (attendu 20000, lu None)
- **agrandi_binarise** : A0013 (attendu 11500, lu 41500), A0110 (attendu 10500, lu 40500)

## Détection des annonces suspectes : matrice de confusion

Échantillon : 52 annonces ; vérité = `volet_ia/suspectes.csv` rempli à la main ; prix saisi et prix lu par la Vigie : table verifications (M5), prétraitement retenu « binarise » ; photo copiée = empreinte à 40 bits ou moins (sur 256).

| | Vigie : suspecte | Vigie : conforme |
|---|---|---|
| **Vraiment suspecte** | 21 (VP) | 1 (FN) |
| **Vraiment conforme** | 4 (FP) | 26 (VN) |

- Précision = VP / (VP + FP) = 21/25 = **84%**
- Rappel = VP / (VP + FN) = 21/22 = **95%**

Erreurs :

- A0065 : suspecte ratée (prix lu 12000, saisi 12000)
- A0100 : fausse alerte (photo copiée)
- A0106 : fausse alerte (photo copiée)
- A0112 : fausse alerte (photo copiée)
- A0125 : fausse alerte (photo copiée)
