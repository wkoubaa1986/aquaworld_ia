"""Les actions que l'assistant PRÉPARE et que l'employé CONFIRME.

Le modèle n'a aucun moyen d'écrire. `preparer` contrôle la demande (droits, document, blocages connus), en garde la
copie exacte sur le serveur — liée à l'utilisateur et au site, dix minutes — et rend une carte lisible. Le clic sur
« Confirmer » ne transmet que le jeton : `confirmer` relit la copie et appelle la MÊME fonction que le bouton de
l'écran (`service.lancer`, `studio.nouveau`…), avec les droits et les validations d'origine. Une action ne sert
qu'une fois.
"""

from __future__ import annotations

import json
import re
from hashlib import sha256

import frappe
from frappe import _
from frappe.utils import flt

DUREE_PROPOSITION = 600
PREFIXE = "aqia-assistant:action:v1:"

PAYANT = "Payant : cette action appelle l’IA. Le coût s’ajoute au journal des coûts."
GRATUIT = "Sans coût : aucun appel à l’IA."

#: action -> espace, libellé du bouton de confirmation, payant ou non.
ACTIONS = {
	"creer_dossier": {"espace": "documents_produit", "payant": False},
	"rediger_fiche": {"espace": "documents_produit", "payant": True, "lancer": "fiche"},
	"rediger_manuel": {"espace": "documents_produit", "payant": True, "lancer": "manuel"},
	"rediger_les_deux": {"espace": "documents_produit", "payant": True, "lancer": "les_deux"},
	"generer_pdf": {"espace": "documents_produit", "payant": False, "lancer": "pdf"},
	"valider_version": {"espace": "documents_produit", "payant": False, "lancer": "valider"},
	"traduire": {"espace": "documents_produit", "payant": True, "lancer": "traduire"},
	"fiches_variantes": {"espace": "documents_produit", "payant": True, "lancer": "variantes"},
	"creer_design": {"espace": "studio_emballage", "payant": False},
	"dupliquer_design": {"espace": "studio_emballage", "payant": False},
	"composer_pdf": {"espace": "studio_emballage", "payant": False},
	"proposer_textes": {"espace": "studio_emballage", "payant": True},
}


class Refus(Exception):
	"""L'action ne peut pas être préparée : le message dit pourquoi, en mots simples, pour l'employé."""


def actions_de(espace: str) -> list[str]:
	return [nom for nom, a in ACTIONS.items() if a["espace"] == espace]


def _court(valeur, taille=140) -> str:
	return " ".join(str(valeur or "").split())[:taille]


# ------------------------------------------------------------------ préparation (aucune écriture)
def _plafond_libre():
	from aquaworld_ia.ia import journal
	from aquaworld_ia.ia.client import reglages

	plafond = flt(reglages().get("plafond_mensuel_usd"))
	if plafond > 0 and flt(journal.cout_du_mois()) >= plafond:
		raise Refus("Le plafond IA mensuel est atteint : les rédactions sont refusées jusqu’au mois prochain, ou "
		            "jusqu’à ce que le responsable relève le plafond dans Aquaworld IA Réglages.")


def _dossier_libre(nom):
	from aquaworld_ia.documents_produit import service

	if not nom:
		raise Refus("Il faut le dossier concerné (son numéro DPR-…).")
	d = service.dossier(nom, "write")
	if d.etat_traitement in ("En attente", "En cours"):
		raise Refus("Un traitement est déjà en cours sur ce dossier : attendez qu’il se termine.")
	return d


def _version(dossier, document, type_voulu=None):
	from aquaworld_ia.documents_produit import service

	if not document:
		raise Refus("Il faut préciser la version concernée (son numéro DOC-P-…).")
	v = service.document(document, "write")
	if v.dossier != dossier.name:
		raise Refus("Cette version appartient à un autre dossier.")
	return v


def _verifier(action: str, p: dict) -> dict:
	"""Contrôle la demande et rend la carte {titre, lignes, params}. Lève Refus avec une explication."""
	from aquaworld_ia.documents_produit import contexte as C

	if action == "creer_dossier":
		if not p.get("article"):
			raise Refus("Il faut la référence de l’article.")
		if not frappe.has_permission(C.DOSSIER, "create"):
			raise Refus("Votre compte ne permet pas de créer un dossier produit.")
		a = C.article_lisible(p["article"])
		parent = a.variant_of or a.name
		existant = frappe.db.get_value(C.DOSSIER, {"article": parent}, "name")
		if existant:
			raise Refus("Ce produit a déjà un dossier : %s. Ouvrez-le au lieu d’en créer un autre." % existant)
		return {"titre": "Créer le dossier produit de « %s »" % _court(a.item_name, 80),
		        "lignes": [["Article", parent], ["Ce qui se passe", "Les variantes et les photos de l’article sont reprises."]],
		        "params": {"article": a.name}}

	if ACTIONS[action]["espace"] == "documents_produit":
		d = _dossier_libre(p.get("nom"))
		lignes = [["Dossier", "%s — %s" % (d.name, _court(d.titre, 70))]]
		params = {"nom": d.name}
		if action in ("rediger_fiche", "rediger_manuel", "rediger_les_deux"):
			_plafond_libre()
			quoi = {"rediger_fiche": "la fiche technique", "rediger_manuel": "le manuel d’utilisation",
			        "rediger_les_deux": "la fiche technique et le manuel"}[action]
			lignes += [["Variantes couvertes", str(len(d.variantes or []))], ["Documents sources", str(len(d.sources or []))],
			           ["Durée", "Une à quelques minutes, en tâche de fond."]]
			return {"titre": "Rédiger %s par l’IA" % quoi, "lignes": lignes, "params": params}
		if action == "fiches_variantes":
			from aquaworld_ia.documents_produit import variantes as V

			_plafond_libre()
			if not d.variantes:
				raise Refus("Cochez d’abord les variantes couvertes par le dossier (étape Préparer).")
			if not V.mere_courante(d.name):
				raise Refus("Créez d’abord la fiche technique du produit : les fiches par variante la reprennent.")
			lignes += [["Variantes", str(len(d.variantes))], ["Durée", "Plusieurs minutes, en tâche de fond."]]
			return {"titre": "Créer ou actualiser les fiches par variante", "lignes": lignes, "params": params}
		v = _version(d, p.get("document"))
		lignes.append(["Version", "%s — %s, version %s (%s)" % (v.name, v.type_document, v.numero, v.libelle_langue or v.langue)])
		params["document"] = v.name
		if action == "generer_pdf":
			return {"titre": "Générer le PDF de cette version", "lignes": lignes, "params": params}
		if action == "valider_version":
			if json.loads(v.contenu_json or "{}").get("points_a_verifier"):
				raise Refus("Cette version a encore des points à vérifier : résolvez-les et enregistrez avant de valider.")
			lignes.append(["Effet", "La version est figée et son PDF est généré."])
			return {"titre": "Valider cette version et générer son PDF", "lignes": lignes, "params": params}
		if action == "traduire":
			_plafond_libre()
			langue = _court(p.get("langue"), 30).lower()
			if v.langue != "fr":
				raise Refus("On traduit à partir d’une version française : choisissez la version française.")
			if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", langue) or langue == "fr":
				raise Refus("Il faut la langue cible, par son code : en (anglais), ar (arabe), de, es, it…")
			libelle = frappe.db.get_value("Aquaworld IA Langue", langue, "libelle") or langue
			lignes.append(["Langue", libelle])
			params.update(langue=langue, libelle=libelle)
			return {"titre": "Traduire cette version en %s" % libelle.lower(), "lignes": lignes, "params": params}

	if action == "creer_design":
		if not frappe.has_permission("Design Emballage", "create"):
			raise Refus("Votre compte ne permet pas de créer un design d’emballage.")
		if not p.get("article"):
			raise Refus("Il faut la référence de l’article à emballer.")
		a = C.article_lisible(p["article"])
		return {"titre": "Créer un design d’emballage pour « %s »" % _court(a.item_name, 80),
		        "lignes": [["Article", a.name], ["Ce qui se passe", "Nom, photo, code-barres et logo de la marque sont repris de l’article."]],
		        "params": {"article": a.name}}

	if not p.get("nom"):
		raise Refus("Il faut le design concerné (son numéro EMB-…).")
	doc = frappe.get_doc("Design Emballage", p["nom"])
	lignes = [["Design", "%s — %s" % (doc.name, _court(doc.nom_produit, 70))]]
	if action == "dupliquer_design":
		doc.check_permission("read")
		if not frappe.has_permission("Design Emballage", "create"):
			raise Refus("Votre compte ne permet pas de créer un design d’emballage.")
		params = {"nom": doc.name}
		if p.get("article"):
			a = C.article_lisible(p["article"])
			lignes.append(["Nouvel article", "%s — %s" % (a.name, _court(a.item_name, 60))])
			params["article"] = a.name
		lignes.append(["Ce qui se passe", "La copie reprend tout sauf le PDF et les aperçus, à refaire."])
		return {"titre": "Dupliquer ce design", "lignes": lignes, "params": params}
	doc.check_permission("write")
	from aquaworld_ia.emballage import exports
	from aquaworld_ia.emballage.variantes import GENRE
	from aquaworld_ia.ia import etat

	if etat.bloque(etat.lire_etat(GENRE, doc.name)):
		raise Refus("Un traitement est déjà en cours sur ce design : attendez qu’il se termine.")
	if action == "composer_pdf":
		manques = exports.verifier(doc)
		if manques:
			raise Refus("Le PDF ne peut pas encore être composé. " + " ".join(manques))
		lignes.append(["Durée", "Environ une minute, en tâche de fond."])
		return {"titre": "Composer le PDF pour l’imprimeur", "lignes": lignes, "params": {"nom": doc.name}}
	if action == "proposer_textes":
		_plafond_libre()
		lignes += [["Langues", ", ".join(l.langue for l in (doc.langues or [])) or "français"],
		           ["Effet", "Les textes proposés ne remplacent rien avant « Appliquer à l’impression »."]]
		return {"titre": "Faire proposer les textes par l’IA", "lignes": lignes, "params": {"nom": doc.name}}
	raise Refus("Action inconnue.")


def _cle(jeton: str) -> str:
	if not isinstance(jeton, str) or not re.fullmatch(r"[A-Za-z0-9]{24,64}", jeton):
		frappe.throw(_("Cette confirmation est invalide. Redemandez l’action à l’assistant."))
	return PREFIXE + sha256(jeton.encode()).hexdigest()


def preparer(espace: str, action: str, **p) -> dict:
	"""-> la carte à afficher {jeton, titre, lignes, cout, bouton}. Lève Refus si l'action n'est pas possible."""
	if action not in ACTIONS or ACTIONS[action]["espace"] != espace:
		raise Refus("Cette action n’existe pas dans cet outil.")
	p = {k: _court(v) for k, v in p.items() if v not in (None, "")}
	try:
		carte = _verifier(action, p)
	except frappe.DoesNotExistError:
		frappe.clear_messages()
		raise Refus("Je ne trouve pas cet article ou ce document : vérifiez sa référence.")
	except frappe.PermissionError:
		frappe.clear_messages()
		raise Refus("Votre compte n’a pas le droit de faire cette action.")
	jeton = frappe.generate_hash(length=40)
	fiche = {"utilisateur": frappe.session.user, "site": frappe.local.site, "espace": espace, "action": action,
	         "params": carte["params"], "titre": carte["titre"]}
	frappe.cache().set_value(_cle(jeton), fiche, expires_in_sec=DUREE_PROPOSITION)
	# Redis peut être momentanément injoignable : ne jamais afficher un bouton Confirmer que le serveur a oublié.
	if frappe.cache().get_value(_cle(jeton), expires=True) != fiche:
		raise Refus("Je n’ai pas pu préparer l’action pour le moment. Réessayez dans un instant.")
	return {"jeton": jeton, "action": action, "titre": carte["titre"], "lignes": carte["lignes"],
	        "cout": PAYANT if ACTIONS[action]["payant"] else GRATUIT}


# ------------------------------------------------------------------ confirmation (le clic de l'employé)
def _executer(action: str, p: dict) -> dict:
	"""Appelle la fonction de l'écran. -> {message, ouvrir: {cible, nom, etape}}."""
	if action == "creer_dossier":
		from aquaworld_ia.documents_produit import service

		nom = service.creer(p["article"])["name"]
		return {"message": "Le dossier %s est créé. Commencez par l’étape Préparer." % nom,
		        "ouvrir": {"cible": "dossier", "nom": nom, "etape": "preparer"}}
	if "lancer" in ACTIONS[action]:
		from aquaworld_ia.documents_produit import service

		service.lancer(p["nom"], ACTIONS[action]["lancer"], document_name=p.get("document"), langue=p.get("langue"),
		               libelle=p.get("libelle"))
		return {"message": "C’est lancé. La progression s’affiche dans le dossier ; le résultat arrive à l’étape "
		                   "Relire et produire.",
		        "ouvrir": {"cible": "dossier", "nom": p["nom"], "etape": "relire"}}
	if action == "creer_design":
		from aquaworld_ia.emballage import studio

		nom = studio.nouveau(p["article"])["name"]
		return {"message": "Le design %s est créé. Commencez par la forme et les dimensions (étape 1)." % nom,
		        "ouvrir": {"cible": "design", "nom": nom, "etape": "1"}}
	if action == "dupliquer_design":
		from aquaworld_ia.emballage import studio

		nom = studio.dupliquer(p["nom"], p.get("article"))["name"]
		return {"message": "La copie %s est créée. Son PDF est à composer à l’étape 4." % nom,
		        "ouvrir": {"cible": "design", "nom": nom, "etape": "1"}}
	if action == "composer_pdf":
		from aquaworld_ia.emballage import resolution

		resolution.lancer_pdf(p["nom"])
		return {"message": "La composition du PDF est lancée : environ une minute. Il apparaîtra à l’étape 4.",
		        "ouvrir": {"cible": "design", "nom": p["nom"], "etape": "4"}}
	if action == "proposer_textes":
		from aquaworld_ia.emballage import textes

		textes.preparer(p["nom"])
		return {"message": "Les textes sont proposés. Relisez-les à l’étape 2, puis « Appliquer à l’impression ».",
		        "ouvrir": {"cible": "design", "nom": p["nom"], "etape": "2"}}
	frappe.throw(_("Action inconnue."))


def confirmer(jeton: str) -> dict:
	cle = _cle(jeton)
	fiche = frappe.cache().get_value(cle, expires=True)
	if not isinstance(fiche, dict):
		frappe.throw(_("Cette confirmation a expiré. Redemandez l’action à l’assistant."))
	if fiche.get("utilisateur") != frappe.session.user or fiche.get("site") != frappe.local.site:
		frappe.throw(_("Cette confirmation appartient à un autre utilisateur."), frappe.PermissionError)
	frappe.cache().delete_value(cle)   # une confirmation ne sert qu'une fois, même si l'action échoue ensuite
	return _executer(fiche["action"], fiche["params"])


def annuler(jeton: str) -> None:
	cle = _cle(jeton)
	fiche = frappe.cache().get_value(cle, expires=True)
	if isinstance(fiche, dict) and fiche.get("utilisateur") == frappe.session.user:
		frappe.cache().delete_value(cle)
