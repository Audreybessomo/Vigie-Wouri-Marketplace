"""Mission 5 : lire sur une capture le prix affiché à l'acheteur, et le jeton du contrôle visuel.

Une capture (mission 3) montre la fiche telle que l'acheteur la voit. Le prix « affiché » est :
  - celui du bandeau promotionnel, s'il y en a un : il est dessiné sur la photo (image ou canvas)
    et n'existe donc PAS dans le HTML ;
  - sinon, la ligne « Prix : 14 500 FCFA » du bloc d'informations.
Le jeton « Contrôle visuel : 0CAA5F73 » n'existe lui aussi que dans le rendu de la page.

Les captures ont toujours la même mise en page (fenêtre et échelle fixes en mission 3) : on peut
donc découper des zones fixes. Le bandeau, lui, est repéré par sa couleur jaune.
"""
import json
import math
import re
import shutil
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageOps

# Zones de la capture, en pixels (fenêtre 1280 x 900, échelle 1)
ZONE_PHOTO = (0, 0, 590, 460)        # photo principale
ZONE_BANDEAU = (0, 0, 380, 190)      # coin haut gauche de la photo : là où se trouve le bandeau
PIXELS_JAUNES_MIN = 3000             # premier tri par la couleur ; c'est la lecture du prix qui confirme
ZONE_INFOS = (590, 0, 1000, 230)     # bloc d'informations : titre, auteur, « Prix : … »
HAUTEUR_CONTROLE = 70                # bande du bas : « Contrôle visuel : … »

# Prétraitement appliqué avant l'OCR (le volet IA compare plusieurs prétraitements)
PRETRAITEMENTS = ("aucun", "agrandi", "binarise", "agrandi_binarise")
PRETRAITEMENT = "agrandi_binarise"   # pour la page (« Prix : … ») et le contrôle visuel
METHODES_VIGIE = ("agrandi_binarise", "agrandi", "binarise")  # bandeau : ces trois lectures votent
RETENU_PAR_LE_VOLET_IA = Path(__file__).resolve().parent.parent / "volet_ia" / "pretraitement_retenu.json"
if RETENU_PAR_LE_VOLET_IA.exists():  # le volet IA a mesuré le meilleur prétraitement sur l'échantillon de référence
    METHODES_VIGIE = tuple(json.loads(RETENU_PAR_LE_VOLET_IA.read_text(encoding="utf-8"))["methodes"])
MODES_TESSERACT = (6, 11)
AGRANDISSEMENT = 3
SEUIL_NOIR = 110                     # un pixel plus sombre que ce seuil est considéré comme du texte

# Caractères autorisés pour lire un bandeau : « PROMO », des chiffres et « FCFA » (évite les confusions)
CARACTERES_BANDEAU = "-c tessedit_char_whitelist=0123456789FCAPROM"

PRIX = re.compile(r"(\d[\d .  ]{0,10}\d|\d)\s*F\s*[CG]\s*F\s*A", re.IGNORECASE)
JETON = re.compile(r"[0-9A-F]{8}")
CONFUSIONS_HEXA = str.maketrans({"O": "0", "Q": "0", "S": "5", "I": "1", "L": "1", "|": "1",
                                 "Z": "2", "G": "6"})


def tesseract_disponible():
    return shutil.which("tesseract") is not None


# ---------------------------------------------------------------- Prétraitements
def pretraiter(image, methode=PRETRAITEMENT):
    """Prépare une zone d'image pour l'OCR.
    - agrandi : 3 fois plus grand (Tesseract lit mal les petits caractères) ;
    - binarise : noir et blanc, le texte sombre en noir, le reste (fond jaune, hachures) en blanc."""
    if methode not in PRETRAITEMENTS:
        raise ValueError(f"prétraitement inconnu : {methode}")
    image = image.convert("L")
    if methode in ("agrandi", "agrandi_binarise"):
        image = image.resize((image.width * AGRANDISSEMENT, image.height * AGRANDISSEMENT),
                             Image.Resampling.LANCZOS)
    if methode in ("binarise", "agrandi_binarise"):
        image = image.point(lambda p: 0 if p < SEUIL_NOIR else 255)
    return ImageOps.expand(image, border=20, fill=255)  # une marge blanche aide Tesseract


def ocr(image, config="--psm 6"):
    import pytesseract  # importé ici : les tests sans Tesseract n'en ont pas besoin
    return pytesseract.image_to_string(image, lang="eng", config=config)


# ---------------------------------------------------------------- Lecture du texte
def extraire_prix(texte):
    """« PROMO 11 500 FCFA » ou « Prix : 14 500 FCFA » donne 11500 ou 14500 ; None sinon."""
    trouve = PRIX.search(texte or "")
    if not trouve:
        return None
    chiffres = re.sub(r"\D", "", trouve.group(1))
    return int(chiffres) if chiffres else None


def extraire_jeton(texte):
    """« Contrôle visuel : 0CAA5F73 » donne « 0CAA5F73 ». Le jeton est hexadécimal (0-9, A-F) : on corrige
    les confusions classiques de l'OCR (O lu à la place de 0, S de 5, I ou l de 1…). Une lecture qui ne
    donne pas exactement 8 caractères hexadécimaux est rejetée plutôt que devinée."""
    suite = (texte or "").split(":")[-1]
    mot = re.sub(r"\s", "", suite).upper().translate(CONFUSIONS_HEXA)
    return mot if JETON.fullmatch(mot) else None


def zone_du_bandeau(capture):
    """Rectangle du bandeau promotionnel (jaune), en haut à gauche de la photo, ou None.
    Le bandeau peut être dessiné par la page (canvas) ou imprimé dans la photo elle-même :
    dans les deux cas, seul le rendu le montre, et c'est sa couleur qui permet de le repérer."""
    zone = capture.convert("RGB").crop(ZONE_BANDEAU)
    rouge, vert, bleu = zone.split()
    jaune = ImageChops.multiply(ImageChops.multiply(rouge.point(lambda v: 255 if v > 220 else 0),
                                                    vert.point(lambda v: 255 if v > 170 else 0)),
                                bleu.point(lambda v: 255 if v < 100 else 0))
    if jaune.histogram()[255] < PIXELS_JAUNES_MIN:
        return None
    gauche, haut, droite, bas = jaune.getbbox()
    marge = 6
    return (max(0, gauche - marge), max(0, haut - marge), min(zone.width, droite + marge),
            min(zone.height, bas + marge))


def angle_du_bandeau(zone):
    """Le bandeau est légèrement penché (quelques degrés) : son angle est celui de l'axe principal du
    nuage de ses pixels jaunes (analyse en composantes principales)."""
    pixels = np.asarray(zone.convert("RGB")).astype(int)
    jaunes = (pixels[..., 0] > 220) & (pixels[..., 1] > 170) & (pixels[..., 2] < 100)
    ys, xs = np.nonzero(jaunes)
    if len(xs) < 10:
        return 0.0
    valeurs, vecteurs = np.linalg.eigh(np.cov(np.vstack([xs - xs.mean(), ys - ys.mean()])))
    vx, vy = vecteurs[:, np.argmax(valeurs)]
    angle = math.degrees(math.atan2(vy, vx))
    return (angle + 90) % 180 - 90  # ramené entre -90 et +90 degrés


def voter(lectures):
    """Le prix lu le plus souvent ; à égalité, le premier lu (ordre des essais)."""
    votes = Counter(p for p in lectures if p)
    return votes.most_common(1)[0][0] if votes else None


def lire_bandeau(zone, methodes):
    """Redresse le bandeau, puis le lit avec chaque prétraitement et deux modes de Tesseract (6 : un bloc
    de texte ; 11 : du texte épars) ; le prix lu le plus souvent l'emporte."""
    droit = zone.rotate(angle_du_bandeau(zone), resample=Image.Resampling.BICUBIC, expand=True,
                        fillcolor=(255, 255, 255))
    lectures = [extraire_prix(ocr(pretraiter(droit, methode), f"--psm {mode} {CARACTERES_BANDEAU}"))
                for methode in methodes for mode in MODES_TESSERACT]
    return voter(lectures), lectures


def lire_prix_affiche(capture, methode=None, methodes=None):
    """Le prix que voit l'acheteur : {"prix": 11500, "source": "bandeau" | "page" | None, "texte": …}.
    methode : un seul prétraitement (comparaisons du volet IA) ; par défaut, la Vigie en combine trois."""
    methodes = methodes or ((methode,) if methode else METHODES_VIGIE)
    capture = capture.convert("RGB")
    cadre = zone_du_bandeau(capture)
    if cadre:
        prix, lectures = lire_bandeau(capture.crop(ZONE_BANDEAU).crop(cadre), methodes)
        if prix:
            return {"prix": prix, "source": "bandeau", "texte": str(lectures)}
    texte = ocr(pretraiter(capture.crop(ZONE_INFOS), methodes[0]))
    prix = extraire_prix(texte)
    return {"prix": prix, "source": "page" if prix else None, "texte": texte}


def lire_controle_visuel(capture):
    """Le jeton écrit en bas de la capture (« Contrôle visuel : … »), ou None. Deux lectures votent."""
    bas = capture.convert("RGB").crop((0, capture.height - HAUTEUR_CONTROLE, capture.width, capture.height))
    return voter([extraire_jeton(ocr(pretraiter(bas, methode), config="--psm 7"))
                  for methode in ("agrandi_binarise", "agrandi")])
