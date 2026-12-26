"""Contrôles déterministes de la fiche finale, indépendants des points saisis par le rédacteur."""

import re
import unicodedata

from . import formats, plan as PL, une_page, variantes as V

PAGE = re.compile(r"S([1-9][0-9]{0,2}) p\.([1-9][0-9]{0,5})")
CONFORMITE = re.compile(r"(?<!\w)(CE(?!\w)|(?i:NSF|ISO|RoHS|WQA|FDA)(?![a-zA-Z]))")
CITER = "Corrigez la valeur ou citez l’article, une page avec texte ou une consigne écrite qui la confirme."


def nombres_absents(textes, connus):
	from . import illustrations as I

	return I.nombres_inconnus([n for t in textes for n in I._nombres(t)], connus)


def nombres(texte):
	from . import illustrations as I

	return set(I._nombres(unicodedata.normalize("NFKC", texte).replace("−", "-")))


def mentions(valeur, motif=CONFORMITE):
	from . import illustrations as I

	return set(motif.findall(" ".join(I._textes(valeur))))


def constat(code, endroit, valeur, raison, solution):
	return dict(code=code, endroit=endroit, valeur=str(valeur), raison=raison, solution=solution)


def _champs(contenu, ctx):
	"""Les seules données imprimables. Exclure chemins de fichier, largeurs, identifiants et points résolus."""
	from . import illustrations as I

	def textes(objet):
		return "\n".join(I._textes(objet))

	cible = ctx.get("variante") or ctx["article"]["name"]
	for k in ("titre", "sous_titre", "resume", "gamme", "libelles"):
		if contenu.get(k):
			yield k, textes(contenu[k]), cible, None
	for k in ("points_cles", "legendes", "variantes"):
		for i, valeur in enumerate(contenu.get(k, [])):
			portee = cible
			if k == "variantes":
				portee = valeur["article"]
			elif k == "legendes":
				portee = ctx["images"][i].get("article") or cible
			yield f"{k}.{i}", textes(valeur), portee, None
	for k in ("sections", "caracteristiques"):
		for i, ligne in enumerate(contenu[k]):
			valeurs = {nom: ligne[nom] for nom in ("titre", "texte", "tableau", "graphe", "image_legende",
				"nom", "valeur", "unite", "categorie") if nom in ligne}
			if k == "sections":
				valeurs["texte"] = V.NUMERO_DE_LISTE.sub("", valeurs["texte"])
			yield f"{k}.{i}", textes(valeurs), ligne.get("article") or cible, ligne.get("source") or ""


def _donnee(portee, texte, consigne=False):
	return {"portee": portee, "texte": texte, "nombres": nombres(texte),
		"mentions": set() if consigne else {m.upper() for m in mentions(texte)}}


def donnees(ctx, consignes_variantes=""):
	from . import illustrations as I

	parent = ctx["article"]["name"]
	resultat = {}
	for article in [ctx["article"], *ctx["variantes"]]:
		a = article["name"]
		texte = "\n".join(I._textes({k: article.get(k) for k in ("name", "brand", "item_name", "description", "attributs")}))
		if a == parent and ctx.get("marque_document"):
			texte += "\n" + ctx["marque_document"]
		resultat["Article " + a] = _donnee(a, texte)
	if ctx.get("consignes"):
		resultat["Consignes"] = _donnee(parent, ctx["consignes"], True)
	if ctx.get("variante") and consignes_variantes:
		resultat["Consignes variantes"] = _donnee(ctx["variante"], consignes_variantes, True)
	return resultat


def portee_admise(article, parent, cible):
	return not article or article in (parent, cible)


def _sources(endroit, source, portee, parent, preuves):
	if source is None:
		return [p for cle, p in preuves.items() if not PAGE.fullmatch(cle) and p["portee"] in (parent, portee)], []
	valides, erreurs = [], []
	for cle in dict.fromkeys(s.strip() for s in source.split(";")):
		p = preuves.get(cle)
		if not p:
			erreurs.append(constat("source_inconnue", endroit, cle, "Référence absente ou inconnue.",
				"Copiez la référence exacte de dossier_redaction ou voir_media_fiche."))
		elif not portee_admise(p["portee"], parent, portee):
			erreurs.append(constat("portee_source", endroit, cle, f"Cette source ne justifie que {p['portee']}.",
				"Corrigez la portée ou choisissez une source applicable à cet article."))
		else:
			valides.append(p)
	return valides, erreurs


def _presentation(contenu, ctx, pages):
	sections, plan = contenu["sections"], ctx.get("plan")
	if not sections and not contenu["caracteristiques"]:
		yield constat("fiche_vide", "sections", "", "Aucune rubrique ni caractéristique.",
			"Renseignez au moins une rubrique ou une caractéristique documentée.")
	if plan:
		for erreur in PL.points(sections, plan):
			raison = erreur.split(". ")[0]
			yield constat("plan", "sections", raison.partition(" : ")[2], raison, "Suivez le plan du dossier.")
		if PL.ordonner(sections, plan)[0] != sections:
			yield constat("ordre_plan", "sections", PL.resume(plan), "Titres ou ordre du plan modifiés.",
				"Reprenez les titres exacts dans l’ordre prévu.")
	if ctx.get("format_fiche"):
		nom = ctx["format_fiche"]["id"]
		f = formats.lire(nom)
		for ecart in formats.conformite(f, contenu, ctx, pages, verifier_pages=pages is not None)["ecarts"]:
			yield constat("format", "format_fiche", nom, ecart, "Consultez formats_fiche et corrigez cet écart.")
	elif pages is not None and une_page.compose(ctx.get("mise_en_page"), "fr", False) and pages != 1:
		yield constat("pages", "mise_en_page", pages, "Le modèle impose une seule page.", "Raccourcissez la fiche.")
	if ctx.get("variante") and (ctx.get("fiche_variante") or {}).get("mere_validee") is False:
		yield constat("mere_non_validee", "version_mere", ctx["fiche_variante"]["mere"], V.POINT_MERE,
			"Validez d’abord la fiche du produit puis actualisez la variante.")


def verifier(contenu, ctx, consignes_variantes="", pages=None):
	from . import illustrations as I

	preuves = donnees(ctx, consignes_variantes)
	ouverts = list(_presentation(contenu, ctx, pages))
	for endroit, texte, portee, source in _champs(contenu, ctx):
		sources, erreurs = _sources(endroit, source, portee, ctx["article"]["name"], preuves)
		ouverts.extend(erreurs)
		connus = set().union(*(p["nombres"] for p in sources))
		for n in nombres_absents([unicodedata.normalize("NFKC", texte).replace("−", "-")], connus):
			ouverts.append(constat("nombre_absent", endroit, I.formater(n),
				"Nombre absent des données applicables à cet endroit.", CITER))
		for m in sorted(mentions(texte)):
			if not any(m.upper() in p["mentions"] for p in sources):
				ouverts.append(constat("conformite_absente", endroit, m,
					"Mention de conformité sans preuve applicable.",
					"Retirez-la ou citez un article ou une page avec texte qui l’atteste. Une consigne ne suffit pas."))
	return ouverts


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
