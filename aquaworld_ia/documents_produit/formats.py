"""Bibliothèque des fiches techniques. Une ligne Format Fiche par version immuable."""

import json

from . import mise_en_page as M, plan as PL, structure as S

DOCTYPE = "Format Fiche"
CHAMPS = {"nom", "description", "actif", "modele", "mise_en_page", "plan", "categories", "regles", "entete"}


def nom_format(texte):
	nom = S.texte(texte, 100)
	if not nom or any(c in nom for c in "/\\<>\r\n"):
		raise ValueError("Indiquez un nom de format sur une ligne, sans barre ni chevrons.")
	return nom


def normaliser(valeurs):
	"""Le modèle est réglable seul. La disposition stockée en contient toujours la même valeur."""
	if not isinstance(valeurs, dict) or set(valeurs) - CHAMPS:
		raise ValueError("Champs d’un format autorisés uniquement " + ", ".join(sorted(CHAMPS)))
	mise = M.de_base(valeurs.get("mise_en_page"))
	modele = valeurs.get("modele", mise.get("modele", ""))
	if not isinstance(modele, str) or modele not in M.MODELES:
		raise ValueError("Modèle de page inconnu.")
	mise = M.normaliser({**mise, "modele": modele})
	actif = valeurs.get("actif", 1)
	if type(actif) is not int or actif not in (0, 1):
		raise ValueError("Actif doit valoir 0 ou 1.")
	plan = valeurs.get("plan", [])
	if not isinstance(plan, list) or len(PL.normaliser(plan)) != len(plan):
		raise ValueError("Fournissez un plan de rubriques distinctes avec un titre chacune.")
	categories = valeurs.get("categories", [])
	if not isinstance(categories, (list, str)) or not all(isinstance(c, str) for c in categories):
		raise ValueError("Indiquez les catégories sous forme de liste de textes.")
	return {
		"nom": nom_format(valeurs.get("nom", "")), "description": S.texte(valeurs.get("description", ""), 1000),
		"actif": actif, "modele": modele, "mise_en_page": mise, "plan": PL.normaliser(plan),
		"categories": S.categories(categories), "regles": S.texte(valeurs.get("regles", ""), 4000),
		"entete": S.texte(valeurs.get("entete", ""), 140),
	}


def champs_doc(valeurs):
	return {**valeurs, "mise_en_page": json.dumps(valeurs["mise_en_page"], ensure_ascii=False),
		"plan": json.dumps(valeurs["plan"], ensure_ascii=False), "categories": "\n".join(valeurs["categories"])}


def valeurs_doc(doc):
	return normaliser({
		"nom": doc.nom, "description": doc.description or "", "actif": doc.actif,
		"modele": doc.modele or "", "mise_en_page": json.loads(doc.mise_en_page or "{}"),
		"plan": json.loads(doc.plan or "[]"), "categories": doc.categories or "",
		"regles": doc.regles or "", "entete": doc.entete or "",
	})


def reference(identifiant):
	"""Le lien est aussi le nom canonique de la révision. Aucune lecture de la bibliothèque pour une empreinte."""
	nom, _, version = identifiant.rpartition(" · v")
	if not nom or not version.isdigit():
		raise ValueError("Identifiant de format invalide.")
	return {"id": identifiant, "nom": nom, "version": int(version)}


def lire(identifiant):
	import frappe

	if not isinstance(identifiant, str) or not identifiant:
		raise ValueError("Indiquez l’identifiant exact du format.")
	doc = frappe.get_doc(DOCTYPE, identifiant)
	doc.check_permission("read")
	return {**valeurs_doc(doc), **reference(doc.name)}


def dernier(nom):
	import frappe

	lignes = frappe.get_list(DOCTYPE, filters={"nom": nom_format(nom)}, pluck="name",
		order_by="version_format desc", limit_page_length=1)
	return lire(lignes[0]) if lignes else None


def version_suivante(valeurs, precedente=None, appliquer=False):
	"""La clé primaire (nom, version) empêche deux éditions concurrentes de remplacer la même version."""
	import frappe
	from . import entetes

	frappe.has_permission(DOCTYPE, "create", throw=True)
	valeurs = normaliser(valeurs)
	actuelle = dernier(valeurs["nom"])
	if (actuelle and actuelle["id"]) != precedente:
		raise ValueError("Ce nom existe déjà ou le format a changé. Relisez la dernière version.")
	if actuelle and valeurs == {k: actuelle[k] for k in CHAMPS}:
		return {"applique": False, "inchange": True, "format": actuelle}
	entetes.instantane(valeurs["entete"])
	version = actuelle["version"] + 1 if actuelle else 1
	identifiant = f"{valeurs['nom']} · v{version}"
	if appliquer:
		doc = frappe.get_doc({"doctype": DOCTYPE, **champs_doc(valeurs), "version_format": version})
		doc.flags.nouveau_format = True
		doc.insert()
		identifiant = doc.name
	return {"applique": appliquer, "format": {**valeurs, **reference(identifiant)}}
