"""Bibliothèque des fiches et manuels. Une ligne Format Fiche par version immuable."""

import json

from . import mise_en_page as M, plan as PL, structure as S

DOCTYPE = "Format Fiche"
CHAMPS = {"type_document", "nom", "description", "actif", "modele", "mise_en_page", "mise_en_page_variantes",
	"plan", "categories", "regles", "entete"}


def du_type(f, type_document):
	if f["type_document"] != S.verifier_type(type_document):
		raise ValueError("Ce format concerne un autre type de document.")
	return f


def nom_format(texte):
	nom = S.texte(texte, 100)
	if not nom or any(c in nom for c in "/\\<>\r\n"):
		raise ValueError("Indiquez un nom de format sur une ligne, sans barre ni chevrons.")
	return " ".join(nom.split())


def normaliser(valeurs):
	"""Le modèle est réglable seul. La disposition stockée en contient toujours la même valeur."""
	if not isinstance(valeurs, dict) or set(valeurs) - CHAMPS:
		raise ValueError("Champs d’un format autorisés uniquement " + ", ".join(sorted(CHAMPS)))
	genre = S.verifier_type(valeurs.get("type_document", S.TYPES[0]))
	manuel = genre == S.TYPES[1]
	mise = M.de_base(valeurs.get("mise_en_page"))
	variante = valeurs.get("mise_en_page_variantes")
	if variante is not None:
		if manuel:
			raise ValueError("La disposition des variantes concerne les formats de fiche.")
		variante = M.de_base(variante)
	if manuel and (valeurs.get("modele") or mise.get("modele")):
		raise ValueError("Le manuel ne propose pas de modèle 1 page.")
	if manuel and (valeurs.get("categories") or valeurs.get("entete")):
		raise ValueError("L’en-tête et les catégories sont partagés. Réglez-les dans le dossier.")
	modele = valeurs.get("modele", mise.get("modele", ""))
	if not isinstance(modele, str) or modele not in M.MODELES:
		raise ValueError("Modèle de page inconnu.")
	mise = M.normaliser({**mise, "modele": modele})
	actif = valeurs.get("actif", 1)
	if type(actif) is not int or actif not in (0, 1):
		raise ValueError("Actif doit valoir 0 ou 1.")
	plan = valeurs.get("plan", [])
	propre = PL.normaliser(plan)
	if not isinstance(plan, list) or len(propre) != len(plan):
		raise ValueError("Fournissez un plan de rubriques distinctes avec un titre chacune.")
	for rubrique, resultat in zip(plan, propre):
		if isinstance(rubrique, dict):
			sous = rubrique.get("sous", [])
			if set(rubrique) - {"titre", "sous"} or not isinstance(sous, list) or len(sous) != len(resultat["sous"]):
				raise ValueError("Vérifiez les sous-rubriques du plan.")
	categories = valeurs.get("categories", [])
	if not isinstance(categories, (list, str)) or not all(isinstance(c, str) for c in categories):
		raise ValueError("Indiquez les catégories sous forme de liste de textes.")
	return {
		"type_document": genre, "nom": nom_format(valeurs.get("nom", "")), "description": S.texte(valeurs.get("description", ""), 1000),
		"actif": actif, "modele": modele, "mise_en_page": mise, "plan": propre,
		**({"mise_en_page_variantes": variante} if variante is not None else {}),
		"categories": [] if manuel else S.categories(categories), "regles": S.texte(valeurs.get("regles", ""), 4000),
		"entete": S.texte(valeurs.get("entete", ""), 140),
	}


def champs_doc(valeurs):
	"""La colonne JSON existante du format porte aussi la disposition facultative des variantes."""
	doc = dict(valeurs)
	mise = dict(doc["mise_en_page"])
	if "mise_en_page_variantes" in doc:
		mise["variante"] = doc.pop("mise_en_page_variantes")
	doc.update(mise_en_page=json.dumps(mise, ensure_ascii=False),
		plan=json.dumps(doc["plan"], ensure_ascii=False), categories="\n".join(doc["categories"]))
	return doc


def valeurs_doc(doc):
	mise = json.loads(doc.mise_en_page or "{}")
	if not isinstance(mise, dict):
		raise ValueError("Mise en page de format invalide.")
	variante = mise.pop("variante", None)
	return normaliser({
		"type_document": doc.get("type_document") or S.TYPES[0], "nom": doc.nom, "description": doc.description or "", "actif": doc.actif,
		"modele": doc.modele or "", "mise_en_page": mise, "mise_en_page_variantes": variante,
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
	if actuelle:
		du_type(actuelle, valeurs["type_document"])
	if actuelle and valeurs == {k: actuelle[k] for k in CHAMPS if k in actuelle}:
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


def regles(d):
	return lire(d.get("format_fiche"))["regles"] if d.get("format_fiche") else ""


def ecarts(d, f):
	from . import service

	genre = f["type_document"]
	controle = {"mise_en_page": M.de_base(M.pour_document(d, genre)), "plan": PL.pour_document(d, genre)}
	if genre == S.TYPES[0]:
		controle.update(categories=service.categories_caracteristiques(d), entete=d.get("entete") or "")
		variante = M.configuration(d.get("mises_en_page")).get("variante")
		controle["mise_en_page_variantes"] = M.de_base(variante) if variante else None
	return {k: {"actuel": v, "attendu": f.get(k)} for k, v in controle.items() if v != f.get(k)}


def diagnostic(d, type_document=S.TYPES[0]):
	identifiant = d.get("format_" + M.TYPES[S.verifier_type(type_document)])
	if not identifiant:
		return None
	f = du_type(lire(identifiant), type_document)
	recente = dernier(f["nom"])
	return {**reference(f["id"]), "regles": f["regles"], "ecarts": ecarts(d, f),
		"derniere": recente["id"], "actif": recente["actif"], "ancienne_version": recente["id"] != f["id"]}


def affecter(d, f):
	"""Le manuel ne modifie aucun réglage partagé avec les fiches."""
	partie = M.TYPES[f["type_document"]]
	pages = M.configuration(d.get("mises_en_page"))

	def avec_produit(mise, actuelle):
		base = M.de_base(actuelle)
		propres = {k: v for k, v in actuelle.items() if k not in base}
		return M.normaliser({**mise, **propres})

	pages[partie] = avec_produit(f["mise_en_page"], pages.get(partie, {}))
	if partie == "fiche":
		if f.get("mise_en_page_variantes"):
			pages["variante"] = avec_produit(f["mise_en_page_variantes"], pages.get("variante", pages[partie]))
		else:
			pages.pop("variante", None)
	plans = PL.configuration(d.get("plans"))
	if f["plan"]:
		plans[partie] = f["plan"]
	else:
		plans.pop(partie, None)
	d.mises_en_page = json.dumps(pages, ensure_ascii=False)
	d.plans = json.dumps(plans, ensure_ascii=False) if plans else ""
	if partie == "fiche":
		d.categories_caracteristiques = "\n".join(f["categories"])
		d.entete = f["entete"]
		d.format_fiche = f["id"]
	else:
		d.format_manuel = f["id"]


def appliquer(d, identifiant, appliquer=0, modifie_le=None, type_document=S.TYPES[0]):
	"""Le demandeur fournit le dossier chargé sous verrou pour une écriture."""
	import frappe
	from . import entetes

	if type(appliquer) is not int or appliquer not in (0, 1):
		raise ValueError("Choisissez 0 pour l’aperçu ou 1 pour enregistrer.")
	d.check_permission("write" if d.name else "create")
	f = du_type(lire(identifiant), type_document)
	if dernier(f["nom"])["id"] != f["id"] or not f["actif"]:
		raise ValueError("Sélectionnez la dernière version active du format.")
	entetes.instantane(f["entete"])
	if appliquer and d.get("etat_traitement") in ("En attente", "En cours"):
		raise ValueError("Attendez la fin du traitement du dossier.")
	if d.name and (appliquer or modifie_le) and str(d.modified) != modifie_le:
		raise frappe.TimestampMismatchError("Dossier modifié. Reprenez l’aperçu avec modifie_le à jour.")
	changements = ecarts(d, f)
	cle = "format_" + M.TYPES[type_document]
	if f["id"] != d.get(cle):
		changements[cle] = {"actuel": d.get(cle), "attendu": f["id"]}
	if appliquer and (changements or not d.name):
		affecter(d, f)
		if d.name:
			d.save()
		else:
			d.insert()
	return {"applique": bool(appliquer), "dossier": d.name, "article_parent": d.article,
		"modifie_le": str(d.modified) if d.name else None, "format": reference(f["id"]),
		"changements": changements, "regles": f["regles"], "variantes": len(d.variantes),
		"note": "Seuls le plan et la mise en page du manuel changent." if type_document == S.TYPES[1] else
			"La mère et les variantes suivront à leur actualisation. L’en-tête et les catégories sont partagés avec le manuel. Les consignes et les versions existantes sont conservées."}


def conformite(f, contenu, ctx, pages, langue="fr", rtl=False, *, verifier_pages=True):
	"""Vérifier le contenu final et le nombre de pages réellement composé. Aucun appel de rédaction."""
	from . import une_page as UP, variantes as V

	ecarts = []
	sections = contenu.get("sections", [])
	if f["plan"] and langue == "fr":
		sections = V.sans_specificites(sections, ctx)
		ecarts.extend(PL.points(sections, f["plan"]))
		if PL.ordonner(sections, f["plan"])[0] != sections:
			ecarts.append("Respectez les titres et l’ordre des rubriques du format.")
		sous = {PL.cle(r["titre"]): r["sous"] for r in f["plan"]}
		for section in sections:
			titre = section.get("titre", "")
			if PL.sous_titres(section.get("texte")) != sous.get(PL.cle(titre), []):
				ecarts.append(f"Vérifiez les sous-rubriques et leur ordre dans « {titre} ».")
	lignes = contenu.get("caracteristiques", []) if f["type_document"] == S.TYPES[0] and langue == "fr" else []
	for categorie in dict.fromkeys(c.get("categorie") for c in lignes):
		if categorie and not S.categorie_admise(categorie, f["categories"]):
			ecarts.append(f"Catégorie hors format « {categorie} ».")
	if S.ranger_caracteristiques(lignes, f["categories"]) != lignes:
		ecarts.append("Respectez l’ordre des catégories du format.")
	mise = M.de_base(ctx.get("mise_en_page"))
	attendue = f["mise_en_page"]
	if ctx.get("variante"):
		attendue = f.get("mise_en_page_variantes") or attendue
		attendue = V.mise_en_page_variante({**ctx, "mise_en_page": attendue})["mise_en_page"]
	modele = UP.CLE if UP.compose(mise, langue, rtl) else ""
	if modele != attendue.get("modele", ""):
		ecarts.append("Le modèle composé diffère de celui du format.")
	if mise != attendue:
		ecarts.append("La mise en page s’écarte du format.")
	if f["type_document"] == S.TYPES[0] and (ctx.get("entete") or {}).get("nom", "") != f["entete"]:
		ecarts.append("L’en-tête diffère de celui du format.")
	if verifier_pages and pages is None:
		ecarts.append("Nombre de pages à vérifier sur l’aperçu ou le PDF.")
	elif verifier_pages and (pages < 1 or (attendue.get("modele") == UP.CLE and pages != 1)):
		ecarts.append("Le nombre de pages ne respecte pas le format.")
	return {"format": f["id"], "conforme": not ecarts, "ecarts": ecarts, "modele": modele, "pages": pages}


def anciennes(nom, debut=0):
	"""Dernière fiche et dernière validée par dossier, variante et langue. Pas les archives remplacées."""
	import frappe
	from . import contexte as C, service

	if type(debut) is not int or debut < 0:
		raise ValueError("Début invalide.")
	f = dernier(nom)
	if not f:
		raise ValueError("Format introuvable.")
	vues, dossiers = set(), {}
	lignes, position, curseur = [], 0, 0
	while True:
		lot = frappe.get_list(C.DOCUMENT, filters={"type_document": f["type_document"]},
			fields=["name", "dossier", "variante", "statut", "langue", "contexte_json"],
			order_by="numero desc, creation desc, name desc", limit_start=curseur, limit_page_length=50)
		for v in lot:
			cle = (v.dossier, v.variante or "", v.langue)
			if cle in vues and (v.statut != "Validé" or cle + ("Validé",) in vues):
				continue
			vues.add(cle)
			if v.statut == "Validé":
				vues.add(cle + ("Validé",))
			ref = json.loads(v.contexte_json).get("format_" + M.TYPES[f["type_document"]])
			if not ref or ref["nom"] != f["nom"] or ref["version"] >= f["version"]:
				continue
			try:
				if v.dossier not in dossiers:
					dossiers[v.dossier] = service.dossier(v.dossier).article
				if v.variante:
					C.article_lisible(v.variante)
			except (frappe.DoesNotExistError, frappe.PermissionError):
				continue
			if position >= debut:
				if len(lignes) == 50:
					return {"fiches": lignes, "debut_suivant": position}
				lignes.append({"document": v.name, "dossier": v.dossier, "article": v.variante or dossiers[v.dossier],
					"langue": v.langue, "statut": v.statut, "format": ref["id"], "derniere": f["id"]})
			position += 1
		if len(lot) < 50:
			return {"fiches": lignes, "debut_suivant": None}
		curseur += len(lot)


def catalogue(inactifs=False, type_document=S.TYPES[0]):
	"""Sélectionner la dernière révision avant de filtrer les inactifs."""
	import frappe

	S.verifier_type(type_document)
	lignes = frappe.get_list(DOCTYPE, fields=["name", "nom", "description", "modele", "actif", "type_document"],
		order_by="nom asc, version_format desc", limit_page_length=0)
	retenus = {}
	for ligne in lignes:
		if (ligne.get("type_document") or S.TYPES[0]) != type_document:
			continue
		retenus.setdefault(ligne.nom, {**reference(ligne.name), "description": ligne.description or "",
			"modele": ligne.modele or "", "actif": ligne.actif})
	return [f for f in retenus.values() if inactifs or f["actif"]]


def similaires(valeurs):
	"""Même modèle et même structure, à un détail éditorial ou de présentation près."""
	proches = []
	for resume in catalogue(inactifs=True, type_document=valeurs["type_document"]):
		if resume["modele"] != valeurs["modele"]:
			continue
		f = lire(resume["id"])
		differences = [k for k in ("entete", "regles", "mise_en_page_variantes") if f.get(k) != valeurs.get(k)]
		if f["plan"] != valeurs["plan"] or f["categories"] != valeurs["categories"]:
			continue
		a, b = f["mise_en_page"], valeurs["mise_en_page"]
		differences += sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
		if len(differences) <= 1:
			proches.append({"id": f["id"], "actif": f["actif"], "differences": differences})
	return proches


def enregistrer(valeurs, precedente=None, document=None, appliquer=0, distinct_de=None, type_document=S.TYPES[0]):
	from . import redaction

	if any(x is not None and (not isinstance(x, str) or not x) for x in (precedente, document, distinct_de)):
		raise ValueError("Indiquez les identifiants exacts.")
	if type(appliquer) is not int or appliquer not in (0, 1) or not isinstance(valeurs, dict):
		raise ValueError("Indiquez les valeurs du format et appliquer à 0 ou 1.")
	if precedente and document:
		raise ValueError("Modifiez une version ou partez d’une fiche validée.")
	S.verifier_type(type_document)
	if "type_document" in valeurs:
		du_type(valeurs, type_document)
	base = {}
	if precedente:
		f = du_type(lire(precedente), type_document)
		if valeurs.get("nom", f["nom"]) != f["nom"]:
			raise ValueError("Le nom est commun à toutes les versions.")
		base = {k: f[k] for k in CHAMPS if k in f}
	elif document:
		exemple = redaction.exemple(document, type_document)
		base = {"mise_en_page": exemple["presentation"]["base_reutilisable"],
			"modele": "une_page" if exemple["format_fiche"] == "une_page" else "",
			"entete": exemple["presentation"]["entete"], "plan": exemple["plan"],
			"categories": exemple["categories"]}
		if type_document == S.TYPES[1]:
			base.update(entete="", categories=[])
		if exemple.get("format_applique"):
			base["regles"] = lire(exemple["format_applique"]["id"])["regles"]
	if "mise_en_page" in valeurs and "modele" not in valeurs and isinstance(valeurs["mise_en_page"], dict):
		if "modele" in valeurs["mise_en_page"]:
			base.pop("modele", None)
	proposition = normaliser({**base, **valeurs, "type_document": type_document})
	proches = [] if precedente else similaires(proposition)
	if proches and (any(not p["differences"] for p in proches) or distinct_de not in {p["id"] for p in proches}):
		return {"applique": False, "proches": proches, "format": proposition,
			"note": "Réutilisez le format indiqué. Pour une différence volontaire, précisez son identifiant dans distinct_de."}
	return version_suivante(proposition, precedente, bool(appliquer))


def consulter(identifiant=None, anciennes_versions=0, inactifs=0, debut=0, type_document=S.TYPES[0]):
	if any(type(x) is not int or x not in (0, 1) for x in (anciennes_versions, inactifs)):
		raise ValueError("Les options doivent valoir 0 ou 1.")
	if type(debut) is not int or debut < 0:
		raise ValueError("Début invalide.")
	if identifiant is None:
		if anciennes_versions:
			raise ValueError("Précisez le format dont vous souhaitez vérifier les fiches.")
		liste = catalogue(bool(inactifs), type_document)
		return {"formats": liste[debut:debut + 50], "debut_suivant": debut + 50 if len(liste) > debut + 50 else None}
	f = du_type(lire(identifiant), type_document)
	if anciennes_versions:
		return anciennes(f["nom"], debut)
	return {"format": f, "derniere": dernier(f["nom"])["id"]}


def appliquer_au_code(code, identifiant, enregistrer=0, modifie_le=None, type_document=S.TYPES[0]):
	from . import redaction, service

	d, _ = redaction.ouvrir(code)
	if d.name and enregistrer:
		d = service.dossier(d.name, "write", True)
	if not d.name and modifie_le:
		raise ValueError("Dossier introuvable. Reprenez l’aperçu.")
	return appliquer(d, identifiant, enregistrer, modifie_le, type_document)
