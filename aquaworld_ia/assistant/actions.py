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
	"appliquer_format": {"espace": "documents_produit", "payant": False},
	"creer_dossier": {"espace": "documents_produit", "payant": False},
	"rediger_fiche": {"espace": "documents_produit", "payant": True, "lancer": "fiche"},
	"rediger_manuel": {"espace": "documents_produit", "payant": True, "lancer": "manuel"},
	"rediger_les_deux": {"espace": "documents_produit", "payant": True, "lancer": "les_deux"},
	"generer_pdf": {"espace": "documents_produit", "payant": False, "lancer": "pdf"},
	"valider_version": {"espace": "documents_produit", "payant": False, "lancer": "valider"},
	"traduire": {"espace": "documents_produit", "payant": True, "lancer": "traduire"},
	"fiches_variantes": {"espace": "documents_produit", "payant": True, "lancer": "variantes"},
	# Méthode des fiches à variantes (30/11/2026) : lire les photos, valider les fiches prêtes ; et deux gestes de
	# relecture qui appellent l'IA au clic puis POSENT le résultat dans la fiche ouverte, sans l'enregistrer.
	"lire_photos": {"espace": "documents_produit", "payant": True, "lancer": "photos"},
	"valider_fiches_variantes": {"espace": "documents_produit", "payant": False, "lancer": "valider_variantes"},
	"reecrire_rubrique": {"espace": "documents_produit", "payant": True, "sur_la_fiche": True},
	"repondre_point": {"espace": "documents_produit", "payant": True, "sur_la_fiche": True},
	"creer_design": {"espace": "studio_emballage", "payant": False},
	"dupliquer_design": {"espace": "studio_emballage", "payant": False},
	"composer_pdf": {"espace": "studio_emballage", "payant": False},
	"proposer_textes": {"espace": "studio_emballage", "payant": True},
	# Retouches d'un design existant (30/11/2026) : l'assistant modifie le fond des faces, la couleur d'un texte ou
	# un logo — par la fonction d'enregistrement de l'écran, et toujours après le clic sur « Confirmer ».
	"fond_des_faces": {"espace": "studio_emballage", "payant": False, "retouche": True},
	"couleur_texte": {"espace": "studio_emballage", "payant": False, "retouche": True},
	"reprendre_logo": {"espace": "studio_emballage", "payant": False, "retouche": True},
	"ajouter_a_la_palette": {"espace": "studio_emballage", "payant": False, "retouche": True},
	"taille_des_caracteristiques": {"espace": "studio_emballage", "payant": False, "retouche": True},
}


class Refus(Exception):
	"""L'action ne peut pas être préparée : le message dit pourquoi, en mots simples, pour l'employé."""


def actions_de(espace: str) -> list[str]:
	return [nom for nom, a in ACTIONS.items() if a["espace"] == espace]


def _court(valeur, taille=140) -> str:
	return " ".join(str(valeur or "").split())[:taille]


#: Ce que la personne dicte (une consigne, une information, une liste de variantes) peut être plus long qu'un nom.
LONGUEURS = {"texte": 900, "point": 400, "variantes": 900, "rubrique": 200}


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
		if action == "appliquer_format":
			from aquaworld_ia.documents_produit import formats

			r = formats.appliquer(d, p.get("format_fiche"))
			if not r["changements"]:
				raise Refus("Ce format est déjà appliqué.")
			params.update(identifiant=r["format"]["id"], modifie_le=r["modifie_le"])
			libelles = {"format_fiche": "format", "mise_en_page": "mise en page", "entete": "en-tête",
				"mise_en_page_variantes": "présentation des variantes", "categories": "catégories", "plan": "plan"}
			lignes.extend([["Réglages remplacés", ", ".join(libelles[k] for k in r["changements"])],
				["Effet", r["note"]]])
			return {"titre": "Appliquer le format " + params["identifiant"], "lignes": lignes, "params": params}
		if action in ("rediger_fiche", "rediger_manuel", "rediger_les_deux"):
			_plafond_libre()
			return _carte_redaction(action, d, p, lignes, params)
		if action in ("fiches_variantes", "lire_photos", "valider_fiches_variantes"):
			return _carte_variantes(action, d, p, lignes, params)
		if ACTIONS[action].get("sur_la_fiche"):
			_plafond_libre()
			return _carte_sur_la_fiche(action, d, p, lignes, params)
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
	if ACTIONS[action].get("retouche"):
		return _verifier_retouche(action, doc, p, lignes)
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


# ------------------------------------------------------------------ documents produit : rédaction, variantes, relecture
def _carte_redaction(action: str, d, p: dict, lignes: list, params: dict) -> dict:
	"""La carte d'une rédaction dit sur quoi l'IA va s'appuyer, et ce qui manque : c'est le moment de le voir, pas
	après avoir payé une fiche pleine de « points à vérifier »."""
	from aquaworld_ia.assistant import lecture as L
	from aquaworld_ia.assistant import methode as M

	e = L.etat_pour_la_methode(d)
	quoi = {"rediger_fiche": "la fiche technique", "rediger_manuel": "le manuel d’utilisation",
	        "rediger_les_deux": "la fiche technique et le manuel"}[action]
	consigne = _court(p.get("texte"), LONGUEURS["texte"])
	manques = [m for m in M.manques_de_preparation(dict(e, consignes=e["consignes"] or bool(consigne)))]
	lignes += [["Variantes couvertes", str(e["variantes"]) if e["variantes"] else "aucune (l’article du dossier seul)"],
	           ["Documents sources", str(e["sources"]) if e["sources"] else "aucun"],
	           ["Consignes du dossier", "« %s%s »" % (_court(d.consignes, 160), "…" if len(_court(d.consignes, 400)) > 160 else "")
	            if e["consignes"] else "aucune"]]
	if consigne:
		lignes.append(["Consigne ajoutée", "« %s » — elle est écrite dans les consignes du dossier, et servira aussi aux "
		               "rédactions suivantes." % consigne])
		params["consigne"] = consigne
	lignes.append(["Dossier prêt ?", "Oui." if not manques else "Pas tout à fait : " + " ; ".join(manques) + "."])
	fiche = e["fiche"]
	if fiche and action != "rediger_manuel":
		lignes.append(["Fiche actuelle", "version %s (%s) : elle est conservée, une nouvelle version est rédigée.%s" % (
			fiche["version"], fiche["statut"],
			" Les fiches par variante déjà faites passeront « à actualiser »." if any(l.get("fiche") for l in e["lignes"]) else "")])
	lignes.append(["Durée", "Une à quelques minutes, en tâche de fond."])
	return {"titre": "Rédiger %s par l’IA" % quoi, "lignes": lignes, "params": params}


def _cout_moyen_par_fiche() -> float:
	"""Ce qu'a coûté en moyenne un appel de fiche de variante (journal des 90 derniers jours), ou 0 si trop peu."""
	n, moyenne = frappe.db.sql("""select count(*), coalesce(avg(cout_estime), 0) from `tabJournal IA`
	                              where action_produit = 'variantes' and appel = 'chat' and cout_estime > 0
	                                and horodatage > date_sub(now(), interval 90 day)""")[0]
	return flt(moyenne) if n >= 3 else 0.0


def _carte_variantes(action: str, d, p: dict, lignes: list, params: dict) -> dict:
	from aquaworld_ia.assistant import lecture as L
	from aquaworld_ia.assistant import methode as M

	if not d.variantes:
		raise Refus("Cochez d’abord les variantes couvertes par le dossier (étape Préparer).")
	e = L.etat_pour_la_methode(d)
	suivi, photos, fiche = e["lignes"], e["photos"], e["fiche"]
	non_lues = max(0, (photos.get("total") or 0) - (photos.get("lues") or 0))
	if action == "lire_photos":
		_plafond_libre()
		if not photos.get("total"):
			raise Refus("Les variantes de ce dossier n’ont aucune photo à lire.")
		if not non_lues:
			raise Refus("Les %d photos des variantes sont déjà lues. Pour relire ce que l’IA y a vu : étape Relire et "
			            "produire, bouton « Photos lues »." % photos["total"])
		lignes += [["Photos à lire", "%d sur %d (un appel IA par photo ; une photo partagée n’est lue qu’une fois)" % (non_lues, photos["total"])],
		           ["Ensuite", "Relisez ce que l’IA a vu (bouton « Photos lues ») et corrigez une observation fausse avant de créer les fiches."]]
		return {"titre": "Faire lire par l’IA les photos des variantes", "lignes": lignes, "params": params}
	if not fiche:
		raise Refus("Créez d’abord la fiche technique du produit : les fiches par variante la reprennent.")
	if action == "valider_fiches_variantes":
		b = M.bilan_des_fiches(suivi)
		pretes = [l for l in suivi if l.get("fiche") and not M.hors_de_la_fiche(l) and not l["fiche"]["a_actualiser"]
		          and l["fiche"]["statut"] != "Validé" and not l["fiche"]["points"]]
		if not pretes:
			raise Refus("Aucune fiche prête à valider : une fiche se valide quand elle est à jour et sans point à vérifier."
			            + (" La fiche du produit n’est pas validée : validez-la d’abord." if fiche["statut"] != "Validé" else
			               " %d ont encore des points à vérifier : ouvrez-les une à une." % b["avec_points"] if b["avec_points"] else ""))
		lignes += [["Fiches validées", "%d : %s" % (len(pretes), _liste(pretes))],
		           ["Effet", "Chaque fiche est figée ; son PDF définitif est joint à l’article de sa variante."]]
		if b["avec_points"] or b["a_produire"]:
			lignes.append(["Restent", " ; ".join(x for x in (
				"%d avec des points à vérifier" % b["avec_points"] if b["avec_points"] else "",
				"%d à créer ou à actualiser" % b["a_produire"] if b["a_produire"] else "") if x)])
		params["articles"] = [l["article"] for l in pretes]
		return {"titre": "Valider les %d fiches de variante prêtes" % len(pretes) if len(pretes) > 1 else "Valider la fiche de variante prête",
		        "lignes": lignes, "params": params}

	# fiches_variantes : un essai, toutes celles à faire, ou des variantes nommées
	_plafond_libre()
	try:
		cibles, genre = M.variantes_demandees(suivi, p.get("variantes"))
	except M.Introuvable as err:
		raise Refus(str(err))
	hors = [l for l in cibles if M.hors_de_la_fiche(l)]
	if hors:
		raise Refus("%s n’était pas cochée quand la fiche du produit a été rédigée : elle n’y figure pas. Rédigez de nouveau la "
		            "fiche du produit d’abord." % hors[0]["article"])
	if not cibles:
		raise Refus("Toutes les fiches par variante sont à jour. Pour faire réécrire celle d’une variante, nommez-la.")
	validee = fiche["statut"] == "Validé"
	if not validee and len(cibles) > M.ESSAI:
		# Le garde-fou de la méthode : pas toute une gamme sur une fiche du produit encore en brouillon.
		raise Refus(
			"La fiche du produit (%s, version %s) n’est pas encore validée%s. Chaque fiche de variante la recopie : ce qui y est "
			"faux serait recopié dans %d fiches, et aucune ne pourrait être validée. Deux façons d’avancer : lever ses points "
			"puis la valider ; ou faire d’abord un essai sur %d variantes (variantes « essai »). L’écran garde le bouton "
			"« Créer / actualiser les fiches » pour qui veut tout lancer quand même."
			% (fiche["document"], fiche["version"],
			   " : il lui reste %d point%s à vérifier" % (fiche["points"], "s" if fiche["points"] > 1 else "") if fiche["points"] else "",
			   len(cibles), min(M.ESSAI, len(cibles))))
	a_jour = [l for l in cibles if l.get("fiche") and not l["fiche"]["a_actualiser"]]
	lignes.append(["Variantes", "%d : %s" % (len(cibles), _liste(cibles))])
	appels = "%d (un par variante)" % len(cibles)
	moyenne = _cout_moyen_par_fiche()
	if moyenne:
		appels += ", soit environ %.2f USD d’après les dernières fiches faites" % (moyenne * len(cibles))
	if non_lues:
		appels += " ; les photos pas encore lues le sont d’abord (un appel par photo, une seule fois)"
	lignes.append(["Appels à l’IA", appels])
	if not validee:
		lignes.append(["À savoir", "La fiche du produit n’est pas encore validée : ces fiches garderont un point bloquant "
		               "jusqu’à sa validation."])
	if a_jour:
		lignes.append(["Attention", "%d de ces fiches %s à jour : l’IA réécrira leurs spécificités, et vos corrections de ces "
		               "spécificités seront remplacées." % (len(a_jour), "sont" if len(a_jour) > 1 else "est")])
		params["forcer"] = 1
	if genre == "essai":
		reste = len(M.a_produire(suivi)) - len(cibles)
		lignes.append(["Ensuite", "Relisez ces fiches. Ce qui vaut pour toute la gamme se corrige dans la fiche du produit ; ce "
		               "qui est propre à une variante, dans sa fiche. Puis lancez les %d autres." % reste if reste > 0 else
		               "Relisez ces fiches, puis validez celles qui sont prêtes."])
	elif genre == "toutes" and len(cibles) > M.ESSAI and not any(l.get("fiche") for l in suivi):
		lignes.append(["Conseil", "Aucune fiche de variante n’existe encore. Un essai sur %d variantes bien différentes montre si "
		               "l’IA a compris ce que change chaque option, avant de payer les %d appels : annulez et demandez "
		               "« un essai » si vous préférez." % (M.ESSAI, len(cibles))])
	lignes.append(["Durée", "Plusieurs minutes, en tâche de fond." if len(cibles) > M.ESSAI else "Une à quelques minutes, en tâche de fond."])
	params["articles"] = [l["article"] for l in cibles]
	return {"titre": {"essai": "Essayer les fiches par variante sur %d variantes" % len(cibles),
	                  "toutes": "Créer ou actualiser les %d fiches par variante à faire" % len(cibles)}.get(
		genre, "Créer ou actualiser %s" % ("la fiche de %s" % cibles[0]["article"] if len(cibles) == 1 else "%d fiches par variante" % len(cibles))),
		"lignes": lignes, "params": params}


def _liste(suivi: list, combien: int = 5) -> str:
	from aquaworld_ia.assistant import methode as M

	return " ; ".join(M.libelle_variante(l) for l in suivi[:combien]) + ((" ; … et %d autre%s" % (len(suivi) - combien, "s" if len(suivi) - combien > 1 else "") if len(suivi) > combien else ""))


def _derniere_de_sa_lignee(v):
	"""La version la plus récente de la même lignée (même type, même langue, même variante) : celle que l'écran
	affiche après un enregistrement, puisque chaque correction enregistrée crée une nouvelle version."""
	from aquaworld_ia.documents_produit import contexte as C

	filtres = {"dossier": v.dossier, "type_document": v.type_document, "langue": v.langue,
	           "variante": v.variante if v.variante else ["is", "not set"]}
	return frappe.get_all(C.DOCUMENT, filters=filtres, order_by="numero desc, creation desc", limit=1, pluck="name")[0]


def _partie_a_traiter(action: str, v, p: dict) -> dict:
	"""Ce que l'action vise dans la version `v` : -> {cible, titre} (réécriture) ou {point} (point à vérifier)."""
	from aquaworld_ia.assistant import methode as M

	contenu = json.loads(v.contenu_json or "{}")
	try:
		if action == "reecrire_rubrique":
			cible, titre = M.trouver_rubrique(contenu, p.get("rubrique"))
			return {"cible": cible, "titre": titre}
		return {"point": M.trouver_point([x for x in contenu.get("points_a_verifier") or [] if x], p.get("point"))}
	except M.Introuvable as err:
		raise Refus(str(err))


def _carte_sur_la_fiche(action: str, d, p: dict, lignes: list, params: dict) -> dict:
	"""Réécrire une rubrique, répondre à un point à vérifier : l'IA écrit au clic, le résultat se pose dans la fiche
	OUVERTE À L'ÉCRAN, surligné, et rien n'est enregistré avant « Enregistrer » — exactement comme les boutons
	« Réécrire avec l'IA » et « Traiter avec l'IA » de l'écran."""
	v = _version(d, p.get("document") or p.get("affiche"))
	if v.langue != "fr":
		raise Refus("Cela se fait sur la version française ; la traduction se refait ensuite à partir d’elle.")
	if v.name != _derniere_de_sa_lignee(v):
		raise Refus("%s n’est plus la dernière version : ouvrez la dernière (%s) et redemandez." % (v.name, _derniere_de_sa_lignee(v)))
	if p.get("affiche") != v.name:
		raise Refus("Ouvrez d’abord la version %s à l’écran (étape Relire et produire) : le texte de l’IA s’y affichera pour que "
		            "vous le relisiez avant d’enregistrer." % v.name)
	texte = _court(p.get("texte"), LONGUEURS["texte"])
	partie = _partie_a_traiter(action, v, p)
	lignes.append(["Version", "%s — %s, version %s%s" % (v.name, v.type_document, v.numero, " (variante %s)" % v.variante if v.variante else "")])
	params["document"] = v.name
	ensuite = ["Ensuite", "Le résultat s’affiche dans la fiche, surligné en vert. Rien n’est enregistré : relisez, puis cliquez Enregistrer."]
	if action == "reecrire_rubrique":
		if not texte and partie["cible"]["type"] != "gamme":
			raise Refus("Il faut dire ce que l’IA doit changer dans cette partie (plus court, plus détaillé, un autre angle…).")
		lignes += [["Partie réécrite", partie["titre"]], ["Ce que l’IA doit changer", "« %s »" % texte if texte else "rédiger ou améliorer l’introduction de la gamme"],
		           ["Règle", "L’instruction change la forme ou l’angle ; elle ne crée pas de fait : ce qui manque reste « à vérifier »."], ensuite]
		params.update(rubrique=partie["titre"], texte=texte)
		return {"titre": "Faire réécrire « %s » par l’IA" % _court(partie["titre"], 70), "lignes": lignes, "params": params}
	if not texte:
		raise Refus("Il faut l’information qui répond à ce point, telle que la personne la donne : l’IA la met en forme et la "
		            "place, elle n’invente rien.")
	lignes += [["Point à vérifier", _court(partie["point"], 260)], ["Votre information", "« %s »" % texte],
	           ["Où l’écrire", "L’IA choisit l’endroit (rubrique, présentation ou tableau des caractéristiques)."], ensuite]
	params.update(point=partie["point"][:1000], texte=texte)
	return {"titre": "Répondre à ce point à vérifier avec l’IA", "lignes": lignes, "params": params}


def _executer_sur_la_fiche(action: str, p: dict) -> dict:
	"""L'appel à l'IA, par la fonction du bouton de l'écran. Rien n'est enregistré : la page pose le résultat dans
	la fiche ouverte (`appliquer`), l'employé relit et enregistre."""
	from aquaworld_ia.documents_produit import service

	v = service.document(p["document"], "write")
	# La page enregistre ce qui a changé avant le clic : une correction enregistrée crée une nouvelle version, c'est
	# elle qui est maintenant à l'écran.
	v = service.document(_derniere_de_sa_lignee(v), "write")
	ici = {"cible": "dossier", "nom": p["nom"], "etape": "relire"}
	if action == "reecrire_rubrique":
		partie = _partie_a_traiter(action, v, {"rubrique": p["rubrique"]})
		r = service.reecrire_partie(p["nom"], v.name, partie["cible"], p.get("texte") or "")
		return {"message": "« %s » est réécrit dans la fiche, surligné en vert. Relisez, puis cliquez Enregistrer : rien n’est "
		                   "encore enregistré." % partie["titre"],
		        "appliquer": {"genre": "reecrire", "document": v.name, "cible": partie["cible"], "titre": partie["titre"], "resultat": r},
		        "ouvrir": ici}
	partie = _partie_a_traiter(action, v, {"point": p["point"]})
	r = service.traiter_point(p["nom"], v.name, partie["point"], p["texte"])
	return {"message": "%s Les parties modifiées sont surlignées en vert dans la fiche. Relisez, puis cliquez Enregistrer : "
	                   "rien n’est encore enregistré." % (_court(r.get("action"), 240) or "Le point est traité."),
	        "appliquer": {"genre": "point", "document": v.name, "contenu": r["contenu"], "changements": r.get("changements") or []},
	        "ouvrir": ici}


# ------------------------------------------------------------------ retouches d'un design
def _objet(valeur) -> dict:
	valeur = frappe.parse_json(valeur) if isinstance(valeur, str) and valeur else valeur
	return valeur if isinstance(valeur, dict) else {}


def _plan(doc) -> tuple[list, list]:
	"""-> (les faces de l'aperçu du studio, les mêmes décrites en mots). Lève Refus sans dimensions."""
	from aquaworld_ia.assistant import lecture as L
	from aquaworld_ia.emballage import studio

	apercu = studio.apercu_du_doc(doc)
	decrites = L._faces_decrites(doc)
	if not apercu or apercu.get("erreur") or not decrites:
		raise Refus("Ce design n’a pas encore de plan : renseignez d’abord sa forme et ses dimensions (étape 1).")
	return apercu["faces"], decrites


def _copieuses(faces_apercu: list, code: str) -> list[str]:
	return [f["libelle"] for f in faces_apercu if f.get("copie_de") == code]


def _retouche_fond(doc, p: dict):
	"""-> (réglages de fond à enregistrer, changements pour la carte, codes des faces, réglage)."""
	from aquaworld_ia.assistant import retouches as R

	_apercu, decrites = _plan(doc)
	reglage = R._cle(p.get("fond") or "automatique").replace(" ", "_")
	reglage = {"image": "image_de_fond", "fond": "image_de_fond", "auto": "automatique"}.get(reglage, reglage)
	if reglage == "image_de_fond" and not doc.get("image_fond"):
		raise R.Impossible("Ce design n’a pas d’image de fond : choisissez-en une à l’étape 3 (Image de fond).")
	codes = p.get("codes")
	cibles = [f for f in decrites if f["code"] in codes] if codes else R.faces_demandees(decrites, p.get("faces"))
	fonds, changements = R.regler_fonds(_objet(doc.get("fonds_faces")), cibles, reglage)
	return fonds, changements, [f["code"] for f in cibles], reglage


def _retouche_couleur(doc, p: dict):
	"""-> (mise en page à enregistrer, [(face modifiée, couleurs d'avant)], codes demandés, genre d'élément, faces de l'aperçu)."""
	from aquaworld_ia.assistant import retouches as R

	apercu, decrites = _plan(doc)
	if not p.get("codes") and not p.get("faces"):
		raise R.Impossible("Il faut la ou les faces concernées (ou « toutes »). Faces de ce design : %s." % ", ".join(f["face"] for f in decrites))
	codes = p.get("codes") or [f["code"] for f in R.faces_demandees(decrites, p.get("faces"))]
	genre = p.get("genre") or R.genre_d_element(p.get("element"))
	if not genre:
		raise R.Impossible("Il faut l’élément à colorer : nom du produit, accroche, caractéristiques, avertissements, "
		                   "contact ou texte libre.")
	mep, faites = R.colorer_textes(_objet(doc.get("mise_en_page")), apercu, codes, genre, p.get("couleur"))
	return mep, faites, codes, genre, apercu


def _retouche_logo(doc, p: dict):
	"""-> {"principal": url} ou {"faces": [(face modifiée, url)], "mep": …}, la source, les faces de l'aperçu."""
	from aquaworld_ia.assistant import retouches as R
	from aquaworld_ia.emballage import studio
	from aquaworld_ia.emballage.variantes import url_logo

	if not p.get("source"):
		raise R.Impossible("Il faut le design dont on reprend le logo (son numéro EMB-…).")
	source = frappe.get_doc("Design Emballage", p["source"])
	source.check_permission("read")
	if source.name == doc.name:
		raise R.Impossible("C’est le même design : choisissez le design dont on reprend le logo.")
	apercu, decrites = _plan(doc)
	apercu_source = (studio.apercu_du_doc(source) or {}).get("faces") or []
	codes = p.get("codes")
	if not codes and not p.get("faces"):
		url = url_logo(source)
		if not url:
			raise R.Impossible("Le design %s n’a pas de logo principal." % source.name)
		if (url_logo(doc) or "").rsplit("/", 1)[-1] == url.rsplit("/", 1)[-1]:
			raise R.Impossible("Ce design a déjà le même logo principal que %s." % source.name)
		return {"principal": url}, source, apercu
	cibles = [f for f in decrites if f["code"] in codes] if codes else R.faces_demandees(decrites, p.get("faces"))
	mep, poses = _objet(doc.get("mise_en_page")), []
	for cible in cibles:
		modifiee = R.face_a_modifier(apercu, cible["code"])
		if any(m["code"] == modifiee["code"] for m, _u in poses):
			continue      # « avant et arrière » quand l'arrière copie l'avant : une seule face à modifier
		url = R.logo_de_la_face(apercu_source, modifiee["code"], url_logo(source))
		if not url:
			raise R.Impossible("Le design %s n’a pas de logo à reprendre pour la face « %s »." % (source.name, modifiee["libelle"]))
		actuel = R.logo_de_la_face(apercu, modifiee["code"], url_logo(doc))
		if actuel and actuel.rsplit("/", 1)[-1] == url.rsplit("/", 1)[-1]:
			continue      # cette face montre déjà ce logo
		mep, modifiee = R.poser_logo(mep, apercu, modifiee["code"], url)
		poses.append((modifiee, url))
	if not poses:
		raise R.Impossible("C’est déjà le cas : ces faces montrent le même logo que %s." % source.name)
	return {"faces": poses, "mep": mep, "codes": [f["code"] for f in cibles]}, source, apercu


def _retouche_tailles(doc, p: dict):
	"""-> (la mesure, le réglage trouvé {echelle, minimum, lignes, bloc}). Lève Impossible si rien à faire."""
	from aquaworld_ia.assistant import retouches as R
	from aquaworld_ia.assistant import textes_emballage as T

	minimum = None
	if p.get("taille_minimale") not in (None, ""):
		try:
			minimum = float(str(p["taille_minimale"]).replace(",", "."))
		except ValueError:
			raise R.Impossible("La taille minimale se donne en points, par exemple 9.")
		if not 4 <= minimum <= 40:
			raise R.Impossible("La taille minimale se choisit entre 4 et 40 pt.")
	mesure = T.Mesure(doc)
	if not mesure.lignes:
		raise R.Impossible("Ce design n’a pas de caractéristiques : saisissez-les d’abord à l’étape 2 (Contenus).")
	if not mesure.zones:
		raise R.Impossible("Aucune face ne porte la zone Caractéristiques : ajoutez-la d’abord sur le plan (menu Ajouter).")
	reglage = mesure.meilleur_reglage(minimum)
	if not reglage:
		raise R.Impossible(
			("Avec %g pt au minimum, le texte ne tient pas dans sa zone sans être coupé." % minimum if minimum else
			 "Le texte ne tient pas dans sa zone, même réduit.") + " Agrandissez la zone sur le plan ou raccourcissez le texte"
			+ ("" if mesure.decalage_a_droite_mm() < 1.5 else " ; le contenu est aussi décalé de %g mm vers la droite dans son cadre "
			   "(réglage « Contenu dans le cadre »), ce qui fait couper les lignes longues" % mesure.decalage_a_droite_mm()) + ".")
	if reglage["lignes"] == mesure.lignes and abs(reglage["bloc"] - mesure.bloc()) < 0.01:
		raise R.Impossible("Les caractéristiques sont déjà aux plus grandes tailles qui tiennent dans leur zone. Pour aller plus "
		                   "loin : agrandissez la zone sur le plan ou raccourcissez le texte.")
	return mesure, reglage


def _verifier_retouche(action: str, doc, p: dict, lignes: list) -> dict:
	from aquaworld_ia.assistant import plan as P
	from aquaworld_ia.assistant import retouches as R
	from aquaworld_ia.emballage import exports
	from aquaworld_ia.emballage.variantes import url_logo

	fichier = lambda url: str(url).rsplit("/", 1)[-1]
	try:
		if action == "fond_des_faces":
			_fonds, changements, codes, reglage = _retouche_fond(doc, p)
			if not changements:
				raise Refus("C’est déjà le cas : ces faces sont sur « %s »." % R.LIBELLES_FOND[R.FONDS[reglage]])
			lignes += changements
			lignes.append(["Ensuite", "Le PDF est recomposé (environ une minute) : le résultat se voit dans Aperçu imprimé."
			               if not exports.verifier(doc) else "Le PDF ne peut pas encore être recomposé : il restera à le créer à l’étape 4."])
			return {"titre": "Mettre le fond de %s sur « %s »" % (
				"toutes les faces" if len(changements) > 1 and not p.get("faces") else
				("%d faces" % len(changements) if len(changements) > 1 else "la face « %s »" % changements[0][0]),
				R.LIBELLES_FOND[R.FONDS[reglage]]), "lignes": lignes, "params": {"nom": doc.name, "codes": codes, "fond": reglage}}
		if action == "couleur_texte":
			_mep, faites, codes, genre, apercu = _retouche_couleur(doc, p)
			couleur = p["couleur"].lower()
			libelle = next((z.get("libelle") for f, _a in faites for z in f.get("zones") or [] if z.get("zone") == genre), genre)
			lignes.append(["Élément", libelle])
			for modifiee, avant in faites:
				suivent = _copieuses(apercu, modifiee["code"])
				lignes.append([modifiee["libelle"] + (" (et %s, qui la copie)" % ", ".join(suivent) if suivent else ""),
				               "%s → %s" % (" / ".join(dict.fromkeys(P.couleur_lisible(a) or "couleur par défaut" for a in avant)),
				                            P.couleur_lisible(couleur))])
			return {"titre": "Changer la couleur de « %s » sur %s" % (
				libelle, "la face « %s »" % faites[0][0]["libelle"] if len(faites) == 1 else "%d faces" % len(faites)),
				"lignes": lignes, "params": {"nom": doc.name, "codes": codes, "genre": genre, "couleur": couleur}}
		if action == "ajouter_a_la_palette":
			_palette, avant, nouvelles = R.ajouter_a_la_palette(doc.get("palette"), p.get("couleur"))
			lignes += [["Palette actuelle", ", ".join(P.couleur_lisible(c) for c in avant) or "vide"],
			           ["Couleurs ajoutées", ", ".join(P.couleur_lisible(c) for c in nouvelles)],
			           ["Ensuite", "Elles apparaissent en pastilles à côté de « Couleur », dans les réglages d’un texte."]]
			return {"titre": "Ajouter %s à la palette du design" % ("une couleur" if len(nouvelles) == 1 else "%d couleurs" % len(nouvelles)),
			        "lignes": lignes, "params": {"nom": doc.name, "couleur": ", ".join(nouvelles)}}
		if action == "taille_des_caracteristiques":
			from aquaworld_ia.assistant import textes_emballage as T

			mesure, reglage = _retouche_tailles(doc, p)
			pt = lambda v: ("%g" % v).replace(".", ",") + " pt"
			avant, apres = T.tailles(mesure.lignes, mesure.bloc()), T.tailles(reglage["lignes"], reglage["bloc"])
			changees = sum(1 for a, b in zip(avant, apres) if abs(a - b) > 0.01)
			lignes += [["Lignes agrandies ou réduites", "%d sur %d" % (changees, len(avant))],
			           ["Plus petite ligne", "%s → %s" % (pt(min(avant)), pt(min(apres)))],
			           ["Ligne ordinaire (taille du bloc)", "%s → %s" % (pt(mesure.bloc()), pt(reglage["bloc"]))],
			           ["Plus grande ligne", "%s → %s" % (pt(max(avant)), pt(max(apres)))]]
			mesure.minimum = reglage["minimum"]
			for a, b in zip(mesure.essayer(1.0) if not reglage["minimum"] else T.Mesure(doc).essayer(1.0), mesure.essayer(reglage["echelle"])):
				lignes.append([b["face"], "le texte remplit %d %% → %d %% de la hauteur de sa zone, sans être réduit ni coupé"
				               % (round(a["occupe"] * 100), round(b["occupe"] * 100))])
			mesure.minimum = None
			possible = mesure.echelle_en_hauteur()
			if possible and possible - reglage["echelle"] > 0.05 and mesure.decalage_a_droite_mm() >= 1.5:
				lignes.append(["Ce qui empêche plus grand", "le contenu est décalé de %s mm vers la droite dans son cadre : plus grand, les "
				               "lignes longues seraient coupées au bord. En réduisant ce décalage (« Contenu dans le cadre ») ou en "
				               "élargissant la zone, tout le bloc pourrait grandir de %d %%."
				               % (("%g" % mesure.decalage_a_droite_mm()).replace(".", ","), round((possible - 1) * 100))])
			if len(mesure.imprimes) > 1:
				lignes.append(["Autres langues", "elles reprennent les mêmes tailles, ligne pour ligne."])
			params = {"nom": doc.name}
			if p.get("taille_minimale") not in (None, ""):
				params["taille_minimale"] = float(str(p["taille_minimale"]).replace(",", "."))
			return {"titre": "Ajuster la taille des caractéristiques pour qu’elles soient bien visibles", "lignes": lignes, "params": params}
		if action == "reprendre_logo":
			quoi, source, apercu = _retouche_logo(doc, p)
			lignes.append(["Logo repris de", "%s — %s" % (source.name, _court(source.nom_produit, 60))])
			if "principal" in quoi:
				sans_logo_propre = [f["libelle"] for f in apercu if any(z.get("zone") == "logo" and not z.get("logo") for z in f.get("zones") or [])]
				propres = [f["libelle"] for f in apercu if any(z.get("zone") == "logo" and z.get("logo") for z in f.get("zones") or [])]
				lignes += [["Logo principal", "%s → %s" % (fichier(url_logo(doc)) if url_logo(doc) else "aucun", fichier(quoi["principal"]))],
				           ["Faces qui changent", ", ".join(sans_logo_propre) or "aucune pour l’instant"]]
				if propres:
					lignes.append(["Faces qui gardent leur propre logo", ", ".join(propres)])
				lignes.append(["L’ancien logo", "Il reste dans la Médiathèque du design."])
				return {"titre": "Reprendre le logo principal de %s" % source.name, "lignes": lignes,
				        "params": {"nom": doc.name, "source": source.name}}
			for modifiee, url in quoi["faces"]:
				suivent = _copieuses(apercu, modifiee["code"])
				lignes.append([modifiee["libelle"] + (" (et %s, qui la copie)" % ", ".join(suivent) if suivent else ""),
				               "%s → %s" % (fichier(R.logo_de_la_face(apercu, modifiee["code"], url_logo(doc)) or "aucun"), fichier(url))])
			lignes.append(["L’ancien logo", "Il reste dans la Médiathèque du design."])
			return {"titre": "Reprendre le logo de %s sur %s" % (source.name, ", ".join("« %s »" % m["libelle"] for m, _u in quoi["faces"])),
			        "lignes": lignes, "params": {"nom": doc.name, "source": source.name, "codes": quoi["codes"]}}
	except R.Impossible as e:
		raise Refus(str(e))
	raise Refus("Action inconnue.")


def _executer_retouche(action: str, p: dict) -> dict:
	"""Recalcule la retouche sur le design tel qu'il est AU MOMENT DU CLIC, puis enregistre par la fonction de l'écran."""
	from aquaworld_ia.assistant import retouches as R
	from aquaworld_ia.emballage import studio

	doc = frappe.get_doc("Design Emballage", p["nom"])
	doc.check_permission("write")
	ici = {"cible": "design", "nom": doc.name, "etape": "3"}
	try:
		if action == "fond_des_faces":
			fonds, changements, _codes, _reglage = _retouche_fond(doc, p)
			if not changements:
				return {"message": "Rien à changer : ces faces étaient déjà sur ce réglage.", "ouvrir": ici}
			studio.enregistrer(doc.name, {"fonds_faces": fonds})
			fait = "Le fond est changé sur %d face%s." % (len(changements), "s" if len(changements) > 1 else "")
			try:
				from aquaworld_ia.emballage import resolution

				resolution.lancer_pdf(doc.name)
			except frappe.ValidationError as e:
				# Le fond est enregistré ; seul le PDF n'a pas pu partir (dimensions manquantes, traitement en cours…).
				raison = frappe.utils.strip_html(str(e))[:200]
				frappe.clear_messages()
				return {"message": "%s Le PDF n’a pas pu être recomposé (%s) : créez-le à l’étape 4." % (fait, raison), "ouvrir": ici}
			return {"message": "%s Le PDF se recompose : environ une minute, puis regardez Aperçu imprimé." % fait,
			        "ouvrir": {"cible": "design", "nom": doc.name, "etape": "4"}, "suivre": True}
		if action == "couleur_texte":
			mep, faites, _codes, _genre, _apercu = _retouche_couleur(doc, p)
			studio.enregistrer(doc.name, {"mise_en_page": mep})
			return {"message": "La couleur est changée sur %s. Elle se voit dans Édition ; actualisez le PDF à l’étape 4 pour "
			                   "l’imprimer." % ", ".join("« %s »" % f["libelle"] for f, _a in faites), "ouvrir": ici}
		if action == "ajouter_a_la_palette":
			palette, _avant, nouvelles = R.ajouter_a_la_palette(doc.get("palette"), p.get("couleur"))
			studio.enregistrer(doc.name, {"palette": palette})
			return {"message": "%d couleur%s ajoutée%s à la palette. Elles sont proposées en pastilles dans les réglages de "
			                   "couleur." % (len(nouvelles), "s" if len(nouvelles) > 1 else "", "s" if len(nouvelles) > 1 else ""), "ouvrir": ici}
		if action == "taille_des_caracteristiques":
			from aquaworld_ia.assistant import textes_emballage as T

			mesure, reglage = _retouche_tailles(doc, p)
			valeurs = {"caracteristiques": "\n".join(reglage["lignes"]), "taille_caracteristiques": reglage["bloc"]}
			# Une zone qui impose sa propre taille (réglage « Taille (pt) » d'un texte) suit la même échelle.
			mep, touche = _objet(doc.get("mise_en_page")), False
			for zones in mep.values():
				for z in zones if isinstance(zones, list) else []:
					typo = z.get("typo") if isinstance(z, dict) and isinstance(z.get("typo"), dict) else None
					if z.get("zone") == T.GENRE and typo and typo.get("taille"):
						typo["taille"] = T.a_l_echelle([], float(typo["taille"]), reglage["echelle"], reglage["minimum"])[1]
						touche = True
			if touche:
				valeurs["mise_en_page"] = mep
			studio.enregistrer(doc.name, valeurs)
			return {"message": "Les tailles des caractéristiques sont ajustées : la plus petite ligne est à %s pt. Regardez les "
			                   "côtés dans Édition ; actualisez le PDF à l’étape 4 pour l’imprimer."
			                   % ("%g" % min(T.tailles(reglage["lignes"], reglage["bloc"]))).replace(".", ","), "ouvrir": ici}
		if action == "reprendre_logo":
			quoi, source, _apercu = _retouche_logo(doc, p)
			copies = {}

			def copie(url):      # un même logo repris sur plusieurs faces n'est copié qu'une fois
				if url not in copies:
					copies[url] = studio._copier_fichier(url, "%s-logo-de-%s" % (doc.name, source.name), "Design Emballage", doc.name)
				return copies[url]

			if "principal" in quoi:
				studio.enregistrer(doc.name, {"logo": copie(quoi["principal"])})
				return {"message": "Le logo principal est remplacé par celui de %s. L’ancien reste dans la Médiathèque." % source.name,
				        "ouvrir": {"cible": "design", "nom": doc.name, "etape": "2"}}
			mep = _objet(doc.get("mise_en_page"))
			apercu, _decrites = _plan(doc)
			for modifiee, url in quoi["faces"]:
				mep, _face = R.poser_logo(mep, apercu, modifiee["code"], copie(url))
			studio.enregistrer(doc.name, {"mise_en_page": mep})
			return {"message": "Le logo de %s est posé sur %s. Il se voit dans Édition ; actualisez le PDF à l’étape 4 pour "
			                   "l’imprimer." % (source.name, ", ".join("« %s »" % m["libelle"] for m, _u in quoi["faces"])), "ouvrir": ici}
	except R.Impossible as e:
		frappe.throw(_(str(e)))
	frappe.throw(_("Action inconnue."))


def _cle(jeton: str) -> str:
	if not isinstance(jeton, str) or not re.fullmatch(r"[A-Za-z0-9]{24,64}", jeton):
		frappe.throw(_("Cette confirmation est invalide. Redemandez l’action à l’assistant."))
	return PREFIXE + sha256(jeton.encode()).hexdigest()


def preparer(espace: str, action: str, **p) -> dict:
	"""-> la carte à afficher {jeton, titre, lignes, cout, bouton}. Lève Refus si l'action n'est pas possible."""
	if action not in ACTIONS or ACTIONS[action]["espace"] != espace:
		raise Refus("Cette action n’existe pas dans cet outil.")
	p = {k: (v if isinstance(v, (int, float)) and not isinstance(v, bool) else _court(v, LONGUEURS.get(k, 140)))
	     for k, v in p.items() if v not in (None, "")}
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
	if action == "appliquer_format":
		from aquaworld_ia.documents_produit import service

		service.appliquer_format(p["nom"], p["identifiant"], 1, p["modifie_le"])
		return {"message": "Format appliqué au dossier. Les versions existantes sont conservées.",
			"ouvrir": {"cible": "dossier", "nom": p["nom"], "etape": "presenter"}}
	if ACTIONS[action].get("sur_la_fiche"):
		return _executer_sur_la_fiche(action, p)
	if "lancer" in ACTIONS[action]:
		from aquaworld_ia.documents_produit import service

		if p.get("consigne"):
			# La consigne dictée à l'assistant rejoint celles du dossier, par l'enregistrement de l'écran : c'est là que
			# la rédaction les lit, et l'employé les y retrouve.
			actuelles = (service.dossier(p["nom"], "write").consignes or "").strip()
			if p["consigne"] not in actuelles:
				service.enregistrer(p["nom"], {"consignes": (actuelles + "\n" + p["consigne"]).strip()})
		lot = {"articles": p["articles"], "forcer": p.get("forcer") or 0} if p.get("articles") else {}
		service.lancer(p["nom"], ACTIONS[action]["lancer"], document_name=p.get("document"), langue=p.get("langue"),
		               libelle=p.get("libelle"), **lot)
		message = {
			"fiches_variantes": "C’est lancé pour %d variante%s. Quand c’est fini : ouvrez chaque fiche (bouton Ouvrir de sa "
			                    "ligne) et relisez-la." % (len(p.get("articles") or []), "s" if len(p.get("articles") or []) > 1 else ""),
			"lire_photos": "La lecture des photos est lancée. Ensuite, ouvrez « Photos lues » et corrigez ce que l’IA a mal vu.",
			"valider_fiches_variantes": "La validation est lancée : le PDF de chaque fiche sera joint à l’article de sa variante.",
		}.get(action, "C’est lancé. La progression s’affiche dans le dossier ; le résultat arrive à l’étape Relire et produire.")
		return {"message": message, "ouvrir": {"cible": "dossier", "nom": p["nom"], "etape": "relire"}}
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
	if ACTIONS[action].get("retouche"):
		return _executer_retouche(action, p)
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
