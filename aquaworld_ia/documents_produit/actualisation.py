"""Diagnostic et reprise sélective de la présentation d'une fiche française, sans IA."""

from copy import deepcopy
import json

import frappe
from frappe.utils import get_datetime, now_datetime

from . import constats, contexte as C, domaines as D, gamme, photos, redaction, service, structure as S, variantes as V

CHOIX = ("photos", "legendes", "mise_en_page")


def selection(domaines, admis=CHOIX):
	if domaines is None or domaines == []:
		return set(admis)
	if not isinstance(domaines, list) or not all(isinstance(k, str) for k in domaines):
		raise ValueError("Indiquez une liste de domaines.")
	choix = set(domaines)
	if "presentation" in choix:
		choix = (choix - {"presentation"}) | {"mise_en_page"}
	if not choix.issubset(admis):
		raise ValueError("Domaines possibles : " + ", ".join(admis))
	return choix


def ouvrir(code, document, appliquer):
	if type(appliquer) is not int or appliquer not in (0, 1):
		raise ValueError("appliquer doit valoir 0 ou 1.")
	if bool(code) == bool(document) or not isinstance(code or document, str):
		raise ValueError("Donnez le code du produit ou le nom du document.")
	if document:
		nom = service.document(document).dossier
	else:
		d, a = redaction.ouvrir(code)
		if a.variant_of or not d.name:
			raise ValueError("Choisissez le produit parent d’un dossier existant.")
		nom = d.name
	if appliquer:
		frappe.has_permission(C.DOCUMENT, "create", throw=True)
	d = service.dossier(nom, "write" if appliquer else "read", verrou=bool(appliquer))
	if (appliquer and d.etat_traitement in ("En attente", "En cours") and d.debut_traitement
			and (now_datetime() - get_datetime(d.debut_traitement)).total_seconds() < 3900):
		raise ValueError("Un traitement est en cours. Attendez la fin puis relisez le dossier.")
	return d


def lignes_touchees(avant, actuel, contenu):
	"""Les références désignent les articles par code et les sources par rang, même après déplacement."""
	def articles(ctx):
		return {a["name"]: D.article(a) for a in [ctx.get("article"), *ctx.get("variantes", [])] if a}

	a, b = articles(avant), articles(actuel)
	modifies = {nom for nom in a.keys() | b.keys() if a.get(nom) != b.get(nom)}
	sources = set()
	for i in range(max(len(avant.get("sources", [])), len(actuel.get("sources", [])))):
		if D.fichiers(avant.get("sources", [])[i:i+1]) != D.fichiers(actuel.get("sources", [])[i:i+1]):
			sources.add("S" + str(i + 1))
	consignes = avant.get("consignes") != actuel.get("consignes")
	calcul = gamme.axes(avant.get("variantes")) != gamme.axes(actuel.get("variantes"))
	justifications = (avant.get("redaction_agent") or {}).get("justifications") or []
	resultat = []
	for nature in ("sections", "caracteristiques"):
		for i, row in enumerate(contenu.get(nature, [])):
			endroit = f"{nature}.{i}"
			refs = [r.strip() for r in row.get("source", "").split(";")]
			refs += [j["source"] for j in justifications if j["endroit"] == endroit]
			if row.get("image"):
				refs.append(row["image"])
			if row.get("article") in modifies or any(
					(r.startswith("Article ") and r[8:] in modifies) or r.partition(" ")[0] in sources
					or (consignes and r == "Consignes") or (calcul and r == gamme.CALCUL) for r in refs):
				resultat.append(endroit)
	for i, row in enumerate(contenu.get("variantes", [])):
		if row["article"] in modifies:
			resultat.append(f"variantes.{i}")
	if calcul and contenu.get("gamme"):
		resultat.append("gamme")
	return resultat


def diagnostic(avant, actuel, contenu):
	modifies = D.modifications(avant, actuel)
	rediger = bool(set(modifies).difference(D.PRESENTATION))
	resultat = dict(domaines_modifies=modifies, a_actualiser=bool(modifies), appel_ia=rediger,
		actualisation="À jour", lignes_touchees=[])
	if rediger:
		resultat.update(actualisation="Relire les données et corriger les lignes concernées de la fiche mère",
			lignes_touchees=lignes_touchees(avant, actuel, contenu),
			nombres_gamme=sorted(gamme.calcul(actuel.get("variantes"))))
	elif modifies:
		resultat.update(actualisation="Présentation à actualiser sans réécriture")
	return resultat


def presentation(avant, actuel, choix):
	"""Ne jamais copier les données ou les sources à l'occasion d'un changement graphique."""
	ctx = deepcopy(avant)
	if "mise_en_page" in choix:
		for k, domaine in D.CLASSEMENT["contexte"].items():
			if domaine != "mise_en_page":
				continue
			ctx.pop(k, None)
			if k in actuel:
				ctx[k] = deepcopy(actuel[k])
	if "photos" in choix or "legendes" in choix:
		# Une vue conservée suit son adresse et sa portée, jamais sa position.
		vues = deepcopy(actuel.get("images", []) if "photos" in choix else avant.get("images", []))
		modele = actuel if "legendes" in choix else avant
		restantes = list(modele.get("images", []))
		for vue in vues:
			for i, ref in enumerate(restantes):
				if vue["image"] == ref["image"] and vue.get("article") == ref.get("article"):
					vue["legende"] = restantes.pop(i).get("legende", "")
					break
		ctx["images"] = vues
	return ctx


def actualiser_fiche(code=None, document=None, domaines=None, appliquer=0, *, _dossier=None):
	choix = selection(domaines, (*CHOIX, "donnees"))
	d = _dossier or ouvrir(code, document, appliquer)
	mere = V.mere_courante(d.name)
	if not mere:
		raise ValueError("Créez d’abord la fiche du produit.")
	v = service.document(mere.name, "write" if appliquer else "read")
	avant, contenu = json.loads(v.contexte_json), json.loads(v.contenu_json)
	actuel = redaction.contexte_fiche(d)
	comparable = C.comparer_fichiers(avant, actuel, not v.get("empreintes_domaines"))
	bilan = diagnostic(comparable, actuel, contenu)
	ctx = presentation(comparable, actuel, choix)
	changes = D.modifications(comparable, ctx)
	if document and document != v.name:
		# Rejeu de la même demande après perte de la réponse, sans toucher à une autre version.
		initiale = service.document(document)
		if (changes or initiale.variante or initiale.langue != "fr" or initiale.type_document != V.GENRE
				or initiale.dossier != d.name or initiale.numero + 1 != v.numero):
			raise ValueError("Relisez la dernière fiche française du produit.")
	if any(im.get("article") and im["article"] not in {d.article, *(a["name"] for a in avant.get("variantes", []))}
			for im in ctx.get("images", [])):
		raise ValueError("Une photo concerne une variante absente de cette version.")
	nouveau = photos.legendes(contenu, avant, ctx)
	if S.normaliser(nouveau, ctx) != nouveau:
		raise ValueError("La normalisation modifierait le texte. Relisez la version avant de la reprendre.")
	service.verifier_images(nouveau, ctx)
	trace = ctx.get("redaction_agent") or {}
	controles = constats.examiner(nouveau, ctx, justifications=trace.get("justifications"), dossier=d.name, document=v.name)
	if changes and appliquer:
		if trace:
			trace.update(controles)
		v = service.appliquer_entete(v, d, contexte_prepare=ctx)
	return dict(bilan, **controles, dossier=d.name, document=v.name, numero=v.numero, applique=bool(appliquer),
		identique=not changes, domaines_repris=changes, domaines_restants=D.modifications(ctx, actuel))
