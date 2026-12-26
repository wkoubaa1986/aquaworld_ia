"""Contrôles déterministes de la fiche finale, indépendants des points saisis par le rédacteur."""

from collections import Counter
from datetime import date
from html import escape
import re

import frappe

from . import confirmations as F, formats, gamme, plan as PL, structure as S, une_page, variantes as V

PAGE = S.PAGE_SOURCE
CONFORMITE = re.compile(r"(?<!\w)(CE(?!\w)|(?i:NSF|ISO|RoHS|WQA|FDA)(?![a-zA-Z]))")
CITER = "Corrigez la valeur ou citez l’article, une page avec texte ou une consigne écrite qui la confirme."


# Un terme technique inconnu n'est dispensé de la comparaison numérique que s'il est cité à l'identique.
_MOT = re.compile(r"(?<![\w.+-])[a-z0-9]+(?:[-_][a-z0-9]+)*(?![\w-])", re.I)


def _references(texte):
	return {m.casefold() for m in _MOT.findall(texte)
		if any(c.isdigit() for c in m) and ("-" in m or any(c.isalpha() for c in m))}


def nombres_absents(textes, connus, codes=frozenset(), cites=()):
	from . import illustrations as I

	valeurs = []
	for texte in textes:
		texte = I.sans_identifiants(texte, codes)
		if cites:
			texte = _MOT.sub(lambda m: " " if m[0].casefold() in cites else m[0], texte)
		valeurs.extend(I.valeurs_numeriques(texte))
	return I.nombres_inconnus(valeurs, connus)


def nombres(texte, codes=frozenset()):
	from . import illustrations as I

	return set(I._nombres(texte, codes))


def mentions(valeur, motif=CONFORMITE):
	from . import illustrations as I

	return set(motif.findall(" ".join(I._textes(valeur))))


# Une seule classification, y compris pour les contrôles du manuel et les anciennes traces.
REGLES = {
	"connaissances_generales": ("avertissement", "texte_general_a_relire", ("relire",)),
	"contradiction_mere": ("bloquant", "adaptation_non_prouvee", ("citer", "confirmer", "ligne_mere", "corriger")),
	"source_inconnue": ("bloquant", "reference_inconnue", ("citer", "confirmer", "corriger")),
	"portee_source": ("bloquant", "autre_article", ("citer", "corriger")),
	"source_interne": ("bloquant", "document_interne", ("citer", "corriger")),
	"source_scannee": ("bloquant", "texte_illisible", ("citer", "corriger")),
	"confirmation_perimee": ("bloquant", "donnee_modifiee", ("confirmer", "citer", "corriger")),
	"confirmation_ancienne": ("avertissement", "plus_de_douze_mois", ("relire",)),
	"nombre_absent": ("bloquant", "nombre_non_justifie", ("citer", "confirmer", "corriger")),
	"conformite_absente": ("bloquant", "conformite_non_prouvee", ("citer", "confirmer", "corriger")),
	"fiche_vide": ("bloquant", "contenu_manquant", ("dossier", "corriger")),
	"plan": ("bloquant", "rubriques_du_plan", ("dossier", "corriger")),
	"ordre_plan": ("bloquant", "ordre_des_rubriques", ("dossier", "corriger")),
	"format": ("bloquant", "ecart_au_format", ("format", "corriger")),
	"pages": ("bloquant", "depassement", ("apercu", "corriger")),
	"mere_non_validee": ("bloquant", "validation_mere", ("mere", "reprendre")),
	"point": ("bloquant", "point_ouvert", ("corriger",)),
	"actualisation": ("bloquant", "version_perimee", ("dossier", "actualiser")),
	"etapes_absentes": ("bloquant", "etapes_manquantes", ("dossier", "corriger")),
	"portee_etape": ("bloquant", "autre_modele", ("dossier", "corriger")),
	"etape_vide": ("bloquant", "texte_manquant", ("dossier", "corriger")),
	"securite": ("bloquant", "securite_non_sourcee", ("citer", "corriger")),
	"mesure": ("bloquant", "unite_ou_valeur", ("citer", "corriger")),
	"manuel_fournisseur": ("bloquant", "appui_manquant", ("citer", "corriger")),
	"consigne_sans_source": ("bloquant", "hors_rubrique", ("citer", "corriger")),
}


def qualifier(point):
	gravite, cause, _ = REGLES.get(point["code"], ("bloquant", point["code"], ()))
	return dict(point, gravite=gravite, cause=cause)


def constat(code, endroit, valeur, raison, solution):
	return qualifier(dict(code=code, endroit=endroit, valeur=str(valeur), raison=raison, solution=solution))


def trier(points):
	bloquants, avertissements = [], []
	for point in points:
		p = qualifier(point)
		(avertissements if p["gravite"] == "avertissement" else bloquants).append(p)
	return bloquants, avertissements


def suite(bloquants):
	comptes = Counter(p["code"] for p in bloquants)
	detail = ", ".join(f"{code} × {n}" for code, n in sorted(comptes.items()))
	return f"Constats ouverts ({len(bloquants)}) · {detail} · appelez diagnostiquer_fiche."


def note(avertissements):
	if not avertissements:
		return ""
	return "Avertissements · " + " · ".join(escape(p["endroit"] + " — " + p["raison"]) for p in avertissements)


def ancienne(preuve):
	try:
		jour = date.fromisoformat(str(preuve.get("confirme_le"))[:10])
	except ValueError:
		return False
	aujourdhui = date.today()
	return (jour.year + 1, jour.month, jour.day) < (aujourdhui.year, aujourdhui.month, aujourdhui.day)


def _champs(contenu, ctx):
	"""Les seules données imprimables. Exclure chemins de fichier, largeurs, identifiants et points résolus."""
	from . import illustrations as I

	def textes(objet):
		return "\n".join(I._textes(objet))

	cible = ctx.get("variante") or ctx["article"]["name"]
	photos = I.noms_photos(ctx)
	for k in ("titre", "sous_titre", "resume", "gamme", "libelles"):
		if contenu.get(k):
			yield k, textes(contenu[k]), cible, None
	for k in ("points_cles", "legendes", "variantes"):
		for i, valeur in enumerate(contenu.get(k, [])):
			portee = cible
			if k == "variantes":
				portee = valeur["article"]
			elif k == "legendes":
				if valeur.strip() in photos and I.NOMBRE.fullmatch(valeur.strip()):
					continue
				portee = ctx["images"][i].get("article") or cible
			yield f"{k}.{i}", textes(valeur), portee, None
	for k in ("sections", "caracteristiques"):
		for i, ligne in enumerate(contenu[k]):
			valeurs = {nom: ligne[nom] for nom in ("titre", "texte", "tableau", "graphe", "image_legende",
				"nom", "valeur", "unite", "categorie") if nom in ligne}
			if k == "sections":
				valeurs["texte"] = V.NUMERO_DE_LISTE.sub("", valeurs["texte"])
			yield f"{k}.{i}", textes(valeurs), ligne.get("article") or cible, ligne.get("source") or ""


def _donnee(portee, texte, consigne=False, codes=frozenset()):
	from . import illustrations as I

	utile = I.sans_identifiants(texte, codes)
	return {"portee": portee, "texte": texte, "lisible": bool(texte.strip()), "nombres": set(I.valeurs_numeriques(utile)),
		"references": _references(utile),
		"mentions": set() if consigne else {m.upper() for m in mentions(texte)}}


def donnees(ctx, consignes_variantes="", codes=None):
	from . import illustrations as I

	parent = ctx["article"]["name"]
	codes = I.identifiants(ctx) if codes is None else codes
	resultat = {}
	for article in [ctx["article"], *ctx["variantes"]]:
		a = article["name"]
		texte = "\n".join(I._textes({k: article.get(k) for k in ("name", "brand", "item_name", "description", "attributs")}))
		if a == parent and ctx.get("marque_document"):
			texte += "\n" + ctx["marque_document"]
		resultat["Article " + a] = _donnee(a, texte, codes=codes)
	if ctx.get("consignes"):
		resultat["Consignes"] = _donnee(parent, ctx["consignes"], True, codes)
	if ctx.get("variante") and consignes_variantes:
		resultat["Consignes variantes"] = _donnee(ctx["variante"], consignes_variantes, True, codes)
	return resultat


def portee_admise(article, parent, cible):
	return not article or article in (parent, cible)


def _confirmations(dossier, refs):
	if dossier and any(F.HISTORIQUE.fullmatch(ref) or ref.startswith("Confirmation de l’entreprise du ") for ref in refs):
		return F.actives(dossier)
	return []


def avertissements_ecran(dossier, contenu, ctx):
	"""Pour une rédaction de l'écran, signaler l'ancienneté sans imposer les contrôles de validation de l'agent."""
	refs = {ref.strip() for nature in F.NOMS for row in contenu.get(nature, [])
		for ref in (row.get("source") or "").split(";")}
	preuves = _confirmations(dossier, refs)
	if not preuves and V.SOURCE_CONNAISSANCES not in refs:
		return []
	alertes = []
	parent = ctx["article"]["name"]
	for nature in F.NOMS:
		for i, row in enumerate(contenu.get(nature, [])):
			portee = row.get("article") or ctx.get("variante") or parent
			_, points = _sources(f"{nature}.{i}", row.get("source"), portee, parent, {}, row, preuves,
				propre=bool(ctx.get("variante") and row.get("article") == ctx["variante"]))
			alertes.extend(trier(points)[1])
	return alertes


def _sources(endroit, source, portee, parent, preuves, row, confirmations, codes=frozenset(), *, propre=False):
	if source is None:
		return [p for cle, p in preuves.items() if (cle.startswith(("Article ", "Consignes"))
			or (endroit == "gamme" and cle == gamme.CALCUL)) and p["portee"] in (parent, portee)], []
	valides, erreurs = [], []
	for cle in dict.fromkeys(s.strip() for s in source.split(";")):
		if propre and cle == V.SOURCE_CONNAISSANCES:
			erreurs.append(constat("connaissances_generales", endroit, cle,
				"Texte fondé sur des connaissances générales, à relire.",
				"Vérifiez que le texte s’applique à cette variante. Justifiez séparément les nombres et la conformité."))
			continue
		p = preuves.get(cle)
		if not p and row and (preuve := F.trouver(confirmations, row, endroit.split(".")[0], cle, parent, portee)):
			if F.couvre(preuve, row):
				if ancienne(preuve):
					erreurs.append(constat("confirmation_ancienne", endroit, cle,
						"Confirmation de plus de douze mois.", "Vérifiez que la donnée est toujours valable."))
				if preuve.get("genre") == F.CONFORMITE:
					# Une déclaration ne vaut que pour son sigle. Ni les autres mentions ni les chiffres.
					valides.append(dict(portee=portee, nombres=set(), mentions={preuve["sigle"].upper()}))
				else:
					valides.append(_donnee(portee, preuve["intitule"] + "\n" + (preuve["texte"] or ""), consigne=True, codes=codes))
			else:
				erreurs.append(constat("confirmation_perimee", endroit, cle,
					"La confirmation portait sur « " + (preuve["texte"] or preuve["intitule"])[:300] + " ».",
					"Rétablissez la valeur ou demandez une nouvelle confirmation à l’entreprise."))
		elif not p:
			erreurs.append(constat("source_inconnue", endroit, cle, "Référence absente ou inconnue.",
				"Copiez la référence exacte de dossier_redaction ou voir_media_fiche."))
		elif not portee_admise(p["portee"], parent, portee):
			erreurs.append(constat("portee_source", endroit, cle, f"Cette source ne justifie que {p['portee']}.",
				"Corrigez la portée ou choisissez une source applicable à cet article."))
		elif p.get("interne"):
			erreurs.append(constat("source_interne", endroit, cle, "Ce PDF est une fiche composée ici : il ne prouve rien.",
				"Citez l’article, une page du fournisseur ou une consigne écrite de l’entreprise."))
		elif not p["lisible"]:
			erreurs.append(constat("source_scannee", endroit, cle, "Page sans texte relisible par le serveur.",
				f"Demandez à l’entreprise de confirmer par écrit la valeur et la page {cle} dans les consignes, puis citez Consignes."))
		else:
			valides.append(p)
	return valides, erreurs


def _presentation(contenu, ctx, pages):
	sections, plan = contenu["sections"], ctx.get("plan")
	if not sections and not contenu["caracteristiques"]:
		yield constat("fiche_vide", "sections", "", "Aucune rubrique ni caractéristique.",
			"Renseignez au moins une rubrique ou une caractéristique documentée.")
	if plan:
		sections = V.sans_specificites(sections, ctx)
		for erreur in PL.points(sections, plan):
			raison = erreur.split(". ")[0]
			yield constat("plan", "sections", raison.partition(" : ")[2], raison, "Suivez le plan du dossier.")
		if PL.ordonner(sections, plan)[0] != sections:
			yield constat("ordre_plan", "sections", PL.resume(plan), "Titres ou ordre du plan modifiés.",
				"Reprenez les titres exacts dans l’ordre prévu.")
	cle = "format_manuel" if ctx.get("format_manuel") else "format_fiche"
	if ctx.get(cle):
		nom = ctx[cle]["id"]
		f = formats.lire(nom)
		for ecart in formats.conformite(f, contenu, ctx, pages, verifier_pages=pages is not None)["ecarts"]:
			yield constat("format", cle, nom, ecart, "Consultez formats_fiche et corrigez cet écart.")
	elif pages is not None and une_page.compose(ctx.get("mise_en_page"), "fr", False) and pages != 1:
		yield constat("pages", "mise_en_page", pages, "Le modèle impose une seule page.", "Raccourcissez la fiche.")
	if ctx.get("variante") and (ctx.get("fiche_variante") or {}).get("mere_validee") is False:
		yield constat("mere_non_validee", "version_mere", ctx["fiche_variante"]["mere"], V.POINT_MERE,
			"Validez d’abord la fiche du produit puis actualisez la variante.")


def _pages(ctx, references, cache, codes):
	"""Texte natif des seules pages citées. Cache borné à l’appel, partagé entre variantes."""
	import pymupdf
	from . import contexte as C

	resultat = {}
	for i, src in enumerate(ctx.get("sources", []), 1):
		cles = {ref: int(m[2]) - 1 for ref in references if (m := PAGE.fullmatch(ref)) and int(m[1]) == i}
		photo = f"S{i} photo"
		if photo in references:
			# Une source image n’a aucune couche de texte. Seule sa portée est connue.
			resultat[photo] = _donnee(src.get("article") or ctx["article"]["name"], "")
		if not cles:
			continue
		fichier = src["fichier"]
		if C.produit_ici(fichier):
			resultat.update({ref: dict(_donnee(src.get("article") or ctx["article"]["name"], ""), interne=True) for ref in cles})
			continue
		cle = (fichier, src.get("pages"), src.get("hash"), src.get("article"))
		absentes = {ref: n for ref, n in cles.items() if (cle, ref) not in cache}
		if absentes:
			try:
				b = C.octets(fichier)
				with pymupdf.open(stream=b, filetype="pdf") as pdf:
					selection = C.pages_selection(src.get("pages"), len(pdf))
					for ref, n in absentes.items():
						if n in selection:
							texte = pdf[n].get_text("text", sort=True).strip()
							cache[cle, ref] = texte
			except (ValueError, RuntimeError, OSError, frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError):
				# Jamais de preuve par défaut en cas de fichier inaccessible, illisible ou hors sélection.
				pass
			for ref in absentes:
				cache.setdefault((cle, ref), None)
		for ref in cles:
			if cache[cle, ref] is not None:
				resultat[ref] = _donnee(src.get("article") or ctx["article"]["name"], cache[cle, ref], codes=codes)
	return resultat


def _justifications(liste):
	if not isinstance(liste, list) or len(liste) > 250:
		raise ValueError("Donnez jusqu’à 250 justifications par fiche.")
	resultat = {}
	for j in liste:
		if not isinstance(j, dict) or set(j) != {"endroit", "valeur", "source", "raison"}:
			raise ValueError("Chaque justification demande endroit, valeur, source et raison.")
		j = {k: S.texte(v, 600) for k, v in j.items()}
		if not all(j.values()):
			raise ValueError("Renseignez tous les champs de la justification.")
		resultat[j["endroit"], j["valeur"]] = j
	return resultat


def _bilan(ouverts, justifications, preuves, portees, parent):
	restants, leves = [], []
	for point in ouverts:
		valeur = point["valeur"]
		endroit = point["endroit"]
		j = justifications.get((endroit, valeur))
		p = preuves.get(j["source"]) if j else None
		if j and j["source"] == gamme.CALCUL and endroit != "gamme" and endroit.split(".")[0] not in F.NOMS:
			p = None
		if p and portee_admise(p["portee"], parent, portees.get(endroit)):
			if ((point["code"] == "nombre_absent" and S.nombre(valeur) in p["nombres"])
					or (point["code"] == "conformite_absente" and valeur.upper() in p["mentions"])):
				leves.append(dict(point, source=j["source"], justification=j["raison"]))
				continue
		restants.append(point)
	return dict(constats=restants, leves=leves)


def attente_mere(v):
	"""La mère courante est la dernière version française du dossier, ordonnée par numéro."""
	from . import service

	if not (v.variante and v.version_mere and v.langue == "fr" and v.type_document == V.GENRE):
		return
	mere = V.mere_courante(v.dossier)
	if not mere or mere.statut != "Brouillon" or mere.name == v.version_mere:
		return
	brouillon = service.document(mere.name)
	return dict(constat("mere_non_validee", "version_mere", brouillon.name,
		f"Une version plus récente de la fiche du produit (V{brouillon.numero}) n’est pas validée.",
		"Diagnostiquez et validez la fiche du produit, puis synchronisez les variantes."),
		mere_plus_recente=True)


def recalculer(v, pages=None):
	"""Entrée commune à la relecture et à la validation. Relire le dossier, jamais les verdicts de la version."""
	import json
	from . import redaction, service

	genre = S.verifier_type(v.type_document)
	if v.langue != "fr":
		from . import traduction_agent

		return traduction_agent.recalculer(v)
	if genre == S.TYPES[1] and v.variante:
		raise ValueError("Choisissez une version française du produit.")
	d = service.dossier(v.dossier)
	if attente := attente_mere(v):
		return dict(constats=[attente], leves=[])
	ctx = redaction.contexte_document(d, genre)
	trace = json.loads(v.contexte_json).get("redaction_agent") or {}
	if v.variante:
		if v.variante not in {r.article for r in d.variantes}:
			raise ValueError("La variante ne figure plus dans le dossier.")
		from . import synchronisation

		p = V.plan(d, [v.variante])
		ligne, mere = p["lignes"][v.variante], p["mere"]
		if not mere or mere.name != v.version_mere:
			raise ValueError("Actualisez la variante à partir de la fiche du produit en cours.")
		cible = synchronisation.cible(d, p, v.variante, ctx)
		if not synchronisation.verifier_empreinte(v, p, cible):
			raise ValueError("Actualisez la variante à partir de la fiche du produit en cours.")
		ctx = cible
	elif not service.contexte_a_jour(v, ctx):
		raise ValueError("Actualisez le document avant validation. Les données du dossier ont changé.")
	contenu = S.normaliser(json.loads(v.contenu_json), ctx)
	if genre == S.TYPES[1]:
		service.verifier_images(contenu, ctx, manuel=True)
	return examiner(contenu, ctx, d.get("consignes_variantes"), pages, trace.get("justifications"),
		type_document=genre, dossier=d.name, document=v.name)


def verifier(contenu, ctx, consignes_variantes="", pages=None):
	return examiner(contenu, ctx, consignes_variantes, pages)["constats"]


def _heritage(contenu, ctx, dossier, cache):
	"""Rattacher les preuves par ligne, jamais par indice ni par verdict de la mère."""
	import json
	from . import heritage, illustrations as I, service

	article = ctx.get("variante")
	fiche = ctx.get("fiche_variante") or {}
	nom = fiche.get("mere")
	if not (dossier and article and nom) or fiche.get("mere_validee") is False:
		return {}, {}, {}
	cle = ("mere", dossier, nom)
	if cle not in cache:
		mere = service.document(nom)
		if (mere.dossier != dossier or mere.variante or mere.statut != "Validé"
				or mere.type_document != V.GENRE or mere.langue != "fr"):
			return {}, {}, {}
		cache[cle] = (json.loads(mere.contenu_json), json.loads(mere.contexte_json))
	m, contexte = cache[cle]
	parent = ctx["article"]["name"]
	if (contexte["article"]["name"] != parent
			or not any(v["name"] == article for v in contexte.get("variantes", []))):
		return {}, {}, {}

	trace = contexte.get("redaction_agent") or {}
	codes = I.identifiants(contexte, dossier, nom)
	reprises, propres, justifications = {}, {}, {}
	for nature, champ in F.NOMS.items():
		index = {}
		for i, row in enumerate(m.get(nature, [])):
			if portee_admise(row.get("article"), parent, article):
				index.setdefault(PL.cle(row[champ]), []).append((i, row))
		for j, row in enumerate(contenu[nature]):
			endroit = f"{nature}.{j}"
			lignes = index.get(heritage.cle(nature, row), [])
			copie = next(((i, r) for i, r in lignes if r[champ] == row[champ]
				and F.description(nature, row) == F.description(nature, r)
				and row.get("source") == r.get("source")), None)
			if not copie:
				if row.get("article") == article or not any(heritage.identique(nature, row, r) for _, r in lignes):
					propres[endroit] = [r for _, r in lignes]
				continue
			i, originale = copie
			reprises[endroit] = (originale.get("article") or parent, codes)
			for preuve in trace.get("justifications") or []:
				if preuve["endroit"] == f"{nature}.{i}":
					justifications[endroit, preuve["valeur"]] = dict(preuve, endroit=endroit)
	return reprises, propres, justifications


def _sources_propres(row, nature, originales, ctx, dossier, cache, codes):
	"""La référence porte sur la rubrique de la mère validée applicable à cette variante."""
	from . import heritage

	nom = ctx["fiche_variante"]["mere"]
	refs = {ref.strip() for ref in row.get("source", "").split(";")}
	cles = [ref for ref in refs if heritage.reference_mere(ref, nom, dossier, cache)]
	if not cles:
		return {}
	texte = "\n".join(r[F.NOMS[nature]] + "\n" + V.NUMERO_DE_LISTE.sub("", F.description(nature, r))
		for r in originales)
	p = _donnee(ctx["variante"], texte, codes=codes)
	# Le libellé reste connu après suppression de la ligne, mais ne justifie alors rien.
	p["lisible"] = True
	# Une définition ou une certification de composant ne doit pas changer d’objet.
	p["mentions"] = {m.upper() for r in originales if heritage.identique(nature, row, r)
		for m in mentions(F.description(nature, r))}
	return dict.fromkeys(cles, p)


def _nombres_communs(nature, originales, codes):
	return set().union(*(nombres(V.NUMERO_DE_LISTE.sub("", F.description(nature, r)), codes) for r in originales))


def _preuve_propre(row, nature, originales, ctx, preuves, confirmations, codes):
	"""Une valeur modifiée doit être présente dans l'article cité ou confirmée pour cette variante."""
	from . import heritage

	if any(heritage.identique(nature, row, r) for r in originales):
		return True
	a, parent = ctx["variante"], ctx["article"]["name"]
	refs = {ref.strip() for ref in row.get("source", "").split(";")}
	for ref in refs:
		p = F.trouver(confirmations, row, nature, ref, parent, a)
		if p and p.get("article") == a and p.get("genre") != F.CONFORMITE and F.couvre(p, row):
			return True
	article = "Article " + a
	if article not in refs or article not in preuves:
		return False
	p = preuves[article]
	# Une option ajoutée peut être décrite par un attribut (« incluse » ne figure
	# pas nécessairement dans l'article). Les nombres et sigles restent contrôlés.
	if not originales:
		return True
	texte = F.description(nature, row)
	if nature == "caracteristiques":
		# La simple présence d'un autre chiffre dans l'article ne prouve pas une matière ou une couleur.
		valeur = row.get("valeur", "").strip()
		if not valeur:
			return False
		if not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", valeur):
			return bool(PL.cle(valeur)) and " " + PL.cle(valeur) + " " in " " + PL.cle(p["texte"]) + " "
		if S.nombre(valeur) not in p["nombres"]:
			return False
		unite = row.get("unite", "")
		return (not unite or any(r.get("unite") == unite for r in originales)
			or PL.cle(valeur + " " + unite) in PL.cle(p["texte"]))
	# Le texte commun peut déjà contenir des mesures justifiées par la mère. Seuls
	# les nombres ajoutés doivent aussi figurer dans l'article de cette configuration.
	communs = _nombres_communs(nature, originales, codes)
	return not nombres_absents([V.NUMERO_DE_LISTE.sub("", texte)], p["nombres"] | communs, codes, p["references"])


def examiner(contenu, ctx, consignes_variantes="", pages=None, justifications=None, cache=None,
		type_document=V.GENRE, dossier=None, document=None):
	from . import illustrations as I

	codes = I.identifiants(ctx, dossier, document)
	preuves = donnees(ctx, consignes_variantes, codes)
	cache = cache if cache is not None else {}
	reprises, propres, heritees = _heritage(contenu, ctx, dossier, cache)
	justifications = {**heritees, **_justifications([] if justifications is None else justifications)}
	champs = list(_champs(contenu, ctx))
	portees = {endroit: portee for endroit, _, portee, _ in champs}
	refs = {ref.strip() for _, _, _, source in champs for ref in (source or "").split(";")}
	refs.update(j["source"] for j in justifications.values())
	if contenu.get("gamme") or gamme.CALCUL in refs:
		variantes = ctx["variantes"]
		if ctx.get("variante") and dossier:
			# Le contexte d'une fiche individuelle ne conserve qu'une variante.
			from . import redaction, service

			variantes = redaction.contexte_fiche(service.dossier(dossier))["variantes"]
		if calcul := gamme.calcul(variantes):
			preuves[gamme.CALCUL] = dict(portee=ctx["article"]["name"], texte="", lisible=True,
				nombres=calcul, mentions=set())
	confirmations = _confirmations(dossier, refs)
	preuves.update(_pages(ctx, refs, cache, codes))
	ouverts = list(_presentation(contenu, ctx, pages))
	if S.verifier_type(type_document) == S.TYPES[1]:
		from . import manuel_agent

		ouverts.extend(manuel_agent.controles(contenu, ctx, preuves))
	for endroit, texte, portee, source in champs:
		row = F.ligne(contenu, endroit)
		portee, identifiants = reprises.get(endroit, (portee, codes))
		portees[endroit] = portee
		applicables = preuves
		if endroit in propres:
			nature = endroit.split(".")[0]
			originales = propres[endroit]
			applicables = {**preuves, **_sources_propres(row, nature, originales, ctx, dossier, cache, codes)}
		sources, erreurs = _sources(endroit, source, portee, ctx["article"]["name"], applicables,
			row, confirmations, identifiants, propre=endroit in propres)
		ouverts.extend(erreurs)
		if endroit in propres:
			if not _preuve_propre(row, nature, originales, ctx, preuves, confirmations, codes):
				if originales:
					ouverts.append(constat("contradiction_mere", endroit, row[F.NOMS[nature]],
						"La ligne diffère de la fiche du produit sans preuve propre à la variante.",
						"Citez son article ou ses attributs, faites confirmer cette ligne pour la variante ou reprenez la ligne de la mère."))
				elif not erreurs:
					ouverts.append(constat("portee_source", endroit, source,
						"Ajout sans preuve propre à la variante.", "Citez les données de cet article ou sa confirmation."))
		connus = set().union(*(p["nombres"] for p in sources))
		# Une adaptation de portée explicite garde les mesures communes. Un simple
		# déplacement de justification sur une ligne sans portée n'est pas une adaptation.
		if endroit in propres and row.get("article") == ctx["variante"] and sources:
			connus.update(_nombres_communs(nature, originales, codes))
		cites = set().union(*(p.get("references", ()) for p in sources))
		for n in nombres_absents([texte], connus, identifiants, cites):
			scan = next((e["valeur"] for e in erreurs if e["code"] == "source_scannee"), None)
			solution = (f"Demandez à l’entreprise de confirmer {I.formater(n)} de {scan} dans les consignes écrites."
				if scan else CITER)
			ouverts.append(constat("nombre_absent", endroit, I.formater(n),
				"Nombre absent des données applicables à cet endroit.", solution))
		for m in sorted(mentions(texte)):
			if not any(m.upper() in p["mentions"] for p in sources):
				ouverts.append(constat("conformite_absente", endroit, m,
					"Mention de conformité sans preuve applicable.",
					"Citez un article ou une page qui l’atteste, demandez une déclaration précise à l’entreprise ou retirez la mention."))
	return _bilan(ouverts, justifications, preuves, portees, ctx["article"]["name"])


def points_sources(contenu, ctx):
	"""Rédaction de l’écran. Ses preuves extraites par IA et ses libellés historiques restent compatibles."""
	points = []
	# Une référence inconnue ne devient jamais une source validée par simple affirmation de l'IA.
	references = ["Article " + a["name"] for a in [ctx["article"]] + ctx["variantes"]]
	references += [p["source"] for p in ctx.get("preuves", [])]
	for row in contenu["sections"] + contenu["caracteristiques"]:
		if not row.get("source") or not any(ref in row["source"] for ref in references):
			points.append(
				"Source à confirmer : " + (row.get("titre") or row.get("nom") or "")[:200]
			)
		for preuve in ctx.get("preuves", []):
			if (
				not portee_admise(preuve.get("article"), ctx["article"]["name"], row.get("article"))
				and preuve["source"] in row.get("source", "")
			):
				points.append(
					"Modèle concerné à vérifier pour « {} » : {} ne justifie que {}.".format(
						row.get("titre") or row.get("nom"), preuve["source"], preuve["article"]
					)
				)
	return points
