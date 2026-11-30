# Résultats de la Vigie Wouri Marketplace (groupe G10)

Mesures et tableaux demandés par le sujet, sur le site du groupe G10. Chaque section indique la commande
qui la reproduit.

## Mission 1 : module de collecte responsable

*À compléter (mission 1).*

## Mission 2 : collecte des annonces

*À compléter (mission 2).*

## Mission 3 : rendu dynamique et captures

*À compléter (mission 3).*

## Mission 4 : téléchargement des images et Wikimedia Commons

*À compléter (mission 4).*

## Mission 5 : lecture des captures

Commande : `python m5_lecture/verifier.py` (taux : `python m5_lecture/taux_reference.py`).

**Méthode.** Le prix affiché à l'acheteur est celui du bandeau promotionnel s'il y en a un, sinon la ligne
« Prix : … » de la fiche. Le bandeau est repéré par sa couleur jaune en haut à gauche de la photo, redressé
selon son angle (axe principal de ses pixels jaunes, quelques degrés), puis lu par Tesseract avec trois
prétraitements (agrandi et binarisé, agrandi, binarisé) et deux modes de lecture : le prix lu le plus
souvent l'emporte. Le jeton « Contrôle visuel » du bas de la capture est lu de la même façon ; comme il est
hexadécimal, les confusions O/0, S/5, I/1 sont corrigées, et une lecture incomplète est rejetée.

**Résultats sur les 149 captures du 30/11/2026** (40 s) :

| Mesure | Résultat |
|---|---|
| Captures sans bandeau : prix de la page lu | 125 sur 125 (comparé au prix du HTML) |
| Bandeaux promotionnels trouvés | 24 : 12 dessinés par la page (canvas), 12 imprimés dans la photo elle-même |
| Bandeaux dont le prix diffère du prix saisi | 9, vérifiés un par un à l'œil sur les captures |
| Jetons « Contrôle visuel » lus | 148 sur 149 (le dernier est rejeté plutôt que deviné) |

Les 12 bandeaux imprimés dans la photo n'apparaissent nulle part dans le HTML : seule la lecture de la
capture les révèle.

**Annonces dont le prix affiché diffère du prix saisi** (écart = prix affiché - prix saisi) :

| Annonce | Prix affiché (bandeau) | Prix saisi | Écart |
|---|---|---|---|
| A0013 | 11 500 | 14 500 | -3 000 |
| A0021 | 21 500 | 23 000 | -1 500 |
| A0023 | 5 000 | 7 500 | -2 500 |
| A0024 | 8 500 | 10 500 | -2 000 |
| A0031 | 5 000 | 5 500 | -500 |
| A0066 | 21 000 | 21 500 | -500 |
| A0068 | 23 000 | 24 000 | -1 000 |
| A0108 | 4 000 | 4 500 | -500 |
| A0138 | 21 000 | 22 000 | -1 000 |

Dans les 9 cas, l'acheteur voit un prix plus bas que celui qu'il paiera : ce sont les réclamations du
service client.

**Photos presque identiques entre annonces différentes** (empreinte perceptuelle de la mission 4, 256 bits,
seuil 40 bits).

8 paires d'annonces différentes partagent une photo presque identique (0 bit : copie exacte ; au-delà : recadrage, retouche, ou une personne ajoutée).

| Annonces | Distance (bits sur 256) |
|---|---|
| A0007 et A0015 | 0 |
| A0011 et A0109 | 0 |
| A0025 et A0056 | 0 |
| A0071 et A0094 | 8 |
| A0092 et A0103 | 12 |
| A0117 et A0127 | 13 |
| A0100 et A0112 | 15 |
| A0106 et A0125 | 29 |

**Taux de prix correctement lus sur l'échantillon de référence** (`m5_lecture/reference.csv`, 36 annonces
dont les 24 à bandeau) : *à mesurer quand le groupe aura relevé à la main le prix affiché de chaque
annonce de l'échantillon.*

## Mission 6 : mise en production

Commande : `python vigie.py` (une seule commande). Chaque étape tourne dans un processus à part ; une étape
en échec est journalisée et n'interrompt pas les suivantes. Les tests (`python -m pytest`) s'exécutent sans
le site : 80 tests.

**Durée de chaque étape** (exécution complète du 30/11/2026, depuis une base vide) :

| Étape | Durée | Volume |
|---|---|---|
| collecte | 173 s | 149 annonces, 9 partenaires, 909 adresses de photos |
| captures | 303 s | 149 captures |
| espace_partenaire | 2 s | statistiques de 149 annonces |
| telechargement | 302 s | 303 photos |
| analyse_images | 1 s | 303 empreintes et EXIF |
| commons | 136 s | 29 images retenues |
| lecture | 40 s | 149 captures lues |
| journaux | 5 s | 2 journaux |
| **total** | **961 s** | exécution complète, code de sortie 0 |

## Volet cybersécurité

### Photos contenant une position GPS

Commande : `python volet_cyber/photos_gps.py`. Script de nettoyage : `python volet_cyber/nettoyer_metadonnees.py` ;
le test `tests/test_nettoyer_metadonnees.py` vérifie qu'aucune métadonnée EXIF ne subsiste.

14 photos d'annonces contiennent une position GPS (EXIF lus par la mission 4) :

| Annonce | Partenaire | Latitude | Longitude | Appareil |
|---|---|---|---|---|
| A0017 | le-grenier-de-la-mifi | 4.05486 | 9.76835 | itel S24 |
| A0026 | la-case-aux-livres | 3.87101 | 11.49885 | TECNO CAMON 30 |
| A0033 | le-grenier-de-la-mifi | 4.07401 | 9.78845 | Samsung Galaxy A15 |
| A0035 | bouquinerie-nde | 3.84842 | 11.49314 | Infinix HOT 40 |
| A0042 | librairie-des-peuples | 5.44920 | 10.40681 | Infinix HOT 40 |
| A0050 | librairie-du-plateau | 5.50219 | 10.41794 | Xiaomi Redmi Note 13 |
| A0059 | la-case-aux-livres | 3.83745 | 11.47756 | TECNO CAMON 30 |
| A0075 | la-case-aux-livres | 3.86568 | 11.48317 | Samsung Galaxy A15 |
| A0076 | la-case-aux-livres | 3.85211 | 11.51359 | Infinix HOT 40 |
| A0101 | librairie-du-plateau | 5.46038 | 10.44582 | Xiaomi Redmi Note 13 |
| A0110 | les-feuilles-du-wouri | 4.05504 | 9.79324 | Apple iPhone 12 |
| A0112 | le-coin-du-lecteur | 4.06031 | 9.74673 | TECNO CAMON 30 |
| A0122 | le-grenier-de-la-mifi | 4.07135 | 9.75121 | Xiaomi Redmi Note 13 |
| A0135 | les-feuilles-du-wouri | 4.05604 | 9.75628 | TECNO CAMON 30 |

### Le robot du 14 novembre

Commande : `python volet_cyber/robot_14_novembre.py`. Journal : 3 711 lignes, 73 adresses IP.

| Mesure | Résultat |
|---|---|
| Adresse IP | 154.72.108.20 |
| User-Agent | `Mozilla/5.0 (Linux; Android 14; TECNO CL8) … Chrome/140.0.0.0 Mobile Safari/537.36` : il se fait passer pour un téléphone |
| Période | 14/11/2026, de 14:15:14 à 14:20:49 |
| Nombre de requêtes | 1 239 |
| Débit maximal | 225 requêtes par minute |
| Part des requêtes sur des images | 87 % (1 077 requêtes) |
| Adresses interdites par le robots.txt demandées | 168 adresses différentes, toutes sous `/images/originaux/` |
| Autres signes | 49 réponses 429 ignorées ; aucune feuille de style ni aucun script chargé ; aucun en-tête Referer |

### Script de détection

Commande : `python volet_cyber/detection.py`. Règle : une adresse est signalée si elle ne se comporte pas comme un
navigateur (aucune feuille de style ni aucun script chargé, ou plus de 90 % de requêtes sans Referer) et si,
en plus, elle dépasse 60 requêtes par minute ou demande une adresse interdite par le robots.txt.

| Seuil de débit (requêtes par minute) | Robot détecté | Faux positifs |
|---|---|---|
| 10 | oui | 0 sur 72 |
| 20 | oui | 0 sur 72 |
| 30 | oui | 0 sur 72 |
| 60 (retenu) | oui | 0 sur 72 |
| 100 | oui | 0 sur 72 |
| 150 | oui | 0 sur 72 |
| 200 | oui | 0 sur 72 |

Le débit seul ne suffit pas : le visiteur humain le plus rapide de la journée (41.202.178.122) atteint
104 requêtes par minute, mais son navigateur charge pour chaque page la feuille de style, les scripts et les
photos, avec un Referer. Le robot d'indexation (bingbot, 157.55.39.12) ne charge ni style ni script, mais il
fait une requête par minute et respecte le robots.txt. Aucun des deux n'est signalé.

## Volet IA

*À compléter (volet pas encore attribué).*

## Volet ASI

*À compléter (volet pas encore attribué).*
