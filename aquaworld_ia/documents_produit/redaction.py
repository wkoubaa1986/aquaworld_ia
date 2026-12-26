"""Lecture pour le rédacteur externe. Ni session de travail, ni génération, ni enregistrement."""

import json

import frappe

from . import contexte as C
from . import formats, gamme, medias, mise_en_page as M, plan as PL, service, structure as S, traitement, variantes as V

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


def contexte_document(d, genre):
	if S.verifier_type(genre) == V.GENRE:
		return contexte_fiche(d)
	ctx = C.contexte(d, tolerer_logo_absent=True)
	return M.appliquer(PL.appliquer(ctx, d, genre), d, genre)


def derniere(d, genre, langue="fr", variante=None):
	if not d.name:
		return None
	if genre == V.GENRE and langue == "fr" and not variante:
		return V.mere_courante(d.name)
	rows = frappe.get_all(C.DOCUMENT, filters={"dossier": d.name, "type_document": genre, "langue": langue,
		"variante": variante or ["is", "not set"]}, fields=["name", "numero", "statut"],
		order_by="numero desc, creation desc", limit=1)
	return rows[0] if rows else None


def _courantes(d, ctx, codes, genre):
	if not d.name:
		return []
	lignes = frappe.get_list(C.DOCUMENT, filters={"dossier": d.name, "type_document": genre},
		fields=["name", "titre", "numero", "statut", "langue", "variante", "version_mere", "type_document",
			"source_fr", "empreinte_context", "empreinte_variante"],
		order_by="numero desc, creation desc", limit_page_length=0)
	courantes = {}
	for v in lignes:
		if not v.variante or v.variante in codes:
			courantes.setdefault((v.variante or "", v.langue), v)
	versions = list(courantes.values())
	service.actualisations(d, versions, {genre: ctx})
	return versions


def _article(a, selection):
	info = C.info_article(a)
	info.pop("image")  # La liste des photos consultables passe par le contrôle de File.
	return dict(info, groupe=a.item_group, unite=a.stock_uom, desactive=bool(a.disabled),
		selectionne=a.name in selection, source="Article " + a.name)


def dossier_redaction(code, debut=0, limite=None, commun=1, type_document=V.GENRE):
	genre = S.verifier_type(type_document)
	manuel = genre == S.TYPES[1]
	limite = TAILLE_PAGE if limite is None else limite
	if type(limite) is not int or not 1 <= limite <= TAILLE_PAGE or type(commun) is not int or commun not in (0, 1):
		raise ValueError("Choisissez une limite de 1 à 50 et commun à 0 ou 1.")
	if type(debut) is not int or debut < 0:
		raise ValueError("Début invalide.")
	d, a = ouvrir(code)
	selection = {v.article for v in d.variantes}
	# Inclure les variantes hors sélection. Un dossier ne peut en cocher que 250.
	codes = frappe.get_list("Item", filters={"variant_of": d.article}, pluck="name",
		order_by="name", limit_page_length=0)
	page = codes[debut:debut + limite]
	articles = [_article(C.article_lisible(nom), selection) for nom in page]
	paquet = dict(type_document=genre, code=a.name, dossier=d.name or None, modifie_le=str(d.modified) if d.name else None,
		variantes=articles, total_variantes=len(codes),
		debut_suivant=debut + len(page) if debut + len(page) < len(codes) else None)
	if not commun:
		medias.inventaire({"images": [], "sources": []}, articles)
		paquet["versions"] = frappe.get_list(C.DOCUMENT, filters={"dossier": d.name, "langue": "fr",
			"variante": ["in", page], "type_document": V.GENRE}, fields=["name", "numero", "variante", "statut"],
			order_by="numero desc, creation desc", limit_page_length=0) if d.name and page and not manuel else []
		dernieres = {}
		for v in paquet["versions"]:
			dernieres.setdefault(v.variante, v)
		paquet["versions"] = list(dernieres.values())
		return paquet
	ctx = contexte_document(d, genre)
	parent = _article(C.article_lisible(d.article), {d.article})
	inventaire = medias.inventaire(ctx, [parent, *articles])
	presentation = M.pour_document(d, genre)
	resultat = {
		**paquet, "article": parent, **inventaire, "selection": sorted(selection),
		"gamme": gamme.axes(ctx["variantes"]), "consignes": ctx["consignes"],
		"consignes_variantes": d.get("consignes_variantes") or "", "variante_modele": d.get("variante_modele"),
		"connaissances_generales": bool(ctx.get("connaissances_generales")),
		"format_applique": formats.diagnostic(d, genre),
		"plan": ctx.get("plan", []), "categories_caracteristiques": service.categories_caracteristiques(d),
		"marque": ctx.get("marque_document") or ctx["article"]["brand"], "entete": d.get("entete") or "",
		"modele": presentation.get("modele", ""), "mise_en_page": presentation,
		"versions": _courantes(d, ctx, set(page), genre),
		"regles": {M.TYPES[genre]: traitement.regles_redaction(d, genre, ctx),
			"preuves_agent": "Pour enregistrer_fiches, citez la source d’origine même sur une ligne adaptée. "
				"Références exactes uniquement, séparées par un point-virgule : Article REF, S1 p.3, Consignes, "
				"Consignes variantes, Calcul ERPNext (comptes de gamme et bornes des axes). Une fiche modèle ou une photo ne prouve aucun chiffre. "
				"Une consigne ne prouve aucune certification. Ne créez pas de consigne pour lever un constat."},
		"schema": S.schema_fiche(),
	}
	if manuel:
		from . import manuel_agent

		resultat.pop("variante_modele")
		resultat.pop("consignes_variantes")
		resultat["regles"]["preuves_agent"] = manuel_agent.REGLES
	else:
		resultat["mise_en_page_variantes"] = M.configuration(d.get("mises_en_page")).get("variante")
		resultat["regles"]["variante"] = V.systeme(bool(d.get("variante_modele")))
	return resultat


def _format(ctx, langue, rtl):
	from . import une_page

	return une_page.CLE if une_page.compose(ctx.get("mise_en_page"), langue, rtl) else "detaillee"


def exemple(document, type_document=S.TYPES[0]):
	"""Relire la version choisie indépendamment des changements ultérieurs du dossier."""
	if not isinstance(document, str) or not document.strip():
		raise ValueError("Identifiant de version invalide.")
	v = service.document(document)
	if v.type_document != S.verifier_type(type_document) or v.statut != "Validé":
		raise ValueError("Choisissez une version validée du type demandé.")
	ctx, contenu = json.loads(v.contexte_json), json.loads(v.contenu_json)
	code = v.variante or service.dossier(v.dossier).article
	C.article_lisible(code)
	mise = M.normaliser(ctx.get("mise_en_page"))
	return {
		"document": v.name, "dossier": v.dossier, "code": code, "numero": v.numero, "langue": v.langue,
		"statut": v.statut, "contenu": contenu, "format_fiche": _format(ctx, v.langue, v.rtl),
		"type_document": type_document, "format_applique": ctx.get("format_" + M.TYPES[type_document]),
		"presentation": {"mise_en_page": mise, "base_reutilisable": M.de_base(mise),
			"entete": (ctx.get("entete") or {}).get("nom", ""), "logo_marque_avec_entete": bool(ctx.get("logo_marque_avec_entete"))},
		"plan": PL.depuis_contenu(contenu), "plan_prevu": ctx.get("plan", []),
		"categories": list(dict.fromkeys(c["categorie"] for c in contenu.get("caracteristiques", []) if c.get("categorie"))),
	}


def _candidates(dossier, texte, genre):
	"""Lire les instantanés par lots. Ne jamais renvoyer en liste les preuves et les contenus."""
	filtres = {"type_document": genre, "statut": "Validé"}
	if dossier:
		filtres["dossier"] = dossier
	champs = ["name", "dossier", "titre", "numero", "langue", "rtl", "variante", "contexte_json"]
	if texte:
		champs.append("contenu_json")
	debut = 0
	while True:
		lot = frappe.get_list(C.DOCUMENT, filters=filtres, fields=champs, order_by="creation desc, name desc",
			limit_start=debut, limit_page_length=TAILLE_PAGE)
		yield from lot
		if len(lot) < TAILLE_PAGE:
			return
		debut += len(lot)


def _contient_texte(valeur, texte):
	if isinstance(valeur, dict):
		return any(_contient_texte(v, texte) for v in valeur.values())
	if isinstance(valeur, list):
		return any(_contient_texte(v, texte) for v in valeur)
	return isinstance(valeur, str) and texte in valeur.casefold()


def fiches_validees(code=None, dossier=None, texte=None, groupe=None, format_fiche=None, debut=0, limite=20,
		type_document=V.GENRE):
	genre = S.verifier_type(type_document)
	if genre == S.TYPES[1] and format_fiche == "une_page":
		raise ValueError("Le manuel ne propose pas de modèle 1 page.")
	if any(v is not None and not isinstance(v, str) for v in (code, dossier, texte, groupe, format_fiche)):
		raise ValueError("Les filtres de recherche doivent être du texte.")
	if format_fiche not in (None, "detaillee", "une_page"):
		raise ValueError("Choisissez detaillee ou une_page.")
	if type(debut) is not int or debut < 0 or type(limite) is not int or not 1 <= limite <= 50:
		raise ValueError("Début positif ou nul et limite de 1 à 50 attendus.")
	if dossier:
		service.dossier(dossier)
	if code:
		C.article_lisible(code)
	texte = (texte or "").strip().casefold()
	resultats, position = [], 0
	articles, dossiers = {}, {}
	for v in _candidates(dossier, texte, genre):
		ctx = json.loads(v.contexte_json)
		modele = _format(ctx, v.langue, v.rtl)
		if format_fiche and modele != format_fiche:
			continue
		try:
			if v.dossier not in dossiers:
				dossiers[v.dossier] = service.dossier(v.dossier).article
			cible = v.variante or dossiers[v.dossier]
			if code and cible != code:
				continue
			if cible not in articles:
				a = C.article_lisible(cible)
				articles[cible] = (a.item_name, a.item_group)
		except (frappe.PermissionError, frappe.DoesNotExistError):
			continue
		nom, famille = articles[cible]
		if groupe and famille != groupe:
			continue
		if texte and not _contient_texte([v.name, v.titre, cible, nom, json.loads(v.contenu_json)], texte):
			continue
		if position >= debut:
			if len(resultats) == limite:
				return {"fiches": resultats, "debut_suivant": position}
			resultats.append(dict(type_document=genre, document=v.name, code=cible, nom=nom, groupe=famille, titre=v.titre, dossier=v.dossier,
				produit=dossiers[v.dossier], variante=v.variante or "", langue=v.langue, numero=v.numero, format_fiche=modele))
		position += 1
	return {"fiches": resultats, "debut_suivant": None}
