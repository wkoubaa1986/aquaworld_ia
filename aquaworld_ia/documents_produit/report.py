"""Report manuel de dossiers produit entre deux sites. Lire le mode opératoire dans le README.

Commandes locales Administrator, sans API HTTP ni commit interne. Une erreur annule la transaction complète.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from unittest.mock import patch

import frappe
from frappe.model.naming import parse_naming_series

from aquaworld_ia.documents_produit import domaines, marques, mise_en_page, plan, service
from aquaworld_ia.documents_produit import report_fichiers as F
from aquaworld_ia.documents_produit import structure as S
from aquaworld_ia.documents_produit import variantes as V
from aquaworld_ia.documents_produit.contexte import DOSSIER, DOCUMENT

CHAMPS = ("article", "titre", "entete", "marque_document", "logo_marque_avec_entete", "consignes",
	"consignes_variantes", "variante_modele", "connaissances_generales", "categories_caracteristiques",
	"mises_en_page", "plans", "format_fiche", "format_manuel", "etat_traitement", "progression", "message_traitement")
TABLES = {"variantes": ("article",), "sources": ("fichier", "pages", "article"), "images": ("image", "legende", "article")}
VERSION = ("name", "dossier", "type_document", "titre", "langue", "libelle_langue", "rtl", "numero", "statut",
	"source_fr", "variante", "version_mere", "empreinte_variante", "contenu_json", "contexte_json", "empreinte_context", "empreintes_domaines",
	*F.PIECES)
JSON = ("mises_en_page", "plans", "contexte_json", "contenu_json", "empreintes_domaines")
ETAT = ("statut", "a_actualiser", "raison_actualisation")
_ID = re.compile(r"\b(?:DOC-P|DPR)-\d{4}-\d{5,}\b")


def _local():
	if frappe.session.user != "Administrator" or frappe.request:
		raise PermissionError("Commande réservée à Administrator en console locale.")


def _extraire(doc, cles):
	return {k: json.loads(doc.get(k)) if k in JSON and doc.get(k) else doc.get(k) for k in cles}


def _champs(d):
	if d.get("etat_traitement") in ("En attente", "En cours"):
		raise ValueError(f"{d.name} est en cours de traitement.")
	champs = _extraire(d, CHAMPS)
	for table, cles in TABLES.items():
		champs[table] = [_extraire(r, cles) for r in d.get(table)]
	return champs


def _valeurs(champs):
	# Frappe ajoute le doctype et les identifiants techniques dans les lignes qu'on lui passe.
	return {k: json.dumps(v, ensure_ascii=False) if k in JSON and v not in (None, "") else deepcopy(v)
		for k, v in champs.items() if k != "name"}


def _etat(lecture):
	return {v["name"]: {k: v.get(k) for k in ETAT} for v in lecture["documents"]}


def _bases(d, versions):
	"""Les entrées des empreintes courantes, sans les textes des observations ni les identifiants de leurs auteurs."""
	articles = {v["variante"] for v in versions if v["variante"]}
	if not articles:
		return {}
	p = V.plan(d, [r.article for r in d.variantes if r.article in articles])
	bases = {}
	for a, ligne in p["lignes"].items():
		if not p["mere"]:
			continue
		redaction = ligne["redaction"]
		spec = V.base_specifiques(ligne["info"], ligne["photos"], p["observations"], redaction["commune"],
			redaction["variante_modele"], "" if ligne["protegee"] else (d.consignes_variantes or "").strip())
		fiche = V.base_variante(p["mere"].name, p["mere"].statut == "Validé", S.empreinte(spec), p["logo_galerie"], d.get("format_fiche"))
		bases[a] = {"spec": spec, "fiche": fiche}
	return bases


def _exporter_dossier(article):
	nom = frappe.db.get_value(DOSSIER, {"article": article})
	if not nom:
		raise ValueError(f"Aucun dossier pour {article}.")
	d = service.dossier(nom)
	lecture = service.charger(nom)
	versions = [_extraire(v, VERSION) for v in frappe.get_all(DOCUMENT, filters={"dossier": nom},
		fields=list(VERSION), order_by="creation asc, name asc")]
	etats = _etat(lecture)
	if etats.keys() != {v["name"] for v in versions}:
		raise ValueError("Lecture incomplète des versions par le studio.")
	marque = marques.effective(d)
	logo = (frappe.db.get_value("Brand", marque, "image") or "") if marque else ""
	if logo and not logo.startswith(("/files/", "/private/files/")):
		raise ValueError(f"Le logo de la marque {marque} doit être un fichier local.")
	# Le logo courant entre dans l’inventaire par son propre champ, même sans image de galerie.
	ressources = F.urls({k: v for k, v in lecture["contexte"].items() if k != "logo"})
	return {"name": nom, "champs": _champs(d), "versions": versions, "etats": etats, "bases": _bases(d, versions),
		"marque_effective": marque, "logo_marque": logo, "ressources": sorted(ressources)}


def exporter(chemin, articles):
	"""Export en lecture seule sur le site. Le paquet privé doit rester hors du dépôt."""
	_local()
	if (not isinstance(articles, list) or not articles or not all(isinstance(a, str) and a for a in articles)
			or len(set(articles)) != len(articles)):
		raise ValueError("Indiquez une liste d’articles distincts.")
	paquet = {"format": 1, "origine": frappe.local.site, "dossiers": [_exporter_dossier(a) for a in sorted(articles)]}
	F.ecrire(chemin, paquet)
	return {"versions": {d["champs"]["article"]: len(d["versions"]) for d in paquet["dossiers"]},
		"fichiers": len(paquet["fichiers"]), "rattachements": sum(len(f["liens"]) for f in paquet["fichiers"].values())}


def _ordre(d):
	"""Lier chaque version à ses prédécesseurs du même dossier. Le lien du dossier au modèle est posé en dernier."""
	versions = {v["name"]: v for v in d["versions"]}
	if len(versions) != len(d["versions"]) or versions.keys() != d["etats"].keys():
		raise ValueError("Versions en double ou diagnostics incomplets.")
	modele = d["champs"]["variante_modele"]
	if modele and modele not in versions:
		raise ValueError("Modèle absent du dossier.")
	for v in versions.values():
		if v["dossier"] != d["name"] or v["contexte_json"]["article"]["name"] != d["champs"]["article"]:
			raise ValueError("Version d’un autre dossier ou article.")
		if v["type_document"] not in S.TYPES or v["statut"] not in ("Validé", "Brouillon"):
			raise ValueError("Type ou statut inconnu.")
		S.normaliser(v["contenu_json"], v["contexte_json"])
		if v["statut"] == "Validé" and (not v["pdf"] or v["contenu_json"].get("points_a_verifier")):
			raise ValueError("Version validée sans PDF ou avec des points à vérifier.")
		fiche = v["contexte_json"].get("fiche_variante") or {}
		for lien in (v["version_mere"], v["source_fr"], fiche.get("mere"), fiche.get("variante_modele")):
			if lien and lien not in versions:
				raise ValueError("Référence de version hors dossier.")
	ordre = {}
	while len(ordre) < len(versions):
		for nom, v in versions.items():
			if nom not in ordre and all(not v[k] or v[k] in ordre for k in ("source_fr", "version_mere")):
				ordre[nom] = v
				break
		else:
			raise ValueError("Références circulaires entre les versions.")
	return list(ordre.values())


def _empreinte(ctx):
	return S.empreinte(S.contexte_version(ctx))


def _version(v, bases, noms, urls):
	"""Ne transposer une empreinte que si on sait la reproduire. Une ancienne version doit rester périmée."""
	resultat = F.remplacer(v, urls)
	for k in ("name", "dossier", "version_mere", "source_fr"):
		if v[k]:
			resultat[k] = noms[v[k]]
	ctx = resultat["contexte_json"]
	fiche = ctx.get("fiche_variante") or {}
	for k in ("mere", "variante_modele"):
		if fiche.get(k):
			fiche[k] = noms[fiche[k]]
	base = bases.get(v["variante"])
	if base:
		spec = F.remplacer(base["spec"], urls)
		if spec.get("variante_modele"):
			spec["variante_modele"] = noms[spec["variante_modele"]]
		if fiche.get("empreinte_specifiques") == S.empreinte(base["spec"]):
			fiche["empreinte_specifiques"] = S.empreinte(spec)
		if v["empreinte_variante"] == S.empreinte(base["fiche"]):
			nouvelle = F.remplacer(base["fiche"], urls)
			nouvelle.update(mere=noms[nouvelle["mere"]], specifiques=S.empreinte(spec))
			resultat["empreinte_variante"] = S.empreinte(nouvelle)
	if _empreinte(v["contexte_json"]) == v["empreinte_context"]:
		resultat["empreinte_context"] = _empreinte(ctx)
	if v.get("empreintes_domaines"):
		resultat["empreintes_domaines"] = domaines.empreintes(ctx, resultat["contenu_json"])
	return resultat


def _dossier(d, noms, urls):
	champs = F.remplacer(d["champs"], urls)
	if champs["variante_modele"]:
		champs["variante_modele"] = noms[champs["variante_modele"]]
	if champs["message_traitement"]:
		champs["message_traitement"] = _ID.sub(lambda m: noms.get(m[0], m[0]), champs["message_traitement"])
	return champs


def _suivant(dt, compteurs):
	"""Aperçu sans consommation. À l’insertion le nom réel est attribué par Frappe et comparé à la prévision."""
	def numero(prefixe, chiffres):
		if prefixe not in compteurs:
			compteurs[prefixe] = int(frappe.db.get_value("Series", prefixe, "current", order_by="name") or 0)
		compteurs[prefixe] += 1
		return str(compteurs[prefixe]).zfill(chiffres)

	nom = parse_naming_series(frappe.get_meta(dt).autoname, number_generator=numero)
	if frappe.db.exists(dt, nom):
		raise ValueError(f"Série en retard sur {nom}.")
	return nom


def _identite(v):
	return (v["type_document"], v["langue"], v["variante"] or "", v["numero"])


def _signature(v):
	return S.empreinte({k: v[k] for k in VERSION if k not in (*F.PIECES, "statut", "empreintes_domaines")})


def _correspondance(paquet, verrou):
	"""L’article prime toujours sur le numéro de dossier. Un commentaire Info relie chaque origine à sa cible."""
	noms, compteurs, existants, recus = {}, {}, {}, {}
	articles = set()
	for d in paquet["dossiers"]:
		champs = d["champs"]
		article = champs["article"]
		if not isinstance(article, str) or not article or article in articles or set(champs) != set(CHAMPS) | set(TABLES):
			raise ValueError("Article répété ou schéma du dossier incorrect.")
		if champs["etat_traitement"] in ("En attente", "En cours"):
			raise ValueError("Le traitement du dossier source n’est pas terminé.")
		articles.add(article)
		for table, cles in TABLES.items():
			if any(set(r) != set(cles) for r in champs[table]):
				raise ValueError("Schéma d’une ligne du dossier incorrect.")
		# Le cache déduit des deux JSON n'entre pas dans les reçus de report historiques.
		for v in d["versions"]:
			v.setdefault("empreintes_domaines", None)
		if any(set(v) != set(VERSION) for v in d["versions"]):
			raise ValueError("Schéma de version incorrect.")
		mise_en_page.configuration(champs["mises_en_page"])
		plan.configuration(champs["plans"])
		if not frappe.db.exists("Item", {"name": article, "disabled": 0, "variant_of": ["is", "not set"]}):
			raise ValueError(f"Article parent absent ou inactif pour {article}.")
		parent = frappe.db.get_value(DOSSIER, {"article": article}, for_update=verrou)
		locale = {}
		if parent:
			doc = service.dossier(parent, "write", verrou)
			if doc.article != article:
				raise ValueError("Le dossier cible concerne un autre article.")
			existants[parent] = _champs(doc)
			for r in frappe.get_all(DOCUMENT, filters={"dossier": parent}, fields=list(VERSION)):
				locale[r.name] = _extraire(r, VERSION)
		d["versions"] = _ordre(d)
		for v in [d, *d["versions"]]:
			dt = DOSSIER if v is d else DOCUMENT
			source = v["name"]
			if not _ID.fullmatch(source) or source in noms:
				raise ValueError("Identifiant source invalide ou répété.")
			cle = "report-" + S.empreinte([paquet["origine"], article, d["name"], source])
			recu = frappe.db.get_value("Comment", cle, ["reference_doctype", "reference_name", "subject"], as_dict=True)
			signature = _signature(v) if dt == DOCUMENT else S.empreinte([article, source])
			if recu and recu.reference_doctype != dt:
				raise ValueError("Correspondance de report incohérente.")
			if recu and recu.subject != signature:
				raise ValueError("Un identifiant d’origine a été réutilisé avec un autre contenu.")
			if dt == DOSSIER:
				cible = parent
			elif recu:
				cible = recu.reference_name
				if cible not in locale:
					raise ValueError("La version déjà importée n’appartient plus au dossier.")
			else:
				# Cas commun hérité des deux sites (AP-M v20). Le contenu complet est vérifié après réécriture.
				candidats = [n for n, x in locale.items() if _identite(x) == _identite(v)]
				if len(candidats) > 1:
					raise ValueError("Plusieurs versions locales portent le même numéro.")
				cible = candidats[0] if candidats else None
			if recu and recu.reference_name != cible:
				raise ValueError("Le dossier de destination a changé.")
			if cible and dt == DOCUMENT:
				existants[cible] = locale[cible]
			cible = cible or _suivant(dt, compteurs)
			if cible in noms.values():
				raise ValueError("Deux origines pour la même cible.")
			noms[source] = cible
			if not recu:
				recus[cle] = (dt, cible, source, signature)
	return noms, existants, recus


def _ecarts(avant, apres):
	return [k for k, valeur in apres.items() if avant.get(k) != valeur
		and not (avant.get(k) in ("", None) and valeur in ("", None))]


def _conserver_empreintes(v, avant):
	"""Une mère ou un modèle plus récent peut avoir remplacé la base qui avait permis la première transposition.
	Le reçu a déjà vérifié l'identité de la version source. Garder les empreintes figées à la première insertion.
	"""
	v["empreinte_context"] = avant["empreinte_context"]
	v["empreintes_domaines"] = avant.get("empreintes_domaines")
	v["empreinte_variante"] = avant["empreinte_variante"]
	fiche = avant["contexte_json"].get("fiche_variante") or {}
	if "empreinte_specifiques" in fiche:
		v["contexte_json"]["fiche_variante"]["empreinte_specifiques"] = fiche["empreinte_specifiques"]


def _preparer(paquet, noms, urls, existants, recus):
	dossiers, versions = {}, {}
	nouveaux = {cible for _, cible, _, _ in recus.values()}
	for d in paquet["dossiers"]:
		parent = noms[d["name"]]
		champs = _dossier(d, noms, urls)
		dossiers[parent] = (champs, _ecarts(existants.get(parent, {}), champs))
		for origine in d["versions"]:
			v = _version(origine, d["bases"], noms, urls)
			nom = v["name"]
			if nom in existants:
				avant = existants[nom]
				if nom not in nouveaux:
					_conserver_empreintes(v, avant)
				modifies = _ecarts(avant, v)
				if modifies and (nom in nouveaux or avant["statut"] == "Validé"
						or set(modifies) - {"statut", *F.PIECES}):
					raise ValueError(f"Conflit avec la version locale {nom} ({', '.join(modifies)}).")
				if not modifies:
					continue
			versions[nom] = v
	return dossiers, versions


def _logos(chemin, paquet, liens, verrou):
	"""Contrôler toutes les marques avant la première écriture. Une marque peut servir à plusieurs dossiers."""
	sources = {}
	for d in paquet["dossiers"]:
		url = d.get("logo_marque")
		if not url:
			continue
		marque = d.get("marque_effective")
		if not marque or marque != marques.effective(frappe._dict(d["champs"])):
			raise ValueError(f"Marque effective différente pour {d['champs']['article']} ({marque}).")
		if url not in paquet["fichiers"] or sources.setdefault(marque, url) != url:
			raise ValueError(f"Logo absent du paquet ou incohérent pour la marque {marque}.")

	bilan, a_poser, conserves = {}, {}, {}
	for marque, url in sorted(sources.items()):
		cible = frappe.db.get_value("Brand", marque, ["name", "image"], as_dict=True, for_update=verrou)
		if not cible or cible.name != marque:
			raise ValueError(f"Marque absente sur le site cible ({marque}).")
		fichier = paquet["fichiers"][url]
		if not cible.image:
			bilan[marque] = "logo à poser"
			a_poser[marque] = url
			liens[url].append(("Brand", marque, "image", fichier["nom"]))
		elif F.logo_identique(chemin, fichier["sha256"], cible.image):
			bilan[marque] = "logo identique"
			conserves[url] = cible.image
		else:
			raise ValueError(f"La marque {marque} a déjà un autre logo ou son fichier est invérifiable.")
	return bilan, a_poser, conserves


def _creer(doc, prevu):
	doc.insert()
	if doc.name != prevu:
		raise ValueError("La série a avancé pendant le report. Relancez l’aperçu.")


def _enregistrer_versions(versions, existants):
	# Les File explicites du paquet comprennent les liens avec ET sans champ. La copie automatique du hook
	# on_update créerait un deuxième fichier renommé, susceptible de supprimer un original au rollback.
	from frappe.core.doctype.file import utils

	attacher = utils.attach_files_to_document

	def hors_lot(doc, event):
		if doc.doctype != DOCUMENT or doc.name not in versions:
			return attacher(doc, event)

	with patch.object(utils, "attach_files_to_document", hors_lot):
		for nom, v in versions.items():
			if nom in existants:
				doc = frappe.get_doc(DOCUMENT, nom, for_update=True)
				if _ecarts(_extraire(doc, VERSION), existants[nom]):
					raise ValueError("La version locale vient de changer.")
				doc.update({k: v[k] for k in ("statut", *F.PIECES)})
				doc.flags.document_produit_interne = True
				doc.save()
			else:
				doc = frappe.new_doc(DOCUMENT)
				doc.update(_valeurs(v))
				doc.flags.document_produit_interne = True
				_creer(doc, nom)


def _verifier(dossiers, noms, valeurs, versions):
	for nom, v in versions.items():
		ecarts = _ecarts(_extraire(frappe.get_doc(DOCUMENT, nom), VERSION), v)
		if ecarts:
			raise ValueError(f"Champs de version différents pour {nom} ({', '.join(ecarts)}).")
	for d in dossiers:
		parent = noms[d["name"]]
		lecture = service.charger(parent)
		ecarts = _ecarts(_champs(lecture["dossier"]), valeurs[parent][0])
		if ecarts:
			raise ValueError(f"Champs de dossier différents pour {parent} ({', '.join(ecarts)}).")
		etats = _etat(lecture)
		for origine, attendu in d["etats"].items():
			nom = noms[origine]
			if etats.get(nom) != attendu:
				raise ValueError(f"Diagnostic du studio différent pour {origine} → {nom} "
					f"({', '.join(_ecarts(etats.get(nom, {}), attendu))}).")


def _reporter(chemin, appliquer):
	paquet = F.lire(chemin)
	if paquet["origine"] == frappe.local.site:
		raise ValueError("Le site de destination doit être différent de l’origine.")
	noms, existants, recus = _correspondance(paquet, appliquer)
	fichiers = paquet["fichiers"]
	liens = F.rattachements(paquet["dossiers"], fichiers, noms)
	logos, a_poser, conserves = _logos(chemin, paquet, liens, appliquer)
	# Un logo identique peut déjà exister sous un autre nom. Ne le recopier que si le dossier en a aussi besoin.
	if conserves:
		utilises = F.urls([{k: v for k, v in d.items() if k != "logo_marque"} for d in paquet["dossiers"]])
		fichiers = {url: f for url, f in fichiers.items() if url not in conserves or liens[url] or url in utilises}
	urls = F.adresses(chemin, fichiers, noms, conserves)
	dossiers, versions = _preparer(paquet, noms, urls, existants, recus)
	if appliquer:
		for nom, (champs, _) in dossiers.items():
			if nom not in existants:
				# D’abord le parent. Les images doivent être lisibles et le modèle doit déjà exister au save.
				doc = frappe.new_doc(DOSSIER)
				doc.article = champs["article"]
				doc.titre = champs["titre"]
				_creer(doc, nom)
		_enregistrer_versions(versions, existants)
	pieces = F.installer(chemin, fichiers, noms, urls, liens, appliquer)
	if appliquer:
		# Le File Brand/image est déjà en place, le hook Attach Image de Frappe le réutilise.
		for marque, url in a_poser.items():
			b = frappe.get_doc("Brand", marque, for_update=True)
			if b.image:
				raise ValueError(f"Le logo de la marque {marque} vient de changer.")
			b.image = urls[url]
			b.save()
			if frappe.db.get_value("Brand", marque, "image") != urls[url]:
				raise ValueError(f"Logo différent après enregistrement de la marque {marque}.")
		for nom, (champs, modifies) in dossiers.items():
			if modifies:
				doc = service.dossier(nom, "write", True)
				if doc.article != champs["article"]:
					raise ValueError("Incohérence de l’article de destination.")
				doc.update(_valeurs({k: champs[k] for k in modifies}))
				doc.save()
		for cle, (dt, cible, source, signature) in recus.items():
			frappe.get_doc({"doctype": "Comment", "comment_type": "Info", "reference_doctype": dt,
				"reference_name": cible, "subject": signature, "content": f"Report de {source}."}).insert(set_name=cle)
		_verifier(paquet["dossiers"], noms, dossiers, versions)
	modification = bool(versions or recus or a_poser or pieces["copies"] or pieces["rattachements"]
		or any(modifies for _, modifies in dossiers.values()))
	return {"applique": appliquer and modification, "deja_applique": not modification, "correspondance": noms, "logos": logos,
		"dossiers": {champs["article"]: {"nom": n, "creation": n not in existants, "champs": cles}
			for n, (champs, cles) in dossiers.items()},
		"versions_a_creer": [n for n in versions if n not in existants],
		"versions_a_mettre_a_jour": [n for n in versions if n in existants], "recus": len(recus), **pieces}


def importer(chemin, appliquer=0):
	"""Aperçu par défaut. En application, le succès laisse le commit à l’appelant (bench execute)."""
	_local()
	if appliquer not in (0, 1, "0", "1"):
		raise ValueError("Indiquez appliquer=0 ou appliquer=1.")
	if appliquer in (0, "0"):
		return _reporter(chemin, False)
	try:
		return _reporter(chemin, True)
	except BaseException:
		frappe.db.rollback()
		raise
