"""Les retouches qu'un employé demande à l'assistant sur un emballage existant.

Demande du 30/11/2026 : « est-ce que l'assistant peut exécuter une procédure pour moi des fois ? … vas-y ». Ce jour-là
il avait buté trois fois sur un geste qu'il savait expliquer sans pouvoir le faire : remettre l'image de fond sur les
six faces, donner au nom du dessus la couleur de la face avant, reprendre le logo d'un autre design.

Ce module calcule ce qu'il faut écrire — et ce qui change, face par face, pour la carte de confirmation — exactement
comme le ferait l'écran : le fond d'une face est un réglage par face (`fonds_faces`), la couleur d'un texte et le logo
d'une face vivent dans la mise en page (`mise_en_page`). Il n'écrit rien : `actions.py` enregistre par la fonction
de l'écran, après le clic sur « Confirmer ». Pur.
"""

from __future__ import annotations

import copy
import re

from aquaworld_ia.assistant import plan as P
from aquaworld_ia.assistant.guide import sans_accent

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

#: Les réglages de « Fond de cette face » que l'assistant sait poser : ce que le modèle écrit -> le mode enregistré.
FONDS = {"automatique": None, "image_de_fond": "fond", "blanc": "blanc"}
LIBELLES_FOND = {None: "Automatique", "fond": "Image de fond", "blanc": "Blanc", "couleur": "Couleur", "image": "Image propre à la face"}

#: Ce que l'aperçu ajoute à une zone pour l'afficher, et qui ne s'enregistre pas.
_CLES_D_AFFICHAGE = ("libelle", "apercu_texte", "apercu_elements", "auto")


class Impossible(Exception):
	"""La retouche ne peut pas être préparée : le message dit pourquoi, en mots simples."""


def _cle(texte) -> str:
	return sans_accent(str(texte or "")).lower().replace("_", " ").strip()


def faces_demandees(faces: list[dict], demande) -> list[dict]:
	"""« toutes », rien, ou des noms de faces séparés par des virgules ou « et » -> les faces décrites, dans l'ordre
	du plan. Une face inconnue arrête tout : mieux vaut redemander que régler la mauvaise."""
	texte = _cle(demande)
	if not texte or texte in ("toutes", "toutes les faces", "tout", "partout", "toute la boite"):
		return list(faces)
	trouvees = []
	for morceau in re.split(r"\s*(?:,|;|\bet\b|\+)\s*", texte):
		if not morceau:
			continue
		face = P.trouver_face(faces, morceau)
		if not face:
			raise Impossible("Je ne reconnais pas la face « %s ». Faces de ce design : %s." % (morceau, ", ".join(f["face"] for f in faces)))
		if face not in trouvees:
			trouvees.append(face)
	return [f for f in faces if f in trouvees]


# ------------------------------------------------------------------ fond des faces
def regler_fonds(fonds_actuels: dict | None, faces: list[dict], reglage: str) -> tuple[dict, list[list[str]]]:
	"""-> (les réglages à enregistrer, les changements [face, « avant → après »]). Même règle que l'écran :
	« Automatique » retire le réglage de la face ; les autres modes gardent ce que la face avait déjà (une couleur
	choisie plus tôt, une image composée), pour qu'on puisse y revenir."""
	if reglage not in FONDS:
		raise Impossible("Je sais mettre le fond d’une face sur Automatique, Image de fond ou Blanc.")
	mode = FONDS[reglage]
	fonds = copy.deepcopy(fonds_actuels) if isinstance(fonds_actuels, dict) else {}
	changements = []
	for face in faces:
		actuel = fonds.get(face["code"]) if isinstance(fonds.get(face["code"]), dict) else None
		avant = (actuel or {}).get("mode") if (actuel or {}).get("mode") in LIBELLES_FOND else None
		if avant == mode:
			continue
		if mode is None:
			fonds.pop(face["code"], None)
		else:
			fonds[face["code"]] = dict(actuel or {}, mode=mode)
		changements.append([face["face"], "%s → %s" % (LIBELLES_FOND[avant], LIBELLES_FOND[mode])])
	return fonds, changements


# ------------------------------------------------------------------ mise en page : couleur d'un texte, logo d'une face
def zone_a_enregistrer(zone: dict) -> dict:
	"""Une zone de l'aperçu telle qu'elle s'enregistre : sans ce qui ne sert qu'à l'afficher."""
	return {k: copy.deepcopy(v) for k, v in zone.items() if k not in _CLES_D_AFFICHAGE}


def face_a_modifier(faces_apercu: list[dict], code: str) -> dict:
	"""La face où écrire : elle-même, ou sa source si elle la copie (dos = avant, côté gauche = côté droit)."""
	par_code = {f["code"]: f for f in faces_apercu}
	face = par_code.get(code)
	if not face:
		raise Impossible("Cette face n’existe pas sur ce design.")
	return par_code.get(face.get("copie_de")) or face


def zones_de_la_face(mise_en_page: dict | None, face_apercu: dict) -> list[dict]:
	"""Les zones enregistrées de la face ; à défaut (face encore automatique), celles que le studio dessine — la face
	devient alors « placée à la main », comme lorsqu'on y déplace un élément à la souris."""
	mep = mise_en_page if isinstance(mise_en_page, dict) else {}
	if isinstance(mep.get(face_apercu["code"]), list):
		return copy.deepcopy(mep[face_apercu["code"]])
	return [zone_a_enregistrer(z) for z in face_apercu.get("zones") or [] if not z.get("auto")]


def genre_d_element(demande) -> str | None:
	"""« Nom du produit », « le nom », « caractéristiques », « texte libre »… -> le genre de zone, ou None."""
	cle = _cle(demande)
	synonymes = {"nom": ("nom", "nom du produit", "titre", "le nom"), "accroche": ("accroche", "slogan"),
	             "caracteristiques": ("caracteristiques", "caracteristique", "specifications", "liste"),
	             "avertissements": ("avertissements", "avertissement", "mises en garde"),
	             "contact": ("contact", "coordonnees"), "texte_libre": ("texte libre", "texte")}
	for genre, mots in synonymes.items():
		if cle in mots or any(cle == "le " + m or cle == "les " + m for m in mots):
			return genre
	return None


def colorer_texte(mise_en_page: dict | None, faces_apercu: list[dict], code: str, genre: str, couleur: str) -> tuple[dict, list[str], dict]:
	"""-> (la mise en page à enregistrer, les couleurs d'avant, la face réellement modifiée)."""
	if not isinstance(couleur, str) or not _HEX.match(couleur):
		raise Impossible("Il faut la couleur par son code, par exemple #245c89.")
	if genre not in P.TEXTES:
		raise Impossible("Je sais changer la couleur du nom du produit, de l’accroche, des caractéristiques, des "
		                 "avertissements, du contact ou d’un texte libre.")
	couleur = couleur.lower()
	face = face_a_modifier(faces_apercu, code)
	zones = zones_de_la_face(mise_en_page, face)
	cibles = [z for z in zones if z.get("zone") == genre]
	if not cibles:
		raise Impossible("La face « %s » ne porte pas cet élément." % face["libelle"])
	avant = []
	for z in cibles:
		style = z.get("style") if isinstance(z.get("style"), dict) else {}
		avant.append(style.get("texte") if isinstance(style.get("texte"), str) and _HEX.match(style["texte"]) else None)
		z["style"] = dict(style, texte=couleur)
	if all((a or "").lower() == couleur for a in avant):
		raise Impossible("Ce texte est déjà de cette couleur sur la face « %s »." % face["libelle"])
	mep = copy.deepcopy(mise_en_page) if isinstance(mise_en_page, dict) else {}
	mep[face["code"]] = zones
	return mep, avant, face


def colorer_textes(mise_en_page: dict | None, faces_apercu: list[dict], codes: list[str], genre: str, couleur: str) -> tuple[dict, list]:
	"""La même couleur sur l'élément de plusieurs faces. -> (mise en page, [(face modifiée, couleurs d'avant)]).
	Une face qui ne porte pas l'élément, ou qui a déjà cette couleur, est laissée de côté ; s'il n'en reste aucune,
	la raison de la dernière est rendue."""
	mep, faites, raison = mise_en_page, [], None
	for code in codes:
		source = face_a_modifier(faces_apercu, code)
		if any(f["code"] == source["code"] for f, _a in faites):
			continue      # « avant et arrière » quand l'arrière copie l'avant : une seule face à modifier
		try:
			mep, avant, face = colorer_texte(mep, faces_apercu, source["code"], genre, couleur)
		except Impossible as e:
			if "par son code" in str(e) or "Je sais changer" in str(e):
				raise
			raison = e
			continue
		faites.append((face, avant))
	if not faites:
		raise raison or Impossible("Aucune face à modifier.")
	return mep, faites


def ajouter_a_la_palette(palette_actuelle, couleurs) -> tuple[str, list[str], list[str]]:
	"""-> (la palette à enregistrer, la palette d'avant, les couleurs réellement ajoutées). Même écriture que la
	pipette de l'écran : des codes #rrggbb séparés par « , », sans doublon, les nouveaux à la fin."""
	def codes(texte):
		trouves = []
		for morceau in re.split(r"[\s,;]+", str(texte or "")):
			c = morceau.strip().lower()
			if c and not c.startswith("#"):
				c = "#" + c
			if re.fullmatch(r"#[0-9a-f]{3}", c):
				c = "#" + "".join(x * 2 for x in c[1:])
			if _HEX.match(c) and c not in trouves:
				trouves.append(c)
		return trouves

	avant, demandees = codes(palette_actuelle), codes(couleurs)
	if not demandees:
		raise Impossible("Il faut au moins une couleur par son code, par exemple #245c89.")
	nouvelles = [c for c in demandees if c not in avant]
	if not nouvelles:
		raise Impossible("Ces couleurs sont déjà dans la palette du design.")
	if len(avant) + len(nouvelles) > 12:
		raise Impossible("La palette aurait plus de 12 couleurs : retirez-en d’abord (cliquer une pastille la retire).")
	return ", ".join(avant + nouvelles), avant, nouvelles


def logo_de_la_face(faces_apercu: list[dict], code: str | None, logo_principal: str | None) -> str | None:
	"""Le logo qu'une face MONTRE : celui de sa zone Logo s'il lui est propre, sinon le logo principal du design.
	Sans face (ou face sans zone Logo), le logo principal."""
	face = next((f for f in faces_apercu if f["code"] == code), None) if code else None
	zone = next((z for z in (face or {}).get("zones") or [] if z.get("zone") == "logo"), None)
	return (zone or {}).get("logo") or logo_principal


def poser_logo(mise_en_page: dict | None, faces_apercu: list[dict], code: str, url: str) -> tuple[dict, dict]:
	"""Le logo `url` sur la zone Logo de la face. -> (la mise en page à enregistrer, la face réellement modifiée).
	Même geste que « Choisir un autre logo » : le recadrage mémorisé de l'ancien logo est abandonné."""
	face = face_a_modifier(faces_apercu, code)
	zones = zones_de_la_face(mise_en_page, face)
	cibles = [z for z in zones if z.get("zone") == "logo"]
	if not cibles:
		raise Impossible("La face « %s » n’a pas de zone Logo : ajoutez-la d’abord (menu Ajouter)." % face["libelle"])
	for z in cibles:
		z["logo"] = url
		z.pop("centre_visuel", None)
	mep = copy.deepcopy(mise_en_page) if isinstance(mise_en_page, dict) else {}
	mep[face["code"]] = zones
	return mep, face
