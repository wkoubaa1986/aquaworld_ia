"""Les PDF qui impriment une référence de membrane comme un débit sont recomposés (demande 26/12/2026 : la fiche
AP-SM-5-400GPD portait « 11400–1510 L/jour (3012-400 GPD) »). La conversion fautive se faisait à la composition
(unites.py) : le contenu enregistré est juste, aucun texte ni statut ne change, et aucun appel IA n'est fait.

Repris : chaque version validée, et la dernière version de chaque document, dont le PDF ENREGISTRÉ porte la valeur
fautive — lue dans le PDF, donc rien n'est refait deux fois. Le PDF validé d'une variante est joint de nouveau à son
article. Une erreur est consignée (Error Log) sans bloquer la migration ; pour rejouer :
`bench --site <site> execute aquaworld_ia.patches.v0_66.references_de_membrane.execute`.
"""
import json
import re

import frappe

DOCUMENT = "Document Produit"


def execute():
	if not frappe.db.exists("DocType", DOCUMENT):
		return
	refaits, echecs = [], []
	for r in concernes():
		try:
			if not fautif(r):
				continue
			refaire(r.name)
			frappe.db.commit()
			refaits.append(r.name)
		except Exception:
			frappe.db.rollback()
			echecs.append(r.name)
			frappe.log_error(title=f"Aquaworld IA : PDF {r.name} non recomposé (référence de membrane)", message=frappe.get_traceback())
	print("Aquaworld IA — références de membrane, PDF recomposés :", refaits or "aucun", "· échecs, voir Error Log :" if echecs else "", echecs or "")
	return {"refaits": refaits, "echecs": echecs}


def concernes():
	vus, resultat = set(), []
	for r in frappe.get_all(DOCUMENT, fields=["name", "dossier", "type_document", "langue", "variante", "statut", "pdf", "contenu_json"],
			order_by="numero desc, creation desc", limit_page_length=0):
		cle = (r.dossier, r.type_document, r.langue, r.variante or "")
		derniere = cle not in vus
		vus.add(cle)
		if r.pdf and (derniere or r.statut == "Validé") and valeurs_fautives(json.loads(r.contenu_json), r.langue):
			resultat.append(r)
	return resultat


def valeurs_fautives(contenu, langue="fr"):
	"""Ce que l'ancienne conversion imprimait pour des lignes qui sont des références. Pur."""
	from aquaworld_ia.documents_produit import unites as U

	resultat = []
	for c in contenu.get("caracteristiques") or []:
		ligne = (c.get("valeur", ""), c.get("unite", ""), c.get("nom", ""))
		faux = U.calculer(*ligne, langue) if U.est_reference(*ligne) else None
		if faux:
			resultat.append(faux)
	return resultat


def sans_blancs(texte):
	return re.sub(r"\s+", "", texte)


def fautif(r):
	import pymupdf

	from aquaworld_ia.documents_produit import contexte as C

	with pymupdf.open(stream=C.octets(r.pdf), filetype="pdf") as pdf:
		imprime = sans_blancs("".join(page.get_text() for page in pdf))
	return any(sans_blancs(v) in imprime for v in valeurs_fautives(json.loads(r.contenu_json), r.langue))


def refaire(name):
	from aquaworld_ia.documents_produit.latex import generer_pdf
	from aquaworld_ia.documents_produit.variantes import joindre_pdf_article

	v = frappe.get_doc(DOCUMENT, name)
	generer_pdf(v)   # garde le statut : une version validée reste validée
	if v.statut == "Validé" and v.get("variante") and v.type_document == "Fiche technique":
		joindre_pdf_article(v)
