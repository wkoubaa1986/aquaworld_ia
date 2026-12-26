"""Ce que l'assistant LIT dans la base, avec les droits de l'utilisateur connecté.

Aucune écriture ici. Chaque lecture passe par les contrôles de l'app (`service.dossier`, `check_permission`,
`frappe.get_list`) : l'assistant ne voit jamais plus que la personne qui lui parle. Les résultats sont courts
(le modèle économique lit mal les longs tableaux, et chaque caractère se paie à chaque question).
"""

from __future__ import annotations

import json
import re

import frappe
from frappe.utils import cint, flt, strip_html

from aquaworld_ia.assistant import methode as M

LIMITE_LISTE = 12
#: Lignes relues pour une recherche mot par mot (designs et dossiers se comptent en dizaines, pas en milliers).
LIMITE_RECHERCHE = 400


def _court(valeur, taille=140) -> str:
	return " ".join(str(valeur or "").split())[:taille]


def _abrege(texte, taille: int) -> str:
	texte = _court(texte, 400)
	return texte if len(texte) <= taille else texte[:taille - 1].rstrip(" ,(") + "…"


def _fichier(url) -> str | None:
	"""Le nom d'un fichier, sans son chemin : assez pour dire « le même logo » ou « un autre »."""
	return str(url).rsplit("/", 1)[-1] if url else None


def _comme(recherche) -> str:
	return "%" + _court(recherche, 80).replace("%", "").replace("_", r"\_") + "%"


# ------------------------------------------------------------------ articles
def _noms_d_articles(references) -> dict:
	"""{référence: nom de l'article}, pour chercher un design ou un dossier par le nom de son article."""
	references = sorted({r for r in references if r})
	if not references:
		return {}
	return dict(frappe.get_all("Item", filters={"name": ("in", references)}, fields=["name", "item_name"], as_list=True))


def chercher_articles(recherche: str) -> dict:
	from aquaworld_ia.assistant import recherche as R

	recherche = _court(recherche, 80)
	demandes = R.mots(recherche)
	if len(recherche) < 2 or not demandes:
		return {"erreur": "Donnez au moins deux caractères de la référence ou du nom."}
	champs = ["name", "item_name", "item_group", "brand", "has_variants", "variant_of"]

	def lire(mot):
		return frappe.get_list("Item", filters={"disabled": 0},
		                       or_filters=[["Item", "name", "like", _comme(mot)], ["Item", "item_name", "like", _comme(mot)]],
		                       fields=champs, order_by="has_variants desc, modified desc", limit_page_length=300)

	# La base filtre sur le mot le plus long (le plus discriminant) ; les autres mots sont vérifiés ensuite.
	lignes = lire(max(demandes, key=len))
	if not R.classer(lignes, recherche, ("name", "item_name"))[0]:
		vus = {l.name for l in lignes}
		for mot in demandes:
			lignes += [l for l in lire(mot) if l.name not in vus and not vus.add(l.name)]
	return R.reponse("articles", lignes, recherche, ("name", "item_name"), LIMITE_LISTE, lambda l: {
		"reference": l.name, "nom": _court(l.item_name, 90), "famille": l.item_group, "marque": l.brand,
		"role": "modèle avec variantes" if l.has_variants else ("variante de " + l.variant_of if l.variant_of else "article simple"),
		"libelle": "%s — %s" % (l.name, _abrege(l.item_name, 70))}, pertinence=True)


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
	from aquaworld_ia.assistant import recherche as R

	lignes = frappe.get_list("Dossier Produit", fields=["name", "article", "titre", "etat_traitement", "modified"],
	                         order_by="modified desc", limit_page_length=LIMITE_RECHERCHE)
	noms = _noms_d_articles(l.article for l in lignes)
	for l in lignes:
		l["nom_article"] = noms.get(l.article)
	return R.reponse("dossiers", lignes, _court(recherche), ("name", "titre", "article", "nom_article"), LIMITE_LISTE, lambda l: {
		"dossier": l.name, "article": l.article, "produit": _court(l.titre or l.nom_article, 90),
		"versions": frappe.db.count("Document Produit", {"dossier": l.name}),
		"traitement": l.etat_traitement or "aucun", "modifie_le": str(l.modified)[:10],
		"libelle": "%s — %s" % (l.name, _abrege(l.titre or l.nom_article or l.article, 70))})


def _points(contenu_json) -> list:
	try:
		return [p for p in (json.loads(contenu_json or "{}").get("points_a_verifier") or []) if p]
	except (TypeError, ValueError):
		return []


#: Au-delà, la liste des variantes n'est plus recopiée au modèle (un dossier de 45 variantes tient ; 80 non).
MAX_VARIANTES_LISTEES = 48


def _etat_fiche(ligne: dict) -> str:
	"""L'état d'une fiche de variante, dans les mots de la colonne « État » de l'écran."""
	fiche = ligne.get("fiche")
	if ligne.get("protegee"):
		return "variante modèle protégée"
	if M.hors_de_la_fiche(ligne):
		return "hors de la fiche du produit"
	if not fiche:
		return "à créer"
	if fiche.get("classe") == "rattachement":
		return "à rattacher à la mère validée"
	if fiche["a_actualiser"]:
		return fiche.get("actualisation") or "à actualiser"
	if fiche["statut"] == "Validé":
		return "validée"
	return "%d point%s à vérifier" % (fiche["points"], "s" if fiche["points"] > 1 else "") if fiche["points"] else "prête à valider"


def etat_pour_la_methode(d) -> dict:
	"""L'état d'un dossier tel que `methode.parcours` l'attend, relu dans la base : préparation, fiche du produit
	(la dernière fiche technique française, hors variantes), fiches par variante, photos lues."""
	from aquaworld_ia.documents_produit import contexte as C

	e = {"variantes": len(d.variantes or []), "gamme_possible": bool(frappe.db.get_value("Item", d.article, "has_variants")),
	     "sources": len(d.sources or []), "consignes": bool((d.consignes or "").strip()),
	     "en_cours": d.etat_traitement in ("En attente", "En cours"), "fiche": None, "lignes": [], "photos": {}}
	try:
		from aquaworld_ia.documents_produit import variantes as V

		mere = V.mere_courante(d.name)
		if mere:
			contenu, pdf = frappe.db.get_value(C.DOCUMENT, mere.name, ["contenu_json", "pdf"])
			e["fiche"] = {"document": mere.name, "version": mere.numero, "statut": mere.statut,
			              "points": len(_points(contenu)), "pdf": bool(pdf)}
		if d.variantes:
			suivi = V.etat(d)
			e["lignes"], e["photos"] = suivi["lignes"], suivi["photos"]
	except Exception:
		# Le suivi des fiches par variante est un complément : son échec ne cache pas le reste du bilan.
		frappe.clear_messages()
	return e


def voir_dossier(dossier: str) -> dict:
	"""Le bilan d'un dossier : ce qui est préparé, les dernières versions, les fiches par variante, le coût."""
	from aquaworld_ia.documents_produit import contexte as C
	from aquaworld_ia.documents_produit import formats, service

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
		"format_applique": formats.diagnostic(d),
		"formats_disponibles": [f["id"] for f in formats.catalogue()] if frappe.has_permission(formats.DOCTYPE, "read") else [],
		"marque_du_document": d.marque_document or "celle de l’article",
		"preparation": {
			"variantes_cochees": len(d.variantes or []), "documents_sources": len(d.sources or []),
			"photos": len(d.images or []), "consignes_de_redaction": bool((d.consignes or "").strip()),
			"variante_modele": d.get("variante_modele") or None,
			"consignes_variantes": bool((d.get("consignes_variantes") or "").strip()),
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
	# Demande du 30/11/2026 : la méthode, et l'étape où en est CE dossier, calculée ici — jamais devinée par le modèle.
	e = etat_pour_la_methode(d)
	bilan["parcours_conseille"] = M.parcours(e)
	lignes = e["lignes"]
	if lignes:
		b = M.bilan_des_fiches(lignes)
		bilan["fiches_par_variante"] = {
			"variantes": b["variantes"], "sans_fiche": b["sans_fiche"], "a_actualiser": b["a_actualiser"],
			"pretes_a_valider": b["pretes"], "validees": b["validees"], "avec_points_a_verifier": b["avec_points"],
			"hors_de_la_fiche_du_produit": b["hors"],
			"photos_des_variantes": "%d lues sur %d" % (e["photos"].get("lues", 0), e["photos"].get("total", 0)),
			# Pour désigner une variante dans `preparer_action` : sa référence, avant le tiret.
			"liste": [M.libelle_variante(l) + " : " + _etat_fiche(l) for l in lignes[:MAX_VARIANTES_LISTEES]],
		}
		if len(lignes) > MAX_VARIANTES_LISTEES:
			bilan["fiches_par_variante"]["liste"].append("… et %d autres (visibles à l’écran, étape Relire et produire)"
			                                             % (len(lignes) - MAX_VARIANTES_LISTEES))
	return bilan


def voir_version(document: str) -> dict:
	from aquaworld_ia.documents_produit import diagnostic, service

	v = service.document(_court(document))
	try:
		contenu = json.loads(v.contenu_json or "{}")
	except (TypeError, ValueError):
		contenu = {}
	points = _points(v.contenu_json)
	bilan = diagnostic.pour_version(v)
	return {
		"controles": {k: bilan[k] for k in ("resume", "bloquants", "avertissements", "nombre_leves",
			"pret_a_valider", "controle_ecran")},
		"premiers_constats": [{k: _court(p[k], 200) for k in ("libelle_endroit", "valeur", "gravite", "raison", "solution")}
			| {"outils_mcp": [issue["outil"] for issue in p.get("issues", [])]} for p in bilan["constats"][:8]],
		"document": v.name, "dossier": v.dossier, "type": v.type_document, "langue": v.libelle_langue or v.langue,
		"version": v.numero, "statut": v.statut, "pdf_fait": bool(v.pdf), "variante": v.variante or None,
		"titre": _court(contenu.get("titre"), 160), "presentation": _court(contenu.get("resume"), 300),
		"rubriques": [_court(s.get("titre"), 80) for s in (contenu.get("sections") or []) if isinstance(s, dict)][:25],
		"lignes_de_caracteristiques": len(contenu.get("caracteristiques") or []),
		# Numérotés : `preparer_action` (repondre_point) accepte le numéro.
		"points_a_verifier": ["%d. %s" % (i + 1, _court(p, 220)) for i, p in enumerate(points[:12])],
		"nombre_de_points_a_verifier": len(points),
	}


# ------------------------------------------------------------------ studio emballage
def lister_designs(recherche: str | None = None) -> dict:
	from aquaworld_ia.assistant import recherche as R

	lignes = frappe.get_list("Design Emballage", fields=["name", "nom_produit", "article", "marque", "statut", "type_boite", "modified"],
	                         order_by="modified desc", limit_page_length=LIMITE_RECHERCHE)
	noms = _noms_d_articles(l.article for l in lignes)
	for l in lignes:
		l["nom_article"] = noms.get(l.article)

	def montrer(l):
		precision = " (%s)" % _abrege(l.nom_article, 44) if l.nom_article and sans_accent_min(l.nom_article) != sans_accent_min(l.nom_produit) else ""
		return {"design": l.name, "nom": _court(l.nom_produit, 90), "article": l.article, "nom_de_l_article": _court(l.nom_article, 90) or None,
		        "marque": l.marque, "forme": l.type_boite, "statut": l.statut, "modifie_le": str(l.modified)[:10],
		        "libelle": "%s — %s%s" % (l.name, _abrege(l.nom_produit or l.article or "sans nom", 28), precision)}

	return R.reponse("designs", lignes, _court(recherche), ("name", "nom_produit", "article", "nom_article", "marque", "type_boite"),
	                 LIMITE_LISTE, montrer)


def sans_accent_min(texte) -> str:
	from aquaworld_ia.assistant.guide import sans_accent

	return sans_accent(str(texte or "")).lower().strip()


def voir_design(design: str) -> dict:
	"""Le bilan d'un design : ce qui est renseigné, ce qui bloque le PDF, où en sont le PDF et la 3D."""
	from aquaworld_ia.assistant import plan as P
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
		"logo_principal": _fichier(url_logo(doc)) or "aucun",
		"palette_du_design": [P.couleur_lisible(c) for c in _palette(doc)] or "vide",
		"images": _images(doc),
		# Ce que ce design a déjà mis en bibliothèque : un autre design peut le reprendre depuis sa Médiathèque.
		"logos_de_ce_design_gardes_en_bibliotheque": frappe.get_list(
			"Ressource Emballage", filters={"design_origine": doc.name, "categorie": "Logo"}, pluck="nom", limit_page_length=10) or "aucun",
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
		"fond": _bilan_fond(doc),
		"ce_qui_bloque_le_pdf": exports.verifier(doc) or "rien",
		"pdf_imprimeur": {"absent": "à créer", "a_jour": "à jour", "a_regenerer": "à régénérer (le design a changé)"}[etats["pdf"]],
		"simulation_3d_a_jour": etats["simulation_a_jour"],
		"traitement_en_cours": _court(en_cours.get("etape") or "en cours", 120) if etat.bloque(en_cours) else None,
		"cout_ia_du_design_usd": round(flt(journal.cout_document("Design Emballage", doc.name)), 2),
	}


# ------------------------------------------------------------------ coûts et listes de référence
def _faces_decrites(doc) -> list | None:
	"""Les faces du design telles que le studio les dessine, décrites pour l'assistant ; None sans dimensions."""
	from aquaworld_ia.assistant import plan as P
	from aquaworld_ia.emballage import composition as C
	from aquaworld_ia.emballage import contenus, studio
	from aquaworld_ia.emballage.variantes import CHAMPS_FACES

	apercu = studio.apercu_du_doc(doc)
	if not apercu or apercu.get("erreur") or not apercu.get("faces"):
		return None
	bruts = frappe.parse_json(doc.fonds_faces) if doc.get("fonds_faces") else {}
	fonds = {f["code"]: C.reglage_fond(bruts, f["code"]) for f in apercu["faces"]}
	# Même règle que la composition du PDF : le fond continu remplace les visuels de l'IA.
	continu = bool(cint(doc.get("fond_continu"))) and bool(doc.get("image_fond"))
	variante = None if continu else next(
		(v for v in doc.get("variantes") or [] if v.numero == cint(doc.get("variante_choisie")) and v.statut == "Prête" and v.image), None)
	visuels = set()
	if variante:
		visuels.add("avant")
		if cint(doc.get("faces_identiques")):
			visuels.add("arriere")
		visuels.update(code for code, champ in CHAMPS_FACES.items() if getattr(variante, champ, None))
	imprimes = contenus.imprimes(doc)
	premiere = imprimes[next(iter(imprimes))] if imprimes else {}
	# Ce qui s'applique à un texte dont ni la police ni la taille n'ont été choisies (mêmes valeurs que la composition).
	defauts = {"nom": (None, "automatique : la plus grande qui tient dans le cadre"), "accroche": (None, 11),
	           "caracteristiques": (doc.get("police_caracteristiques") or None, flt(doc.get("taille_caracteristiques")) or 8.5),
	           "avertissements": (None, 7), "contact": (None, 7), "texte_libre": (None, C.TAILLE_TEXTE_LIBRE)}
	from aquaworld_ia.emballage.variantes import url_logo

	return P.decrire(apercu["faces"], fonds=fonds, couleur_fond=doc.get("couleur_fond"), image_fond=bool(doc.get("image_fond")),
	                 visuels_ia=visuels, nom_produit=doc.get("nom_produit") or doc.get("article"), textes=premiere, defauts=defauts,
	                 logo_principal=url_logo(doc))


def _palette(doc) -> list[str]:
	from aquaworld_ia.emballage.logo_couleur import normaliser

	return list(dict.fromkeys(c for c in (normaliser(x) for x in re.split(r"[\s,;]+", doc.get("palette") or "")) if c))


def couleurs_a_disposition(doc) -> dict:
	"""Les couleurs que l'employé peut vouloir reprendre : la palette du design, puis celles que le studio sait lire
	dans les logos, l'image de fond et la photo (30/11/2026 : « deux couleurs qui viennent du bleu de mon logo et du
	bleu de mon image, pour les textes »). Mêmes lectures que le dialogue « Logo d'une seule couleur »."""
	from aquaworld_ia.assistant import plan as P
	from aquaworld_ia.emballage import logo_couleur as LC
	from aquaworld_ia.emballage import studio
	from aquaworld_ia.emballage.composition import couleurs_dominantes
	from aquaworld_ia.emballage.variantes import url_logo, url_photo
	from aquaworld_ia.ia import fichiers

	def lisibles(couleurs, limite=3):
		return [P.couleur_lisible(c) for c in P.couleurs_distinctes([LC.normaliser(c) for c in couleurs])][:limite]

	def lire(url, extraire):
		try:
			return lisibles(extraire(fichiers.lire(url)))
		except Exception:
			return []      # fichier absent ou illisible : cette source est simplement omise

	out = {"palette_du_design": [P.couleur_lisible(c) for c in _palette(doc)] or "vide"}
	logos = {}
	if url_logo(doc):
		logos[url_logo(doc)] = ["logo principal"]
	for face in (studio.apercu_du_doc(doc) or {}).get("faces") or []:
		for zone in face.get("zones") or []:
			if zone.get("zone") == "logo" and zone.get("logo"):
				logos.setdefault(zone["logo"], []).append(face["libelle"])
	for url, ou in list(logos.items())[:4]:
		couleurs = lire(url, LC.couleurs_logo)
		if couleurs:
			out.setdefault("couleurs_des_logos", {})["%s — fichier %s" % (", ".join(dict.fromkeys(ou)), _fichier(url))] = couleurs
	if doc.get("image_fond"):
		couleurs = lire(doc.image_fond, lambda octets: couleurs_dominantes(octets, 6))
		if couleurs:
			out["couleurs_de_l_image_de_fond"] = couleurs
	if url_photo(doc):
		couleurs = lire(url_photo(doc), lambda octets: LC.couleurs_logo(octets, 5))
		if couleurs:
			out["couleurs_de_la_photo_du_produit"] = couleurs
	out["note"] = "Couleurs dominantes lues dans les fichiers : approximatives pour une photo ou un dégradé."
	return out


def _images(doc) -> dict:
	"""Le logo, la photo et l'image de fond du design, avec les boutons que l'écran propose pour chacune ; puis ce que
	le dernier PDF a mesuré de leur résolution."""
	from aquaworld_ia.assistant import plan as P
	from aquaworld_ia.emballage import studio

	try:
		fichiers = studio.images_du_design(doc)
	except Exception:
		fichiers = []
	genres = {"logo": ("Logo",), "photo_produit": ("Photo",), "image_fond": ("Fond", "Motif")}

	def autres(champ):
		actuel = _fichier(doc.get(champ))
		return list(dict.fromkeys(
			i.get("file_name") for i in fichiers
			if str(i.get("genre") or "").startswith(genres[champ]) and i.get("file_name") and i.get("file_name") != actuel))

	out = {{"logo": "logo", "photo_produit": "photo_du_produit", "image_fond": "image_de_fond"}[champ]:
	       P.image_du_design(champ, doc.get(champ), autres(champ) if doc.get(champ) else None) for champ in P.IMAGES_DU_DESIGN}
	rapport = frappe.parse_json(doc.get("rapport_resolution")) if doc.get("rapport_resolution") else None
	if isinstance(rapport, dict) and "ameliorees" in rapport:
		out["resolution_mesuree_au_dernier_pdf"] = (
			"%d image(s) agrandie(s), %d encore sous %d ppp — détail : étape 4, bouton « Bilan résolution ». Pour tout préparer "
			"d’un coup : étape 4, cocher « Préparer toutes les images à 300 ppp », puis actualiser le PDF."
			% (cint(rapport.get("ameliorees")), cint(rapport.get("insuffisantes")), cint(rapport.get("cible_ppp")) or 300))
	return out


def _bilan_fond(doc) -> dict | str:
	from aquaworld_ia.assistant import plan as P

	faces = _faces_decrites(doc)
	if faces is None:
		return "pas encore de plan : les dimensions manquent"
	return P.bilan_fond(faces, bool(doc.get("image_fond")), bool(cint(doc.get("fond_continu"))) and bool(doc.get("image_fond")))


def voir_mise_en_page(design: str, face: str | None = None) -> dict:
	"""Ce que le plan montre : pour chaque face, son fond et ses éléments (couleur du texte, cartouche, police,
	taille), et ce qui diffère d'une face à l'autre. Avec `face`, le détail de cette face."""
	from aquaworld_ia.assistant import plan as P

	doc = frappe.get_doc("Design Emballage", _court(design))
	doc.check_permission("read")
	faces = _faces_decrites(doc)
	if faces is None:
		return {"erreur": "Pas encore de plan : les dimensions de l’emballage manquent (étape 1, Produit et format)."}
	if _court(face):
		choisie = P.trouver_face(faces, face)
		if not choisie:
			return {"erreur": "Face inconnue. Faces de ce design : " + ", ".join(f["face"] for f in faces)}
		return {"design": doc.name, **choisie,
		        "differences_entre_faces": [d for d in P.differences(faces) if choisie["face"] in d["par_face"]] or "aucune pour cette face"}
	return {"design": doc.name, **P.vue_d_ensemble(faces), "couleurs_a_disposition": couleurs_a_disposition(doc)}


def voir_textes(design: str) -> dict:
	"""Ce qui est écrit sur l'emballage : les caractéristiques ligne par ligne avec leur taille, l'accroche, les
	avertissements, le contact — et si le bloc des caractéristiques tient dans sa zone."""
	from aquaworld_ia.assistant import textes_emballage as T

	doc = frappe.get_doc("Design Emballage", _court(design))
	doc.check_permission("read")
	return T.lire(doc)


def selection(design: str, face: str | None, zone=None) -> dict | None:
	"""La face cliquée sur le plan, et l'élément sélectionné dedans : ce que l'employé a sous la main."""
	from aquaworld_ia.assistant import plan as P

	if not face:
		return None
	doc = frappe.get_doc("Design Emballage", _court(design))
	doc.check_permission("read")
	choisie = next((f for f in _faces_decrites(doc) or [] if f["code"] == face), None)
	if not choisie:
		return None
	out = {"face_selectionnee": choisie["face"], "fond_de_la_face": choisie["fond"], "mise_en_page_de_la_face": choisie["mise_en_page"]}
	if isinstance(zone, int) and 0 <= zone < len(choisie["elements"]):
		out["element_selectionne"] = choisie["elements"][zone]
	return out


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
	# Les logos, fonds et photos gardés pour resservir d'un design à l'autre (Médiathèque, « Bibliothèque »).
	"bibliotheque_du_studio": ("Ressource Emballage", ["nom", "categorie", "marque", "design_origine"], ["nom", "categorie", "design_origine"]),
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
