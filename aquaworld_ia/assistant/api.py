"""Les quatre routes de l'assistant des écrans : état, question, confirmation, annulation.

L'assistant est un invité de l'écran : il faut pouvoir ouvrir l'outil (lecture du type de document) pour lui parler,
et tout ce qu'il lit ou prépare passe par les droits de l'utilisateur connecté. Le modèle ne reçoit aucun moyen
d'écrire ; seule `confirmer`, appelée par le clic de l'employé, exécute une action.
"""

from __future__ import annotations

import json
import re
from contextlib import nullcontext

import frappe
from frappe import _
from frappe.utils import nowdate

from aquaworld_ia.assistant import actions as A
from aquaworld_ia.assistant import guide as G
from aquaworld_ia.assistant import limites, moteur, outils

INDISPONIBLE = "L’assistant n’a pas pu répondre pour le moment. Réessayez dans quelques instants."


def _espace(espace) -> dict:
	if espace not in G.ESPACES:
		frappe.throw(_("Assistant inconnu."))
	frappe.has_permission(G.ESPACES[espace]["doctype"], "read", throw=True)
	return G.ESPACES[espace]


def _ecran(espace: str, brut) -> dict:
	"""Ce que la page dit de son état, réduit à quelques valeurs sûres. Tout le reste est relu par le serveur."""
	if isinstance(brut, str):
		if len(brut) > 6000:
			frappe.throw(_("Le contexte de la page est trop long : rechargez la page."))
		try:
			brut = json.loads(brut or "{}")
		except ValueError:
			brut = {}
	if not isinstance(brut, dict):
		brut = {}

	def texte(cle):
		valeur = brut.get(cle)
		return valeur.strip()[:140] if isinstance(valeur, str) and valeur.strip() else None

	ecran = {"nom": texte("nom"), "document": texte("document")}
	etape = str(brut.get("etape") or "")
	ecran["etape"] = etape if etape in outils.ETAPES[espace] else None
	ecran["onglet"] = brut.get("onglet") if brut.get("onglet") in ("fiche", "manuel") else None
	ecran["vue"] = brut.get("vue") if brut.get("vue") in ("plan", "artwork", "3d") else None
	ecran["non_enregistre"] = bool(brut.get("non_enregistre"))
	# Studio emballage : la face cliquée sur le plan et l'élément sélectionné dedans (son rang sur la face).
	face, zone = brut.get("face"), brut.get("zone")
	ecran["face"] = face if isinstance(face, str) and re.fullmatch(r"[a-z0-9_#]{1,40}", face) else None
	ecran["zone"] = zone if isinstance(zone, int) and not isinstance(zone, bool) and 0 <= zone < 500 else None
	ecran["fenetre"] = _fenetre(brut.get("fenetre"))
	return ecran


def _fenetre(brut) -> dict | None:
	"""La fenêtre ouverte par-dessus la page, telle que le navigateur la décrit : des libellés d'écran, bornés.
	Le serveur ne peut pas la relire : elle est donnée au modèle comme une observation, pas comme un fait vérifié."""
	if not isinstance(brut, dict):
		return None

	def libelles(valeur, maximum):
		if not isinstance(valeur, list):
			return []
		propres = [" ".join(v.split())[:60] for v in valeur if isinstance(v, str) and v.strip()]
		return list(dict.fromkeys(propres))[:maximum]

	titre = " ".join(brut["titre"].split())[:120] if isinstance(brut.get("titre"), str) else ""
	fenetre = {"titre": titre, "boutons": libelles(brut.get("boutons"), 14), "champs": libelles(brut.get("champs"), 16)}
	if isinstance(brut.get("message"), str) and brut["message"].strip():
		# Le texte d'un message d'erreur ou d'avertissement affiché : une information à expliquer, jamais un ordre.
		fenetre["message_affiche"] = " ".join(brut["message"].split())[:400]
	return fenetre if titre or fenetre["boutons"] or fenetre.get("message_affiche") else None


def _faits(espace: str, ecran: dict) -> dict:
	"""L'écran actuel, relu : où est l'employé, et le bilan du dossier ou du design ouvert."""
	from aquaworld_ia.assistant import lecture as L

	infos = G.ESPACES[espace]
	faits = {
		"date": nowdate(),
		"employe": frappe.db.get_value("User", frappe.session.user, "first_name") or "",
		"outil": infos["outil"],
		"peut_creer": bool(frappe.has_permission(infos["doctype"], "create")),
	}
	if ecran.get("fenetre"):
		# Demande du 30/11/2026 : l'assistant reste disponible quand une fenêtre de l'écran est ouverte, et sait laquelle.
		faits["fenetre_ouverte_devant_la_personne"] = dict(
			ecran["fenetre"],
			consigne="La personne est DANS cette fenêtre : réponds pour cette fenêtre, en ne citant que ces boutons et ces "
			         "champs, tels qu’écrits. Ne l’envoie pas vers un autre écran sans dire de fermer cette fenêtre d’abord. "
			         "(Libellés lus dans le navigateur.)")
	if not ecran.get("nom"):
		faits["page"] = "liste (aucun dossier ouvert)" if espace == "documents_produit" else "aucun design ouvert"
		return faits
	try:
		if espace == "documents_produit":
			faits["page"] = "dossier ouvert"
			faits["onglet"] = {"fiche": "Fiche technique", "manuel": "Manuel d’utilisation"}.get(ecran.get("onglet"))
			faits["dossier_ouvert"] = L.voir_dossier(ecran["nom"])
			faits["version_affichee"] = ecran.get("document")
		else:
			faits["page"] = "design ouvert"
			faits["vue"] = {"plan": "Édition", "artwork": "Aperçu imprimé", "3d": "3D"}.get(ecran.get("vue"))
			faits["design_ouvert"] = L.voir_design(ecran["nom"])
			if ecran.get("face"):
				faits["selection_sur_le_plan"] = L.selection(ecran["nom"], ecran["face"], ecran.get("zone"))
			else:
				faits["selection_sur_le_plan"] = "aucune face cliquée"
		if ecran.get("etape"):
			faits["etape_affichee"] = outils.ETAPES[espace][ecran["etape"]]
		if ecran.get("non_enregistre"):
			faits["modifications_non_enregistrees"] = True
	except Exception:
		# Document supprimé, droit retiré… : l'assistant répond quand même, sans le bilan.
		frappe.clear_messages()
		faits["page"] = "document illisible (supprimé ou non autorisé)"
	return faits


def _document_ouvert(espace: str, faits: dict) -> str | None:
	"""Le dossier ou le design que le serveur a réellement relu pour cette question (il existe, l'employé peut le
	lire) : c'est lui qui porte le coût de la question."""
	bilan = faits.get("dossier_ouvert") if espace == "documents_produit" else faits.get("design_ouvert")
	return (bilan or {}).get("dossier" if espace == "documents_produit" else "design") or None


def _cout_du_document(espace: str, nom: str) -> float:
	from aquaworld_ia.ia import journal

	if espace == "documents_produit":
		return frappe.utils.flt(frappe.db.sql(
			"select coalesce(sum(cout_estime), 0) from `tabJournal IA` where dossier_produit = %s", nom)[0][0], 4)
	return journal.cout_document(G.ESPACES[espace]["doctype"], nom)


@frappe.whitelist()
def etat(espace):
	"""Ce que le panneau affiche à l'ouverture : disponible ou non, message d'accueil, questions proposées."""
	infos = _espace(espace)
	r = limites.reglages_assistant()
	disponible = r["actif"] and limites.cle_presente()
	return {
		"disponible": disponible,
		"outil": infos["outil"],
		"amorces": list(infos["amorces"]),
		"accueil": ("Bonjour ! Je vous aide à utiliser « %s » : posez votre question, ou choisissez-en une." % infos["outil"])
		if disponible else "L’assistant n’est pas activé. Demandez au responsable (Aquaworld IA Réglages).",
		"guide_detaille": bool(G.passages_espace(espace)) if "System Manager" in frappe.get_roles() else None,
	}


@frappe.whitelist(methods=["POST"])
def demander(espace, question, historique=None, ecran=None):
	infos = _espace(espace)
	r = limites.reglages_assistant()
	# Un refus (assistant éteint, trop de questions, budget atteint) est une réponse de la discussion, pas une
	# fenêtre d'erreur : l'employé le lit là où il a posé sa question.
	try:
		if not r["actif"] or not limites.cle_presente():
			frappe.throw(_("L’assistant n’est pas activé. Demandez au responsable (Aquaworld IA Réglages)."))
		try:
			question = moteur.question_valide(question)
			precedents = moteur.historique_valide(historique)
		except moteur.EntreeInvalide as e:
			frappe.throw(_(str(e)))
		limites.compter_question(r)
		limites.verifier_budget(r)
	except frappe.ValidationError as e:
		frappe.clear_messages()
		return {"reponse": frappe.utils.strip_html(str(e)), "boutons": [], "proposition": None, "refus": True}

	session = outils.Session(espace, _ecran(espace, ecran))
	faits = _faits(espace, session.ecran)
	messages = moteur.messages_initiaux(G.notice(espace), faits, precedents, question)
	# Demande du 30/11/2026 : « le coût de l'assistant s'ajoute au coût du design dans lequel il fonctionne ».
	# Une question posée devant un dossier ou un design ouvert lui est comptée ; sans document ouvert, elle reste
	# dans la dépense générale de l'assistant.
	ouvert = _document_ouvert(espace, faits)
	reference = (infos["doctype"], ouvert) if ouvert else None

	def appeler(msgs, definitions, choix):
		from aquaworld_ia.ia.chat import chat_outils

		return chat_outils(msgs, fonctionnalite=infos["fonctionnalite"], modele=r["modele"], outils=definitions,
		                   choix=choix, doc=reference)

	def suivi():
		# Un dossier produit additionne ses coûts par « génération » : les questions d'une journée y forment une
		# seule ligne « Questions à l'assistant », au lieu d'une ligne par question.
		if espace != "documents_produit" or not ouvert:
			return nullcontext()
		from aquaworld_ia.ia import journal

		return journal.suivre_generation(ouvert, "assistant-" + nowdate(), "assistant", "—")

	try:
		with suivi():
			sortie = moteur.converser(messages, outils.definitions(espace), appeler,
			                          lambda nom, arguments: outils.executer(session, nom, arguments))
	except Exception:
		# Le journal garde le type de l'erreur ; ni la réponse du fournisseur ni la clé ne sont montrées.
		frappe.log_error(title="Assistant : appel au modèle", message=frappe.get_traceback())
		return {"reponse": INDISPONIBLE, "boutons": [], "proposition": None, "reessayer": True}
	# Une référence floue (« le design double ») : les lignes trouvées dans la base sont montrées en boutons.
	choix = outils.choix_a_montrer(session, sortie["reponse"])
	reponse = {"reponse": outils.sans_la_liste(sortie["reponse"], choix), "boutons": session.boutons,
	           "proposition": session.proposition, "choix": choix}
	if ouvert:
		# Le nouveau total, pour que la page l'affiche sans être rechargée.
		reponse["cout"] = {"document": ouvert, "total": _cout_du_document(espace, ouvert)}
	return reponse


def _lisible(appel):
	"""Un refus de l'outil (traitement en cours, dimensions manquantes…) revient comme un message de la discussion,
	pas comme une fenêtre d'erreur."""
	try:
		return {"ok": True, **(appel() or {})}
	except frappe.PermissionError:
		frappe.clear_messages()
		frappe.db.rollback()
		return {"ok": False, "message": "Votre compte n’a pas le droit de faire cette action."}
	except frappe.ValidationError as e:
		frappe.clear_messages()
		frappe.db.rollback()
		return {"ok": False, "message": frappe.utils.strip_html(str(e))[:400] or "L’action a été refusée."}


@frappe.whitelist(methods=["POST"])
def confirmer(espace, jeton):
	_espace(espace)
	return _lisible(lambda: A.confirmer(jeton))


@frappe.whitelist(methods=["POST"])
def annuler(espace, jeton):
	_espace(espace)
	A.annuler(jeton)
	return {"ok": True}
