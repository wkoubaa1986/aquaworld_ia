"""File des PDF de variantes. Les threads ne reçoivent que du LaTeX et des octets."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import frappe

from . import contexte as C, latex, service, traitement, variantes as V

PARALLELE = 3


def demander(documents):
	for nom in documents:
		frappe.db.set_value(C.DOCUMENT, nom, {"pdf_agent_demande_par": frappe.session.user,
			"pdf_agent_erreur": ""}, update_modified=False)
	if documents:
		_programmer()


def _programmer():
	frappe.enqueue("aquaworld_ia.documents_produit.pdf_agent.traiter", queue="long", timeout=3600,
		enqueue_after_commit=True)


def _attente():
	return frappe.get_all(C.DOCUMENT, filters={"pdf_agent_demande_par": ["is", "set"]},
		fields=["name", "pdf_agent_demande_par"], order_by="creation, name", limit_page_length=PARALLELE)


def _brouillon(nom, utilisateur, verrou=False):
	frappe.set_user(utilisateur)
	if verrou:
		frappe.db.get_value(C.DOCUMENT, nom, "name", for_update=True)
	if not frappe.db.get_value("User", utilisateur, "enabled"):
		raise frappe.PermissionError()
	v = service.document(nom, "write")
	if v.pdf_agent_demande_par != utilisateur:
		raise ValueError("La demande de PDF a changé.")
	if v.type_document != V.GENRE or not v.variante or not json.loads(v.contexte_json).get("redaction_agent"):
		raise ValueError("Une variante rédigée par l’agent est requise.")
	C.article_lisible(v.variante)
	return v if not v.pdf and v.statut == "Brouillon" else None


def _fin(nom, utilisateur, erreur="", pages=None):
	champs = {"pdf_agent_demande_par": "", "pdf_agent_erreur": erreur[:500]}
	if pages is not None:
		champs["pdf_agent_pages"] = pages
	frappe.db.set_value(C.DOCUMENT, {"name": nom, "pdf_agent_demande_par": utilisateur}, champs, update_modified=False)
	frappe.db.commit()


def _echec(nom, utilisateur, exc):
	frappe.db.rollback()
	_fin(nom, utilisateur, traitement.message_echec(exc, "PDF de variante"))


def _composer(lignes, pool):
	travaux = []
	for ligne in lignes:
		nom, utilisateur = ligne.name, ligne.pdf_agent_demande_par
		try:
			v = _brouillon(nom, utilisateur)
			if not v:
				_fin(nom, utilisateur)
				continue
			tex, fichiers = latex.preparer(json.loads(v.contenu_json), json.loads(v.contexte_json), v.langue, v.rtl, v.numero)
			travaux.append((nom, utilisateur, tex, pool.submit(latex.compiler, tex, fichiers)))
		except Exception as exc:
			_echec(nom, utilisateur, exc)
	# Ne conserver ni instantané de lecture, ni verrou pendant XeLaTeX.
	frappe.db.commit()
	for nom, utilisateur, tex, compilation in travaux:
		try:
			pdf, archive = compilation.result()
			v = _brouillon(nom, utilisateur, verrou=True)
			pages = latex.enregistrer_pdf(v, tex, pdf, archive)["pages"] if v else None
			_fin(nom, utilisateur, pages=pages)
		except Exception as exc:
			_echec(nom, utilisateur, exc)


def traiter():
	"""Un seul travailleur long compose les paquets en attente du site, même issus d’appels simultanés."""
	verrou = frappe.cache.lock(frappe.cache.make_key("pdf-fiches-agent"), timeout=3650, blocking=False)
	if not verrou.acquire():
		return
	precedent = frappe.session.user
	fin = time.monotonic() + 3000
	try:
		with ThreadPoolExecutor(max_workers=PARALLELE) as pool:
			while time.monotonic() < fin and (lignes := _attente()):
				_composer(lignes, pool)
	finally:
		frappe.set_user(precedent)
		verrou.release()
	# Un autre appel peut avoir déposé un paquet entre la dernière lecture et la libération.
	frappe.db.commit()
	if _attente():
		_programmer()
