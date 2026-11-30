"""Les textes imprimés d'un emballage : ce qui est écrit, et la taille qui les rend lisibles.

Demande du 30/11/2026 (capture) : « qu'est-ce qui est écrit dans caractéristiques ? » — l'assistant ne pouvait pas les
lire ; puis « tu peux ajuster les tailles de chaque ligne pour qu'elles soient bien visibles dans le packaging » — il
a proposé un agrandissement qu'il ne savait pas faire.

Les caractéristiques s'impriment ligne par ligne, chacune avec sa taille (`mise_en_forme`), dans une zone de chaque
face. Trop grandes, le moteur réduit TOUT le bloc pour qu'il tienne ; trop petites, elles laissent la zone à moitié
vide et se lisent mal sur un grand carton. « Bien visibles » se calcule donc : la plus grande échelle, appliquée à
toutes les tailles à la fois (la hiérarchie titre / ligne / mention est gardée), pour laquelle le texte tient dans sa
zone sur chaque face, sans réduction et sans déborder du cadre. La mesure est celle de la composition du PDF
(même HTML, même moteur, mêmes polices), sur une page jetable.
"""

from __future__ import annotations

import frappe
from frappe.utils import flt

from aquaworld_ia.emballage import mise_en_forme as MF

GENRE = "caracteristiques"
#: Bornes de l'échelle cherchée, et pas de la recherche : au-delà de ×4 ou en deçà de ×0,4 ce n'est plus un réglage.
ECHELLE_MIN, ECHELLE_MAX, PRECISION = 0.4, 4.0, 0.01
#: Une ligne se règle au demi-point, comme dans l'éditeur de l'écran.
PAS_PT = 0.5
TAILLE_BLOC_DEFAUT = 8.5
#: Marge gardée sous le texte et à droite (pt) : un bloc au ras du cadre paraît coupé.
MARGE_PT = 2.0


# ------------------------------------------------------------------ pur : les lignes et leurs tailles
def arrondir(taille: float) -> float:
	return max(MF.TAILLE_MIN, min(MF.TAILLE_MAX, round(float(taille) / PAS_PT) * PAS_PT))


def a_l_echelle(lignes: list[str], bloc: float, k: float, minimum: float | None = None) -> tuple[list[str], float]:
	"""Toutes les tailles multipliées par `k` : celle du bloc, et celle de chaque ligne qui a la sienne. Une ligne
	sans taille propre suit le bloc et n'est pas réécrite. `minimum` : aucune ligne en dessous de cette taille
	(« les mentions en bas sont illisibles ») — le plancher s'applique après l'échelle. Pur."""
	plancher = float(minimum) if minimum else 0.0
	sortie = []
	for ligne in lignes:
		style, texte = MF.analyser(ligne)
		if style and style.get("taille"):
			ligne = MF.ecrire(dict(style, taille=arrondir(max(plancher, style["taille"] * k))), texte)
		sortie.append(ligne)
	return sortie, arrondir(max(plancher, bloc * k))


def tailles(lignes: list[str], bloc: float) -> list[float]:
	"""La taille imprimée demandée pour chaque ligne non vide (la sienne, sinon celle du bloc). Pur."""
	out = []
	for ligne in lignes:
		style, texte = MF.analyser(ligne)
		if texte.strip():
			out.append(float(style["taille"]) if style and style.get("taille") else float(bloc))
	return out


def decrire_ligne(ligne: str, bloc: float) -> str:
	"""« SPECIFICATIONS — 16 pt, gras » : une ligne telle qu'un employé la lirait. Pur."""
	style, texte = MF.analyser(ligne)
	style = style or (dict(MF.STYLE_INTERTITRE) if MF.est_intertitre(texte) else {})
	mots = ["%g pt" % (style.get("taille") or bloc)]
	mots += [m for cle, m in (("gras", "gras"), ("italique", "italique")) if style.get(cle)]
	if style.get("police"):
		mots.append(style["police"])
	return "%s — %s" % (" ".join(texte.split())[:90], ", ".join(mots))


# ------------------------------------------------------------------ mesure : la composition, sur une page jetable
class Mesure:
	"""Ce qu'il faut pour mesurer les caractéristiques d'un design comme le PDF les posera. Les polices et l'aperçu
	sont lus une fois ; chaque essai d'échelle ne refait que la mise en page du texte."""

	def __init__(self, doc, minimum: float | None = None):
		self.minimum = minimum
		from aquaworld_ia.emballage import composition as C
		from aquaworld_ia.emballage import contenus, studio
		from aquaworld_ia.manuels import rendu

		self.C, self.doc = C, doc
		self.imprimes = contenus.imprimes(doc)
		self.langue = next(iter(self.imprimes), None)
		self.lignes = list((self.imprimes.get(self.langue) or {}).get(GENRE) or [])
		self.langues = C._langues(doc)
		self.familles = rendu.familles_disponibles()
		self.fam_titres = C.famille_titres(rendu.FAMILLE_TITRES in {f for f, _u in rendu.polices_personnalisees()})
		self.archive, self.css = rendu.polices_archive(), rendu.css_base()
		apercu = studio.apercu_du_doc(doc) or {}
		# Une face copiée a les mêmes zones que sa source : la mesurer une fois suffit.
		self.zones = [(f, z) for f in apercu.get("faces") or [] if not f.get("copie_de")
		              for z in f.get("zones") or [] if z.get("zone") == GENRE]
		self.copies = {f["copie_de"]: f["libelle"] for f in apercu.get("faces") or [] if f.get("copie_de")}

	def bloc(self, zone: dict | None = None) -> float:
		"""La taille du bloc : celle de la zone si elle en impose une, sinon celle du design."""
		typo = (zone or {}).get("typo") if isinstance((zone or {}).get("typo"), dict) else {}
		return flt(typo.get("taille")) or flt(self.doc.get("taille_caracteristiques")) or TAILLE_BLOC_DEFAUT

	def zones_a_taille_propre(self) -> list[str]:
		return [f["libelle"] for f, z in self.zones if isinstance(z.get("typo"), dict) and z["typo"].get("taille")]

	def _html(self, zone: dict, k: float) -> str:
		doc = frappe._dict(self.doc.as_dict() if hasattr(self.doc, "as_dict") else dict(self.doc))
		doc.taille_caracteristiques = a_l_echelle([], self.bloc(), k, self.minimum)[1]
		textes = {code: dict(t, **({GENRE: a_l_echelle(list(t.get(GENRE) or []), self.bloc(), k, self.minimum)[0]})) for code, t in self.imprimes.items()}
		if isinstance(zone.get("typo"), dict) and zone["typo"].get("taille"):
			zone = dict(zone, typo=dict(zone["typo"], taille=a_l_echelle([], flt(zone["typo"]["taille"]), k, self.minimum)[1]))
		return self.C.html_zone(doc, zone, textes, self.langues, self.familles, fam_titres=self.fam_titres)

	def essayer(self, k: float) -> list[dict]:
		"""Pour chaque face qui porte les caractéristiques : le texte tient-il à cette échelle ? -> [{face, tient,
		echelle_imposee, occupe}] — `echelle_imposee` < 1 : le moteur réduirait le bloc ; `occupe` : part de la
		hauteur utile réellement remplie."""
		import pymupdf

		C, out = self.C, []
		for face, zone in self.zones:
			rect = C._rect_pt(zone["x"], zone["y"], zone["w"], zone["h"])
			cadre = pymupdf.Rect(*rect)
			page = pymupdf.open().new_page(width=cadre.x1 + 20, height=cadre.y1 + 20)
			interieur = pymupdf.Rect(*C.dessiner_cartouche(page, rect, C.style_zone(zone)))
			contenu = self._html(zone, k)
			if not contenu:
				continue
			_reste, echelle = page.insert_htmlbox(interieur, contenu, css=self.css, scale_low=0.4, archive=self.archive)
			mots = page.get_text("words")
			decalage = C.decalage_zone(zone)
			dx, dy = C.MM(decalage.get("x", 0)), C.MM(decalage.get("y", 0))
			# Le contenu est décalé puis coupé au cadre : rien ne doit en sortir, à droite comme en bas.
			droite = max((m[2] for m in mots), default=interieur.x0) + dx
			bas = max((m[3] for m in mots), default=interieur.y0) + dy
			gauche = min((m[0] for m in mots), default=interieur.x0) + dx
			haut = min((m[1] for m in mots), default=interieur.y0) + dy
			dedans = (droite <= cadre.x1 - MARGE_PT and bas <= cadre.y1 - MARGE_PT
			          and gauche >= cadre.x0 - 0.5 and haut >= cadre.y0 - 0.5)
			out.append({"face": face["libelle"] + (" (et %s, qui la copie)" % self.copies[face["code"]] if face["code"] in self.copies else ""),
			            "tient": bool(mots) and echelle >= 0.999 and dedans,
			            # La hauteur seule : elle croît avec l'échelle, ce qui permet de chercher par moitiés.
			            "tient_en_hauteur": bool(mots) and echelle >= 0.999 and bas <= cadre.y1 - MARGE_PT,
			            "echelle_imposee": round(float(echelle), 2), "occupe": round(max(0.0, bas - cadre.y0) / max(1.0, cadre.height), 2),
			            "zone_mm": "%d × %d" % (round(zone["w"]), round(zone["h"]))})
		return out

	def tient(self, k: float, cle: str = "tient") -> bool:
		mesures = self.essayer(k)
		return bool(mesures) and all(m[cle] for m in mesures)

	def meilleure_echelle(self) -> float | None:
		"""La plus grande échelle pour laquelle tout tient ; None si rien ne tient, même réduit.

		En deux temps. La hauteur croît avec l'échelle : on cherche par moitiés la plus grande échelle qui tient en
		hauteur. La largeur, elle, ne croît pas régulièrement — une ligne qui passe à la ligne se raccourcit d'un coup,
		et le contenu décalé vers la droite est coupé au cadre : on redescend donc pas à pas depuis cette échelle
		jusqu'à la première où rien ne déborde non plus à droite."""
		if not self.zones or not self.lignes:
			return None
		bas, haut = ECHELLE_MIN, ECHELLE_MAX
		if not self.tient(bas, "tient_en_hauteur"):
			return None
		if not self.tient(haut, "tient_en_hauteur"):
			while haut - bas > PRECISION:
				milieu = (bas + haut) / 2
				if self.tient(milieu, "tient_en_hauteur"):
					bas = milieu
				else:
					haut = milieu
		else:
			bas = haut
		k = round(bas, 2)
		while k >= ECHELLE_MIN:
			if self.tient(k):
				return k
			k = round(k - PRECISION, 2)
		return None


	def echelle_en_hauteur(self) -> float | None:
		"""La plus grande échelle si seule la hauteur comptait : ce que le texte pourrait gagner sans le frein de la largeur."""
		if not self.zones or not self.lignes or not self.tient(ECHELLE_MIN, "tient_en_hauteur"):
			return None
		bas, haut = ECHELLE_MIN, ECHELLE_MAX
		if self.tient(haut, "tient_en_hauteur"):
			return haut
		while haut - bas > PRECISION:
			milieu = (bas + haut) / 2
			if self.tient(milieu, "tient_en_hauteur"):
				bas = milieu
			else:
				haut = milieu
		return round(bas, 2)

	def decalage_a_droite_mm(self) -> float:
		return max((flt(self.C.decalage_zone(z).get("x")) for _f, z in self.zones), default=0.0)

	def meilleur_reglage(self, minimum: float | None = None) -> dict | None:
		"""Ce qui rend chaque ligne la plus visible possible sans rien couper : d'abord la plus grande échelle commune,
		puis — s'il reste de la hauteur — la plus grande taille plancher pour les petites lignes (au plus la taille du
		bloc : une mention ne dépasse pas une ligne ordinaire). `minimum` : le plancher que l'employé exige AU MOINS ;
		un plancher plus haut est retenu s'il tient. -> {echelle, minimum, lignes, bloc} ou None si rien ne tient."""
		exige = float(minimum) if minimum else 0.0
		self.minimum = None
		k = self.meilleure_echelle()
		plancher = None
		if k is not None:
			bloc_k = arrondir(self.bloc() * k)
			petite = min(tailles(a_l_echelle(self.lignes, self.bloc(), k)[0], bloc_k))
			essai = bloc_k
			while essai > petite and essai >= exige:
				self.minimum = essai
				if self.tient(k):
					plancher = essai
					break
				essai -= PAS_PT
			if exige and plancher is None and petite >= exige:
				plancher = 0.0      # toutes les lignes sont déjà au-dessus du minimum demandé
		if exige and plancher is None:
			# Le minimum demandé dépasse ce que l'échelle commune permet : le bloc entier est recalculé avec ce plancher.
			self.minimum = exige
			k = self.meilleure_echelle()
			plancher = exige if k is not None else None
		self.minimum = None
		if k is None or (exige and plancher is None):
			return None
		lignes, bloc = a_l_echelle(self.lignes, self.bloc(), k, plancher or None)
		return {"echelle": k, "minimum": plancher or None, "lignes": lignes, "bloc": bloc}


# ------------------------------------------------------------------ ce que l'assistant lit
def lire(doc) -> dict:
	"""Les textes imprimés (première langue) et, pour les caractéristiques, ce que donne la taille actuelle."""
	m = Mesure(doc)
	premiere = m.imprimes.get(m.langue) or {}
	out = {"design": doc.name, "langue_lue": m.langue, "autres_langues": [c for c in m.imprimes if c != m.langue],
	       "nom_du_produit": doc.get("nom_produit") or doc.get("article"), "accroche": premiere.get("accroche") or "aucune"}
	if m.lignes:
		bloc = m.bloc()
		demandees = tailles(m.lignes, bloc)
		out[GENRE] = {
			"lignes": [decrire_ligne(l, bloc) for l in m.lignes[:45]],
			"nombre_de_lignes": len(m.lignes), "taille_du_bloc_pt": bloc, "police_du_bloc": doc.get("police_caracteristiques") or "par défaut",
			"plus_petite_ligne_pt": min(demandees), "plus_grande_ligne_pt": max(demandees),
			"sur_le_plan": [{k: v for k, v in x.items() if k != "tient_en_hauteur"} for x in m.essayer(1.0)]
			               or "aucune face ne porte la zone Caractéristiques",
			"lecture": "tient = le texte s’imprime à la taille demandée ; echelle_imposee < 1 = tout le bloc est réduit pour "
			           "tenir ; occupe = part de la hauteur de la zone remplie. Pour rendre les lignes plus visibles : la "
			           "retouche taille_des_caracteristiques calcule les plus grandes tailles qui tiennent.",
		}
	else:
		out[GENRE] = "aucune"
	for cle in ("avertissements", "contact"):
		valeur = premiere.get(cle)
		out[cle] = ([MF.texte_seul(l)[:120] for l in valeur[:12]] if isinstance(valeur, list) else str(valeur or "").strip()[:300]) or "aucun"
	return out
