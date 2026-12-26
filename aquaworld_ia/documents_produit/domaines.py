"""Empreintes pures des entrées et du contenu d'une version de Document Produit."""

import json

from . import structure as S

DOMAINES = ("technique", "sources", "photos", "mise_en_page", "selection")
PRESENTATION = ("photos", "mise_en_page")

# Le conteneur donne le domaine par défaut de ses valeurs. Les lignes mixtes sont
# ventilées champ par champ. La filiation et les caches composites n'ont pas de
# contenu propre : leur comparaison reste celle du plan de synchronisation.
CLASSEMENT = {
	"contexte": {
		"article": "technique", "variantes": "selection", "variante": "selection",
		"consignes": "technique", "connaissances_generales": "technique", "plan": "technique",
		"marque_document": "technique", "fiche_variante": "technique", "sources": "sources",
		"images": "photos", "entete": "mise_en_page", "logo": "mise_en_page",
		"logo_hash": "mise_en_page", "logo_marque_avec_entete": "mise_en_page",
		"format_fiche": "mise_en_page", "format_manuel": "mise_en_page", "mise_en_page": "mise_en_page",
	},
	"fiche_variante": {
		"commune": "technique", "variante_modele": "technique", "consignes_variantes": "technique",
		"caracteristiques_retirees": "technique", "photos": "photos", "observations": "photos",
		"legendes_ia": "photos",
	},
	"contenu": {
		"titre": "technique", "sous_titre": "technique", "resume": "technique", "gamme": "technique",
		"sections": "technique", "caracteristiques": "technique", "points_cles": "technique",
		"variantes": "technique", "libelles": "mise_en_page", "legendes": "photos",
		"points_a_verifier": "sources", "points_resolus": "sources", "points_traites": "sources",
	},
	"ligne": {
		"titre": "technique", "texte": "technique", "origine": "technique", "article": "technique",
		"nom": "technique", "valeur": "technique", "unite": "technique", "categorie": "technique",
		"tableau": "technique", "graphe": "technique", "source": "sources", "image": "photos",
		"image_legende": "photos", "image_position": "mise_en_page", "image_largeur": "mise_en_page",
		"saut_page": "mise_en_page", "tableau_position": "mise_en_page", "tableau_largeur": "mise_en_page",
	},
	"trace": {"justifications": "sources", "confirmations": "sources", "preuves": "sources"},
}


def article(info):
	# L'image de couverture de l'article n'est pas forcément retenue. Seules
	# les vues réellement choisies (images du contexte) entrent dans le PDF.
	return {k: v for k, v in info.items() if k != "image"}


def fichiers(lignes):
	return [{k: v for k, v in ligne.items() if k != "nom"} for ligne in lignes]


def empreintes(ctx, contenu=None):
	"""Sans lecture du site. Sans contenu, compare seulement les entrées actuelles du dossier."""
	groupes = {d: {} for d in DOMAINES}

	def ajouter(table, cle, valeur, prefixe=""):
		domaine = CLASSEMENT[table].get(cle)
		if not domaine:
			raise ValueError(f"Champ de fiche à classer : {table}.{cle}")
		groupes[domaine][prefixe + table + "." + cle] = valeur

	for cle, valeur in S.contexte_version(ctx).items():
		if cle == "variantes":
			# L'ordre des références relève de la sélection, pas de la technique.
			groupes["technique"]["articles"] = {a["name"]: article(a) for a in valeur}
			valeur = [a["name"] for a in valeur]
		elif cle == "article":
			valeur = article(valeur)
		elif cle in ("images", "sources"):
			valeur = fichiers(valeur)
		elif cle == "fiche_variante":
			for k, v in valeur.items():
				if k not in ("mere", "mere_validee", "empreinte_specifiques"):
					ajouter(cle, k, v)
			continue
		ajouter("contexte", cle, valeur)

	if contenu is not None:
		for cle, valeur in contenu.items():
			if cle in ("sections", "caracteristiques"):
				for i, ligne in enumerate(valeur):
					for k, v in ligne.items():
						ajouter("ligne", k, v, f"{cle}.{i}.")
			else:
				ajouter("contenu", cle, valeur)
		trace = ctx.get("redaction_agent") or {}
		for k in CLASSEMENT["trace"]:
			if valeur := (ctx.get(k) if k == "preuves" else trace.get(k)):
				ajouter("trace", k, valeur)
	return {d: S.empreinte(g) for d, g in groupes.items()}


def lire(v):
	"""Les anciennes versions ne nécessitent ni écriture ni migration de données."""
	if v.get("empreintes_domaines"):
		return json.loads(v.get("empreintes_domaines"))
	return empreintes(json.loads(v.contexte_json), json.loads(v.contenu_json))


def modifications(avant, actuel):
	a, b = empreintes(avant), empreintes(actuel)
	return [d for d in DOMAINES if a[d] != b[d]]


def a_jour(v, actuel):
	"""Garder le contrôle historique. N'accepter un écart hors contenu que sur un instantané intègre."""
	if v.empreinte_context == S.empreinte(S.contexte_version(actuel)):
		return True
	if not v.get("contexte_json"):
		return False
	avant = json.loads(v.contexte_json)
	return v.empreinte_context == S.empreinte(S.contexte_version(avant)) and not modifications(avant, actuel)
