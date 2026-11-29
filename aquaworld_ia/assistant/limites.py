"""Réglages, plafond et fréquence de l'assistant des écrans.

Trois garde-fous avant chaque question : l'assistant est activé, l'utilisateur n'a pas dépassé son nombre de
questions (par heure, par jour), et la dépense du mois reste sous le plafond propre à l'assistant ET sous le plafond
général de l'app. Aucun e-mail d'alerte ici : c'est un simple refus, expliqué à l'employé.
"""

from __future__ import annotations

import math

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from aquaworld_ia.assistant.guide import ESPACES

MODELE_DEFAUT = "gpt-6-luna"       # le modèle le moins cher de la grille (ia/couts.py) qui sait appeler des outils
PLAFOND_DEFAUT_USD = 5.0
QUESTIONS_HEURE_DEFAUT = 30
QUESTIONS_JOUR_DEFAUT = 100
RESERVE_USD = 0.01                 # ce qu'une question peut coûter au pire (quatre tours bornés)

FONCTIONNALITES = tuple(e["fonctionnalite"] for e in ESPACES.values())


def lire(reglages) -> dict:
	"""Les réglages de l'assistant à partir du Single `Aquaworld IA Reglages` (ou d'un dict). PUR.

	Une valeur jamais enregistrée (None) prend le défaut : l'assistant est donc actif dès l'installation, avec un
	petit plafond. Plafond 0 = pas de plafond propre (le plafond général de l'app reste appliqué)."""
	def lu(champ):
		return reglages.get(champ) if hasattr(reglages, "get") else getattr(reglages, champ, None)

	def entier(champ, defaut, maxi):
		valeur = lu(champ)
		return defaut if valeur in (None, "") else max(1, min(cint(valeur), maxi))

	actif = lu("assistant_actif")
	plafond = lu("assistant_plafond_usd")
	plafond = PLAFOND_DEFAUT_USD if plafond in (None, "") else flt(plafond)
	if not math.isfinite(plafond) or plafond < 0:
		plafond = PLAFOND_DEFAUT_USD
	return {
		"actif": True if actif in (None, "") else bool(cint(actif)),
		"modele": str(lu("modele_assistant") or "").strip() or MODELE_DEFAUT,
		"plafond_usd": round(plafond, 2),
		"questions_heure": entier("assistant_questions_heure", QUESTIONS_HEURE_DEFAUT, 500),
		"questions_jour": entier("assistant_questions_jour", QUESTIONS_JOUR_DEFAUT, 5000),
	}


def reglages_assistant() -> dict:
	from aquaworld_ia.ia.client import reglages

	return lire(reglages())


def cle_presente() -> bool:
	from aquaworld_ia.ia.client import _ai_settings, _valeur

	return bool(_valeur(_ai_settings(), "openai_api_key") or frappe.conf.get("openai_api_key"))


def depense_assistant(fonctionnalites: tuple = FONCTIONNALITES) -> float:
	debut = now_datetime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
	lignes = frappe.db.sql(
		"select coalesce(sum(cout_estime), 0) from `tabJournal IA` where horodatage >= %s and fonctionnalite in %s",
		(debut, tuple(fonctionnalites)))
	return flt(lignes[0][0] if lignes else 0, 4)


def verifier_budget(r: dict) -> None:
	from aquaworld_ia.ia import journal
	from aquaworld_ia.ia.client import reglages

	if r["plafond_usd"] > 0 and depense_assistant() + RESERVE_USD > r["plafond_usd"]:
		frappe.throw(_("Le budget mensuel de l’assistant est atteint. Demandez au responsable de le relever "
		               "(Aquaworld IA Réglages)."))
	general = flt(reglages().get("plafond_mensuel_usd"))
	if general > 0 and flt(journal.cout_du_mois()) + RESERVE_USD > general:
		frappe.throw(_("Le plafond IA mensuel de l’application est atteint : l’assistant est en pause jusqu’au mois "
		               "prochain, ou jusqu’à ce que le responsable relève le plafond."))


def compter_question(r: dict) -> None:
	"""Compte la question de l'utilisateur et refuse au-delà des limites. Le compteur vit dans Redis : il se remet à
	zéro tout seul à l'heure et au jour suivants."""
	cache = frappe.cache()
	maintenant = now_datetime()
	for periode, limite, duree, quand in (
		(maintenant.strftime("%Y%m%d%H"), r["questions_heure"], 3700, _("dans une heure")),
		(maintenant.strftime("%Y%m%d"), r["questions_jour"], 90000, _("demain")),
	):
		cle = cache.make_key("aqia-assistant:questions:%s:%s" % (frappe.session.user, periode))
		nombre = cache.incr(cle)
		if nombre == 1:
			cache.expire(cle, duree)
		if nombre > limite:
			frappe.throw(_("Vous avez posé beaucoup de questions : l’assistant reprend {0}.").format(quand))
