"""Étapes du manuel de gamme et illustrations tirées des seuls fichiers du dossier."""

import re
import unicodedata

import pymupdf

from . import contexte as C, plan, structure as S

REGLES = """Un seul manuel pour la gamme, sur le code parent. Le plan du manuel prime, y compris Présentation.
Pour une étape limitée à un modèle, renseignez article avec son code. Répétez la rubrique pour chaque modèle concerné.
Dans chaque rubrique et caractéristique, citez exactement Article REF, S1 p.3 ou Consignes, séparés par un point-virgule.
Placez les consignes dans les rubriques. Pour la sécurité, recopiez les phrases documentées sans les reformuler.
Conservez nombres et unités ensemble. Une image ou une connaissance générale ne prouve aucune consigne.
Sans page fournisseur lisible, demandez une consigne écrite de l’entreprise dans le dossier, puis citez Consignes.
Pour illustrer une étape, indiquez dans image une photo du dossier (I1) ou une page sélectionnée (S1 p.3)."""
FOURNISSEUR = "Ajoutez un manuel fournisseur pour confirmer les consignes d’installation, d’utilisation et de sécurité."
RISQUE = re.compile(
	r"\b(?:securit|danger|attention|avertissement|precaution|interdi|risque|jamais|imperatif|obligatoire|"
	r"install|montage|raccord|branch|debranch|courant|electri|alimentation|tension|prise\b|terre\b|"
	r"pression|depressur|vanne|soupape|chimi|acide|chlore|javel|dosage|melang|desinfect|toxi|corrosi|"
	r"entretien|maintenan|nettoy|remplac|coupez|couper|portez|ne pas\b|ne jamais\b)")
LIMITE = re.compile(r"\b(?:certaines? (?:modeles?|variantes?)|certains? modeles?|selon (?:le modele|la variante)|(?:uniquement|seulement) (?:sur|pour|avec))\b")
MESURE = re.compile(r"(?<!\d)[+−-]?\d+(?:[.,]\d+)?\s*(?:°[CF]|%|[mkM]?Pa|bars?|psi|[km]?[VAW]|Hz|"
	r"[cmµ]?m|[mk]?g|[mM]?[lL]|ppm|[lL]/(?:h|min)|m[³3]/h|min|h|s)(?!\w)")


def page(ctx, image, rendre=False):
	"""Relire la sélection figée et les droits File. Aucune pièce temporaire dans Frappe."""
	m = S.PAGE_SOURCE.fullmatch(image)
	if not m or int(m[1]) > len(ctx.get("sources", [])):
		raise ValueError("Page source absente du dossier.")
	source = ctx["sources"][int(m[1]) - 1]
	index = int(m[2]) - 1
	with pymupdf.open(stream=C.octets(source["fichier"]), filetype="pdf") as pdf:
		if pdf.needs_pass or index not in C.pages_selection(source.get("pages"), len(pdf)):
			raise ValueError("Page hors de la sélection du dossier.")
		if rendre:
			p = pdf[index]
			zoom = min(2, 2400 / max(p.rect.width, p.rect.height))
			return p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")


def _portee(s, ctx):
	parent = ctx["article"]["name"]
	cible = s["article"] or parent
	image = s.get("image", "")
	if m := S.PAGE_SOURCE.fullmatch(image):
		images = ctx["sources"][int(m[1]) - 1:int(m[1])]
	else:
		images = [i for i in ctx["images"] if i["image"] == image]
	if any(i.get("article") not in (None, "", parent, cible) for i in images):
		return True
	texte = " ".join((s["titre"], s["texte"], s.get("image_legende", "")))
	if ctx["variantes"] and cible == parent and LIMITE.search(plan.cle(texte)):
		return True
	# Une unité dans une mesure n'est pas le code d'un modèle (ex. variante V et tension de 230 V).
	texte = MESURE.sub(" ", texte)
	for v in ctx["variantes"]:
		code = v["name"]
		if code != cible and re.search(r"(?<![\w-])" + re.escape(code) + r"(?![\w-])", texte, re.I):
			return True
	return False


def _nettoyer(t):
	return " ".join(unicodedata.normalize("NFC", t).casefold().replace("’", "'").split()).strip(" .!?•")


def _mesure(t):
	return "".join(t.split()).replace(",", ".").replace("−", "-")


def controles(contenu, ctx, preuves):
	from .constats import constat, portee_admise

	parent = ctx["article"]["name"]
	appui = False
	if not contenu["sections"]:
		yield constat("etapes_absentes", "sections", "", "Aucune étape dans ce manuel.", "Rédigez les étapes documentées.")
	for i, s in enumerate(contenu["sections"]):
		endroit = f"sections.{i}"
		if _portee(s, ctx):
			yield constat("portee_etape", endroit, s["article"], "Étape ou image propre à un autre modèle.",
				"Précisez le code dans article et séparez les étapes par modèle.")
		if not s["texte"].strip():
			yield constat("etape_vide", endroit, s["titre"], "Étape sans texte.", "Ajoutez le texte documenté.")
		textes = {}
		for ref in (v.strip() for v in s["source"].split(";")):
			p = preuves.get(ref)
			if p and p["lisible"] and portee_admise(p["portee"], parent, s["article"] or parent):
				textes[ref] = p["texte"]
		# La simple présence d'un fichier ou d'une consigne éditoriale ne prouve pas une instruction.
		phrases = {ref: {_nettoyer(t) for t in re.split(r"(?<=[.!?])\s+|\n+", texte)}
			for ref, texte in textes.items()}
		sensible = RISQUE.search(plan.cle(s["titre"]))
		for t in [s["texte"], s.get("image_legende", ""), *(" ".join(l) for l in s.get("tableau", []))]:
			for phrase in re.split(r"(?<=[.!?])\s+|\n+", t):
				titre = plan.sous_titre(phrase)
				if not phrase.strip() or (titre and not RISQUE.search(plan.cle(titre))):
					continue
				phrase = titre or phrase
				cle = _nettoyer(phrase)
				trouvees = [ref for ref, extraits in phrases.items() if cle and cle in extraits]
				if any(S.PAGE_SOURCE.fullmatch(ref) or ref == "Consignes" for ref in trouvees):
					appui = True
				if (sensible or RISQUE.search(plan.cle(phrase))) and not trouvees:
					yield constat("securite", endroit, phrase[:200], "Consigne de sécurité non retrouvée dans la source citée.",
						"Reprenez la phrase complète du manuel, de l’article ou des consignes écrites, avec sa référence.")
		if any(S.PAGE_SOURCE.fullmatch(ref) for ref in textes):
			appui = True
		mesures = {_mesure(m) for t in textes.values() for m in MESURE.findall(t)}
		for mesure in MESURE.findall(" ".join([s["texte"], s.get("image_legende", ""),
				*(" ".join(l) for l in s.get("tableau", []))])):
			if _mesure(mesure) not in mesures:
				yield constat("mesure", endroit, mesure, "Valeur avec cette unité absente des sources citées.",
					"Reprenez la mesure et son unité de la source applicable.")
	for i, ligne in enumerate(contenu["caracteristiques"]):
		sources = [preuves.get(ref.strip()) for ref in ligne["source"].split(";")]
		mesures = {_mesure(m) for p in sources if p and portee_admise(p["portee"], parent, ligne["article"] or parent)
			for m in MESURE.findall(p["texte"])}
		for mesure in MESURE.findall(ligne["valeur"] + " " + ligne["unite"]):
			if _mesure(mesure) not in mesures:
				yield constat("mesure", f"caracteristiques.{i}", mesure, "Mesure absente des sources citées.",
					"Reprenez la valeur et son unité de la source applicable.")
	if not appui:
		yield constat("manuel_fournisseur", "sources", "", FOURNISSEUR,
			"Citez une page lisible ou demandez à l’entreprise une consigne écrite dans le dossier puis citez Consignes.")
	for champ in ("resume", "gamme", "sous_titre", "points_cles", "legendes"):
		for t in (contenu.get(champ) if isinstance(contenu.get(champ), list) else [contenu.get(champ)]):
			if t and (RISQUE.search(plan.cle(t)) or MESURE.search(t)):
				yield constat("consigne_sans_source", champ, t[:200], "Consigne hors d’une rubrique sourcée.",
					"Déplacez-la dans une rubrique et renseignez source.")
