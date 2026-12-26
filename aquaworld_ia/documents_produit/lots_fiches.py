"""Parcours MCP des fiches françaises. Le moteur de documents conserve la maîtrise des versions."""

from collections import Counter
from html import escape
import json

import frappe
from frappe.utils import now_datetime

from . import actualisation, constats, contexte as C, domaines as D, rapports_fiches as R, service
from . import synchronisation as Y, traitement, variantes as V

SYNC = "synchroniser_variantes"
# Mesure DEV sur 45 variantes : 1,2 s pour simuler, 2,2 s pour appliquer.
SEUIL_SYNC = 50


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


def en_attente(r):
	return guider(dict(lot=r["lot"], dossier=r["dossier"], etat=r["etat"], progression=r["progression"],
		total=len(r["cibles"]), applique=bool(r["arguments"]["appliquer"])), appel("suivre_lot_fiches", lot=r["lot"]))


def totaliser(lignes):
	resume = Counter()
	for ligne in lignes:
		resume.update(ligne.get("resume", {}))
	return dict(resume=dict(resume), bloquants=sum(l.get("bloquants", 0) for l in lignes),
		avertissements=sum(l.get("avertissements", 0) for l in lignes),
		pret_a_valider=bool(lignes and all(l.get("pret_a_valider") for l in lignes)))


def synchroniser_variantes(code, variantes=None, domaines=None, appliquer=0):
	choix = sorted(actualisation.selection(domaines, Y.CHOIX))
	d = actualisation.ouvrir(code, None, 0)
	if type(appliquer) is not int or appliquer not in (0, 1):
		raise ValueError("appliquer doit valoir 0 ou 1.")
	if appliquer:
		frappe.has_permission(C.DOCUMENT, "create", throw=True)
		d = service.dossier(d.name, "write", verrou=True)
	cibles = Y.selection(d, variantes)
	if not cibles:
		raise ValueError("Sélectionnez les variantes dans le dossier.")
	mere = V.derniere_validee(d.name)
	if not mere:
		raise ValueError("Validez d’abord la fiche du produit.")
	args = dict(code=code, variantes=variantes or [], domaines=choix, appliquer=appliquer)
	if not appliquer:
		r = dict(arguments=args, cibles=cibles, mere=mere.name, documents=[], dossier=d.name)
	else:
		differe = len(cibles) > SEUIL_SYNC
		r = R.ouvrir(d, SYNC, args, cibles, differe=differe, mere=mere.name)
		if differe:
			return en_attente(r)
	_synchroniser(d, r, cibles)
	if appliquer:
		R.enregistrer(r, "Terminé")
	return resultat_sync(r)


def _synchroniser(d, r, cibles):
	args = r["arguments"]
	mere = V.derniere_validee(d.name)
	if not mere or mere.name != r["mere"]:
		raise ValueError("La fiche mère a changé. Simulez de nouveau la synchronisation.")

	def controler(ligne, v, pret, nouvelle):
		if nouvelle:
			commenter(nouvelle, SYNC, r["lot"])
		contenu = pret[0] if pret else json.loads(v.contenu_json)
		if not pret and ligne["classe"] == "a_jour":
			ligne.update(constats.recalculer(v))
		ouverts = ligne.pop("constats", [])
		ligne.pop("leves", None)
		ligne.pop("changements", None)
		ligne.update(bilan(contenu.get("points_a_verifier", []), ouverts,
			pret=ligne["classe"] != "specificites" and not ligne.get("domaines_restants")
			and (pret or ligne["classe"] == "a_jour")))
		ligne["contradictions"] = [c for c in ouverts if c["code"] == "contradiction_mere"]
		ligne["pdf"] = None if pret else v.pdf
		ligne["gardees"] = sum(row.get("article") == v.variante
			for nature in ("sections", "caracteristiques") for row in contenu[nature])
		if not ligne["pret_a_valider"]:
			ligne["issue"] = appel("diagnostiquer_fiche", document=ligne["document"])

	resultat = Y.synchroniser(d, cibles, set(args["domaines"]), args["appliquer"], bilan=controler)
	for ligne in resultat["variantes"]:
		if ligne.get("erreur"):
			ligne["classe"] = "echec"
			ligne["issue"] = appel("dossier_redaction", code=d.article)
		r["documents"].append(ligne)


def resultat_sync(r):
	args, lignes = r["arguments"], r["documents"]
	refaire = [l["code"] for l in lignes if l["classe"] == "specificites"]
	echecs = [dict(code=l["code"], raison=l.get("erreur") or l.get("raison_actualisation"))
		for l in lignes if l["classe"] in ("echec", "specificites")]
	if not args["appliquer"] and any(not l.get("identique", True) for l in lignes):
		suite = appel(SYNC, **dict(args, appliquer=1))
	elif refaire or echecs:
		suite = appel("dossier_redaction", code=args["code"])
	else:
		selection = dict(variantes=r["cibles"]) if args["variantes"] else dict(toutes=1)
		suite = appel("valider_fiches_lot", code=args["code"], appliquer=0, **selection)
	return guider(dict(lot=r.get("lot"), dossier=r["dossier"], mere=r["mere"], applique=bool(args["appliquer"]),
		variantes=lignes, classes=dict(Counter(l["classe"] for l in lignes)), a_rediger=refaire,
		succes=[l["code"] for l in lignes if l.get("applique")], echecs=echecs,
		inchangees=[l["code"] for l in lignes if l.get("identique") and l["classe"] != "specificites"],
		**totaliser(lignes)), suite)


def executer(name, token, utilisateur, lot):
	"""Entrée de la file longue. Les écritures et le rapport avancent dans la même transaction."""
	frappe.set_user(utilisateur)
	r = R.dernier(name=lot, dossier=name)
	if not r or r.get("token") != token:
		return
	try:
		if not frappe.db.get_value("User", utilisateur, "enabled"):
			raise frappe.PermissionError()
		frappe.only_for(("Assistant Articles", "Item Manager", "System Manager"))
		if r["outil"] == SYNC:
			while len(r["documents"]) < len(r["cibles"]):
				i = len(r["documents"])
				d = R.verrou(r)
				frappe.has_permission(C.DOCUMENT, "create", throw=True)
				_synchroniser(d, r, r["cibles"][i:i + SEUIL_SYNC])
				R.enregistrer(r)
		else:
			raise ValueError("Outil de lot inconnu.")
		R.verrou(r)
		R.enregistrer(r, "Terminé")
	except Exception as exc:
		frappe.db.rollback()
		# Ne pas annoncer les résultats annulés ni écraser un traitement plus récent.
		r = R.dernier(name=lot, dossier=name)
		R.verrou(r)
		R.enregistrer(r, "Échec", traitement.message_echec(exc, "lot de fiches")[:500])
