"""La mise en page d'un emballage, racontée à l'assistant : face par face, quel élément, quelle couleur, quelle police.

Retour du 30/11/2026 : à « le dessus n'a pas les mêmes couleurs… je parle du texte », l'assistant a répondu « je ne
peux pas voir les couleurs de chaque face ». Le bilan du design ne disait que ce qui était renseigné. Ce module lit
les faces telles que le studio les dessine (mêmes zones, mêmes copies) et en tire deux choses : le détail d'une face,
et surtout les DIFFÉRENCES entre faces pour un même élément — la question que pose un employé devant son plan.

Pur : il reçoit les faces de l'aperçu et les réglages, sans base ni fichier. `lecture.voir_mise_en_page` les lui donne.
"""

from __future__ import annotations

import colorsys
import re

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

#: Les éléments qui portent un texte, donc une couleur, une police et une taille.
TEXTES = ("nom", "accroche", "caracteristiques", "avertissements", "contact", "texte_libre")
ALIGNEMENTS = {"left": "à gauche", "center": "centré", "right": "à droite", "justify": "justifié"}
#: Couleur du texte quand rien n'est imposé : sombre sur fond clair, blanc sur fond foncé (règle de la composition).
SOMBRE, BLANC = "#111827", "#ffffff"

_TEINTES = ((15, "rouge"), (40, "orange"), (65, "jaune"), (160, "vert"), (195, "turquoise"), (255, "bleu"),
            (290, "violet"), (335, "rose"), (361, "rouge"))


def nom_couleur(hexa) -> str | None:
	"""« #113c5f » -> « bleu très foncé » : un employé ne lit pas un code HEX, et le modèle les confond."""
	if not isinstance(hexa, str) or not _HEX.match(hexa):
		return None
	r, v, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
	teinte, clarte, saturation = colorsys.rgb_to_hls(r, v, b)
	if clarte >= 0.97:
		return "blanc"
	if clarte <= 0.06:
		return "noir"
	if saturation < 0.12:
		return "gris très foncé" if clarte < 0.25 else "gris foncé" if clarte < 0.45 else "gris" if clarte < 0.7 else "gris clair"
	nom = next(n for limite, n in _TEINTES if teinte * 360 < limite)
	nuance = " très foncé" if clarte < 0.24 else " foncé" if clarte < 0.4 else "" if clarte < 0.65 else " clair" if clarte < 0.85 else " très clair"
	return nom + nuance


#: Les trois images d'un design réglées à l'étape 2 ou 3, et leur nom à l'écran.
IMAGES_DU_DESIGN = {"logo": "Logo", "photo_produit": "Photo du produit", "image_fond": "Image de fond"}


def est_svg(url) -> bool:
	return bool(re.search(r"\.svg(?:[?#]|$)", str(url or ""), re.I))


def boutons_modifier_image(champ: str, url) -> list[str]:
	"""Les boutons que la fenêtre « Modifier l’image » affiche VRAIMENT pour cette image — même règle que l'écran
	(`modifier_media`). 30/11/2026 : l'assistant a envoyé un employé vers « Améliorer la résolution » alors que sa
	photo était un dessin vectoriel : ce bouton n'existe que pour une image en pixels."""
	if champ not in IMAGES_DU_DESIGN or not url:
		return []
	pixels = not est_svg(url)
	boutons = ["Voir et prélever une couleur"]
	if pixels:
		boutons.append("Améliorer la résolution · gratuit")
	if champ == "logo":
		boutons.append("Recolorer le logo")
	if champ in ("logo", "photo_produit") and pixels:
		boutons.append("SVG couleur · gratuit")
	boutons.append("Préparer ou retoucher par IA…")
	if champ == "photo_produit":
		boutons.append("Composer une mosaïque")
	if champ == "image_fond":
		boutons.append("Nettoyer le fond blanc")
	return boutons + ["Garder en bibliothèque", "Retirer du design"]


def image_du_design(champ: str, url, autres: list[str] | None = None) -> dict | str:
	"""Ce qu'il faut savoir d'une image avant d'en parler : son fichier, sa nature, les boutons proposés."""
	if not url:
		return "aucune"
	fichier = str(url).rsplit("/", 1)[-1]
	out = {"fichier": fichier, "ou": "étape %s, sous « %s » : bouton Modifier, qui ouvre la fenêtre « Modifier l’image »"
	       % ("3 (Mise en page)" if champ == "image_fond" else "2 (Contenus)", IMAGES_DU_DESIGN[champ]),
	       "boutons_affiches_dans_modifier_l_image": boutons_modifier_image(champ, url),
	       "consigne": "Pour cette image, ne cite QUE ces boutons : les autres ne s’affichent pas."}
	if est_svg(url):
		out["nature"] = ("dessin vectoriel (SVG) : net à toute taille, il n’a pas de résolution à améliorer — d’où l’absence du "
		                 "bouton « Améliorer la résolution ». S’il paraît simplifié ou en aplats, c’est l’effet de la "
		                 "vectorisation : reprendre une version en pixels (fermer la fenêtre, bouton Remplacer sous l’image : la Médiathèque "
		                 "garde les versions précédentes) ou la retoucher par IA. La fenêtre affiche elle-même cette explication.")
	else:
		out["nature"] = "image en pixels (%s) : sa netteté dépend de sa taille" % (fichier.rsplit(".", 1)[-1].upper() if "." in fichier else "image")
	if autres:
		out["autres_versions_dans_la_mediatheque"] = autres[:5]
	return out


def couleurs_distinctes(couleurs: list, ecart: float = 28.0) -> list[str]:
	"""Les couleurs utiles pour choisir : sans le blanc ni le presque blanc (ce ne sont pas des couleurs de texte), et
	sans les nuances voisines d'une couleur déjà gardée — un logo en image donne dix bleus à un point d'écart."""
	gardees = []
	for c in couleurs:
		if not isinstance(c, str) or not _HEX.match(c):
			continue
		rvb = tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
		nom = nom_couleur(c) or ""
		if nom == "blanc" or nom.endswith("très clair"):
			continue
		if all(sum((a - b) ** 2 for a, b in zip(rvb, autre)) ** 0.5 > ecart for _c, autre in gardees):
			gardees.append((c.lower(), rvb))
	return [c for c, _rvb in gardees]


def couleur_lisible(hexa) -> str | None:
	nom = nom_couleur(hexa)
	return "%s (%s)" % (hexa.lower(), nom) if nom else None


def _luminance(hexa: str) -> float:
	r, v, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
	return 0.2126 * r + 0.7152 * v + 0.0722 * b


def texte_sur(fond_hex: str) -> str:
	return SOMBRE if _luminance(fond_hex) > 0.5 else BLANC


#: Les réglages de « Fond de cette face », tels que le studio les nomme sur ses boutons.
REGLAGES_FOND = {None: "Automatique", "fond": "Image de fond", "couleur": "Couleur", "blanc": "Blanc", "image": "Image propre à la face"}


def fond_de_face(reglage: dict | None, couleur_fond: str | None, image_fond: bool, visuel_ia: bool) -> tuple[str, str | None]:
	"""-> (le fond de la face en mots, la couleur de texte par défaut ou None si elle dépend d'une image).
	`reglage` : le fond choisi pour CETTE face, déjà normalisé par la composition ; None = règle du design.
	Chaque phrase commence par le réglage tel qu'il se lit dans « Fond de cette face »."""
	if reglage:
		if reglage["mode"] == "blanc":
			return "Blanc : rien n’est imprimé en fond, l’image de fond du design n’y figure pas", texte_sur(BLANC)
		if reglage["mode"] == "couleur":
			return "Couleur %s : l’image de fond du design n’y figure pas" % couleur_lisible(reglage["couleur"]), texte_sur(reglage["couleur"])
		if reglage["mode"] == "image":
			return "Image propre à la face (elle remplace l’image de fond du design)", None
		return ("Image de fond : l’image de fond du design" if image_fond
		        else "Image de fond, mais le design n’a pas d’image de fond"), None
	if visuel_ia:
		return "Automatique : le visuel créé par l’IA", None
	if image_fond:
		return "Automatique : l’image de fond du design", None
	if couleur_fond and _HEX.match(couleur_fond):
		return "Automatique : la couleur de fond du design %s" % couleur_lisible(couleur_fond), texte_sur(couleur_fond)
	return "Automatique : le fond par défaut (gris clair)", SOMBRE


def bilan_fond(faces: list[dict], image_fond: bool, continu: bool = False) -> dict:
	"""Où l'image de fond du design est imprimée, et pourquoi elle ne l'est pas ailleurs (30/11/2026 : « pourquoi
	dans Édition je ne vois pas l'image de fond ? … elle n'est pas appliquée » — les six faces étaient sur « Blanc »)."""
	montrent = [f["face"] for f in faces if "l’image de fond du design" in f["fond"] and "n’y figure pas" not in f["fond"]
	            and "remplace" not in f["fond"]]
	autres = {f["face"]: f["fond"].split(" :")[0].split(" (")[0] for f in faces if f["face"] not in montrent}
	out = {"image_de_fond_du_design": "présente" if image_fond else "aucune",
	       "fond_continu_sur_toutes_les_faces": bool(continu),
	       "reglage_fond_de_chaque_face": {f["face"]: f["fond"].split(" :")[0].split(" (")[0] for f in faces}}
	if not image_fond:
		return out
	out["image_de_fond_imprimee_sur"] = montrent or "aucune face"
	if autres:
		out["pourquoi_pas_ailleurs"] = ("Ces faces ont leur propre réglage dans « Fond de cette face », qui passe devant l’image de fond "
		                                "du design : %s. Pour y remettre l’image : cliquer la face, puis « Automatique » ou « Image de "
		                                "fond ». Le fond se règle face par face, même sur une face copiée."
		                                % ", ".join("%s = %s" % kv for kv in autres.items()))
		# 30/11/2026 : « c'est déjà le cas mais ça ne s'affiche pas » — la colonne de gauche disait « fond automatique »
		# (la couleur du design) alors que chaque face était sur « Blanc » ; l'assistant a supposé un défaut d'enregistrement.
		out["si_la_personne_dit_que_c_est_deja_regle"] = (
			"Ces réglages sont ceux enregistrés. « Sans couleur choisie : fond automatique », dans la colonne de gauche, "
			"parle de la couleur de fond du design, pas des faces : le réglage d’une face se lit en cliquant la face, dans "
			"le volet « Fond de cette face » (fermé par défaut) du panneau de droite. Ne suppose pas un défaut d’enregistrement.")
	out["dans_la_vue_edition"] = ("La vue Édition ne dessine PAS l’image de fond du design (seule une image propre à une face y "
	                              "apparaît) et colore toutes les faces en bleu clair, quel que soit leur fond : elle se voit "
	                              "dans Aperçu imprimé, qui montre le DERNIER PDF créé — à actualiser à l’étape 4 après tout changement.")
	return out


def _extrait(texte, taille: int = 70) -> str | None:
	texte = re.sub(r"\s+", " ", str(texte or "")).strip()
	return (texte[:taille - 1] + "…") if len(texte) > taille else (texte or None)


def texte_de_zone(zone: dict, nom_produit: str | None, textes: dict | None) -> str | None:
	"""Le début du texte qu'un élément imprime, pour que l'employé le reconnaisse."""
	genre = zone.get("zone")
	if genre == "nom":
		return _extrait(nom_produit)
	if genre == "texte_libre":
		return _extrait(zone.get("texte"))
	valeur = (textes or {}).get(genre)
	if isinstance(valeur, (list, tuple)):
		valeur = " · ".join(str(v) for v in valeur[:3])
	return _extrait(valeur)


PAR_DEFAUT = " (par défaut)"


def element(zone: dict, face: dict, texte_par_defaut: str | None, nom_produit: str | None = None,
            textes: dict | None = None, rang: int = 0, defauts: dict | None = None, logo_principal: str | None = None) -> dict:
	"""Un élément d'une face, en mots : ce qu'il est, où il est, et — pour un texte — comment il s'écrit.
	`defauts` : {genre d'élément: (police, taille)} — ce qui s'applique quand rien n'est choisi sur l'élément."""
	out = {"n": rang + 1, "element": zone.get("libelle") or zone.get("zone")}
	if zone.get("auto"):
		out["place"] = "posé automatiquement"
	out["position_mm"] = "à %d mm du bord gauche et %d mm du haut de la face" % (round(zone["x"] - face["x"]), round(zone["y"] - face["y"]))
	out["taille_mm"] = "%d × %d" % (round(zone["w"]), round(zone["h"]))
	if zone.get("zone") == "logo":
		propre = str(zone["logo"]).rsplit("/", 1)[-1] if zone.get("logo") else None
		principal = str(logo_principal).rsplit("/", 1)[-1] if logo_principal else None
		out["logo"] = ("%s (logo propre à cette face)" % propre) if propre and propre != principal else (
			"%s (le logo principal du design)" % principal if principal else "aucun logo choisi")
	if zone.get("zone") not in TEXTES:
		return out
	style = zone.get("style") if isinstance(zone.get("style"), dict) else {}
	typo = zone.get("typo") if isinstance(zone.get("typo"), dict) else {}
	imposee = style.get("texte") if isinstance(style.get("texte"), str) and _HEX.match(style["texte"]) else None
	out["texte"] = texte_de_zone(zone, nom_produit, textes)
	out["couleur_du_texte"] = ("%s, imposée sur cet élément" % couleur_lisible(imposee)) if imposee else (
		"%s, par défaut selon le fond de la face" % couleur_lisible(texte_par_defaut) if texte_par_defaut
		else "par défaut : sombre sur fond clair, blanc sur fond foncé (dépend de l’image de fond)")
	cartouche = style.get("fond") if isinstance(style.get("fond"), str) and _HEX.match(style["fond"]) else None
	out["cartouche"] = couleur_lisible(cartouche) if cartouche else "aucun"
	police, taille = (defauts or {}).get(zone.get("zone")) or (None, None)
	out["police"] = typo.get("police") or (police or "celle du design") + PAR_DEFAUT
	out["taille_pt"] = typo.get("taille") or (("%g" % taille) if isinstance(taille, (int, float)) else str(taille or "automatique")) + PAR_DEFAUT
	if isinstance(typo.get("gras"), bool):
		out["gras"] = typo["gras"]
	if typo.get("italique"):
		out["italique"] = True
	if typo.get("align") in ALIGNEMENTS:
		out["alignement"] = ALIGNEMENTS[typo["align"]]
	return {k: v for k, v in out.items() if v is not None}


def _valeurs(e: dict) -> dict:
	"""Les réglages d'un élément de texte que l'on compare d'une face à l'autre."""
	if "logo" in e:
		return {"logo": e["logo"].split(" (")[0]}
	return {"couleur du texte": e.get("couleur_du_texte", "").split(",")[0], "cartouche": e.get("cartouche"),
	        "police": e.get("police"), "taille (pt)": e.get("taille_pt")}


def _comparable(valeur) -> str:
	"""« Poppins » choisi et « Poppins (par défaut) » s'impriment pareil : ce n'est pas une différence."""
	texte = str(valeur).replace(PAR_DEFAUT, "")
	try:
		return "%g" % float(texte.replace(",", "."))
	except ValueError:
		return texte


def differences(faces: list[dict]) -> list[dict]:
	"""Pour chaque élément de texte présent sur plusieurs faces, les réglages qui ne sont pas les mêmes partout.
	Les faces copiées sont laissées de côté : elles suivent leur face d'origine, par construction."""
	par_element: dict = {}
	for f in faces:
		if f.get("copie_de"):
			continue
		for e in f["elements"]:
			if "couleur_du_texte" in e or "logo" in e:
				par_element.setdefault(e["element"], {}).setdefault(f["face"], []).append(_valeurs(e))
	out = []
	for libelle, par_face in par_element.items():
		if len(par_face) < 2:
			continue
		for reglage in next(iter(par_face.values()))[0]:
			vues = {face: " / ".join(dict.fromkeys(str(v[reglage]) for v in valeurs)) for face, valeurs in par_face.items()}
			if len({" / ".join(dict.fromkeys(_comparable(v[reglage]) for v in valeurs)) for valeurs in par_face.values()}) > 1:
				out.append({"element": libelle, "reglage": reglage, "par_face": vues})
	return out


def _resume(e: dict) -> str:
	if "logo" in e:
		return "%s — %s" % (e["element"], e["logo"])
	if "couleur_du_texte" not in e:
		return e["element"]
	morceaux = ["texte " + e["couleur_du_texte"].split(",")[0] + (" imposé" if "imposée" in e["couleur_du_texte"] else " par défaut")]
	if e.get("cartouche") and e["cartouche"] != "aucun":
		morceaux.append("cartouche " + e["cartouche"])
	morceaux.append("police %s, taille %s" % (e["police"], str(e["taille_pt"]).replace(PAR_DEFAUT, " pt" + PAR_DEFAUT)
	                                           if PAR_DEFAUT in str(e["taille_pt"]) else "%s pt" % e["taille_pt"]))
	return "%s — %s" % (e["element"], ", ".join(morceaux))


def decrire(faces_apercu: list[dict], *, fonds: dict | None = None, couleur_fond: str | None = None,
            image_fond: bool = False, visuels_ia: set | None = None, nom_produit: str | None = None,
            textes: dict | None = None, defauts: dict | None = None, logo_principal: str | None = None) -> list[dict]:
	"""Les faces imprimables, décrites. `fonds` : {code: réglage normalisé du fond de la face}. `visuels_ia` : les
	codes des faces qui portent un visuel créé par l'IA."""
	libelles = {f["code"]: f["libelle"] for f in faces_apercu}
	out = []
	for f in faces_apercu:
		fond, defaut = fond_de_face((fonds or {}).get(f["code"]), couleur_fond, image_fond, f["code"] in (visuels_ia or ()))
		elements = [element(z, f, defaut, nom_produit, textes, i, defauts, logo_principal) for i, z in enumerate(f.get("zones") or [])]
		face = {"face": f["libelle"], "code": f["code"], "taille_mm": "%d × %d" % (round(f["w"]), round(f["h"])),
		        "fond": fond, "elements": elements}
		if f.get("copie_de"):
			face["copie_de"] = libelles.get(f["copie_de"], f["copie_de"])
			face["mise_en_page"] = ("copie de « %s » : ses éléments la suivent, on les règle en modifiant « %s » ; son fond, lui, "
			                        "se règle sur elle-même" % (face["copie_de"], face["copie_de"]))
		elif f.get("personnalisee"):
			face["mise_en_page"] = "placée à la main"
		else:
			face["mise_en_page"] = "automatique (rien n’a encore été déplacé sur cette face)"
		if f.get("copie_bloquee"):
			face["attention"] = "devrait copier « %s » (case cochée) mais garde sa propre mise en page" % libelles.get(f["copie_bloquee"], f["copie_bloquee"])
		out.append(face)
	return out


def trouver_face(faces: list[dict], demande) -> dict | None:
	"""Une face par son code (« dessus ») ou son nom (« Dessus », « face avant »), sans tenir compte des accents."""
	from aquaworld_ia.assistant.guide import sans_accent

	cle = sans_accent(str(demande or "")).lower().replace("_", " ").strip()
	if not cle:
		return None
	for f in faces:
		if cle in (sans_accent(f["code"]).lower().replace("_", " "), sans_accent(f["face"]).lower()):
			return f
	proches = [f for f in faces if cle in sans_accent(f["face"]).lower() or sans_accent(f["face"]).lower() in cle]
	return proches[0] if len(proches) == 1 else None


def vue_d_ensemble(faces: list[dict]) -> dict:
	"""Toutes les faces en une ligne par élément, puis ce qui diffère d'une face à l'autre."""
	ecarts = differences(faces)
	return {
		"faces": [{"face": f["face"], "mise_en_page": f["mise_en_page"], "fond": f["fond"],
		           **({"attention": f["attention"]} if f.get("attention") else {}),
		           "elements": [_resume(e) for e in f["elements"]] or "aucun élément"} for f in faces],
		"differences_entre_faces": ecarts or "aucune : les textes communs à plusieurs faces ont les mêmes couleur, cartouche, police et taille",
		"pour_le_detail": "rappeler l’outil avec le nom d’une face (position et taille de chaque élément, début du texte)",
	}
