"""Validation atomique d'une fiche relue par le client MCP. Aucun travail IA ni commit intermédiaire."""

from html import escape
import json
import re

import frappe
from frappe.utils import get_datetime, now_datetime
import pymupdf

from . import synchronisation, apercu, confirmations, constats, contexte as C, gamme_agent, latex, redaction, service, structure as S, variantes as V


def verifier_derniere(d, v):
	if v.langue != "fr":
		if not v.source_fr:
			raise ValueError("La traduction exige une source française validée.")
		derniere = redaction.derniere(d, v.type_document, v.langue, v.variante)
		if not derniere or derniere.name != v.name:
			raise ValueError("Relisez la dernière traduction et son aperçu.")
		return
	if v.type_document == S.TYPES[1]:
		derniere = redaction.derniere(d, v.type_document)
		if v.variante or not derniere or derniere.name != v.name:
			raise ValueError("Relisez le dernier manuel de la gamme et son aperçu.")
		return
	mere = V.mere_courante(d.name)
	if not mere or (not v.variante and mere.name != v.name):
		raise ValueError("Relisez la dernière fiche du produit et son aperçu.")
	if not v.variante:
		return
	if mere.statut != "Validé" and v.version_mere != mere.name:
		mere = V.derniere_validee(d.name)
	if not mere or mere.statut != "Validé":
		raise ValueError("Validez d’abord la fiche du produit, puis reprenez ses variantes avec reprendre=1.")
	derniere = V.dernieres_fiches(d.name).get(v.variante)
	if not derniere or derniere.name != v.name or v.version_mere != mere.name:
		raise ValueError("Relisez la dernière variante de la fiche du produit actuelle.")
	if not synchronisation.mere_compatible(service.document(mere.name), redaction.contexte_fiche(d), v.variante):
		raise ValueError("Actualisez et validez d’abord la fiche du produit. Le dossier a changé.")
	if (json.loads(v.contexte_json).get("fiche_variante") or {}).get("mere_validee") is False:
		raise ValueError("Reprenez la variante avec enregistrer_fiches et reprendre=1 puis relisez son aperçu.")


def _composer(d, v, empreinte, avertissements, rapport=None):
	contenu, ctx = service.contenu_apercu(v, d)
	if contenu["points_a_verifier"] and rapport is None:
		raise ValueError("Résolvez les points à vérifier avant de valider le document. "
			+ constats.suite([{"code": "point"} for _ in contenu["points_a_verifier"]]))
	if contenu != json.loads(v.contenu_json) or ctx != json.loads(v.contexte_json):
		raise ValueError("La présentation a changé. Actualisez le document puis relisez son aperçu.")
	service.verifier_images(contenu, ctx, manuel=v.type_document == S.TYPES[1])
	# Même source que dans apercu_fiche, y compris les octets des images. Seul le PDF final est compilé.
	args = (contenu, ctx, v.langue, v.rtl, v.numero)
	tex, fichiers = latex.preparer(*args, valide=False)
	final, ressources = latex.preparer(*args, valide=True)
	attendue = apercu.empreinte_sources(contenu, ctx, tex, fichiers)
	if rapport is not None:
		definitive = apercu.empreinte_sources(contenu, ctx, final, ressources)
		if rapport.get("finale", definitive) != definitive:
			raise ValueError("Empreinte périmée du PDF final. Refaites la simulation.")
		rapport["finale"] = definitive
		actuelle = definitive if v.statut == "Validé" else attendue
		rapport.update(empreinte=actuelle, points_a_verifier=contenu["points_a_verifier"])
		if empreinte is None:
			empreinte = actuelle
	if (fichiers != ressources or (empreinte != attendue and not (
			v.statut == "Validé" and empreinte == apercu.empreinte_sources(contenu, ctx, final, ressources)))):
		raise ValueError("Empreinte périmée. Relisez apercu_fiche de la version enregistrée avec le modèle actuel.")
	pdf, archive = latex.compiler(final, ressources)
	with pymupdf.open(stream=pdf, filetype="pdf") as lu:
		if rapport is not None:
			rapport.update(pages=len(lu))
		bilan = constats.recalculer(v, len(lu))
	bloquants, alertes = constats.trier(bilan["constats"])
	if rapport is not None:
		rapport.update(constats=bilan["constats"])
	if contenu["points_a_verifier"]:
		raise ValueError("Résolvez les points à vérifier avant de valider le document.")
	if bloquants:
		p = bloquants[0]
		raise ValueError(f"{constats.suite(bloquants)} {p['raison']} {p['solution']}")
	avertissements.extend(alertes)
	return final, pdf, archive


def valider(document, empreinte, type_document=V.GENRE):
	if (not isinstance(document, str) or not document.strip() or not isinstance(empreinte, str)
			or not re.fullmatch("[0-9a-f]{64}", empreinte)):
		raise ValueError("Indiquez le document et l’empreinte de son aperçu actuel.")
	# Même ordre de verrouillage que les créations de versions. Relire le statut après le worker PDF.
	d = service.dossier(service.document(document, "write").dossier, "write", verrou=True)
	if (d.etat_traitement in ("En attente", "En cours") and d.debut_traitement
			and (now_datetime() - get_datetime(d.debut_traitement)).total_seconds() < 3900):
		raise ValueError("Un traitement est en cours. Attendez la fin puis relisez la fiche.")
	return traiter(d, document, empreinte, type_document)


def traiter(d, document, empreinte, type_document=V.GENRE, *, rapport=None, lot=None, precedent=None):
	"""Dossier déjà verrouillé. Seule la simulation interne du lot omet l’empreinte."""
	if empreinte is None and (rapport is None or lot):
		raise ValueError("L’empreinte de l’aperçu est obligatoire.")
	frappe.db.get_value(C.DOCUMENT, document, "name", for_update=True)
	v = service.document(document, "write")
	if (v.dossier != d.name or v.type_document != S.verifier_type(type_document)
			or v.statut not in ("Brouillon", "Validé")):
		raise ValueError("Choisissez une version du type demandé dans ce dossier.")
	if rapport is not None and v.langue != "fr":
		raise ValueError("Choisissez une fiche française.")
	if v.langue == "fr" and (v.variante or rapport is not None):
		C.article_lisible(v.variante or d.article).check_permission("write")
	if rapport is not None:
		rapport.update(code=v.variante or d.article, pdf=v.pdf, version=v.numero)
	verifier_derniere(d, v)
	if (lot and precedent and v.statut == "Validé" and v.pdf and v.pdf == precedent.get("pdf")
			and precedent.get("statut") in ("validé", "déjà validé")):
		# Même lot et même version immuable déjà contrôlée. Pas de nouvelle validation.
		rapport.update(precedent, deja_fait=True)
		return dict(deja_validee=True, pdf=v.pdf)
	avertissements = []
	composition = _composer(d, v, empreinte, avertissements, rapport)
	if empreinte is None:
		return dict(deja_validee=v.statut == "Validé", pdf=v.pdf)
	resultat = dict(document=v.name, code=v.variante or d.article, dossier=d.name, statut="Validé", empreinte=empreinte,
		avertissements=avertissements)
	if v.statut == "Validé":
		return dict(resultat, deja_validee=True, pdf=v.pdf)
	pdf = latex.enregistrer_pdf(v, *composition, valider=True)
	joint = bool(v.variante and v.langue == "fr")
	if joint and not V.joindre_pdf_article(v):
		raise ValueError("Impossible de joindre le PDF à la variante. Validation annulée.")
	if joint:
		gamme_agent.oublier(d.name, v.variante)
	compte, date = frappe.session.user, str(now_datetime())
	message = f"Validation par l’agent MCP Articles · {escape(compte)} · {date} · aperçu {empreinte}"
	if lot:
		message += f" · valider_fiches_lot · lot {escape(lot)}"
	for note in (confirmations.note_validation(v), constats.note(avertissements)):
		if note:
			message += "<br>" + note
	v.add_comment("Comment", text=message)
	return dict(resultat, deja_validee=False, agent="MCP Articles", compte=compte, date=date,
		pdf=pdf["pdf"], pages=pdf["pages"], joint=joint)
