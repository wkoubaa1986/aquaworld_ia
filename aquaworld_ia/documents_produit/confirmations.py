"""Preuves humaines du dossier, hors du contenu et des empreintes des versions."""

from collections import defaultdict
import json
import re

import frappe
from frappe.utils import now_datetime

from . import plan, structure as S

TABLE = "Confirmation Fiche Produit"
TECHNIQUES = {"guest", "articles.chatgpt@aquaworld.local", "assistant.chatgpt@aquaworld.local"}
ACTIF, REMPLACE = "En vigueur", "Remplacée"
INCONNU = "inconnu (avant le suivi)"
CONFORMITE = "conformité"
OBJETS = ("Produit complet", "Composant", "Définition du sigle")
CONFIRMABLES = {"contradiction_mere", "nombre_absent", "source_inconnue", "confirmation_perimee", "conformite_absente"}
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
	return dict(dossier=v.dossier, libelle=libelle, genre="information", nature=nature, intitule=row[NOMS[nature]],
		texte=description(nature, row), article=v.variante or row.get("article") or "",
		confirme_par=auteur, confirme_le=str(date), origine=origine, document_produit=v.name,
		endroit=endroit, justification=justification, etat=ACTIF,
		cle_reprise=S.empreinte([v.dossier, v.name, endroit, libelle, origine]))


def ligne_cle(p):
	return p["nature"], plan.cle(p["intitule"]), p.get("article") or ""


def cle(p):
	# Les déclarations de plusieurs sigles et la justification des chiffres coexistent sur une ligne.
	return (*ligne_cle(p), p.get("genre") or "information", (p.get("sigle") or "").upper())


def actives(dossier):
	# Accès après contrôle du dossier par service.dossier. Aucune identité ni justification dans le contexte.
	return frappe.get_all(TABLE, filters={"dossier": dossier, "etat": ACTIF},
		fields=["name", "nature", "intitule", "article", "libelle", "texte", "confirme_le", "origine",
			"document_produit", "cle_reprise", "genre", "sigle", "objet", "composant"],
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
			if p.get("etat", ACTIF) == ACTIF and p["libelle"] == libelle and ligne_cle(p) == (nature, nom, article):
				return p


def couvre(p, row):
	# Ne pas accepter un changement de matière ou d'unité au seul motif que les chiffres restent les mêmes.
	from . import constats

	texte = description(p["nature"], row)
	avant = p["texte"] or ""
	titre = row[NOMS[p["nature"]]]
	return (" ".join(texte.split()) == " ".join(avant.split())
		and constats.nombres(titre + "\n" + texte) <= constats.nombres(p["intitule"] + "\n" + avant))


def historique(dossier):
	"""Le journal nominatif reste à l'écran, hors contexte des agents et des PDF."""
	from . import contexte as C

	versions = frappe.get_list(C.DOCUMENT, filters={"dossier": dossier}, pluck="name", limit_page_length=0)
	if not versions:
		return []
	return frappe.get_all(TABLE, filters={"dossier": dossier, "document_produit": ["in", versions]},
		fields=["document_produit", "endroit", "intitule", "texte", "article", "confirme_par", "confirme_le",
			"origine", "justification", "etat", "genre", "sigle", "objet", "composant"], order_by="creation desc")


def note_validation(v):
	"""Compter les lignes effectivement couvertes, sans les paroles ni les identités."""
	if v.langue != "fr":
		return ""
	from . import constats

	contenu, ctx = json.loads(v.contenu_json), json.loads(v.contexte_json)
	refs = {ref.strip() for nature in NOMS for row in contenu.get(nature, [])
		for ref in (row.get("source") or "").split(";")}
	preuves = constats._confirmations(v.dossier, refs)
	if not preuves:
		return ""
	parent = ctx["article"]["name"]
	origines = defaultdict(set)
	for nature in NOMS:
		for i, row in enumerate(contenu.get(nature, [])):
			for ref in (row.get("source") or "").split(";"):
				p = trouver(preuves, row, nature, ref.strip(), parent, v.variante or row.get("article") or parent)
				if p and couvre(p, row):
					origine = p["origine"] if p["origine"] in ("écran", "agent MCP") else "reprise"
					origines[origine].add((nature, i))
	if not origines:
		return ""
	total = len(set().union(*origines.values()))
	return f"Lignes confirmées · {total} (" + ", ".join(f"{o} · {len(l)}" for o, l in sorted(origines.items())) + ")"


def admissible(v, point, row):
	return (v.langue == "fr" and v.statut == "Brouillon" and point["code"] in CONFIRMABLES and row
		and (v.type_document == S.TYPES[0] or point["endroit"].startswith("sections.")))


def propositions(v, contenu, constats):
	resultat = []
	for p in constats:
		row = ligne(contenu, p["endroit"])
		if not admissible(v, p, row):
			continue
		nature = p["endroit"].split(".")[0]
		titre = row[NOMS[nature]]
		if plan.cle(titre):
			resultat.append(dict(endroit=p["endroit"], code=p["code"], valeur=p["valeur"],
				titre=titre, texte=description(nature, row), article=v.variante or row.get("article") or ""))
	return resultat


def question(p):
	debut = f'La fiche dit « {p["titre"]} — {p["texte"]} ».'
	portee = p["article"] or "toute la gamme"
	if p["code"] == "conformite_absente":
		return (f'{debut} Confirmez-vous la mention {p["valeur"]} pour {portee} ? '
			"Concerne-t-elle le produit complet, un composant (lequel ?) ou seulement la définition du sigle ?")
	return f"{debut} Confirmez-vous cette ligne pour {portee} ?"


def _demande(d):
	requis = {"endroit", "code", "valeur", "paroles"}
	if not isinstance(d, dict) or not requis <= d.keys() or d.keys() - requis - {"genre", "sigle", "objet", "composant"}:
		raise ValueError("Chaque confirmation demande endroit, code, valeur et paroles.")
	if not all(isinstance(val, str) for val in d.values()) or not S.texte(d["paroles"], 2000):
		raise ValueError("Citez dans paroles la réponse de la personne à cette ligne.")
	return d


def _declaration(d, p):
	from . import constats

	if p["code"] != "conformite_absente":
		if d.get("genre", "information") != "information" or any(d.get(k) for k in ("sigle", "objet", "composant")):
			raise ValueError("Seule une mention de conformité ouverte peut recevoir une déclaration.")
		return dict(genre="information")
	sigle = p["valeur"]
	if (d.get("genre", CONFORMITE) != CONFORMITE or d.get("sigle", sigle).upper() != sigle.upper()
			or not constats.CONFORMITE.fullmatch(sigle)):
		raise ValueError("Reprenez exactement le sigle du constat de conformité.")
	objet = d.get("objet")
	if objet not in OBJETS:
		raise ValueError("Précisez l’objet de la déclaration de conformité.")
	composant = S.texte(d.get("composant", ""), 140)
	if objet == "Composant":
		nom = plan.cle(composant)
		if not nom or f" {nom} " not in " " + plan.cle(p["titre"] + " " + p["texte"]) + " ":
			raise ValueError("Nommez un composant qui figure dans le texte de la ligne.")
	elif composant:
		raise ValueError("Précisez un composant uniquement pour l’objet Composant.")
	return dict(genre=CONFORMITE, sigle=sigle, objet=objet, composant=composant)


def _cle_demande(d, document):
	return S.empreinte([document, d])


def _rejeu(demandes, v, derniere, actives):
	# Un appel perdu peut désigner le brouillon précédent. Ne jamais en profiter pour écrire sur le suivant.
	contenu = json.loads(derniere.contenu_json)
	par_cle = {p["cle_reprise"]: p for p in actives
		if p["origine"] == "agent MCP" and p.get("document_produit") == v.name}
	for d in demandes:
		p = par_cle.get(_cle_demande(d, v.name))
		row = ligne(contenu, d["endroit"])
		if not p or not row or p["libelle"] not in [ref.strip() for ref in row["source"].split(";")]:
			return False
		nature = d["endroit"].split(".")[0]
		portee = derniere.variante or row.get("article") or ""
		if ligne_cle(p) != (nature, plan.cle(row[NOMS[nature]]), portee) or not couvre(p, row):
			return False
	return True


def _preparer(v, contenu, ouverts, demandes, origine, actives):
	from . import contexte as C, diagnostic

	proposes = {(p["endroit"], p["code"], p["valeur"]): p for p in propositions(v, contenu, ouverts)}
	date = now_datetime()
	lignes, preuves = [], {}
	for d in demandes:
		endroit = d["endroit"]
		p = proposes.get((endroit, d["code"], d["valeur"]))
		if not p:
			raise ValueError("Ce constat ne peut plus être confirmé. Relisez le brouillon.")
		row = ligne(contenu, endroit)
		if p["article"]:
			C.article_lisible(p["article"])
		libelle = "Confirmation de l’entreprise du " + date.strftime("%d/%m/%Y à %H:%M:%S")
		declaration = _declaration(d, p)
		if declaration["genre"] == CONFORMITE:
			libelle += " · " + declaration["sigle"]
		preuve_ligne = preuve(v, endroit, row, libelle, frappe.session.user, date, d["paroles"], origine)
		preuve_ligne.update(declaration)
		preuve_ligne["cle_reprise"] = _cle_demande(d, v.name)
		if cle(preuve_ligne) in preuves:
			raise ValueError("Donnez une seule confirmation par ligne, sigle et portée.")
		preuves[cle(preuve_ligne)] = preuve_ligne
		# Ne remplacer que la référence devenue invalide. Conserver les preuves documentaires.
		ecartes = {a["libelle"] for a in actives if cle(a) == cle(preuve_ligne)}
		if declaration["genre"] == CONFORMITE:
			# Une variante peut renouveler sa propre mention héritée devenue périmée.
			ecartes.update(a["libelle"] for a in actives if a.get("genre") == CONFORMITE
				and a["sigle"].upper() == declaration["sigle"].upper() and a["nature"] == preuve_ligne["nature"]
				and plan.cle(a["intitule"]) == plan.cle(p["titre"]) and not couvre(a, row))
		else:
			ecartes.update(e["valeur"] for e in ouverts if e["endroit"] == endroit
				and e["code"] in ("source_inconnue", "confirmation_perimee"))
		refs = [s.strip() for s in row["source"].split(";") if s.strip() and s.strip() not in ecartes]
		row["source"] = S.texte(" ; ".join([*refs, libelle]), 600)
		lignes.append(dict(p, **declaration, libelle_endroit=diagnostic.situer(p, contenu)["libelle_endroit"],
			portee=p["article"] or "Toute la gamme", libelle=libelle, question=question(p)))
	return lignes, preuves.values()


def _resultat(v, lignes, deja=False):
	from . import diagnostic

	bilan = diagnostic.pour_version(v)
	appel = dict(document=v.name, type_document=v.type_document)
	suite = dict(outil="diagnostiquer_fiche", arguments=appel)
	if bilan["pret_a_valider"]:
		suite = dict(outil="apercu_fiche", arguments=dict(appel, modele="actuel"))
	return dict(applique=not deja, deja_confirme=deja, document=v.name, confirmations=lignes,
		message="Déjà confirmé" if deja else "Confirmations enregistrées", diagnostic=bilan, suite=suite)


def _traiter(name, demandes, appliquer, origine, genre=None):
	from . import constats, contexte as C, redaction, service

	if not isinstance(name, str) or not name.strip():
		raise ValueError("Indiquez le nom de la version enregistrée.")
	parent = service.document(name, "write").dossier
	if origine == "écran" and not habilite(parent):
		raise frappe.PermissionError("La confirmation à l’écran demande un compte personnel avec écriture sur le dossier.")
	d = service.dossier(parent, "write", verrou=True)
	if d.etat_traitement in ("En attente", "En cours"):
		raise ValueError("Attendez la fin du traitement du dossier avant de confirmer.")
	frappe.db.get_value(C.DOCUMENT, name, "name", for_update=True)
	v = service.document(name, "write")
	if v.dossier != d.name or (genre and v.type_document != genre) or v.langue != "fr" or v.statut != "Brouillon":
		raise ValueError("Choisissez le dernier brouillon français du type demandé.")
	derniere = redaction.derniere(d, v.type_document, v.langue, v.variante)
	if not derniere:
		raise ValueError("Relisez la dernière version avant de confirmer.")
	actives_du_dossier = actives(d.name)
	if origine == "agent MCP" and actives_du_dossier:
		actuelle = service.document(derniere.name, "write")
		if _rejeu(demandes, v, actuelle, actives_du_dossier):
			return _resultat(actuelle, [], deja=True)
	if derniere.name != v.name:
		raise ValueError("Relisez la dernière version avant de confirmer.")
	contenu = S.normaliser(json.loads(v.contenu_json), json.loads(v.contexte_json))
	ouverts = constats.recalculer(v)["constats"]
	lignes, preuves = _preparer(v, contenu, ouverts, demandes, origine, actives_du_dossier)
	if not appliquer:
		return dict(applique=False, deja_confirme=False, document=v.name, confirmations=lignes)
	# Toutes les vérifications précèdent les insertions. Une exception annule la transaction Frappe.
	for p in preuves:
		enregistrer(p, actives_du_dossier)
	nouveau = service.corriger(v.name, contenu)
	if origine == "écran":
		return nouveau
	return _resultat(service.document(nouveau["name"]), lignes)


def confirmer(name, endroit, code, valeur, justification, objet="", composant=""):
	if not S.texte(justification, 2000):
		raise ValueError("Indiquez pourquoi vous confirmez cette ligne.")
	d = dict(endroit=endroit, code=code, valeur=valeur, paroles=justification, objet=objet, composant=composant)
	return _traiter(name, [_demande(d)], 1, "écran")


def confirmer_fiche(document, confirmations, appliquer=0, type_document=S.TYPES[0]):
	if not frappe.session.user or frappe.session.user.casefold() == "guest":
		raise frappe.PermissionError("Connexion requise.")
	if type(appliquer) is not int or appliquer not in (0, 1):
		raise ValueError("appliquer doit valoir 0 ou 1.")
	if not isinstance(confirmations, list) or not 1 <= len(confirmations) <= 250:
		raise ValueError("Donnez de 1 à 250 confirmations.")
	return _traiter(document, [_demande(d) for d in confirmations], appliquer, "agent MCP", S.verifier_type(type_document))
