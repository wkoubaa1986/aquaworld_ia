"""Lecture pour le rédacteur externe. Ni session de travail, ni génération, ni enregistrement."""

import frappe

from . import contexte as C
from . import gamme, medias, mise_en_page as M, plan as PL, service, structure as S, traitement, variantes as V

TAILLE_PAGE = 50


def ouvrir(code):
	if not isinstance(code, str) or not code.strip():
		raise ValueError("Indiquez une référence d’article.")
	a = C.article_lisible(code)
	parent = C.article_lisible(a.variant_of) if a.variant_of else a
	nom = frappe.db.get_value(C.DOSSIER, {"article": parent.name}, "name")
	if nom:
		return service.dossier(nom), a
	frappe.has_permission(C.DOSSIER, "read", throw=True)
	return service.dossier_initial(parent, a), a


def contexte_fiche(d):
	ctx = C.contexte(d, tolerer_logo_absent=True)
	return M.appliquer(PL.appliquer(ctx, d, V.GENRE), d, V.GENRE)


def _courantes(d, ctx, codes):
	if not d.name:
		return []
	lignes = frappe.get_list(C.DOCUMENT, filters={"dossier": d.name, "type_document": V.GENRE},
		fields=["name", "titre", "numero", "statut", "langue", "variante", "version_mere", "type_document",
			"source_fr", "empreinte_context", "empreinte_variante"],
		order_by="numero desc, creation desc", limit_page_length=0)
	courantes = {}
	for v in lignes:
		if not v.variante or v.variante in codes:
			courantes.setdefault((v.variante or "", v.langue), v)
	versions = list(courantes.values())
	service.actualisations(d, versions, {V.GENRE: ctx})
	return versions


def _article(a, selection):
	info = C.info_article(a)
	info.pop("image")  # La liste des photos consultables passe par le contrôle de File.
	return dict(info, groupe=a.item_group, unite=a.stock_uom, desactive=bool(a.disabled),
		selectionne=a.name in selection, source="Article " + a.name)


def dossier_redaction(code, debut=0):
	if type(debut) is not int or debut < 0:
		raise ValueError("Début invalide.")
	d, a = ouvrir(code)
	ctx = contexte_fiche(d)
	selection = {v["name"] for v in ctx["variantes"]}
	# Inclure les variantes hors sélection. Un dossier ne peut en cocher que 250.
	codes = frappe.get_list("Item", filters={"variant_of": d.article}, pluck="name",
		order_by="name", limit_page_length=0)
	page = codes[debut:debut + TAILLE_PAGE]
	articles = [_article(C.article_lisible(nom), selection) for nom in page]
	parent = _article(C.article_lisible(d.article), {d.article})
	inventaire = medias.inventaire(ctx, [parent, *articles])
	presentation = M.pour_document(d, V.GENRE)
	return {
		"code": a.name, "dossier": d.name or None, "modifie_le": str(d.modified) if d.name else None,
		"article": parent, **inventaire,
		"variantes": articles, "total_variantes": len(codes), "selection": sorted(selection),
		"debut_suivant": debut + len(page) if debut + len(page) < len(codes) else None,
		"gamme": gamme.axes(ctx["variantes"]), "consignes": ctx["consignes"],
		"consignes_variantes": d.get("consignes_variantes") or "", "variante_modele": d.get("variante_modele"),
		"connaissances_generales": bool(ctx.get("connaissances_generales")),
		"plan": ctx.get("plan", []), "categories_caracteristiques": service.categories_caracteristiques(d),
		"marque": ctx.get("marque_document") or ctx["article"]["brand"], "entete": d.get("entete") or "",
		"modele": presentation.get("modele", ""), "mise_en_page": presentation,
		"versions": _courantes(d, ctx, set(page)),
		"regles": {"fiche": traitement.regles_redaction(d, V.GENRE, ctx),
			"variante": V.systeme(bool(d.get("variante_modele")))},
		"schema": S.schema_fiche(),
	}
