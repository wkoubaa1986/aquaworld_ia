"""Contenu documentaire structuré : aucune commande LaTeX ne provient de l'IA."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import Counter

TYPES = ("Fiche technique", "Manuel d'utilisation")
LIBELLES = dict(
	caracteristiques="Caractéristiques techniques",
	variantes="Gamme et configurations",
	reference="Référence",
	configuration="Configuration",
	marque="Marque",
	parametre="Caractéristique",
	valeur="Valeur",
	unite="Unité",
	portee="Modèles concernés",
	commun="Toute la gamme",
	illustrations="Le produit en images",
	brouillon="BROUILLON — À RELIRE",
	version="Version",
	sources="Sources documentaires",
	photo="Photo",
	sommaire="Sommaire",
	autres="Autres caractéristiques",
)
#: Catégories du tableau des caractéristiques (13/11/2026 : « est-ce que l'IA peut les organiser par catégories,
#: électrique ou autre, en gardant la possibilité d'entrer manuellement ? »). Liste par défaut, remplacée par celle
#: des Réglages puis par celle du dossier. Une ligne sans catégorie reste valable : elle va en fin de tableau.
CATEGORIES_DEFAUT = ("Performances", "Filtration", "Hydraulique", "Électrique", "Dimensions et poids", "Matériaux", "Équipements fournis")
MAX_CATEGORIES = 20
# Anciens noms français d'un libellé : « Photos et illustrations » est devenu « Le produit en images » le 12/11/2026.
# « Variantes couvertes » est devenu « Gamme et configurations » le même jour (titre, texte d'introduction, tableau).
ANCIENS_LIBELLES = {"illustrations": ("Photos et illustrations",), "variantes": ("Variantes couvertes",)}


def verifier_type(type_document):
	if type_document not in TYPES:
		raise ValueError("Choisissez Fiche technique ou Manuel d'utilisation.")
	return type_document


def empreinte(value):
	return hashlib.sha256(
		json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()
	).hexdigest()


def contexte_version(ctx):
	"""Les preuves et la trace d’auteur n’entrent ni dans l’empreinte ni dans une dérivation."""
	return {k: v for k, v in ctx.items() if k not in ("preuves", "correction_humaine", "redaction_agent")}


def texte(value, limite=12000):
	if not isinstance(value, str):
		raise ValueError("Le contenu doit être du texte.")
	if len(value) > limite:
		raise ValueError("Un texte dépasse la longueur autorisée.")
	return value.strip().replace("\x00", "")


def lire_categories(brut):
	"""Une liste de catégories saisie (une par ligne, ou une liste) -> noms nettoyés, sans doublon (casse près). Pur."""
	lignes = brut.splitlines() if isinstance(brut, str) else list(brut or [])
	retenues, vues = [], set()
	for ligne in lignes:
		nom = " ".join(str(ligne).split())[:80]
		if nom and nom.casefold() not in vues:
			vues.add(nom.casefold())
			retenues.append(nom)
	return retenues[:MAX_CATEGORIES]


def categories(*listes):
	"""La liste ordonnée des catégories : la première liste non vide parmi celles données (dossier, puis Réglages),
	sinon la liste par défaut. Pur."""
	for brut in listes:
		retenues = lire_categories(brut)
		if retenues:
			return retenues
	return list(CATEGORIES_DEFAUT)


# Fiche 1 page (une_page.py, 23/12/2026) : un sous-titre sous le grand titre, et quelques points clés en gras sous la
# présentation (« Sac de 25 kg | NaCl > 99,4 % | EN 973A »). Facultatifs ; la fiche détaillée ne les imprime pas.
LIMITE_SOUS_TITRE = 120
POINTS_CLES_MAX = 4
LIMITE_POINT_CLE = 60     # le modèle en demande 30 à l'IA ; la marge laisse passer une traduction plus longue
LIMITE_TITRE = 255   # « référence — nom de l'article — marque » d'une variante dépasse les 140 caractères d'un champ Data


def titre_reference(reference, nom, marque=""):
	"""Le titre d'une fiche technique, toujours de la même forme (demande 16/11/2026 : « il faut tout le temps faire
	comme AP-M : réf — nom de l'article — marque ») : « AP-M-DF-7-MU-SM — Osmoseur … — AquaJad ». Le nom seul sans
	référence, la marque omise si elle manque ; le nom est raccourci s'il le faut, jamais la référence ni la marque. Pur."""
	reference, nom, marque = (" ".join(str(x or "").split()) for x in (reference, nom, marque))
	debut, fin = (reference + " — ") if reference and nom else reference, (" — " + marque) if marque else ""
	place = LIMITE_TITRE - len(debut) - len(fin)
	if len(nom) > place:
		nom = nom[:max(0, place - 1)].rstrip(" ,;") + "…"
	return (debut + nom + fin).strip()


def categorie_admise(valeur, liste):
	"""La catégorie de `liste` que désigne `valeur` (casse et espaces près), écrite comme dans la liste ; « » sinon.
	Sert à ce que rend l'IA : elle classe dans les catégories données, elle n'en crée pas. Pur."""
	cle = " ".join(str(valeur or "").split()).casefold()
	return next((c for c in liste if c.casefold() == cle), "") if cle else ""


def ranger_caracteristiques(lignes, liste=()):
	"""Les lignes regroupées par catégorie, sans changer leur ordre à l'intérieur d'un groupe : d'abord les
	catégories de `liste`, dans son ordre ; puis les autres, dans l'ordre où elles apparaissent ; les lignes sans
	catégorie en dernier. Sans aucune catégorie, l'ordre est inchangé. Pur."""
	if not any((l.get("categorie") or "") for l in lignes):
		return list(lignes)
	rangs = {c.casefold(): i for i, c in enumerate(liste)}
	suivants = {}

	def rang(ligne):
		cle = (ligne.get("categorie") or "").casefold()
		if not cle:
			return len(rangs) + len(lignes) + 1
		if cle in rangs:
			return rangs[cle]
		return len(rangs) + suivants.setdefault(cle, len(suivants))

	return [l for _r, _i, l in sorted(((rang(l), i, l) for i, l in enumerate(lignes)), key=lambda x: x[:2])]


PAGE_SOURCE = re.compile(r"S([1-9][0-9]{0,2}) p\.([1-9][0-9]{0,5})")
IMAGE_RUBRIQUE = re.compile(r"/(?:private/)?files/[^\s\"'<>]+")
POSITIONS_IMAGE = ("droite", "gauche", "dessous", "dessus")
POSITIONS_TABLEAU = ("dessous", "dessus", "droite", "gauche")
COTES = ("droite", "gauche")
TABLEAU_MAX = (40, 8)   # lignes, colonnes
GRAPHE_TYPES = ("barres", "barres_horizontales", "courbe", "secteurs")
GRAPHE_MAX = (12, 4)    # catégories, séries


def cellule(c, limite=300):
	return texte("" if c is None else (str(c) if isinstance(c, (int, float)) and not isinstance(c, bool) else c), limite)


def nombre(v):
	"""Une valeur de graphe : int/float fini (jamais un booléen), ou un texte « 1 234,5 » -> int ou float."""
	if isinstance(v, bool) or v is None:
		raise ValueError("Valeur de graphe invalide.")
	if isinstance(v, str):
		v = v.strip().replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", ".")
	try:
		f = float(v)
	except (TypeError, ValueError):
		raise ValueError("Valeur de graphe invalide.")
	if f != f or f in (float("inf"), float("-inf")):
		raise ValueError("Valeur de graphe invalide.")
	return int(f) if f == int(f) and abs(f) < 1e15 else round(f, 6)


def graphe(spec):
	"""Un graphe de rubrique (demande 07/11/2026) : des DONNÉES, jamais une image — le PDF le compose en vectoriel
	(pgfplots), la traduction en traduit les libellés. {type, titre, axe_x, axe_y, unite, categories, series:[{nom,
	valeurs}]} ; une valeur par catégorie, secteurs = une seule série de valeurs positives."""
	if not isinstance(spec, dict):
		raise ValueError("Graphe de rubrique invalide.")
	genre = spec.get("type") or "barres"
	if genre not in GRAPHE_TYPES:
		raise ValueError("Type de graphe invalide : barres, barres_horizontales, courbe ou secteurs.")
	categories = spec.get("categories") or []
	if not isinstance(categories, list) or not 1 <= len(categories) <= GRAPHE_MAX[0]:
		raise ValueError(f"Un graphe a entre 1 et {GRAPHE_MAX[0]} catégories.")
	categories = [cellule(c, 80) for c in categories]
	series = spec.get("series") or []
	if not isinstance(series, list) or not 1 <= len(series) <= GRAPHE_MAX[1]:
		raise ValueError(f"Un graphe a entre 1 et {GRAPHE_MAX[1]} séries.")
	if genre == "secteurs" and len(series) != 1:
		raise ValueError("Un graphe en secteurs n’a qu’une série.")
	out_series = []
	for serie in series:
		if not isinstance(serie, dict) or not isinstance(serie.get("valeurs"), list) or len(serie["valeurs"]) != len(categories):
			raise ValueError("Chaque série du graphe a exactement une valeur par catégorie.")
		valeurs = [nombre(v) for v in serie["valeurs"]]
		if genre == "secteurs" and (any(v < 0 for v in valeurs) or not sum(valeurs)):
			raise ValueError("Les secteurs demandent des valeurs positives, dont une au moins non nulle.")
		out_series.append({"nom": cellule(serie.get("nom", ""), 80), "valeurs": valeurs})
	return {"type": genre, "titre": cellule(spec.get("titre", ""), 120), "axe_x": cellule(spec.get("axe_x", ""), 80),
		"axe_y": cellule(spec.get("axe_y", ""), 80), "unite": cellule(spec.get("unite", ""), 20),
		"categories": categories, "series": out_series}


def depuis_ia(data):
	"""La réponse JSON d'un modèle, ramenée aux types attendus avant `normaliser` (12/11/2026, essai sur la Mini
	Fontaine : gpt-5.2 rendait points_a_verifier en objets — [{"texte": "…"}] — et toute la fiche était refusée,
	« Le contenu doit être du texte » ; même risque pour « valeur: 75 » ou une unité `null`).
	Un nombre devient son texte, `null` un texte vide, un point rendu en objet son texte ; le reste est laissé tel
	quel, et sera refusé par `normaliser`. Ne s'applique qu'à ce que rend l'IA : la saisie de l'écran reste
	contrôlée strictement."""
	if not isinstance(data, dict):
		return data

	out = dict(data)
	scalaire = scalaire_ia

	for cle in ("titre", "resume", "gamme", "sous_titre"):
		if cle in out:
			out[cle] = scalaire(out[cle])
	if isinstance(out.get("points_cles"), list):
		# Un point clé trop long ou en trop n'annule pas la fiche : l'IA en rend parfois cinq, ou une phrase.
		points = [" ".join(str(x).split()) for x in (texte_de_liste_ia(p) for p in out["points_cles"]) if isinstance(x, str)]
		out["points_cles"] = [p for p in points if p and len(p) <= LIMITE_POINT_CLE][:POINTS_CLES_MAX]
	for cle, champs in (("sections", ("titre", "texte", "article", "source")),
			("caracteristiques", ("nom", "valeur", "unite", "article", "source", "categorie"))):
		if isinstance(out.get(cle), list):
			out[cle] = [{**x, **{k: scalaire(x[k]) for k in champs if k in x}} if isinstance(x, dict) else x for x in out[cle]]
	if isinstance(out.get("points_a_verifier"), list):
		out["points_a_verifier"] = [texte_de_liste_ia(x) for x in out["points_a_verifier"]]
	return out


def scalaire_ia(v):
	"""Un champ texte rendu par un modèle : `null` -> « », nombre -> son texte, le reste inchangé."""
	if v is None:
		return ""
	if isinstance(v, (int, float)) and not isinstance(v, bool):
		return str(v)
	return v


def texte_de_liste_ia(v):
	"""Une entrée d'une liste de textes rendue par un modèle : le texte lui-même, ou celui d'un objet qui n'en porte
	qu'un ({"texte": "…"}, {"point": "…"})."""
	if isinstance(v, dict):
		for cle in ("texte", "text", "point", "description"):
			if isinstance(v.get(cle), str):
				return v[cle]
		textes = [x for x in v.values() if isinstance(x, str)]
		if len(textes) == 1:
			return textes[0]
	return scalaire_ia(v)


def rubrique(s, portee):
	"""Une rubrique : titre, texte, portée, source — et, si l'utilisateur les a posés, une illustration (image :
	graphe exporté, schéma — ou graphe de données composé par le PDF) avec sa disposition, et un tableau (première
	ligne = en-têtes) avec la sienne. Les clés image/graphe/tableau n'apparaissent que remplies, les positions que
	hors défaut : une version antérieure relue sans changement garde la même empreinte (demande 06/11/2026)."""
	if not isinstance(s, dict):
		raise ValueError("Rubrique invalide.")
	out = {
		"titre": texte(s.get("titre", ""), 200),
		"texte": texte(s.get("texte", "")),
		"article": portee(s.get("article")),
		"source": texte(s.get("source", ""), 600),
	}
	if s.get("saut_page"):
		out["saut_page"] = 1          # la rubrique commence sur une nouvelle page (demande 07/11/2026) ; clé absente sinon
	image = texte(s.get("image", "") or "", 500)
	spec = s.get("graphe") or None
	if image and spec:
		raise ValueError("Une rubrique porte une image ou un graphe, pas les deux.")
	if image:
		if not IMAGE_RUBRIQUE.fullmatch(image) and not PAGE_SOURCE.fullmatch(image):
			raise ValueError("L’image d’une rubrique doit être un fichier de l’outil.")
		out["image"] = image
	elif spec:
		out["graphe"] = graphe(spec)
	if image or spec:
		position = s.get("image_position") or "droite"
		if position not in POSITIONS_IMAGE:
			raise ValueError("Disposition de l’illustration de rubrique invalide.")
		largeur = s.get("image_largeur", 40)
		maximum = 60 if position in COTES else 100
		if isinstance(largeur, bool) or not isinstance(largeur, int) or not 20 <= largeur <= maximum:
			raise ValueError(f"La largeur de l’illustration doit être un entier entre 20 et {maximum} %.")
		out.update(image_position=position, image_largeur=largeur, image_legende=texte(s.get("image_legende", "") or "", 300))
	tableau = s.get("tableau") or []
	if tableau:
		if not isinstance(tableau, list) or len(tableau) > TABLEAU_MAX[0] or not all(isinstance(r, list) for r in tableau):
			raise ValueError("Tableau de rubrique invalide.")
		largeurs = {len(r) for r in tableau}
		if len(largeurs) != 1 or not 1 <= largeurs.pop() <= TABLEAU_MAX[1]:
			raise ValueError(f"Un tableau a au plus {TABLEAU_MAX[1]} colonnes, identiques sur chaque ligne.")
		out["tableau"] = [[cellule(c) for c in r] for r in tableau]
		position = s.get("tableau_position") or "dessous"
		if position not in POSITIONS_TABLEAU:
			raise ValueError("Disposition du tableau de rubrique invalide.")
		if position in COTES:
			if out.get("image_position") in COTES:
				raise ValueError("L’illustration et le tableau ne peuvent pas être tous deux à côté du texte : placez l’un dessous ou dessus.")
			largeur = s.get("tableau_largeur", 50)
			if isinstance(largeur, bool) or not isinstance(largeur, int) or not 30 <= largeur <= 70:
				raise ValueError("La largeur du tableau doit être un entier entre 30 et 70 %.")
			out["tableau_largeur"] = largeur
		if position != "dessous":
			out["tableau_position"] = position
	return out


MAX_POINTS_TRAITES = 80
LIMITES_LISTES = {"sections": 40, "caracteristiques": 250, "points_a_verifier": 80, "points_resolus": 80}


def normaliser(data, contexte):
	if not isinstance(data, dict):
		raise ValueError("Le contenu du document est invalide.")
	articles = {contexte["article"]["name"]} | {a["name"] for a in contexte.get("variantes", [])}

	def portee(valeur):
		valeur = texte(valeur or "", 140)
		if valeur and valeur not in articles:
			raise ValueError("Une caractéristique concerne une variante absente de la sélection.")
		return valeur

	out = {
		"titre": texte(data.get("titre", ""), LIMITE_TITRE),
		"resume": texte(data.get("resume", "")),
		"sections": [],
		"caracteristiques": [],
		"points_a_verifier": [],
		# Un libellé enregistré sous son ancien nom français suit le nouveau (les traductions gardent le leur).
		"libelles": {k: (v if data.get("libelles", {}).get(k) in ANCIENS_LIBELLES.get(k, ()) else texte(data.get("libelles", {}).get(k, v), 200))
			for k, v in LIBELLES.items()},
	}
	if not out["titre"]:
		raise ValueError("Le titre est obligatoire.")
	# Une ligne de caractéristique sans nom ni valeur (ligne ajoutée puis laissée vide, ou capturée par erreur) ne
	# compte pas : elle était comptée dans la limite et faisait refuser le document (06/11/2026).
	if isinstance(data.get("caracteristiques"), list):
		data = {**data, "caracteristiques": [c for c in data["caracteristiques"]
			if isinstance(c, dict) and (str(c.get("nom") or "").strip() or str(c.get("valeur") or "").strip())]}
	for cle, limite in LIMITES_LISTES.items():
		if not isinstance(data.get(cle, []), list) or len(data.get(cle, [])) > limite:
			raise ValueError("Liste documentaire invalide : " + cle)
	for s in data.get("sections", []):
		# Figer la photo par son URL dès la normalisation, même si la galerie est réordonnée ensuite.
		if isinstance(s, dict) and (photo := re.fullmatch(r"I([1-9][0-9]?)", str(s.get("image")))):
			index = int(photo[1]) - 1
			if index >= len(contexte.get("images", [])):
				raise ValueError("Photo absente du dossier.")
			s = dict(s, image=contexte["images"][index]["image"])
		out["sections"].append(rubrique(s, portee))
		if contexte.get("variante") and s.get("origine"):
			out["sections"][-1]["origine"] = texte(s["origine"], 200)
	for c in data.get("caracteristiques", []):
		out["caracteristiques"].append(
			{
				**{
					k: texte(c.get(k, ""), 1500 if k == "valeur" else 600)
					for k in ("nom", "valeur", "unite", "source")
				},
				"article": portee(c.get("article")),
			}
		)
		# Catégorie de la ligne (13/11/2026). La clé n'existe que remplie : une version sans catégories garde son
		# empreinte. Les lignes d'une même catégorie restent ensemble, celles sans catégorie en dernier.
		categorie = " ".join(texte(c.get("categorie") or "", 200).split())[:80]
		if categorie:
			out["caracteristiques"][-1]["categorie"] = categorie
	out["caracteristiques"] = ranger_caracteristiques(out["caracteristiques"])
	out["points_a_verifier"] = [texte(p, 1000) for p in data.get("points_a_verifier", []) if p]
	# Points marqués résolus à l'écran (barrés) : conservés pour mémoire, ils ne bloquent plus la validation et ne
	# figurent pas dans le PDF. La clé n'existe que remplie (empreinte des anciennes versions) — demande 07/11/2026.
	resolus = [texte(p, 1000) for p in data.get("points_resolus", []) or [] if p]
	if resolus:
		out["points_resolus"] = resolus
	# Points traités avec l'IA (points.py, 12/11/2026) : {texte, action, information}. Comme les points résolus, ils
	# ne bloquent pas la validation, ne figurent pas dans le PDF, et la clé n'existe que remplie.
	traites = data.get("points_traites") or []
	if not isinstance(traites, list) or len(traites) > MAX_POINTS_TRAITES:
		raise ValueError("Liste documentaire invalide : points_traites")
	traites = [{"texte": texte(t.get("texte", ""), 1000), "action": texte(t.get("action", ""), 1000), "information": texte(t.get("information", ""), 3000)}
		for t in traites if isinstance(t, dict) and str(t.get("texte") or "").strip()]
	if traites:
		out["points_traites"] = traites
	# Texte d'introduction du tableau des variantes (gamme.py, 12/11/2026). La clé n'existe que remplie, pour ne pas
	# changer l'empreinte des versions qui n'en ont pas.
	intro_gamme = texte(data.get("gamme") or "", 3000)
	if intro_gamme:
		out["gamme"] = intro_gamme
	# Sous-titre et points clés de la fiche 1 page (23/12/2026). Les clés n'existent que remplies, pour ne pas changer
	# l'empreinte des versions qui n'en ont pas.
	sous_titre = " ".join(texte(data.get("sous_titre") or "", LIMITE_SOUS_TITRE).split())
	if sous_titre:
		out["sous_titre"] = sous_titre
	points_cles = data.get("points_cles") or []
	if not isinstance(points_cles, list) or len(points_cles) > POINTS_CLES_MAX:
		raise ValueError(f"Une fiche a {POINTS_CLES_MAX} points clés au plus.")
	try:
		points_cles = [" ".join(texte(p, LIMITE_POINT_CLE).split()) for p in points_cles]
	except ValueError:
		raise ValueError(f"Un point clé est un texte court, de {LIMITE_POINT_CLE} caractères au plus (« Sac de 25 kg », « NaCl > 99,4 % »).") from None
	points_cles = [p for p in points_cles if p]
	if points_cles:
		out["points_cles"] = points_cles
	# Ces données proviennent des articles, pas d'une invention du modèle.
	out["variantes"] = copy.deepcopy(
		data.get("variantes")
		if data.get("variantes") is not None
		else [
			{
				"article": a["name"],
				"nom": a["item_name"],
				"marque": contexte.get("marque_document") or a.get("brand") or "",
				"attributs": a["attributs"],
			}
			for a in contexte.get("variantes", [])
		]
	)
	attendus = {a["name"]: a for a in contexte.get("variantes", [])}
	if not isinstance(out["variantes"], list) or len(out["variantes"]) != len(attendus):
		raise ValueError("Les variantes du document ne correspondent plus à la sélection.")
	vus = set()
	for v in out["variantes"]:
		if not isinstance(v, dict) or v.get("article") not in attendus or v["article"] in vus:
			raise ValueError("Référence de variante invalide.")
		vus.add(v["article"])
		a = attendus[v["article"]]
		if v.get("marque", "") != (contexte.get("marque_document") or a.get("brand") or ""):
			raise ValueError("La marque commerciale doit être conservée.")
		v["nom"] = texte(v.get("nom", ""), 500)
		if not isinstance(v.get("attributs"), list) or len(v["attributs"]) != len(a["attributs"]):
			raise ValueError("Attributs de variante incomplets.")
		for attr in v["attributs"]:
			attr["nom"] = texte(attr.get("nom", ""), 140)
			attr["valeur"] = texte(attr.get("valeur", ""), 500)
	out["legendes"] = [
		texte(s, 500)
		for s in data.get("legendes", [i.get("legende", "") for i in contexte.get("images", [])])
	]
	if len(out["legendes"]) != len(contexte.get("images", [])):
		raise ValueError("Le nombre de légendes ne correspond pas aux images.")
	return out


def champs_traduisibles(contenu):
	paths = [("titre",), ("resume",)] + ([("gamme",)] if contenu.get("gamme") else [])
	paths += ([("sous_titre",)] if contenu.get("sous_titre") else []) + [("points_cles", i) for i in range(len(contenu.get("points_cles") or []))]
	paths += [("libelles", k) for k in LIBELLES]
	for cle, champs in (("sections", ("titre", "texte")), ("caracteristiques", ("nom", "valeur"))):
		for i, _row in enumerate(contenu[cle]):
			paths += [(cle, i, k) for k in champs]
	# Une catégorie se traduit UNE fois, sur sa première ligne ; `propager_categories` la recopie aux autres, pour
	# qu'un même groupe ne reçoive pas deux traductions différentes.
	paths += [("caracteristiques", i, "categorie") for i in premieres_lignes_des_categories(contenu["caracteristiques"]).values()]
	for i, s in enumerate(contenu["sections"]):
		if s.get("image") or s.get("graphe"):
			paths.append(("sections", i, "image_legende"))
		g = s.get("graphe")
		if g:
			# Les libellés du graphe se traduisent ; ses valeurs sont des nombres, hors traduction.
			paths += [("sections", i, "graphe", k) for k in ("titre", "axe_x", "axe_y")]
			paths += [("sections", i, "graphe", "categories", j) for j in range(len(g["categories"]))]
			paths += [("sections", i, "graphe", "series", j, "nom") for j in range(len(g["series"]))]
		for r, ligne in enumerate(s.get("tableau") or []):
			paths += [("sections", i, "tableau", r, c) for c in range(len(ligne))]
	paths += [("points_a_verifier", i) for i in range(len(contenu["points_a_verifier"]))]
	paths += [("points_resolus", i) for i in range(len(contenu.get("points_resolus") or []))]
	paths += [("legendes", i) for i in range(len(contenu["legendes"]))]
	for i, v in enumerate(contenu["variantes"]):
		paths.append(("variantes", i, "nom"))
		for j, _a in enumerate(v["attributs"]):
			paths += [("variantes", i, "attributs", j, k) for k in ("nom", "valeur")]
	return [p for p in paths if lire_chemin(contenu, p).strip()]


def premieres_lignes_des_categories(lignes):
	"""{catégorie: indice de sa première ligne}, dans l'ordre du tableau. Pur."""
	premieres = {}
	for i, ligne in enumerate(lignes):
		if ligne.get("categorie"):
			premieres.setdefault(ligne["categorie"], i)
	return premieres


def propager_categories(traduit, source):
	"""Après traduction : chaque ligne reçoit la catégorie traduite sur la première ligne de son groupe. Pur."""
	premieres = premieres_lignes_des_categories(source.get("caracteristiques", []))
	for i, ligne in enumerate(source.get("caracteristiques", [])):
		if ligne.get("categorie") and i < len(traduit.get("caracteristiques", [])):
			traduit["caracteristiques"][i]["categorie"] = traduit["caracteristiques"][premieres[ligne["categorie"]]]["categorie"]
	return traduit


def lire_chemin(data, path):
	for k in path:
		data = data[k]
	return data


def poser_chemin(data, path, value):
	for k in path[:-1]:
		data = data[k]
	data[path[-1]] = value


def tokens_proteges(texte, contexte, *, mots_entiers=False):
	noms = {contexte["article"]["name"], contexte["article"].get("brand") or ""}
	noms.add(contexte.get("marque_document") or "")
	for v in contexte.get("variantes", []):
		noms.update([v["name"], v.get("brand") or ""])
		for a in v["attributs"]:
			if "marque" in a["nom"].lower():
				noms.add(a["valeur"])
	# Conserve les unités et toutes les valeurs, y compris leur multiplicité.
	tokens = Counter(re.findall(r"[+-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?", texte))
	for n in noms:
		if n and n in texte:
			# Un code court (M, V…) ne désigne pas le produit dans « Mise en service ».
			if mots_entiers:
				tokens["nom:" + n] = len(re.findall(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", texte))
			else:
				tokens["nom:" + n] = texte.count(n)
	for n in re.findall(
		r"(?<!\w)(?:m³/h|m3/h|L/h|l/h|L/min|V|Hz|kW|W|mm|cm|kg|bar|psi|°C|GPD|ppm|µm)(?!\w)", texte
	):
		tokens["unite:" + n] += 1
	return tokens


def appliquer_traduction(contenu, paths, sortie, contexte):
	items = sortie.get("items") if isinstance(sortie, dict) else None
	if not isinstance(items, list) or len(items) != len(paths):
		raise ValueError("La traduction est incomplète. Relancez la traduction.")
	resultat = copy.deepcopy(contenu)
	vus = set()
	for item in items:
		i = item.get("i")
		if type(i) is not int or i < 0 or i >= len(paths) or i in vus:
			raise ValueError("La traduction contient un élément invalide.")
		vus.add(i)
		t = texte(item.get("t", ""))
		if not t or tokens_proteges(t, contexte) != tokens_proteges(lire_chemin(contenu, paths[i]), contexte):
			raise ValueError(
				"La traduction a modifié une référence, une marque, une valeur ou une unité. Relancez-la."
			)
		poser_chemin(resultat, paths[i], t)
	return resultat


def schema_fiche():
	"""Schéma JSON de rédaction. Les contrôles croisés restent ceux de normaliser."""
	def chaine(n):
		return {"type": "string", "maxLength": n}

	def liste(item, n=None):
		return {"type": "array", "items": item, **({"maxItems": n} if n is not None else {})}

	def objet(**champs):
		return {"type": "object", "properties": champs}

	graphe = objet(type={"enum": list(GRAPHE_TYPES)}, titre=chaine(120), axe_x=chaine(80), axe_y=chaine(80),
		unite=chaine(20), categories=liste(chaine(80), GRAPHE_MAX[0]),
		series=liste(objet(nom=chaine(80), valeurs=liste({"type": "number"}, GRAPHE_MAX[0])), GRAPHE_MAX[1]))
	section = objet(titre=chaine(200), texte=chaine(12000), article=chaine(140), source=chaine(600),
		origine=chaine(200), saut_page={"enum": [0, 1]}, image=chaine(500), graphe=graphe,
		image_position={"enum": list(POSITIONS_IMAGE)}, image_legende=chaine(300),
		image_largeur={"type": "integer", "minimum": 20, "maximum": 100},
		tableau=liste(liste(chaine(300), TABLEAU_MAX[1]), TABLEAU_MAX[0]),
		tableau_position={"enum": list(POSITIONS_TABLEAU)}, tableau_largeur={"type": "integer", "minimum": 30, "maximum": 70})
	caracteristique = objet(nom=chaine(600), valeur=chaine(1500), unite=chaine(600), article=chaine(140),
		source=chaine(600), categorie=chaine(80))
	variante = objet(article=chaine(140), nom=chaine(500), marque=chaine(140),
		attributs=liste(objet(nom=chaine(140), valeur=chaine(500))))
	contenu = objet(titre={**chaine(LIMITE_TITRE), "minLength": 1}, resume=chaine(12000),
		sous_titre=chaine(LIMITE_SOUS_TITRE), points_cles=liste(chaine(LIMITE_POINT_CLE), POINTS_CLES_MAX),
		gamme=chaine(3000), sections=liste(section, LIMITES_LISTES["sections"]),
		caracteristiques=liste(caracteristique, LIMITES_LISTES["caracteristiques"]),
		points_a_verifier=liste(chaine(1000), LIMITES_LISTES["points_a_verifier"]),
		points_resolus=liste(chaine(1000), LIMITES_LISTES["points_resolus"]),
		points_traites=liste(objet(texte=chaine(1000), action=chaine(1000), information=chaine(3000)), MAX_POINTS_TRAITES),
		libelles=objet(**{k: chaine(200) for k in LIBELLES}), variantes=liste(variante), legendes=liste(chaine(500)))
	return dict(contenu, required=["titre"], description="Omettre variantes et legendes pour reprendre les données du dossier. "
		"Conserver les points à vérifier et l’origine des rubriques de variante. Image ou graphe par rubrique.")
