"""Ce que l'assistant LIT dans la base, avec les droits de l'utilisateur connecté.

Aucune écriture ici. Chaque lecture passe par les contrôles de l'app (`service.dossier`, `check_permission`,
`frappe.get_list`) : l'assistant ne voit jamais plus que la personne qui lui parle. Les résultats sont courts
(le modèle économique lit mal les longs tableaux, et chaque caractère se paie à chaque question).
"""

from __future__ import annotations

import json

import frappe
from frappe.utils import cint, flt, strip_html

LIMITE_LISTE = 12


def _court(valeur, taille=140) -> str:
	return " ".join(str(valeur or "").split())[:taille]


def _comme(recherche) -> str:
	return "%" + _court(recherche, 80).replace("%", "").replace("_", r"\_") + "%"


# ------------------------------------------------------------------ articles
def chercher_articles(recherche: str) -> dict:
	recherche = _court(recherche, 80)
	if len(recherche) < 2:
		return {"erreur": "Donnez au moins deux caractères de la référence ou du nom."}
	lignes = frappe.get_list(
		"Item", filters={"disabled": 0},
		or_filters=[["Item", "name", "like", _comme(recherche)], ["Item", "item_name", "like", _comme(recherche)]],
		fields=["name", "item_name", "item_group", "brand", "has_variants", "variant_of"],
		order_by="has_variants desc, modified desc", limit_page_length=LIMITE_LISTE + 1)
	return {
		"articles": [{"reference": l.name, "nom": _court(l.item_name, 90), "famille": l.item_group, "marque": l.brand,
		              "role": "modèle avec variantes" if l.has_variants else ("variante de " + l.variant_of if l.variant_of else "article simple")}
		             for l in lignes[:LIMITE_LISTE]],
		"autres_resultats": len(lignes) > LIMITE_LISTE,
	}


def voir_article(article: str) -> dict:
	from aquaworld_ia.documents_produit import contexte as C

	a = C.article_lisible(_court(article))
	parent = a.variant_of or a.name
	return {
		"reference": a.name, "nom": a.item_name, "famille": a.item_group, "marque": a.brand,
		"desactive": bool(a.disabled),
		"role": "modèle avec variantes" if a.has_variants else ("variante de " + a.variant_of if a.variant_of else "article simple"),
		"nombre_de_variantes": frappe.db.count("Item", {"variant_of": a.name, "disabled": 0}) if a.has_variants else 0,
		"attributs": [_court("%s : %s" % (r.attribute, r.attribute_value) if r.attribute_value else r.attribute, 80)
		              for r in (a.attributes or [])][:12],
		"description": _court(strip_html(a.description or ""), 400),
		"a_une_image": bool(a.image),
		"sur_le_site_web": bool(C.lien_woocommerce(parent).get("url")),
		"dossier_produit": [{"dossier": d.name, "produit": d.titre} for d in frappe.get_list(
			"Dossier Produit", filters={"article": parent}, fields=["name", "titre"], limit_page_length=3)],
		"designs_emballage": [{"design": d.name, "nom": d.nom_produit, "statut": d.statut} for d in frappe.get_list(
			"Design Emballage", filters={"article": ["in", [a.name, parent]]}, fields=["name", "nom_produit", "statut"],
			order_by="modified desc", limit_page_length=5)],
	}


# ------------------------------------------------------------------ documents produit
def lister_dossiers(recherche: str | None = None) -> dict:
	filtres = None
	if _court(recherche):
		r = _comme(recherche)
		filtres = [["Dossier Produit", "name", "like", r], ["Dossier Produit", "titre", "like", r],
		           ["Dossier Produit", "article", "like", r]]
	lignes = frappe.get_list("Dossier Produit", or_filters=filtres, fields=["name", "article", "titre", "etat_traitement", "modified"],
	                         order_by="modified desc", limit_page_length=LIMITE_LISTE + 1)
	return {
		"dossiers": [{"dossier": l.name, "article": l.article, "produit": _court(l.titre, 90),
		              "versions": frappe.db.count("Document Produit", {"dossier": l.name}),
		              "traitement": l.etat_traitement or "aucun", "modifie_le": str(l.modified)[:10]}
		             for l in lignes[:LIMITE_LISTE]],
		"autres_resultats": len(lignes) > LIMITE_LISTE,
	}


def _points(contenu_json) -> list:
	try:
		return [p for p in (json.loads(contenu_json or "{}").get("points_a_verifier") or []) if p]
	except (TypeError, ValueError):
		return []


def voir_dossier(dossier: str) -> dict:
	"""Le bilan d'un dossier : ce qui est préparé, les dernières versions, les fiches par variante, le coût."""
	from aquaworld_ia.documents_produit import contexte as C
	from aquaworld_ia.documents_produit import service

	d = service.dossier(_court(dossier))
	versions = frappe.get_all(
		C.DOCUMENT, filters={"dossier": d.name},
		fields=["name", "type_document", "langue", "libelle_langue", "numero", "statut", "pdf", "variante", "contenu_json"],
		order_by="numero desc, creation desc", limit_page_length=5000)
	dernieres = {}
	for v in versions:
		if not v.variante:
			dernieres.setdefault((v.type_document, v.langue), v)
	bilan = {
		"dossier": d.name, "article": d.article, "produit": d.titre,
		"marque_du_document": d.marque_document or "celle de l’article",
		"preparation": {
			"variantes_cochees": len(d.variantes or []), "documents_sources": len(d.sources or []),
			"photos": len(d.images or []), "consignes_de_redaction": bool((d.consignes or "").strip()),
			"en_tete_des_pdf": d.entete or None,
			"connaissances_generales_autorisees": bool(cint(d.connaissances_generales)),
		},
		"traitement_en_cours": ({"etat": d.etat_traitement, "progression_pourcent": cint(d.progression),
		                         "message": _court(d.message_traitement, 160)}
		                        if d.etat_traitement in ("En attente", "En cours") else None),
		"dernier_traitement": None if d.etat_traitement in ("En attente", "En cours", None, "") else
		{"etat": d.etat_traitement, "message": _court(d.message_traitement, 200)},
		"dernieres_versions": [
			{"document": v.name, "type": v.type_document, "langue": v.libelle_langue or v.langue, "version": v.numero,
			 "statut": v.statut, "pdf_fait": bool(v.pdf), "points_a_verifier": len(_points(v.contenu_json))}
			for v in dernieres.values()],
		"nombre_de_versions": sum(1 for v in versions if not v.variante),
		"cout_ia_du_dossier_usd": round(flt(frappe.db.sql(
			"select coalesce(sum(cout_estime), 0) from `tabJournal IA` where dossier_produit = %s", d.name)[0][0]), 2),
	}
	if not bilan["dernieres_versions"]:
		bilan["conseil"] = "Aucune version : préparer le dossier (étape 1), puis rédiger (étape 3)."
	try:
		from aquaworld_ia.documents_produit import variantes as V

		lignes = V.etat(d)["lignes"]
		fiches = [l["fiche"] for l in lignes if l["fiche"]]
		if lignes:
			bilan["fiches_par_variante"] = {
				"variantes": len(lignes), "sans_fiche": len(lignes) - len(fiches),
				"a_actualiser": sum(1 for f in fiches if f["a_actualiser"]),
				"validees": sum(1 for f in fiches if f["statut"] == "Validé"),
				"avec_points_a_verifier": sum(1 for f in fiches if f["points"]),
			}
	except Exception:
		pass  # le suivi des fiches par variante est un complément : son échec ne cache pas le reste du bilan
	return bilan


def voir_version(document: str) -> dict:
	from aquaworld_ia.documents_produit import service

	v = service.document(_court(document))
	try:
		contenu = json.loads(v.contenu_json or "{}")
	except (TypeError, ValueError):
		contenu = {}
	points = _points(v.contenu_json)
	return {
		"document": v.name, "dossier": v.dossier, "type": v.type_document, "langue": v.libelle_langue or v.langue,
		"version": v.numero, "statut": v.statut, "pdf_fait": bool(v.pdf), "variante": v.variante or None,
		"titre": _court(contenu.get("titre"), 160), "presentation": _court(contenu.get("resume"), 300),
		"rubriques": [_court(s.get("titre"), 80) for s in (contenu.get("sections") or []) if isinstance(s, dict)][:25],
		"lignes_de_caracteristiques": len(contenu.get("caracteristiques") or []),
		"points_a_verifier": [_court(p, 220) for p in points[:10]],
		"nombre_de_points_a_verifier": len(points),
	}


# ------------------------------------------------------------------ studio emballage
def lister_designs(recherche: str | None = None) -> dict:
	filtres = None
	if _court(recherche):
		r = _comme(recherche)
		filtres = [["Design Emballage", "name", "like", r], ["Design Emballage", "nom_produit", "like", r],
		           ["Design Emballage", "article", "like", r]]
	lignes = frappe.get_list("Design Emballage", or_filters=filtres,
	                         fields=["name", "nom_produit", "article", "statut", "type_boite", "modified"],
	                         order_by="modified desc", limit_page_length=LIMITE_LISTE + 1)
	return {
		"designs": [{"design": l.name, "nom": _court(l.nom_produit, 90), "article": l.article, "forme": l.type_boite,
		             "statut": l.statut, "modifie_le": str(l.modified)[:10]} for l in lignes[:LIMITE_LISTE]],
		"autres_resultats": len(lignes) > LIMITE_LISTE,
	}


def voir_design(design: str) -> dict:
	"""Le bilan d'un design : ce qui est renseigné, ce qui bloque le PDF, où en sont le PDF et la 3D."""
	from aquaworld_ia.emballage import contenus, exports
	from aquaworld_ia.emballage.variantes import GENRE, url_logo, url_photo
	from aquaworld_ia.ia import etat, journal

	doc = frappe.get_doc("Design Emballage", _court(design))
	doc.check_permission("read")
	etats = exports.etat(doc)
	en_cours = etat.lire_etat(GENRE, doc.name)
	imprimes = contenus.imprimes(doc)
	premiere = imprimes[next(iter(imprimes))] if imprimes else {}
	variantes = doc.variantes or []
	return {
		"design": doc.name, "article": doc.article, "nom_du_produit": doc.nom_produit, "marque": doc.marque,
		"statut": doc.statut, "forme": doc.type_boite,
		"dimensions_mm": {"largeur_face_avant": flt(doc.longueur_mm), "hauteur": flt(doc.hauteur_mm),
		                  "profondeur": flt(doc.profondeur_mm)},
		"contenus_renseignes_tous_facultatifs": {
			"logo": bool(url_logo(doc)), "photo_du_produit": bool(url_photo(doc)),
			"langues": [l.langue for l in (doc.langues or [])],
			"textes_imprimes": {"accroche": bool(premiere.get("accroche")),
			                    "caracteristiques": len(premiere.get("caracteristiques") or []),
			                    "avertissements": len(premiere.get("avertissements") or []),
			                    "contact": bool(premiere.get("contact"))},
			"pictogrammes": len(doc.pictogrammes or []),
			"code_barres": doc.type_code_barres if (doc.code_barres or doc.url_qr) else "non renseigné",
		},
		"mise_en_page": {
			"fond": "image" if doc.image_fond else (doc.couleur_fond or "blanc"),
			"face_arriere_identique": bool(cint(doc.faces_identiques)), "cotes_identiques": bool(cint(doc.cotes_identiques)),
			"zones_placees_a_la_main": bool(doc.mise_en_page),
			"variantes_ia": {"pretes": sum(1 for v in variantes if v.statut == "Prête"), "total": len(variantes)},
		},
		"ce_qui_bloque_le_pdf": exports.verifier(doc) or "rien",
		"pdf_imprimeur": {"absent": "à créer", "a_jour": "à jour", "a_regenerer": "à régénérer (le design a changé)"}[etats["pdf"]],
		"simulation_3d_a_jour": etats["simulation_a_jour"],
		"traitement_en_cours": _court(en_cours.get("etape") or "en cours", 120) if etat.bloque(en_cours) else None,
		"cout_ia_du_design_usd": round(flt(journal.cout_document("Design Emballage", doc.name)), 2),
	}


# ------------------------------------------------------------------ coûts et listes de référence
def couts_ia(fonctionnalites: tuple) -> dict:
	"""Dépense IA du mois et plafonds : de quoi expliquer un refus « plafond atteint »."""
	from aquaworld_ia.assistant import limites
	from aquaworld_ia.ia import journal
	from aquaworld_ia.ia.client import reglages

	r = limites.reglages_assistant()
	plafond = flt(reglages().get("plafond_mensuel_usd"))
	depense = flt(journal.cout_du_mois())
	return {
		"depense_ia_du_mois_usd": round(depense, 2),
		"plafond_mensuel_usd": round(plafond, 2) if plafond > 0 else "aucun",
		"plafond_atteint": bool(plafond > 0 and depense >= plafond),
		"assistant": {"depense_du_mois_usd": round(limites.depense_assistant(fonctionnalites), 3),
		              "plafond_mensuel_usd": r["plafond_usd"] or "aucun"},
		"ou_regler": "Aquaworld IA Réglages (responsable)",
	}


#: Les listes de référence que l'assistant peut consulter : libellé pour le modèle -> (type, champs, champs cherchés).
REFERENCES = {
	"marques": ("Brand", ["name", "description"], ["name"]),
	"familles_d_articles": ("Item Group", ["name", "parent_item_group"], ["name"]),
	"langues": ("Aquaworld IA Langue", ["code", "libelle", "actif", "rtl"], ["code", "libelle"]),
	"pictogrammes": ("Aquaworld IA Pictogramme", ["name", "libelle", "categorie"], ["name", "libelle"]),
	"en_tetes_des_pdf": ("Letter Head", ["name", "disabled", "is_default"], ["name"]),
	"manuels_multilingues": ("Manuel Article", ["name", "article", "titre", "statut"], ["name", "article", "titre"]),
}


def consulter(liste: str, recherche: str | None = None) -> dict:
	if liste not in REFERENCES:
		return {"erreur": "Liste inconnue. Listes possibles : " + ", ".join(REFERENCES)}
	doctype, champs, cherches = REFERENCES[liste]
	meta = frappe.get_meta(doctype)
	champs = [c for c in champs if c == "name" or meta.has_field(c)]
	filtres = [[doctype, c, "like", _comme(recherche)] for c in cherches if c == "name" or meta.has_field(c)] \
		if _court(recherche) else None
	lignes = frappe.get_list(doctype, or_filters=filtres, fields=champs, order_by="modified desc", limit_page_length=25)
	return {"liste": liste, "lignes": [{k: _court(v, 100) for k, v in l.items() if v not in (None, "")} for l in lignes],
	        "limite": "25 lignes au plus : préciser la recherche si besoin"}
