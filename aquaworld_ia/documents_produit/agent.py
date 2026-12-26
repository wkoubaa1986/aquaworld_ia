"""Brouillons rédigés par le client MCP, sans appel de génération du site."""

import json
from functools import partial

import frappe
from frappe.utils import get_datetime, now_datetime

from . import constats, contexte as C, gamme_agent, pdf_agent, redaction, service, structure as S, traitement, variantes as V


def _version(d, ctx, contenu, derniere, precedente, appliquer, justifications=None, cache=None,
		type_document=V.GENRE, **liens):
	contenu = S.normaliser(contenu, ctx)
	service.verifier_images(contenu, ctx, manuel=type_document == S.TYPES[1])
	bilan = constats.examiner(contenu, ctx, d.get("consignes_variantes"), justifications=justifications,
		cache=cache, type_document=type_document, dossier=d.name, document=derniere.name if derniere else None)
	retenues = [{k: p[k] for k in ("endroit", "valeur", "source")} | {"raison": p["justification"]} for p in bilan["leves"]]
	return _sauver(d, ctx, contenu, derniere, precedente, appliquer, type_document, liens, bilan, retenues)


def _sauver(d, ctx, contenu, derniere, precedente, appliquer, type_document, liens, bilan, retenues):
	trace = {"auteur": "agent", "compte": frappe.session.user, "justifications": retenues, **bilan}
	if liens.get("source_fr"):
		trace["source_fr"] = liens["source_fr"]
	ctx = dict(ctx, redaction_agent=trace)
	if type_document == V.GENRE and not liens.get("variante") and not liens.get("source_fr"):
		ctx["correction_humaine"] = True
	avant = service.document(derniere.name) if derniere else None
	identique = bool(avant and avant.empreinte_context == S.empreinte(S.contexte_version(ctx))
		and json.loads(avant.contenu_json) == contenu
		and (avant.source_fr or None) == liens.get("source_fr")
		and (not liens.get("source_fr") or avant.rtl == liens["rtl"])
		and (json.loads(avant.contexte_json).get("redaction_agent") or {}).get("justifications") == retenues
		and (avant.variante or "") == (liens.get("variante") or "")
		and (avant.empreinte_variante or "") == (liens.get("empreinte_variante") or ""))
	resultat = dict(applique=bool(appliquer), type_document=type_document, dossier=d.name, precedente=avant.name if avant else None,
		identique=identique, code=liens.get("variante") or d.article, **bilan)
	# Les brouillons restent enregistrables, même avec des constats. Le conseil ne fait pas partie de la trace.
	if bloquants := constats.trier(bilan["constats"])[0]:
		resultat["message_controles"] = constats.suite(bloquants)
	if liens.get("source_fr"):
		resultat.update(source_fr=liens["source_fr"], langue=liens["langue"], rtl=liens["rtl"])
	if not appliquer:
		return dict(resultat, contenu=contenu)
	if identique:
		avant.check_permission("write")
		v = avant
	else:
		if precedente != resultat["precedente"]:
			raise ValueError("La fiche a changé. Relisez la dernière version et indiquez son nom dans precedente.")
		if avant:
			avant.check_permission("write")
		inserer = partial(_inserer, d, contenu, ctx, liens, resultat)
		return inserer if liens.get("verrou_variante") else inserer()
	return dict(resultat, document=v.name, numero=v.numero, statut=v.statut, pdf_pret=bool(v.pdf))


def _inserer(d, contenu, ctx, liens, resultat):
	if not d.name:
		d.insert()
		resultat["dossier"] = d.name
	v = service.nouvelle_version(d.name, resultat["type_document"], contenu, ctx, **liens)
	return dict(resultat, document=v.name, numero=v.numero, statut=v.statut, pdf_pret=bool(v.pdf))


def enregistrer(code, contenu=None, precedente=None, appliquer=0, variantes=None, justifications=None,
		type_document=V.GENRE, source_fr=None, langue=None):
	genre = S.verifier_type(type_document)
	traduction = source_fr is not None or langue is not None
	if traduction and (variantes is not None or justifications is not None or not source_fr or not langue):
		raise ValueError("Donnez source_fr, langue et contenu traduit, sans variantes ni justifications.")
	if genre == S.TYPES[1] and variantes is not None:
		raise ValueError("Un seul manuel pour la gamme. Précisez article dans les rubriques propres à un modèle.")
	if ((contenu is None) == (variantes is None)
			or (variantes is not None and (precedente is not None or justifications is not None))):
		raise ValueError("Donnez le contenu du produit ou une liste de variantes, chacune avec sa propre version.")
	if type(appliquer) is not int or appliquer not in (0, 1):
		raise ValueError("appliquer doit valoir 0 ou 1.")
	d, a = redaction.ouvrir(code)
	if a.variant_of:
		raise ValueError("Donnez le code du produit parent.")
	if appliquer:
		frappe.has_permission(C.DOCUMENT, "create", throw=True)
		if d.name:
			d = service.dossier(d.name, "write", variantes is None)
			if variantes is not None:
				_verrou_partage(d)
			if (d.etat_traitement in ("En attente", "En cours") and d.debut_traitement
					and (now_datetime() - get_datetime(d.debut_traitement)).total_seconds() < 3900):
				raise ValueError("Un traitement est en cours sur le dossier. Suivez-le avant de reprendre.")
		else:
			frappe.has_permission(C.DOSSIER, "create", throw=True)
	if traduction:
		from . import traduction_agent

		traduit, ctx, liens = traduction_agent.preparer(d, genre, source_fr, langue, contenu)
		avant = redaction.derniere(d, genre, liens["langue"], liens["variante"])
		return _sauver(d, ctx, traduit, avant, precedente, appliquer, genre, liens, dict(constats=[], leves=[]), [])
	if variantes is not None:
		return _lot(d, variantes, appliquer)
	mere = redaction.derniere(d, genre)
	return _version(d, redaction.contexte_document(d, genre), contenu, mere, precedente, appliquer,
		justifications, type_document=genre)


def _verrou_partage(d):
	"""Les lots agent peuvent coexister. La préparation et les traitements de l’écran restent exclusifs."""
	etat = frappe.db.sql("""select modified, etat_traitement from `tabDossier Produit`
		where name=%s lock in share mode""", (d.name,), as_dict=True)
	if not etat or str(etat[0].modified) != str(d.modified) or etat[0].etat_traitement != d.etat_traitement:
		raise ValueError("Le dossier a changé. Relisez sa préparation.")


def _verrouiller(ligne):
	# Ligne enfant existante même pour une toute première version. Ne jamais bloquer les autres variantes.
	try:
		article = frappe.db.get_value("Dossier Produit Variante", ligne.name, "article", for_update=True, wait=False)
	except frappe.QueryTimeoutError:
		raise ValueError("Une écriture de cette variante est en cours. Relisez le suivi avant de reprendre.") from None
	if article != ligne.article:
		raise ValueError("Cette sélection a changé. Relisez le dossier.")


def _specificites(d, demande, ligne, contenu_mere, categories):
	a = ligne["info"]["name"]
	rubriques, tableau = V.partie_commune(contenu_mere, a, d.article)
	data = demande["specificites"]
	if not isinstance(data, dict):
		raise ValueError("Les spécificités attendues forment un objet.")
	spec = V.normaliser_specificites(data, a, ligne["photos"],
		[attr["nom"] for attr in ligne["info"]["attributs"]], rubriques, tableau, categories,
		modele={"caracteristiques": tableau} if d.get("variante_modele") else None, agent=True)
	for champ in ("titre", "sous_titre", "points_cles"):
		if champ in data:
			spec[champ] = data[champ]
	if "legendes" in data:
		legendes = data["legendes"]
		if not isinstance(legendes, list) or len(legendes) != len(ligne["photos"]):
			raise ValueError("Donnez une légende par photo de la variante.")
		spec["legendes"] = {p["empreinte"]: texte for p, texte in zip(ligne["photos"], legendes)}
	return spec


def _reprendre_apres_validation(d, v, p, appliquer, cache):
	"""Nouvelle version immuable. Ne changer que la filiation et le point automatique de la mère."""
	m, a = p["mere"], v.variante
	ligne = p["lignes"][a]
	ctx = json.loads(v.contexte_json)
	fiche = ctx["fiche_variante"]
	avant = V.base_variante(m.name, False, ligne["empreinte_specifiques"], p["logo_galerie"], d.get("format_fiche"))
	if (m.statut != "Validé" or v.version_mere != m.name or fiche.get("mere_validee") is not False
			or S.empreinte(avant) != v.empreinte_variante or v.statut != "Brouillon"
			or service.document(m.name).empreinte_context != S.empreinte(redaction.contexte_fiche(d))
			or service.presentation_actuelle(ctx, d, V.GENRE, a) != ctx):
		raise ValueError("D’autres données ont changé. Relisez le dossier puis actualisez la variante.")
	fiche["mere_validee"] = True
	contenu = json.loads(v.contenu_json)
	contenu["points_a_verifier"] = [t for t in contenu["points_a_verifier"] if t != V.point_mere(m.numero)]
	return _version(d, ctx, contenu, v, v.name, appliquer, ctx["redaction_agent"].get("justifications"), cache,
		verrou_variante=True, variante=a, version_mere=m.name, empreinte_variante=ligne["empreinte"])


def _variante(d, demande, p, mere, fiches, categories, appliquer, cache):
	a = demande["code"]
	if not isinstance(a, str) or a not in p["lignes"]:
		raise ValueError("Sélectionnez une variante active de ce dossier.")
	ligne = p["lignes"][a]
	if appliquer:
		_verrouiller(next(r for r in d.variantes if r.article == a))
	if ligne["protegee"]:
		raise ValueError("La variante modèle est protégée.")
	if demande.get("reprendre") == 1:
		if set(demande) != {"code", "reprendre"}:
			raise ValueError("Reprenez le PDF avec code et reprendre uniquement.")
		if a not in fiches:
			raise ValueError("Rédigez d’abord la fiche à jour de cette variante.")
		v = service.document(fiches[a].name, "write" if appliquer else "read")
		if not json.loads(v.contexte_json).get("redaction_agent"):
			raise ValueError("Cette fiche n’a pas été rédigée par l’agent.")
		if v.empreinte_variante != ligne["empreinte"]:
			return _reprendre_apres_validation(d, v, p, appliquer, cache)
		return dict(code=a, applique=bool(appliquer), identique=True, document=v.name, numero=v.numero,
			statut=v.statut, pdf_pret=bool(v.pdf))
	if ("contenu" in demande) == ("specificites" in demande):
		raise ValueError("Donnez soit specificites, soit contenu complet.")
	ctx_mere, contenu_mere = mere
	if not any(v["name"] == a for v in ctx_mere.get("variantes", [])):
		raise ValueError("Recréez la fiche du produit en y incluant cette variante.")
	spec = _specificites(d, demande, ligne, contenu_mere, categories) if "specificites" in demande else None
	ctx, contenu, liens = V.preparer_fiche(d, p, a, ctx_mere, contenu_mere, spec, complet=demande.get("contenu"))
	return _version(d, ctx, contenu, fiches.get(a), demande.get("precedente"), appliquer,
		demande.get("justifications"), cache, verrou_variante=True, **liens)


def _lot(d, variantes, appliquer):
	if not d.name:
		raise ValueError("Créez la fiche du produit avant ses variantes.")
	if not isinstance(variantes, list) or not 1 <= len(variantes) <= 50:
		raise ValueError("Donnez de 1 à 50 variantes par envoi.")
	codes = [v.get("code") if isinstance(v, dict) else None for v in variantes]
	if any(not isinstance(a, str) or not a for a in codes) or len(set(codes)) != len(codes):
		raise ValueError("Indiquez un code distinct par variante.")
	selection = {r.article for r in d.variantes}
	demandes = [a for a in codes if a in selection]
	p, erreurs = gamme_agent.preparer_plan(d, demandes)
	if not p["mere"]:
		raise ValueError("Créez d’abord la fiche du produit.")
	m = service.document(p["mere"].name)
	mere = (json.loads(m.contexte_json), json.loads(m.contenu_json))
	fiches = V.dernieres_fiches(d.name)
	categories = service.categories_caracteristiques(d)
	# Tout préparer (y compris les lectures PDF) avant la première allocation de série DOC-P.
	# La série Frappe reste verrouillée jusqu’au commit. Seules les insertions doivent attendre.
	prets, cache, resultats = [], {}, []
	for demande in variantes:
		try:
			if demande["code"] in erreurs:
				raise ValueError(erreurs[demande["code"]])
			r = _variante(d, demande, p, mere, fiches, categories, appliquer, cache)
			if not appliquer:
				r.pop("contenu", None)
		except Exception as exc:
			r = dict(code=demande["code"], applique=False, erreur=traitement.message_echec(exc, "variante")[:500])
		prets.append(r)
	for code, r in zip(codes, prets):
		if callable(r):
			frappe.db.savepoint("variante_agent")
			try:
				r = r()
			except Exception as exc:
				frappe.db.rollback(save_point="variante_agent")
				r = dict(code=code, applique=False, erreur=traitement.message_echec(exc, "variante")[:500])
		if appliquer and code in selection:
			gamme_agent.memoriser(d.name, code, fiches.get(code), r)
		resultats.append(r)
	pdf = [r["document"] for r in resultats if r["applique"] and not r["pdf_pret"] and r["statut"] == "Brouillon"]
	if pdf:
		pdf_agent.demander(pdf)
	return dict(dossier=d.name, mere=m.name, variantes=resultats, pdf_demandes=pdf)
