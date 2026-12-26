"""Ajouter les deux formats de départ après synchronisation, sans toucher aux dossiers ni au choix par défaut."""

from aquaworld_ia.documents_produit import formats, mise_en_page as M, service, une_page


def execute():
	base = service.presentation_base()
	categories = service.categories_caracteristiques()
	mise = M.de_base(base["mises_en_page"].get("fiche"))
	for modele, description, regles in (
		("", "Fiche détaillée de base pour le produit et sa gamme.",
			"Présentation courte, applications documentées, caractéristiques et options utiles."),
		(une_page.CLE, "Présentation synthétique sur une page A4.", une_page.CONSIGNE.strip()),
	):
		nom = M.MODELES[modele]
		if not formats.dernier(nom):
			formats.version_suivante({"nom": nom, "description": description, "modele": modele,
				"mise_en_page": mise, "entete": base["entete"], "categories": categories, "regles": regles},
				appliquer=True)
