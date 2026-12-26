"""Parcours MCP des fiches françaises. Le moteur de documents conserve la maîtrise des versions."""

from collections import Counter
from html import escape
import json
import re
from time import monotonic

import frappe
from frappe.utils import now_datetime

from . import actualisation, constats, contexte as C, domaines as D, rapports_fiches as R, service
from . import synchronisation as Y, traitement, variantes as V, validation_agent, structure as S

SYNC = "synchroniser_variantes"
VALIDER = "valider_fiches_lot"
PDF = "regenerer_pdf_lot"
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
	r.update(bilan(points, r["constats"], pret=not reste), code=d.article, statut=v.statut,
		deja_fait=bool(appliquer and r["identique"]))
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
	synthese = totaliser(r["documents"])
	synthese["pret_a_valider"] = False
	return guider(dict(lot=r["lot"], dossier=r["dossier"], etat=r["etat"], progression=r["progression"],
		total=len(r["cibles"]), applique=bool(r["arguments"]["appliquer"]), **synthese),
		appel("suivre_lot_fiches", lot=r["lot"]))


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
	if attente := Y.attente_mere(d):
		return attente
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
		ligne["deja_fait"] = bool(args["appliquer"] and ligne["classe"] == "a_jour")
		ligne["gardees"] = sum(row.get("article") == v.variante
			for nature in ("sections", "caracteristiques") for row in contenu[nature])
		if not ligne["pret_a_valider"]:
			ligne["issue"] = appel("diagnostiquer_fiche", document=ligne["document"])

	resultat = Y.synchroniser(d, cibles, set(args["domaines"]), args["appliquer"], bilan=controler)
	if "mere_en_attente" in resultat:
		raise ValueError("Une nouvelle fiche du produit attend sa validation. Relisez son diagnostic.")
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
	if not r or r.get("token") != token or r["etat"] not in ("En attente", "En cours"):
		return
	try:
		frappe.only_for(("Assistant Articles", "Item Manager", "System Manager"))
		# La file longue limite chaque tâche à une heure. Garder du temps pour finir
		# une compilation, puis continuer le même rapport avec un nouveau jeton natif.
		limite = monotonic() + 2700
		if r["outil"] == SYNC:
			while len(r["documents"]) < len(r["cibles"]) and monotonic() < limite:
				i = len(r["documents"])
				d = R.verrou(r)
				frappe.has_permission(C.DOCUMENT, "create", throw=True)
				_synchroniser(d, r, r["cibles"][i:i + SEUIL_SYNC])
				R.enregistrer(r)
		elif r["outil"] == PDF:
			_regenerer(r, limite)
		elif r["outil"] == VALIDER:
			_valider(r, limite)
		else:
			raise ValueError("Outil de lot inconnu.")
		d = R.verrou(r)
		if len(r["documents"]) < len(r["cibles"]):
			r["token"] = service.programmer(d, "aquaworld_ia.documents_produit.lots_fiches.executer", lot=lot)
			R.enregistrer(r, "En attente")
			return
		R.enregistrer(r, "Terminé")
	except Exception as exc:
		frappe.db.rollback()
		# Ne pas annoncer les résultats annulés ni écraser un traitement plus récent.
		r = R.dernier(name=lot, dossier=name)
		if r and r.get("token") == token:
			R.abandonner(r, exc)


def _liste(valeur):
	if (not isinstance(valeur, list) or not 1 <= len(valeur) <= 250
			or any(not isinstance(n, str) or not n.strip() for n in valeur) or len(set(valeur)) != len(valeur)):
		raise ValueError("Donnez de 1 à 250 identifiants distincts.")
	return valeur


def dossier_documents(documents):
	"""Le premier document accessible détermine le dossier. Les autres seront contrôlés un à un."""
	for nom in _liste(documents):
		try:
			return service.document(nom, "write").dossier
		except (frappe.DoesNotExistError, frappe.PermissionError):
			continue
	raise frappe.PermissionError()


def _selection(code, variantes, toutes, documents, appliquer):
	for valeur in (toutes, appliquer):
		if type(valeur) is not int or valeur not in (0, 1):
			raise ValueError("toutes et appliquer doivent valoir 0 ou 1.")
	if documents is not None:
		if code is not None or variantes is not None or toutes:
			raise ValueError("Indiquez les documents seuls ou un produit et ses variantes.")
		nom = dossier_documents(documents)
		args = dict(documents=sorted(documents))
	else:
		if bool(toutes) == (variantes is not None):
			raise ValueError("Indiquez une liste de variantes ou toutes=1.")
		nom = actualisation.ouvrir(code, None, 0).name
		args = dict(code=code, toutes=1) if toutes else dict(code=code, variantes=sorted(_liste(variantes)))
	return service.dossier(nom, "write", verrou=True), args


def _cibles(d, args, avec_mere=False):
	if "documents" in args:
		# Ne pas communiquer les références des versions sans droit d'accès.
		cibles = []
		for nom in args["documents"]:
			try:
				v = service.document(nom, "write")
				mere = v.dossier == d.name and not v.variante and v.type_document == V.GENRE and v.langue == "fr"
			except (frappe.DoesNotExistError, frappe.PermissionError):
				mere = False
			cibles.append(dict(document=nom, mere=mere))
		return sorted(cibles, key=lambda x: not x["mere"])
	selection = {r.article for r in d.variantes}
	codes = args.get("variantes") or sorted(selection)
	fiches = V.dernieres_fiches(d.name)
	resultat = []
	if avec_mere and (mere := V.mere_courante(d.name)):
		resultat.append(dict(document=mere.name, mere=True))
	for a in codes:
		fiche = fiches.get(a) if a in selection else None
		resultat.append(dict(code=a, document=fiche.name if fiche else None))
	if not resultat:
		raise ValueError("Sélectionnez des fiches dans le dossier.")
	return resultat


def jeton(lignes):
	return S.empreinte([[l["document"], l.get("empreinte")] for l in lignes])


def valider_fiches_lot(code=None, variantes=None, toutes=0, documents=None, appliquer=0, jeton_lot=None):
	d, args = _selection(code, variantes, toutes, documents, appliquer)
	if attente := Y.attente_mere(d, args):
		return attente
	attendus = []
	if appliquer:
		if not isinstance(jeton_lot, str) or not re.fullmatch("[0-9a-f]{64}", jeton_lot):
			raise ValueError("Simulez valider_fiches_lot puis reprenez son jeton_lot.")
		cle = R.cle_demande(VALIDER, dict(args, appliquer=0))
		sim = R.dernier(dossier=d.name, jeton_lot=jeton_lot, cle=cle)
		if (not sim or sim["outil"] != VALIDER or sim["etat"] != "Terminé"
				or sim["arguments"] != dict(args, appliquer=0) or jeton(sim["documents"]) != jeton_lot):
			raise ValueError("Jeton de lot inconnu pour cette sélection. Refaites la simulation.")
		cibles = sim["cibles"]
		attendus = sim["documents"]
		args["jeton_lot"] = jeton_lot
	else:
		if jeton_lot is not None:
			raise ValueError("Omettez jeton_lot pour simuler.")
		cibles = _cibles(d, args)
	r = R.ouvrir(d, VALIDER, dict(args, appliquer=appliquer), cibles, differe=True, attendus=attendus)
	return en_attente(r)


def _refus(ligne, exc, d):
	raison = traitement.message_echec(exc, "fiche")[:500]
	if isinstance(exc, frappe.PermissionError):
		ligne.clear()
		ligne.update(document=None)
	nom = ligne.get("document")
	issue = appel("diagnostiquer_fiche", document=nom) if nom else appel("dossier_redaction", code=d.article)
	ligne.update(statut="refusé", admissible=False, raison=raison, issue=issue)


def _valider(r, limite):
	appliquer = r["arguments"]["appliquer"]
	precedent = R.dernier(name=r["reprise_de"], dossier=r["dossier"]) if r.get("reprise_de") else None
	faits = {l["document"]: l for l in precedent["documents"]} if precedent else {}
	for i in range(len(r["documents"]), len(r["cibles"])):
		if monotonic() >= limite:
			return
		d = R.verrou(r)
		if Y.attente_mere(d, r["arguments"]):
			raise ValueError("Une nouvelle fiche du produit attend sa validation. Relisez son diagnostic.")
		cible = r["cibles"][i]
		attendu = r["attendus"][i] if appliquer else {}
		if appliquer and not attendu["admissible"]:
			r["documents"].append(attendu)
			R.enregistrer(r)
			continue
		ligne = dict(document=cible["document"], pages=None, empreinte=None)
		frappe.db.savepoint("valider_fiche")
		try:
			if not cible["document"]:
				ligne["code"] = cible["code"]
				raise ValueError("Variante hors sélection ou sans fiche. Relisez le dossier de rédaction.")
			if appliquer:
				ligne["finale"] = attendu["finale"]
			b = validation_agent.traiter(d, cible["document"], attendu.get("empreinte"),
				rapport=ligne, lot=r["lot"] if appliquer else None, precedent=faits.get(cible["document"]))
			ligne.update(admissible=True, pdf=b["pdf"], statut="déjà validé" if b["deja_validee"]
				else "validé" if appliquer else "admissible")
		except Exception as exc:
			frappe.db.rollback(save_point="valider_fiche")
			_refus(ligne, exc, d)
		if not ligne.get("deja_fait"):
			ouverts = ligne.pop("constats", [])
			synthese = bilan(ligne.get("points_a_verifier", []), ouverts, pret=ligne["admissible"])
			ligne.update(synthese, alertes=constats.trier(ouverts)[1])
			if ligne.get("points_a_verifier"):
				ligne["resume"]["point"] = len(ligne["points_a_verifier"])
		r["documents"].append(ligne)
		R.enregistrer(r)
	if not appliquer:
		r["jeton_lot"] = jeton(r["documents"])


def resultat_documents(r):
	lignes, args = r["documents"], r["arguments"]
	refus = [l for l in lignes if l["statut"] == "refusé"]
	if r["outil"] == PDF and not args["appliquer"] and any(l["statut"] == "à régénérer" for l in lignes):
		suite = appel(PDF, **dict(args, appliquer=1))
	elif r.get("jeton_lot") and any(l["admissible"] for l in lignes):
		suite = appel(VALIDER, **dict(args, appliquer=1, jeton_lot=r["jeton_lot"]))
	elif refus:
		suite = refus[0]["issue"]
	else:
		suite = appel("suivre_documents_produit", dossiers=[r["dossier"]], gamme=1)
	return guider(dict(lot=r["lot"], dossier=r["dossier"], applique=bool(args["appliquer"]),
		jeton_lot=r.get("jeton_lot"), documents=lignes, totaux=dict(Counter(l["statut"] for l in lignes)),
		succes=[l["document"] for l in lignes if l["statut"] != "refusé"],
		echecs=[dict(document=l["document"], raison=l["raison"], issue=l["issue"]) for l in refus],
		**totaliser(lignes)), suite)


def regenerer_pdf_lot(code=None, variantes=None, toutes=0, documents=None, appliquer=0):
	d, args = _selection(code, variantes, toutes, documents, appliquer)
	cibles = _cibles(d, args, avec_mere=bool(toutes))
	return en_attente(R.ouvrir(d, PDF, dict(args, appliquer=appliquer), cibles, differe=True))


def _regenerer(r, limite):
	from concurrent.futures import ThreadPoolExecutor
	from . import pdf_agent

	appliquer = r["arguments"]["appliquer"]
	with ThreadPoolExecutor(max_workers=pdf_agent.PARALLELE) as pool:
		while len(r["documents"]) < len(r["cibles"]):
			if monotonic() >= limite:
				return
			i = len(r["documents"])
			cibles = r["cibles"][i:i + pdf_agent.PARALLELE]
			travaux = pdf_agent.preparer_lot(R.verrou(r), cibles, pool)
			frappe.db.commit()
			for cible, travail in zip(cibles, travaux):
				ligne = dict(document=cible["document"], code=cible.get("code"))
				d = R.verrou(r)
				frappe.db.savepoint("regenerer_pdf")
				try:
					v, pages, identique = pdf_agent.terminer(d, ligne["document"], travail, appliquer)
					if appliquer and not identique:
						commenter(v, PDF, r["lot"])
					ligne.update(document=v.name, code=v.variante or d.article, pdf=v.pdf, pages=pages,
						deja_fait=bool(identique and appliquer),
						identique=identique, statut_fiche=v.statut,
						statut="inchangé" if identique else "régénéré" if appliquer else "à régénérer")
					points = json.loads(v.contenu_json).get("points_a_verifier", [])
					try:
						ouverts = constats.recalculer(v, pages)["constats"]
					except (ValueError, frappe.ValidationError, frappe.DoesNotExistError) as exc:
						# Une version historique peut être recomposée même si elle n’est plus validable.
						ouverts = [constats.constat("actualisation", "document", v.name,
							traitement.message_echec(exc, "diagnostic"), "Relisez la dernière version.")]
						ligne["issue"] = appel("diagnostiquer_fiche", document=v.name)
					ligne.update(bilan(points, ouverts))
				except Exception as exc:
					frappe.db.rollback(save_point="regenerer_pdf")
					ligne.pop("pdf", None)
					_refus(ligne, exc, d)
				r["documents"].append(ligne)
				R.enregistrer(r)


def _relire(d, ligne):
	"""Les droits de lecture peuvent changer entre le travail et la consultation du rapport."""
	nom = ligne.get("document")
	if not nom:
		return
	try:
		v = service.document(nom)
		if v.dossier != d.name:
			raise frappe.PermissionError()
		if v.variante:
			C.article_lisible(v.variante)
	except (frappe.DoesNotExistError, frappe.PermissionError):
		ligne.clear()
		_refus(ligne, frappe.PermissionError(), d)
		ligne.update(classe="echec", code=None, erreur=ligne["raison"])


def suivre_lot_fiches(lot=None, code=None, *, suivi=None):
	if (lot is None) == (code is None) or (lot is not None and (not isinstance(lot, str) or not lot.strip())):
		raise ValueError("Donnez le lot ou le code du produit.")
	if code is not None:
		d = actualisation.ouvrir(code, None, 0)
		r = R.dernier(dossier=d.name)
		if not r and (attente := Y.attente_mere(d)):
			return attente
	else:
		r = R.dernier(name=lot)
	if not r:
		raise ValueError("Aucun lot accessible pour ce compte.")
	d = service.dossier(r["dossier"])
	for ligne in r["documents"]:
		_relire(d, ligne)
	resultat = resultat_sync(r) if r["outil"] == SYNC else resultat_documents(r)
	if r["outil"] == SYNC:
		resultat["documents"] = [{k: l.get(k) for k in ("code", "document", "pdf")} for l in r["documents"]]
	etat = r["etat"]
	resultat.update(outil=r["outil"], progression=r["progression"], traites=len(r["documents"]), total=len(r["cibles"]))
	if "reprise_de" in r:
		resultat["reprise_de"] = r["reprise_de"]
	if etat in ("En attente", "En cours"):
		if d.token_traitement != r.get("token") or not R.occupe(d):
			etat = "Échec"
			r["erreur"] = "Traitement interrompu ou remplacé. Reprenez le même appel."
		else:
			# Utiliser l’état natif seulement pour le traitement auquel appartient le jeton.
			natif = suivi(d.name) if suivi else service.etat(d.name)
			resultat.update(progression=natif["progression"], message=natif.get("message_traitement"))
			resultat = guider(resultat, appel("suivre_lot_fiches", lot=r["lot"]))
	if etat == "Échec":
		resultat["erreur"] = r.get("erreur")
		resultat = guider(resultat, appel(r["outil"], **r["arguments"]))
	if etat != "Terminé":
		resultat["pret_a_valider"] = False
	if attente := Y.attente_mere(d):
		# Les totaux et les liens appartiennent au rapport historique. Seule la suite
		# dépend de la mère aujourd'hui en attente.
		resultat = guider(dict(mere_en_attente=attente["mere_en_attente"], **resultat, etat=etat), attente["suite"])
		resultat["pret_a_valider"] = False
	suite = resultat.pop("suite")
	return dict(resultat, etat=etat, suite=suite)
