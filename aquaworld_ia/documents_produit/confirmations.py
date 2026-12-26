"""Preuves humaines du dossier, hors du contenu et des empreintes des versions."""

import json
import re

import frappe
from frappe.utils import now_datetime

from . import plan, structure as S

TABLE = "Confirmation Fiche Produit"
TECHNIQUES = {"guest", "articles.chatgpt@aquaworld.local", "assistant.chatgpt@aquaworld.local"}
ACTIF, REMPLACE = "En vigueur", "Remplacée"
INCONNU = "inconnu (avant le suivi)"
CONFIRMABLES = {"nombre_absent", "source_inconnue", "confirmation_perimee"}
NOMS = {"sections": "titre", "caracteristiques": "nom"}
_DATE = r"\d{2}/\d{2}/\d{4}"
HISTORIQUE = re.compile(
	rf"(?:Information de l[’']entreprise \({_DATE}\)|Confirmation de l[’']entreprise du {_DATE}"
	r"|Saisie manuelle|rubrique fournie « [^;]+ » — saisie manuelle)"
)


def habilite(dossier):
	from . import contexte as C

	user = frappe.session.user
	return bool(user and user.casefold() not in TECHNIQUES
		and frappe.has_permission(C.DOSSIER, "write", doc=dossier))


def ligne(contenu, endroit):
	nature, _, index = endroit.partition(".")
	if nature in NOMS and index.isdigit() and int(index) < len(contenu[nature]):
		return contenu[nature][int(index)]


def description(nature, row):
	"""Tous les champs imprimés, dans un ordre stable, sans la référence citée ni la mise en page."""
	from . import illustrations as I

	champs = ("texte", "tableau", "graphe", "image_legende") if nature == "sections" else ("valeur", "unite", "categorie")
	return "\n".join(I._textes([row.get(k) for k in champs]))


def preuve(v, endroit, row, libelle, auteur, date, justification, origine):
	nature = endroit.split(".")[0]
	return dict(dossier=v.dossier, libelle=libelle, nature=nature, intitule=row[NOMS[nature]],
		texte=description(nature, row), article=v.variante or row.get("article") or "",
		confirme_par=auteur, confirme_le=str(date), origine=origine, document_produit=v.name,
		endroit=endroit, justification=justification, etat=ACTIF,
		cle_reprise=S.empreinte([v.dossier, v.name, endroit, libelle, origine]))


def cle(p):
	return p["nature"], plan.cle(p["intitule"]), p.get("article") or ""


def actives(dossier):
	# Accès après contrôle du dossier par service.dossier. Aucune identité ni justification dans le contexte.
	return frappe.get_all(TABLE, filters={"dossier": dossier, "etat": ACTIF},
		fields=["name", "nature", "intitule", "article", "libelle", "texte", "confirme_le", "origine"],
		order_by="creation desc")


def enregistrer(p, en_vigueur):
	from aquaworld_ia.aquaworld_ia.doctype.confirmation_fiche_produit.confirmation_fiche_produit import _INTERNE

	doc = frappe.get_doc(dict(doctype=TABLE, **p))
	doc.flags.confirmation_interne = _INTERNE
	doc.insert(ignore_permissions=True)
	if p["etat"] != ACTIF:
		return
	for avant in list(en_vigueur):
		if cle(avant) == cle(p):
			frappe.db.set_value(TABLE, avant["name"], "etat", REMPLACE)
			en_vigueur.remove(avant)
	en_vigueur.append(dict(p, name=doc.name))


def trouver(preuves, row, nature, libelle, parent, cible):
	"""Une confirmation d'une variante ne vaut ni pour la gamme ni pour une voisine."""
	nom = plan.cle(row[NOMS[nature]])
	if not nom:
		return None
	for article in dict.fromkeys((cible, parent, "")):
		for p in preuves:
			if p.get("etat", ACTIF) == ACTIF and p["libelle"] == libelle and cle(p) == (nature, nom, article):
				return p


def couvre(p, row):
	# Ne pas accepter un changement de matière ou d'unité au seul motif que les chiffres restent les mêmes.
	from . import constats

	texte = description(p["nature"], row)
	avant = p["texte"] or ""
	titre = row[NOMS[p["nature"]]]
	return (" ".join(texte.split()) == " ".join(avant.split())
		and constats.nombres(titre + "\n" + texte) <= constats.nombres(p["intitule"] + "\n" + avant))


def propositions(v, contenu, constats):
	if v.langue != "fr" or v.statut != "Brouillon" or not habilite(v.dossier):
		return []
	resultat = []
	for p in constats:
		row = ligne(contenu, p["endroit"])
		if p["code"] not in CONFIRMABLES or not row:
			continue
		nature = p["endroit"].split(".")[0]
		titre = row[NOMS[nature]]
		if plan.cle(titre):
			resultat.append(dict(endroit=p["endroit"], code=p["code"], valeur=p["valeur"],
				titre=titre, texte=description(nature, row), article=v.variante or row.get("article") or ""))
	return resultat


def confirmer(name, endroit, code, valeur, justification):
	from . import constats, contexte as C, redaction, service

	if not isinstance(name, str) or not name.strip():
		raise ValueError("Indiquez le nom de la version enregistrée.")
	justification = S.texte(justification, 2000)
	if not justification:
		raise ValueError("Indiquez pourquoi vous confirmez cette ligne.")
	parent = service.document(name, "write").dossier
	if not habilite(parent):
		raise frappe.PermissionError("La confirmation à l’écran demande un compte personnel avec écriture sur le dossier.")
	d = service.dossier(parent, "write", verrou=True)
	if d.etat_traitement in ("En attente", "En cours"):
		raise ValueError("Attendez la fin du traitement du dossier avant de confirmer.")
	frappe.db.get_value(C.DOCUMENT, name, "name", for_update=True)
	v = service.document(name, "write")
	derniere = redaction.derniere(d, v.type_document, v.langue, v.variante)
	if v.dossier != d.name or not derniere or derniere.name != v.name:
		raise ValueError("Relisez la dernière version avant de confirmer.")
	contenu = S.normaliser(json.loads(v.contenu_json), json.loads(v.contexte_json))
	ouverts = constats.recalculer(v)["constats"]
	if not any((p["endroit"], p["code"], p["valeur"]) == (endroit, code, valeur)
			for p in propositions(v, contenu, ouverts)):
		raise ValueError("Ce constat ne peut plus être confirmé. Relisez le brouillon.")
	row = ligne(contenu, endroit)
	date = now_datetime()
	libelle = "Confirmation de l’entreprise du " + date.strftime("%d/%m/%Y à %H:%M:%S")
	p = preuve(v, endroit, row, libelle, frappe.session.user, date, justification, "écran")
	if p["article"]:
		C.article_lisible(p["article"])
	# Conserver les renvois documentaires valides, notamment les preuves de conformité.
	ecartes = {e["valeur"] for e in ouverts if e["endroit"] == endroit
		and e["code"] in ("source_inconnue", "confirmation_perimee")}
	anciennes = actives(d.name)
	ecartes.update(a["libelle"] for a in anciennes if cle(a) == cle(p))
	refs = [s.strip() for s in row["source"].split(";") if s.strip() and s.strip() not in ecartes]
	row["source"] = S.texte(" ; ".join([*refs, libelle]), 600)
	enregistrer(p, anciennes)
	return service.corriger(v.name, contenu)
