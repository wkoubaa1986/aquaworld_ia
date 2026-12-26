"""Brouillons français rédigés par le client MCP, sans appel de génération du site."""

import json

import frappe
from frappe.utils import get_datetime, now_datetime

from . import constats, contexte as C, redaction, service, structure as S, traitement, variantes as V


def _version(d, ctx, contenu, derniere, precedente, appliquer, justifications=None, cache=None, **liens):
	contenu = S.normaliser(contenu, ctx)
	for rubrique in contenu["sections"]:
		if rubrique.get("image"):
			C.fichier_lisible(rubrique["image"])
	bilan = constats.examiner(contenu, ctx, d.get("consignes_variantes"), justifications=justifications, cache=cache)
	retenues = [{k: p[k] for k in ("endroit", "valeur", "source")} | {"raison": p["justification"]} for p in bilan["leves"]]
	trace = {"auteur": "agent", "compte": frappe.session.user, "justifications": retenues, **bilan}
	ctx = dict(ctx, redaction_agent=trace)
	if not liens.get("variante"):
		ctx["correction_humaine"] = True
	avant = service.document(derniere.name) if derniere else None
	identique = bool(avant and avant.empreinte_context == S.empreinte(S.contexte_version(ctx))
		and json.loads(avant.contenu_json) == contenu
		and (json.loads(avant.contexte_json).get("redaction_agent") or {}).get("justifications") == retenues
		and (avant.variante or "") == (liens.get("variante") or "")
		and (avant.empreinte_variante or "") == (liens.get("empreinte_variante") or ""))
	resultat = dict(applique=bool(appliquer), dossier=d.name, precedente=avant.name if avant else None,
		identique=identique, code=liens.get("variante") or d.article, **bilan)
	if not appliquer:
		return dict(resultat, contenu=contenu)
	if identique:
		v = avant
	else:
		if precedente != resultat["precedente"]:
			raise ValueError("La fiche a changé. Relisez la dernière version et indiquez son nom dans precedente.")
		if avant:
			avant.check_permission("write")
		if not d.name:
			d.insert()
			resultat["dossier"] = d.name
		v = service.nouvelle_version(d.name, V.GENRE, contenu, ctx, **liens)
	return dict(resultat, document=v.name, numero=v.numero, statut=v.statut, pdf_pret=bool(v.pdf))


def enregistrer(code, contenu=None, precedente=None, appliquer=0, variantes=None, justifications=None):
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
			d = service.dossier(d.name, "write", True)
			if (d.etat_traitement in ("En attente", "En cours") and d.debut_traitement
					and (now_datetime() - get_datetime(d.debut_traitement)).total_seconds() < 3900):
				raise ValueError("Un traitement est en cours sur le dossier. Suivez-le avant de reprendre.")
		else:
			frappe.has_permission(C.DOSSIER, "create", throw=True)
	if variantes is not None:
		return _lot(d, variantes, appliquer)
	mere = V.mere_courante(d.name) if d.name else None
	return _version(d, redaction.contexte_fiche(d), contenu, mere, precedente, appliquer, justifications)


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


def _variante(d, demande, p, mere, fiches, categories, appliquer, cache):
	a = demande["code"]
	if not isinstance(a, str) or a not in p["lignes"]:
		raise ValueError("Sélectionnez une variante active de ce dossier.")
	ligne = p["lignes"][a]
	if ligne["protegee"]:
		raise ValueError("La variante modèle est protégée.")
	if ("contenu" in demande) == ("specificites" in demande):
		raise ValueError("Donnez soit specificites, soit contenu complet.")
	ctx_mere, contenu_mere = mere
	if not any(v["name"] == a for v in ctx_mere.get("variantes", [])):
		raise ValueError("Recréez la fiche du produit en y incluant cette variante.")
	spec = _specificites(d, demande, ligne, contenu_mere, categories) if "specificites" in demande else None
	ctx, contenu, liens = V.preparer_fiche(d, p, a, ctx_mere, contenu_mere, spec, complet=demande.get("contenu"))
	return _version(d, ctx, contenu, fiches.get(a), demande.get("precedente"), appliquer,
		demande.get("justifications"), cache, **liens)


def _lot(d, variantes, appliquer):
	if not d.name:
		raise ValueError("Créez la fiche du produit avant ses variantes.")
	if not isinstance(variantes, list) or not 1 <= len(variantes) <= 50:
		raise ValueError("Donnez de 1 à 50 variantes par envoi.")
	codes = [v.get("code") if isinstance(v, dict) else None for v in variantes]
	if any(not isinstance(a, str) or not a for a in codes) or len(set(codes)) != len(codes):
		raise ValueError("Indiquez un code distinct par variante.")
	selection = {r.article for r in d.variantes}
	p = V.plan(d, [a for a in codes if a in selection])
	if not p["mere"]:
		raise ValueError("Créez d’abord la fiche du produit.")
	m = service.document(p["mere"].name)
	mere = (json.loads(m.contexte_json), json.loads(m.contenu_json))
	fiches = V.dernieres_fiches(d.name)
	categories = service.categories_caracteristiques(d)
	resultats, cache = [], {}
	for demande in variantes:
		if appliquer:
			frappe.db.savepoint("variante_agent")
		try:
			r = _variante(d, demande, p, mere, fiches, categories, appliquer, cache)
			# Le contenu commun complet se lit par version. Garder la réponse du lot compacte.
			r.pop("contenu", None)
		except Exception as exc:
			if appliquer:
				frappe.db.rollback(save_point="variante_agent")
			r = dict(code=demande["code"], applique=False, erreur=traitement.message_echec(exc, "variante")[:500])
		resultats.append(r)
	pdf = [r["document"] for r in resultats if r["applique"] and not r["pdf_pret"] and r["statut"] == "Brouillon"]
	if pdf:
		frappe.enqueue("aquaworld_ia.documents_produit.agent.composer_lot", queue="long", timeout=3600,
			enqueue_after_commit=True, dossier=d.name, documents=pdf, utilisateur=frappe.session.user)
	return dict(dossier=d.name, mere=m.name, variantes=resultats, pdf_demandes=pdf)


def composer_lot(dossier, documents, utilisateur):
	from . import latex

	precedent = frappe.session.user
	try:
		frappe.set_user(utilisateur)
		for nom in documents:
			try:
				v = service.document(nom, "write")
				if v.dossier == dossier and v.statut == "Brouillon" and not v.pdf:
					latex.generer_pdf(v)
					frappe.db.commit()
			except Exception:
				frappe.db.rollback()
				frappe.log_error(title="PDF de variante " + nom, message=frappe.get_traceback())
	finally:
		frappe.set_user(precedent)
