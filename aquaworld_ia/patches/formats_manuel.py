"""Ajouter le format de manuel sans rattacher les anciens dossiers ni modifier le défaut des fiches."""

from aquaworld_ia.documents_produit import formats, mise_en_page as M, service, structure as S


def execute():
	nom = S.TYPES[1]
	if formats.dernier(nom):
		return
	base = service.presentation_base()["mises_en_page"].get("manuel")
	formats.version_suivante({
		"nom": nom, "type_document": nom, "description": "Un manuel pour toute la gamme.",
		"mise_en_page": M.de_base(base),
		"plan": ["Présentation", "Sécurité", "Installation", "Mise en service", "Utilisation", "Entretien", "Dépannage"],
		"regles": "Documentez chaque étape. Précisez l’article pour une étape propre à un modèle. "
			"Citez la page du fournisseur, l’article ou la consigne écrite de l’entreprise.",
	}, appliquer=True)
