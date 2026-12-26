"""Historique privé des résultats. L'état des travaux en cours reste celui du Dossier Produit."""

import json

import frappe
from frappe.utils import get_datetime, now_datetime

from . import service, structure as S, traitement

TABLE = "Rapport Lot Fiches"


def dernier(**filtres):
	ligne = frappe.db.get_value(TABLE, dict(filtres, owner=frappe.session.user),
		["name", "dossier", "rapport"], order_by="creation desc", as_dict=True)
	if ligne and ligne.rapport:
		return json.loads(ligne.rapport)


def conserver(r):
	frappe.db.set_value(TABLE, r["lot"], dict(rapport=json.dumps(r, ensure_ascii=False, default=str),
		jeton_lot=r.get("jeton_lot") if not r["arguments"]["appliquer"] else None))


def occupe(d):
	return (d.etat_traitement in ("En attente", "En cours") and d.debut_traitement
		and (now_datetime() - get_datetime(d.debut_traitement)).total_seconds() < 3900)


def cle_demande(outil, arguments):
	"""La sélection demandée distingue deux simulations ayant les mêmes aperçus."""
	return S.empreinte([outil, arguments])


def ouvrir(d, outil, arguments, cibles, *, differe, **options):
	"""Le demandeur détient le verrou du dossier. Les cibles sont figées avant la mise en file."""
	cle = cle_demande(outil, arguments)
	avant = dernier(dossier=d.name, cle=cle)
	if occupe(d):
		if avant and avant.get("token") == d.token_traitement:
			return avant
		raise ValueError("Un traitement est en cours. Attendez la fin puis relisez le dossier.")
	doc = frappe.get_doc(dict(doctype=TABLE, dossier=d.name, cle=cle))
	doc.flags.rapport_interne = True
	doc.insert(ignore_permissions=True)
	r = dict(lot=doc.name, cle=cle, dossier=d.name, outil=outil, arguments=arguments, cibles=cibles,
		documents=[], etat="En attente", progression=0, **options)
	if avant and arguments["appliquer"]:
		r["reprise_de"] = avant["lot"]
	if differe:
		r["token"] = service.programmer(d, "aquaworld_ia.documents_produit.lots_fiches.executer", lot=doc.name)
		conserver(r)
	return r


def verrou(r):
	if not frappe.db.get_value("User", frappe.session.user, "enabled"):
		raise frappe.PermissionError()
	d = service.dossier(r["dossier"], "write", verrou=True)
	if d.token_traitement != r["token"] or d.etat_traitement not in ("En attente", "En cours"):
		raise ValueError("Ce traitement a été remplacé.")
	return d


def abandonner(r, exc):
	"""Libérer uniquement ce jeton, même après révocation des droits sur le dossier."""
	from . import contexte as C

	token = frappe.db.get_value(C.DOSSIER, r["dossier"], "token_traitement", for_update=True)
	if token == r["token"] and r["etat"] in ("En attente", "En cours"):
		enregistrer(r, "Échec", traitement.message_echec(exc, "lot de fiches")[:500])


def enregistrer(r, etat="En cours", erreur=None):
	fini = etat in ("Terminé", "Échec")
	n, total = len(r["documents"]), len(r["cibles"])
	r.update(etat=etat, progression=100 if fini else min(99, 100 * n // max(1, total)))
	if erreur:
		r["erreur"] = erreur
	conserver(r)
	if "token" in r:
		message = erreur or f'{r["outil"]} · {n}/{total} · lot {r["lot"]}'
		traitement._progres(r["dossier"], r["token"], message, r["progression"], etat)
