"""Reprise rejouable des seuls libellés de l'écran validés par une personne."""

import json

import frappe

from aquaworld_ia.documents_produit import confirmations as F, contexte as C, plan


def validation(versions, commentaires):
	if any("Validation par l’agent MCP Articles" in (c or "") for c in commentaires):
		return None
	for version in versions:
		if any(c[0] == "statut" and c[2] == "Validé" for c in json.loads(version.data).get("changed", [])):
			if version.owner.casefold() in F.TECHNIQUES:
				return None
			return version.owner, version.creation
	# modified_by et modified peuvent correspondre à un simple PDF régénéré.
	return F.INCONNU, F.INCONNU


def reprendre(v, versions, commentaires):
	if v.statut != "Validé" or not (trace := validation(versions, commentaires)):
		return
	if trace[0] == F.INCONNU and (v.modified_by or "").casefold() in F.TECHNIQUES:
		return
	contenu = json.loads(v.contenu_json)
	for nature, champ in F.NOMS.items():
		for i, row in enumerate(contenu.get(nature, [])):
			if not plan.cle(row.get(champ)):
				continue
			for source in dict.fromkeys(s.strip() for s in (row.get("source") or "").split(";")):
				if F.HISTORIQUE.fullmatch(source):
					yield F.preuve(v, f"{nature}.{i}", row, source, *trace,
						"Reprise de la ligne validée dans " + v.name, v.name)


def retirer_ancien_role():
	# Certains sites de développement ont déjà joué la première reprise.
	nom = "Confirmation Fiches Produit"
	if frappe.db.exists("Role", nom):
		frappe.get_doc("Role", nom).remove_roles()
		frappe.delete_doc("Role", nom, ignore_permissions=True)


def execute():
	for dossier in frappe.get_all(C.DOSSIER, pluck="name"):
		actives = F.actives(dossier)
		connues = set(frappe.get_all(F.TABLE, filters={"dossier": dossier}, pluck="cle_reprise"))
		for nom in frappe.get_all(C.DOCUMENT, filters={"dossier": dossier, "statut": "Validé"},
				pluck="name", order_by="creation asc, numero asc"):
			v = frappe.get_doc(C.DOCUMENT, nom)
			historique = frappe.get_all("Version", filters={"ref_doctype": C.DOCUMENT, "docname": nom},
				fields=["owner", "creation", "data"], order_by="creation desc")
			commentaires = frappe.get_all("Comment", filters={"reference_doctype": C.DOCUMENT,
				"reference_name": nom, "comment_type": "Comment"}, pluck="content")
			for p in reprendre(v, historique, commentaires):
				if p["cle_reprise"] in connues:
					continue
				# Un rejeu ne déclasse jamais le geste d'une personne à l'écran.
				if any(a["origine"] in ("écran", "agent MCP") and F.cle(a) == F.cle(p) for a in actives):
					p["etat"] = F.REMPLACE
				F.enregistrer(p, actives)
				connues.add(p["cle_reprise"])
