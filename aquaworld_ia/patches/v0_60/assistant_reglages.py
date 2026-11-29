"""Réglages de l'assistant des outils (29/11/2026) : valeurs de départ écrites une seule fois.

Les nouveaux champs d'un réglage unique n'ont pas de valeur tant que le formulaire n'a pas été enregistré : la case
« Activer l'assistant » s'afficherait décochée alors que l'assistant répond (une valeur absente vaut « activé »), et
le premier enregistrement des Réglages l'éteindrait sans que personne l'ait voulu. Le patch pose donc les défauts —
assistant activé, modèle économique, 5 USD par mois, 30 questions par heure et 100 par jour et par employé — sans
toucher à une valeur déjà saisie. Une erreur est consignée (Error Log) sans bloquer la migration.
"""
import frappe

REGLAGES = "Aquaworld IA Reglages"
DEFAUTS = {
	"assistant_actif": 1,
	"modele_assistant": "gpt-6-luna",
	"assistant_plafond_usd": 5,
	"assistant_questions_heure": 30,
	"assistant_questions_jour": 100,
}


def execute():
	try:
		poses = appliquer()
		print("Aquaworld IA, réglages de l'assistant :", ", ".join(poses) or "déjà en place, rien fait")
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title="Aquaworld IA : réglages de l'assistant", message=frappe.get_traceback())


def appliquer() -> list:
	if not frappe.db.exists("DocType", REGLAGES):
		return []
	deja = {r[0] for r in frappe.db.sql(
		"select field from `tabSingles` where doctype = %s and field in %s", (REGLAGES, tuple(DEFAUTS)))}
	poses = []
	for champ, valeur in DEFAUTS.items():
		if champ in deja or not frappe.get_meta(REGLAGES).has_field(champ):
			continue
		frappe.db.set_single_value(REGLAGES, champ, valeur, update_modified=False)
		poses.append(champ)
	if poses:
		frappe.clear_document_cache(REGLAGES, REGLAGES)
	return poses
