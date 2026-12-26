"""Relecture commune de la version enregistrée, sous les droits du lecteur, sans écriture."""

from collections import Counter
import json

import frappe
import pymupdf

from . import confirmations as F, constats as K, contexte as C, redaction, service, structure as S
from . import une_page, validation_agent, variantes as V

LIBELLES = {
	"sections": "Rubrique", "caracteristiques": "Caractéristique", "points_cles": "Point clé",
	"legendes": "Légende", "variantes": "Variante", "titre": "Titre", "sous_titre": "Sous-titre",
	"resume": "Présentation", "gamme": "Gamme et configurations", "libelles": "Libellés",
	"version_mere": "Fiche du produit", "format_fiche": "Format de fiche", "format_manuel": "Format de manuel",
	"mise_en_page": "Mise en page", "sources": "Sources", "document": "Version",
}


def situer(p, contenu):
	endroit = p["endroit"]
	champ, _, index = endroit.partition(".")
	libelle = LIBELLES.get(champ, champ)
	if index.isdigit():
		libelle += " " + str(int(index) + 1)
	row = F.ligne(contenu, endroit)
	if row and row.get(F.NOMS[champ]):
		libelle += " — " + row[F.NOMS[champ]]
	source = (row or {}).get("source", "")
	return dict(K.qualifier(p), libelle_endroit=libelle, source=p.get("source", source), source_citee=source)


def _appel(action, outil, arguments, *a_completer):
	appel = dict(action=action, outil=outil, arguments=arguments)
	if a_completer:
		appel["a_completer"] = list(a_completer)
	return appel


def issues(v, ctx, p, proposition=None):
	"""Préremplir les identifiants connus. Ne jamais fabriquer une réponse, un contenu ou une empreinte."""
	genre = v.type_document
	parent = ctx["article"]["name"]
	document = dict(document=v.name, type_document=genre)
	if p["code"] == "mere_non_validee" and p.get("mere_plus_recente"):
		yield _appel("mere", "diagnostiquer_fiche", dict(document=p["valeur"]))
		yield _appel("synchroniser", "synchroniser_variantes", dict(code=parent, appliquer=0))
		return
	regle = K.REGLES.get(p["code"])
	if not regle:
		return
	for action in regle[2]:
		if action in ("dossier", "citer"):
			yield _appel(action, "dossier_redaction", dict(code=parent, type_document=genre))
		elif action == "confirmer" and proposition:
			ligne = {k: p[k] for k in ("endroit", "code", "valeur")}
			manquants = ["paroles"]
			if p["code"] == "conformite_absente":
				ligne.update(genre=F.CONFORMITE, sigle=p["valeur"])
				manquants.append("objet")
			appel = _appel(action, "confirmer_fiche", dict(document, confirmations=[ligne], appliquer=0), *manquants)
			appel["question"] = F.question(proposition)
			if "objet" in manquants:
				appel.update(objets=list(F.OBJETS), composant_requis_si="Composant")
			yield appel
		elif action in ("relire", "corriger", "actualiser"):
			yield _appel("relire", "lire_document_produit", document)
			if action == "relire":
				continue
			args = dict(code=parent, type_document=genre, appliquer=0)
			cible, prefixe = args, ""
			if v.langue != "fr":
				args.update(langue=v.langue, source_fr=v.source_fr)
			elif v.variante:
				cible, prefixe = dict(code=v.variante), "variantes[0]."
				args["variantes"] = [cible]
			champs = [prefixe + "contenu"]
			if action == "actualiser":
				champs.append(prefixe + "precedente")
			else:
				cible["precedente"] = v.name
			yield _appel(action, "enregistrer_fiches", args, *champs)
		elif action == "ligne_mere" and v.variante and v.version_mere:
			yield _appel(action, "lire_document_produit", dict(document=v.version_mere, type_document=V.GENRE))
		elif action == "format":
			yield _appel(action, "formats_fiche", dict(identifiant=p["valeur"], type_document=genre))
		elif action == "apercu":
			yield _appel(action, "apercu_fiche", dict(document, modele="actuel"))
		elif action == "mere":
			mere = dict(document=p["valeur"], type_document=V.GENRE)
			yield _appel(action, "apercu_fiche", dict(mere, modele="actuel"))
			yield _appel(action, "valider_fiches", mere, "empreinte")
		elif action == "reprendre":
			yield _appel(action, "enregistrer_fiches", dict(code=parent, type_document=genre,
				variantes=[dict(code=v.variante, reprendre=1)], appliquer=0))


def _pages(v):
	if not v.pdf:
		return None
	try:
		with pymupdf.open(stream=C.octets(v.pdf), filetype="pdf") as pdf:
			if not pdf.needs_pass and len(pdf):
				return len(pdf)
	except (frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError, OSError, ValueError, RuntimeError):
		pass
	return None


def pour_version(v):
	"""Le document et son dossier ont été lus par service.document. Ne pas réutiliser les anciens verdicts."""
	if v.variante:
		C.article_lisible(v.variante)
	ctx = json.loads(v.contexte_json)
	contenu = json.loads(v.contenu_json)
	if attente := K.attente_mere(v):
		# L'ancienne présentation et les points de la variante seront relus après synchronisation.
		return _rapport(v, ctx, contenu, None, dict(constats=[attente], leves=[]), attente=True)
	pages = _pages(v)
	bilan = dict(constats=[], leves=[])
	try:
		contenu = S.normaliser(contenu, ctx)
		erreur_pages = False
		if pages is None and une_page.compose(ctx.get("mise_en_page"), v.langue, v.rtl):
			# Quand le nombre de pages conditionne le verdict, mesurer même un brouillon sans fichier.
			from . import latex

			try:
				_, pdf, _ = latex.composer(contenu, ctx, v.langue, v.rtl, v.numero, valide=True)
				with pymupdf.open(stream=pdf, filetype="pdf") as lu:
					pages = len(lu)
			except (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError, ValueError, OSError, RuntimeError):
				erreur_pages = True
		bilan = K.recalculer(v, pages)
		if erreur_pages:
			bilan["constats"].append(K.constat("pages", "mise_en_page", "", "Nombre de pages indisponible.",
				"Vérifiez les fichiers de la version et relisez son aperçu."))
		d = service.dossier(v.dossier)
		if not any(p["code"] == "mere_non_validee" for p in bilan["constats"]):
			validation_agent.verifier_derniere(d, v)
	except ValueError as exc:
		bilan["constats"].append(K.constat("actualisation", "document", v.name, str(exc),
			"Actualisez le document et relisez la version enregistrée."))
	return _rapport(v, ctx, contenu, pages, bilan)


def _rapport(v, ctx, contenu, pages, bilan, attente=False):
	ouverts = [situer(p, contenu) for p in bilan["constats"]]
	proposes = {}
	if not attente and not any(p["code"] == "actualisation" for p in ouverts):
		proposes = {(p["endroit"], p["code"], p["valeur"]): p for p in F.propositions(v, contenu, ouverts)}
	for p in ouverts:
		proposition = proposes.get((p["endroit"], p["code"], p["valeur"]))
		p["issues"] = list(issues(v, ctx, p, proposition))
	leves = [dict(situer(p, contenu), issues=[]) for p in bilan["leves"]]
	bloquants, avertissements = K.trier(ouverts)
	points = [] if attente else contenu.get("points_a_verifier") or []
	trace = ctx.get("redaction_agent") or {}
	r = dict(document=v.name, type_document=v.type_document, langue=v.langue, dossier=v.dossier,
		code=v.variante or ctx["article"]["name"], statut=v.statut, pages=pages,
		constats=ouverts, leves=leves, points_a_verifier=points,
		issues_points=list(issues(v, ctx, {"code": "point"})) if points else [],
		resume=dict(Counter(p["code"] for p in ouverts)), bloquants=len(bloquants),
		avertissements=len(avertissements), nombre_leves=len(leves),
		controle_ecran=bool(trace and (v.langue == "fr" or trace.get("source_fr"))),
		pret_a_valider=not (bloquants or points) and v.statut in ("Brouillon", "Validé"))
	if attente:
		premier = ouverts[0]["issues"][0]
		r.update(suivant=premier["outil"], suite=dict(outil=premier["outil"], arguments=premier["arguments"]))
	return r


def diagnostiquer_fiche(document=None, code=None, type_document=V.GENRE):
	genre = S.verifier_type(type_document)
	if (document is None) == (code is None):
		raise ValueError("Indiquez soit une version, soit un code article.")
	if code is not None:
		d, article = redaction.ouvrir(code)
		variante = article.name if article.variant_of and genre == V.GENRE else None
		derniere = redaction.derniere(d, genre, variante=variante)
		if not derniere:
			raise ValueError("Aucune version française enregistrée pour cet article et ce type.")
		document = derniere.name
	if not isinstance(document, str) or not document.strip():
		raise ValueError("Identifiant de version invalide.")
	v = service.document(document)
	if v.type_document != genre:
		raise ValueError("Choisissez une version du type demandé.")
	return pour_version(v)
