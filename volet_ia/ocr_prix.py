"""Volet IA : lire avec Tesseract le prix affiché sur une capture d'annonce.
 
Petite fonction d'expérimentation du volet IA. La M5 pourra la reprendre (lire_prix) avec
le prétraitement qui aura obtenu le meilleur taux.
 
Le « prix affiché » est celui que voit l'acheteur :
  - s'il y a un bandeau promo, le prix du bandeau ;
  - sinon, le prix écrit « Prix : … FCFA ».
 
Prétraitements comparés. Les noms sont ceux de la M5 (m5_lecture/lecture_prix.py), pour que
le gagnant puisse lui être transmis tel quel ; « brut » sert de point de comparaison :
  brut             : la capture entière, sans recadrage ni rien ;
  aucun            : recadrage seul (bandeau s'il y en a un, sinon la colonne du prix) ;
  agrandi          : recadrage + image agrandie 3 fois (Tesseract lit mal les petits caractères) ;
  binarise         : recadrage + noir et blanc pur (le fond rayé du bandeau gêne l'OCR) ;
  agrandi_binarise : recadrage + agrandissement + noir et blanc.
La M5 recadre toujours avant d'appliquer sa méthode : « aucun » chez elle = notre recadrage seul.
"""
import json
import os
import re
import shutil
from pathlib import Path
 
import pytesseract
from PIL import Image, ImageOps
 
from bandeau import boite_bandeau
 
# Windows : si tesseract.exe n'est pas dans le PATH, on le cherche à l'emplacement par défaut
if not shutil.which("tesseract"):
    defaut = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    pytesseract.pytesseract.tesseract_cmd = os.environ.get("TESSERACT_CMD", defaut)
 
PRETRAITEMENTS = ["brut", "aucun", "agrandi", "binarise", "agrandi_binarise"]
METHODES_M5 = ("aucun", "agrandi", "binarise", "agrandi_binarise")      # ce que la M5 sait appliquer
# un montant : « 11 500 », « 11500 », « 11.500 »... suivi de FCFA (l'OCR lit parfois FCEA, FCFÀ...)
MONTANT = re.compile(r"(\d{1,3}(?:[ \u202f\u00a0.,]\d{3})+|\d{3,6})\s*F\s*C\s*[FE]\s*A", re.IGNORECASE)
 
 
def preparer(image, pretraitement):
    """Applique le prétraitement demandé. Renvoie (image prête pour l'OCR, a_un_bandeau)."""
    image = image.convert("RGB")
    boite = boite_bandeau(image)
    if pretraitement == "brut":
        return image, boite is not None
    if boite:
        image = image.crop(boite)
    else:                                                   # pas de bandeau : la colonne d'infos à droite
        image = image.crop((image.width * 58 // 100, 0, image.width, min(image.height, 220)))
    if pretraitement in ("agrandi", "agrandi_binarise"):
        image = image.resize((image.width * 3, image.height * 3), Image.Resampling.LANCZOS)
    if pretraitement in ("binarise", "agrandi_binarise"):
        gris = ImageOps.grayscale(image)
        # texte foncé (bleu nuit) sur fond clair (jaune ou blanc) : seuil fixe, tout le reste devient blanc
        image = gris.point(lambda v: 0 if v < 110 else 255, mode="1")
    return image, boite is not None
 
 
def montants(texte):
    """Tous les montants en FCFA trouvés dans le texte, en entiers."""
    return [int(re.sub(r"\D", "", m)) for m in MONTANT.findall(texte)]
 
 
RETENU = Path(__file__).with_name("pretraitement_retenu.json")
 
 
def ecrire_retenu(nom, taux, taille):
    """Écrit le gagnant dans pretraitement_retenu.json.
 
    La M5 (m5_lecture/lecture_prix.py) lit la clé « methodes » et remplace ses méthodes par
    défaut par celles-ci : on y met UNIQUEMENT le gagnant, puisque le sujet demande que la
    Vigie utilise celui qui obtient le meilleur taux. « brut » n'existe pas chez la M5
    (elle recadre toujours) : s'il gagnait, on lui transmettrait « aucun »."""
    methode = nom if nom in METHODES_M5 else "aucun"
    RETENU.write_text(json.dumps({"pretraitement": nom, "methodes": [methode], "taux": round(taux, 4),
                                  "echantillon": taille}, ensure_ascii=False, indent=2), encoding="utf-8")
    return RETENU
 
 
def pretraitement_retenu():
    """Le gagnant de evaluer_pretraitements.py, sinon « aucun » (recadrage seul) par défaut."""
    if RETENU.exists():
        nom = json.loads(RETENU.read_text(encoding="utf-8")).get("pretraitement")
        if nom in PRETRAITEMENTS:
            return nom
    return "aucun"
 
 
def lire_prix(chemin, pretraitement=None):
    """Renvoie (prix lu ou None, texte brut de l'OCR). Sans précision : le prétraitement retenu."""
    pretraitement = pretraitement or pretraitement_retenu()
    with Image.open(chemin) as im:
        prete, a_un_bandeau = preparer(im, pretraitement)
    texte = pytesseract.image_to_string(prete, lang="eng", config="--psm 6")
    trouves = montants(texte)
    if not trouves:
        return None, texte
    if pretraitement == "brut" and a_un_bandeau:
        # capture entière : le bandeau est en haut à gauche, lu en premier ; mais on préfère le montant
        # qui suit « PROMO » s'il est trouvé
        apres_promo = re.split(r"PROMO", texte, maxsplit=1, flags=re.IGNORECASE)
        promo = montants(apres_promo[1]) if len(apres_promo) == 2 else []
        return (promo or trouves)[0], texte
    if pretraitement == "brut":
        apres_prix = re.split(r"Prix", texte, maxsplit=1, flags=re.IGNORECASE)
        prix = montants(apres_prix[1]) if len(apres_prix) == 2 else []
        return (prix or trouves)[0], texte
    return trouves[0], texte
    