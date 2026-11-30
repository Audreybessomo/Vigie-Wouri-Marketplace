# Notes d'exploration du site Wouri (groupe G10)

## robots.txt (http://127.0.0.1:8000/robots.txt)
- Chemins interdits : Aucun 404 not found
- Crawl-delay :Aucun
- Autres lignes :Aucune la page renvoie 404 Not found

## Pagination du catalogue
- Adresse de la page 1 :[http://127.0.0.1:8000/annonces/]
- Adresse de la page 2 :[http://127.0.0.1:8000/annonces/?page=2]
- Nombre de pages : 13

## Fiche d'une annonce
- Adresse type :http://127.0.0.1:8000/annonce/la-nuit-d-ebolowa-a0010
- Bloc JSON-LD présent : oui <script type="application/ld+json">{"@context": "https://schema.org", "@type": "Product", "name": "La nuit d'Ebolowa", "sku": "A0010", "isbn": "9782640889597", "image": "/images/a/p575f7856b4-1200.jpg", "offers": {"@type": "Offer", "price": 23000, "priceCurrency": "XAF", "itemCondition": "usé", "seller": {"@type": "Organization", "name": "La Case aux Livres"}}}</script>
- Où se trouve le jeton de contrôle :<meta name="wouri-controle" content="2f2d0f65b6493dbb" data-groupe="G10">

## Images
- Attribut srcset : 
- Photos chargées par JavaScript :  non pas directement

## Bandeaux promotionnels
- Exemple d'annonce avec prix dans l'image :Les saisons des tisserands

## Espace partenaire
- Adresse de connexion :href="/espace/deconnexion">Déconnexion
- Appel d'API vu dans F12 (onglet Réseau) :