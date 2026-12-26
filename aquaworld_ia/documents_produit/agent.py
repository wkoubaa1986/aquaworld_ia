"""Brouillons français rédigés par le client MCP, sans appel de génération du site."""

import json

import frappe
from frappe.utils import get_datetime, now_datetime

from . import contexte as C, redaction, service, structure as S, variantes as V


def _version(d, ctx, contenu, derniere, precedente, appliquer, **liens):
	contenu = S.normaliser(contenu, ctx)
	for rubrique in contenu["sections"]:
		if rubrique.get("image"):
			C.fichier_lisible(rubrique["image"])
	trace = {"auteur": "agent", "compte": frappe.session.user}
	ctx = dict(ctx, redaction_agent=trace)
	if not liens.get("variante"):
		ctx["correction_humaine"] = True
	avant = service.document(derniere.name) if derniere else None
	identique = bool(avant and avant.empreinte_context == S.empreinte(S.contexte_version(ctx))
		and json.loads(avant.contenu_json) == contenu
		and json.loads(avant.contexte_json).get("redaction_agent")
		and (avant.variante or "") == (liens.get("variante") or "")
		and avant.empreinte_variante == liens.get("empreinte_variante"))
	resultat = dict(applique=bool(appliquer), dossier=d.name, precedente=avant.name if avant else None,
		identique=identique, code=liens.get("variante") or d.article)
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


def enregistrer(code, contenu, precedente=None, appliquer=0):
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
	mere = V.mere_courante(d.name) if d.name else None
	return _version(d, redaction.contexte_fiche(d), contenu, mere, precedente, appliquer)
