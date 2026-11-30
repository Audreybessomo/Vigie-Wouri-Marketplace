"""Repérer le bandeau promotionnel jaune sur une capture d'annonce.
 
Le bandeau (dans l'image ou dans le canvas) est un autocollant jaune vif (environ R=255, G=204, B=0)
rayé de jaune clair. On cherche les pixels de ce jaune précis, puis le rectangle qui les contient.
Couleur réglée en regardant les captures : un simple « jaune » trouvait aussi des fonds de photos
jaune pâle ou moutarde (51 annonces au lieu de 24) ; le jaune vif sans bleu (B < 45) les écarte.
Sert à deux choses :
  - savoir si une annonce a un bandeau (pour choisir l'échantillon de référence) ;
  - recadrer la capture sur le bandeau avant l'OCR (prétraitement n°1 du volet IA).
"""
from PIL import Image
 
MIN_PIXELS = 2000          # en dessous, ce n'est qu'une tache jaune, pas un bandeau
 
 
def est_jaune(r, g, b):
    return r >= 245 and 188 <= g <= 216 and b <= 45
 
 
def boite_bandeau(image, marge=6):
    """Renvoie (gauche, haut, droite, bas) du bandeau, ou None s'il n'y en a pas.
 
    Pour aller vite, on travaille sur une version réduite de moitié, puis on remet à l'échelle.
    """
    petit = image.convert("RGB").reduce(2)
    largeur, hauteur = petit.size
    px = petit.load()
    xs, ys = [], []
    for y in range(hauteur):
        for x in range(largeur):
            if est_jaune(*px[x, y]):
                xs.append(x)
                ys.append(y)
    if len(xs) * 4 < MIN_PIXELS:
        return None
    xs.sort()
    ys.sort()
    # 2 % / 98 % plutôt que min / max : quelques pixels jaunes isolés ailleurs ne faussent pas la boîte
    g, d = xs[len(xs) * 2 // 100], xs[len(xs) * 98 // 100]
    h, b = ys[len(ys) * 2 // 100], ys[len(ys) * 98 // 100]
    return (max(0, 2 * g - marge), max(0, 2 * h - marge),
            min(image.width, 2 * d + marge), min(image.height, 2 * b + marge))
 
 
def a_un_bandeau(chemin):
    with Image.open(chemin) as im:
        return boite_bandeau(im) is not None
 