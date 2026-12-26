"""Parcours MCP des fiches françaises. Le moteur de documents conserve la maîtrise des versions."""

from collections import Counter
from html import escape
import json

import frappe
from frappe.utils import now_datetime

from . import actualisation, constats, contexte as C, domaines as D, service


def appel(outil, **arguments):
	return dict(outil=outil, arguments=arguments)


def guider(resultat, suite):
	return dict(resultat, suivant=suite["outil"], suite=suite)


def bilan(points, ouverts, *, pret=True):
	bloquants, alertes = constats.trier(ouverts)
	return dict(resume=dict(Counter(p["code"] for p in ouverts)), bloquants=len(bloquants),
		avertissements=len(alertes), points_a_verifier=points, pret_a_valider=bool(pret and not (bloquants or points)))


def commenter(v, outil, lot=None):
	action = outil + (f" · lot {lot}" if lot else "")
	v.add_comment("Comment", text=f"MCP Articles · {escape(action)} · {escape(frappe.session.user)} · {now_datetime()}")


def actualiser_fiche(code=None, document=None, domaines=None, appliquer=0):
	choix = actualisation.selection(domaines, (*actualisation.CHOIX, "donnees"))
	d = actualisation.ouvrir(code, document, appliquer)
	if appliquer:
		C.article_lisible(d.article).check_permission("write")
	r = actualisation.actualiser_fiche(code, document, sorted(choix), appliquer, _dossier=d)
	v = service.document(r["document"])
	if appliquer and not r["identique"]:
		commenter(v, "actualiser_fiche")
	reste = r["domaines_restants"]
	points = json.loads(v.contenu_json).get("points_a_verifier", [])
	r.update(bilan(points, r["constats"], pret=not reste), code=d.article, statut=v.statut)
	if not appliquer and not r["identique"]:
		suite = appel("actualiser_fiche", document=v.name, domaines=sorted(choix), appliquer=1)
	elif set(reste).difference(D.PRESENTATION):
		suite = appel("dossier_redaction", code=d.article)
		r["redaction"] = appel("enregistrer_fiches", code=d.article, precedente=v.name, appliquer=0)
	elif reste:
		suite = appel("actualiser_fiche", document=v.name, appliquer=0)
	elif not r["pret_a_valider"]:
		suite = appel("diagnostiquer_fiche", document=v.name)
	elif v.statut == "Validé" and d.variantes:
		suite = appel("synchroniser_variantes", code=d.article, appliquer=0)
	else:
		suite = appel("apercu_fiche", document=v.name, modele="actuel")
	return guider(r, suite)
