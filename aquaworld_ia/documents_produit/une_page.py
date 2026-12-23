"""Modèle « Fiche 1 page » de la fiche technique (demande du 23/12/2026 : « un autre modèle qui peut avoir des fiches
techniques comme ça », d'après une fiche S-S25 composée avec ChatGPT — « exactement le même rendu, juste ajoute le
sigle en bas »).

Une seule page A4, à l'habillage fixe : bandeau d'en-tête, « FICHE TECHNIQUE / référence », grand titre, sous-titre,
phrase de présentation, points clés séparés par un filet, photo du produit à droite, caractéristiques en deux tableaux
côte à côte sur un fond teinté, rubriques sur deux colonnes, puis en pied le QR du produit, l'état du document et la
source des données, au-dessus du bandeau de pied. Derrière toute la page, le sigle de l'entreprise en filigrane léger
(retour du même jour : « le sigle Aqua World en léger derrière toute la fiche technique »).

Toutes les cotes ci-dessous sont celles du PDF d'origine, en points PDF (« bp » pour TeX), mesurées au dixième. Le
texte est en Inter, les titres en Manrope (polices libres livrées dans public/fonts) : les largeurs calculées ici
retombent sur celles du PDF d'origine.

Ce module ne fait qu'ÉCRIRE la source XeLaTeX ; `latex.composer` prépare les images et compile. Pur, sans site."""
from __future__ import annotations

import datetime
import functools
import re

from aquaworld_ia.documents_produit import mise_en_page as M
from aquaworld_ia.documents_produit import plan as PL
from aquaworld_ia.documents_produit import unites

CLE = "une_page"
LIBELLE = "Fiche 1 page"

# --- Page (A4) et grille ----------------------------------------------------------------------------------------
PAGE_L, PAGE_H = 595.28, 841.89
MARGE = 39.0
LARGEUR = PAGE_L - 2 * MARGE              # 517,28 : largeur utile, celle des bandeaux
COLONNE = 243.64                          # une des deux colonnes (tableaux, rubriques)
BANDEAU_Y = 20.0                          # haut du bandeau d'en-tête
BANDEAU_ECART = 8.16                      # du bas du bandeau d'en-tête au haut du contenu
BANDEAU_MM = 174.0                        # largeur d'un bandeau dans la fiche détaillée (entetes.rendre), ici ramenée à LARGEUR
PIED_MARGE = 20.16                        # du bas du bandeau de pied au bas de la page
PIED_HAUTEUR = 62.0                       # du filet du pied au haut du bandeau de pied
PIED_GARDE = 9.0                          # du bas du contenu au filet du pied
HAUT_SANS_BANDEAU = 39.0
# --- Bloc de tête -----------------------------------------------------------------------------------------------
PHOTO = 193.0                             # carré de la photo
PHOTO_RETRAIT = 2.28                      # de la photo à la marge droite
TEXTE_TETE = 300.0                        # colonne du titre, à gauche de la photo
INTRO = 262.0                             # largeur de la phrase de présentation
TAILLES_TITRE = (32.0, 28.0, 24.0, 21.0, 18.0)
# --- Rubriques --------------------------------------------------------------------------------------------------
# De la dernière ligne d'une rubrique au titre de la suivante : 29,1 + 1,9 par ligne de la rubrique, ce qui redonne
# les 98, 114 et 153 points d'une rubrique à l'autre du PDF d'origine (4, 5 et 7 lignes).
ECART_RUBRIQUES = (29.1, 1.9)
ETIREMENT_RUBRIQUES = 7.0                 # ce que la colonne la plus courte ajoute au plus à chacun de ses écarts
# --- Pied -------------------------------------------------------------------------------------------------------
QR = 50.0

COULEURS = {
	"dpaccent": "007783",      # sur-titre, sous-titre, titres de rubrique, légende du QR
	"dpmarine": "102F52",      # grand titre, points clés, titres des tableaux, filet du pied
	"dptexte": "243F52",
	"dpgris": "486375",        # noms des caractéristiques, pied
	"dpteinte": "ECF6F7",      # fond des tableaux
	"dpfilet": "BBD4DC",
	"dpfiletfort": "6CAAAF",
}

# Les quelques mots fixes du modèle. Une langue absente d'ici les lit en anglais.
TEXTES = {
	"fr": {"type": "Fiche technique", "brouillon": "Brouillon", "version": "Version",
		"donnees": "Données produit issues du catalogue Aqua World, réf.", "donnees_court": "Catalogue Aqua World, réf."},
	"en": {"type": "Technical data sheet", "brouillon": "Draft", "version": "Version",
		"donnees": "Product data from the Aqua World catalogue, ref.", "donnees_court": "Aqua World catalogue, ref."},
	"es": {"type": "Ficha técnica", "brouillon": "Borrador", "version": "Versión",
		"donnees": "Datos del producto procedentes del catálogo Aqua World, ref.", "donnees_court": "Catálogo Aqua World, ref."},
	"it": {"type": "Scheda tecnica", "brouillon": "Bozza", "version": "Versione",
		"donnees": "Dati del prodotto tratti dal catalogo Aqua World, rif.", "donnees_court": "Catalogo Aqua World, rif."},
	"de": {"type": "Technisches Datenblatt", "brouillon": "Entwurf", "version": "Version",
		"donnees": "Produktdaten aus dem Aqua World Katalog, Art.-Nr.", "donnees_court": "Aqua World Katalog, Art.-Nr."},
	"pt": {"type": "Ficha técnica", "brouillon": "Rascunho", "version": "Versão",
		"donnees": "Dados do produto provenientes do catálogo Aqua World, ref.", "donnees_court": "Catálogo Aqua World, ref."},
}


# Ce que l'IA doit savoir pour rédiger une fiche qui tient sur la page (ajouté à la consigne de rédaction).
CONSIGNE = """Cette fiche technique sort sur UNE SEULE page A4, au modèle « Fiche 1 page » : écris court.
Rends aussi sous_titre : la nature du produit en quelques mots (60 caractères au plus), sans la référence ni la marque ; et points_cles : 3 faits courts tirés des sources (30 caractères chacun au plus), ceux qu'un acheteur regarde d'abord — conditionnement, performance, norme…
resume : une ou deux phrases, 230 caractères au plus.
sections : 4 à 6 rubriques de 2 à 4 phrases (350 caractères au plus chacune), en texte suivi, sans liste, sans sous-titre « ## », sans tableau ; si un plan est imposé, garde ses rubriques et raccourcis leurs textes.
caracteristiques : les 8 à 10 lignes les plus utiles, rangées dans DEUX catégories de taille voisine (elles sont imprimées en deux tableaux côte à côte) ; noms et valeurs courts.
"""


def titre_affiche(titre, reference):
	"""Le grand titre de la fiche 1 page : celui du document, sans la référence qui l'ouvre (« S-S25 — Sel… ») —
	elle est déjà écrite au-dessus, dans « FICHE TECHNIQUE / S-S25 ». Pur."""
	titre = " ".join(str(titre or "").split())
	if reference and titre.casefold().startswith(str(reference).casefold()):
		reste = re.sub(r"^[\s–—\-:|/·]+", "", titre[len(str(reference)):])
		if reste and reste != titre[len(str(reference)):]:
			return reste
	return titre


def demande(disposition):
	"""Vrai si la mise en page (normalisée ou non) choisit ce modèle."""
	return (disposition or {}).get("modele") == CLE


def compose(disposition, langue="fr", rtl=False):
	"""Vrai si le document sort réellement avec ce modèle : il est choisi ET la langue s'écrit en caractères latins,
	grecs ou cyrilliques. Les autres écritures (arabe, chinois…) gardent la fiche détaillée, dont les polices et le
	sens de lecture sont prévus pour elles."""
	from aquaworld_ia.documents_produit import latex as L

	return bool(demande(disposition) and not rtl and (langue or "fr").split("-")[0] not in L.POLICES)


def alerte(disposition, langue="fr", rtl=False, pages=1):
	"""Ce qu'il faut dire à qui a choisi ce modèle, '' s'il n'y a rien à dire : la fiche déborde de sa page, ou la
	langue garde la fiche détaillée. Pur."""
	if not demande(disposition):
		return ""
	if not compose(disposition, langue, rtl):
		return "Le modèle « Fiche 1 page » ne s’applique pas à cette langue : elle garde la fiche détaillée."
	if pages > 1:
		return (f"La fiche 1 page fait {pages} pages : raccourcissez la présentation ou les rubriques, ou retirez des "
			"caractéristiques, jusqu’à ce qu’elle tienne sur une seule.")
	return ""


# --- Mesure des textes (pour les seuls choix de mise en page : taille du titre, répartition des colonnes) -------
@functools.lru_cache(maxsize=8)
def _avances(fichier):
	"""Largeur de chaque caractère d'une police livrée, en fraction du corps ; None si elle n'est pas lisible."""
	try:
		from fontTools.ttLib import TTFont

		from aquaworld_ia.documents_produit import latex as L

		with TTFont(str(L.DOSSIER_POLICES / fichier), lazy=True) as police:
			unite, hmtx = police["head"].unitsPerEm, police["hmtx"]
			return {code: hmtx[glyphe][0] / unite for code, glyphe in police.getBestCmap().items()}
	except Exception:
		return None


def largeur(s, taille, fichier="Inter-Regular.ttf"):
	"""Largeur d'un texte en points. Sans la police : 0,56 corps par caractère, une estimation prudente."""
	avances = _avances(fichier)
	if not avances:
		return len(s) * taille * 0.56
	return sum(avances.get(ord(c), 0.56) for c in s) * taille


def couper(s, taille, largeur_max, fichier="Inter-Regular.ttf"):
	"""Les lignes d'un paragraphe : chaque ligne prend tous les mots qui tiennent dans `largeur_max`, comme dans le
	PDF d'origine. (TeX, laissé seul, resserre les espaces pour gagner un mot et coupe ailleurs.) Pur."""
	espace, sortie, courant, mots = largeur(" ", taille, fichier), [], 0.0, []
	for mot in str(s or "").split():
		w = largeur(mot, taille, fichier)
		if mots and courant + espace + w > largeur_max:
			sortie.append(" ".join(mots))
			mots, courant = [mot], w
		else:
			courant += (espace if mots else 0) + w
			mots.append(mot)
	return sortie + ([" ".join(mots)] if mots else [])


def lignes(s, taille, largeur_max, fichier="Inter-Regular.ttf"):
	"""Nombre de lignes d'un paragraphe dans `largeur_max`. Pur."""
	return len(couper(s, taille, largeur_max, fichier))


def taille_titre(titre, largeur_max=TEXTE_TETE):
	"""Le plus grand corps de TAILLES_TITRE auquel le titre tient en deux lignes au plus, sans mot coupé. Pur."""
	for taille in TAILLES_TITRE:
		if (lignes(titre, taille, largeur_max, "Manrope-Bold.ttf") <= 2
				and all(largeur(m, taille, "Manrope-Bold.ttf") <= largeur_max for m in str(titre or "").split())):
			return taille
	return TAILLES_TITRE[-1]


def paragraphes(texte):
	"""Le texte d'une rubrique en morceaux imprimables : ("titre", sous-titre) ou ("texte", un paragraphe). Pur."""
	sortie = []
	for nature, morceau in PL.decouper(texte):
		if nature == "titre":
			sortie.append(("titre", morceau))
		else:
			sortie += [("texte", " ".join(l.split())) for l in morceau.split("\n") if l.strip()]
	return sortie


def lignes_rubrique(section):
	"""Nombre de lignes du texte d'une rubrique dans sa colonne. Pur."""
	return sum(lignes(morceau, 10.1, COLONNE, "Inter-Bold.ttf" if nature == "titre" else "Inter-Regular.ttf")
		for nature, morceau in paragraphes(section.get("texte")))


def ecart_rubrique(section):
	"""Distance de la dernière ligne d'une rubrique au titre de la suivante. Pur."""
	return ECART_RUBRIQUES[0] + ECART_RUBRIQUES[1] * lignes_rubrique(section)


def hauteur_rubrique(section):
	"""Hauteur estimée d'une rubrique dans sa colonne, du titre à la dernière ligne. Pur."""
	h = (lignes(section.get("titre"), 13.2, COLONNE, "Manrope-Bold.ttf") - 1) * 17.0
	for i, (nature, morceau) in enumerate(paragraphes(section.get("texte"))):
		h += (19.0 if not i else 20.0) + (lignes(morceau, 10.1, COLONNE, "Inter-Bold.ttf" if nature == "titre" else "Inter-Regular.ttf") - 1) * 14.1
	return h


def repartir(hauteurs, ecarts=None):
	"""Nombre de rubriques de la colonne de GAUCHE : elles se lisent colonne après colonne, et la coupe est celle
	qui équilibre le mieux les deux colonnes (à égalité, la gauche est la plus longue). `ecarts` : la distance
	qui suit chaque rubrique (37,5 par défaut). Pur."""
	n = len(hauteurs)
	if n < 2:
		return n
	ecarts = ecarts or [37.5] * n

	def ecart(k):
		gauche = sum(hauteurs[:k]) + sum(ecarts[:k - 1])
		droite = sum(hauteurs[k:]) + sum(ecarts[k:n - 1])
		return abs(gauche - droite)

	return min(range(1, n), key=lambda k: (round(ecart(k), 1), -k))


def tableaux(caracteristiques, labels, langue="fr", reference=""):
	"""Les caractéristiques en tableaux [(titre, [(nom, valeur), …]), …], un par catégorie, dans l'ordre du contenu.
	Les lignes sans catégorie vont sous « Autres caractéristiques », ou sous « Caractéristiques techniques » s'il
	n'y a aucune catégorie. Une seule catégorie est coupée en deux moitiés, pour remplir les deux colonnes : la
	seconde n'a pas de titre. Une ligne propre à un autre article que `reference` (une variante, sur la fiche du
	produit) porte sa référence. Pur."""
	groupes = []
	for c in caracteristiques:
		nom = c["nom"] + (" — " + c["article"] if c.get("article") and c["article"] != reference else "")
		ligne = (nom, unites.afficher(c["valeur"], c["unite"], c["nom"], langue))
		cle = c.get("categorie") or ""
		if groupes and groupes[-1][0].casefold() == cle.casefold():
			groupes[-1][1].append(ligne)
		else:
			groupes.append((cle, [ligne]))
	seul = len(groupes) == 1
	groupes = [(cle or labels["caracteristiques" if seul else "autres"], lignes_) for cle, lignes_ in groupes]
	if seul and len(groupes[0][1]) > 1:
		titre, lignes_ = groupes[0]
		moitie = (len(lignes_) + 1) // 2
		return [(titre, lignes_[:moitie]), ("", lignes_[moitie:])]
	return groupes


def geometrie(bandeaux=None):
	"""Les cotes verticales de la page selon les bandeaux de l'en-tête ({"haut": {largeur, hauteur en mm, align},
	"bas": …}). Avec l'en-tête officiel : contenu de 79 à 724, filet du pied à 733, bandeau de pied à 795. Pur."""
	bandeaux = bandeaux or {}
	echelle = LARGEUR / BANDEAU_MM            # points imprimés ici par millimètre prévu dans la fiche détaillée

	def bandeau(cle):
		b = bandeaux.get(cle)
		if not b:
			return None
		l = min(LARGEUR, b["largeur"] * echelle)
		# La hauteur suit les proportions de l'image quand elles sont connues : celle annoncée est arrondie.
		return {"fichier": b["fichier"], "largeur": l, "hauteur": l * b["rapport"] if b.get("rapport") else b["hauteur"] * echelle,
			"align": b.get("align") or ""}

	haut, bas = bandeau("haut"), bandeau("bas")
	bas_y = PAGE_H - PIED_MARGE - (bas["hauteur"] if bas else 0)
	filet = bas_y - PIED_HAUTEUR
	return {"haut": haut, "bas": bas, "bas_y": bas_y, "filet": filet,
		"contenu_haut": BANDEAU_Y + haut["hauteur"] + BANDEAU_ECART if haut else HAUT_SANS_BANDEAU,
		"contenu_bas": filet - PIED_GARDE}


def domaine(url):
	"""« aquaworldservicing.com » pour « https://www.aquaworldservicing.com/produit/… » ; '' si illisible. Pur."""
	m = re.match(r"https?://(?:www\.)?([^/:?#]+)", str(url or "").strip(), re.I)
	return m.group(1).lower() if m else ""


def _bp(v):
	return ("%.2f" % v).rstrip("0").rstrip(".") + "bp"


PREAMBULE = r"""\documentclass[10pt,a4paper]{article}
\usepackage[a4paper,left=MARGEbp,right=MARGEbp,top=HAUT,bottom=BAS,nohead,nofoot]{geometry}
\usepackage{fontspec}
\usepackage{xcolor}
\usepackage{graphicx}
\usepackage{eso-pic}
\usepackage{hyperref}
\hypersetup{hidelinks}
\pagestyle{empty}
\setlength{\parindent}{0pt}\setlength{\parskip}{0pt}\setlength{\topskip}{0pt}
\lineskiplimit=-\maxdimen \lineskip=0pt
\raggedright\frenchspacing
% --- Pose au point près. Chaque élément est placé par rapport à la LIGNE DE BASE du précédent, quels que soient
% ses jambages : \dpbase y ramène le point courant, puis l'élément suivant donne sa distance.
\newcommand{\dpbase}{\par\ifdim\prevdepth>-999pt\kern-\prevdepth\fi\prevdepth=0pt\relax}
% #1 distance à la ligne de base précédente, #2 corps, #3 interligne, #4 police et couleur, #5 texte.
\newcommand{\dpp}[5]{\dpbase\kern\dimexpr#1-#3\relax{\fontsize{#2}{#3}\selectfont#4#5\par}}
% Filet #2 d'épaisseur, de couleur #3, centré à #1 sous la ligne de base ; le point courant ne bouge pas.
\newcommand{\dpfilet}[3]{\dpbase\kern\dimexpr#1-#2/2\relax{\color{#3}\hrule height#2}\kern-\dimexpr#1+#2/2\relax\prevdepth=0pt\relax}
% Boîte #2 dont la ligne de base tombe à #1 sous la précédente.
\newcommand{\dpboite}[2]{\dpbase{\baselineskip=#1\relax#2}}
% Rangée d'un tableau, #2, à #1 sous la ligne de base précédente. Ses cellules finissent par un jambage fixe de 3 points :
% on revient donc, après elle, à la ligne de base de sa DERNIÈRE ligne, qu'elle en ait une ou plusieurs.
\newcommand{\dprangee}[2]{\dpbase{\baselineskip=#1\relax#2}\par\kern-3bp\prevdepth=0pt\relax}
\newcommand{\dpjambe}{\vrule width0pt depth3bp\relax}
% Le bas de la boîte qui précède devient le point de départ de la suite.
\newcommand{\dpsol}{\par\prevdepth=0pt\relax}
\newcommand{\dphaut}{\hrule height0pt\prevdepth=0pt\relax}
\newcommand{\dpsep}{\hskip14.55bp{\color{dpfilet}\vrule width0.9bp height11bp depth3bp}\hskip14.05bp\relax}
\newbox\dpb\newbox\dpbG\newbox\dpbD
\newdimen\dpgG\newdimen\dpgD\newdimen\dpplace\newdimen\dpbloc
"""


def source(contenu, ctx, langue="fr", numero=1, valide=False, assets=None, date=None):
	"""La source XeLaTeX de la fiche 1 page. `assets` : ceux de `latex.composer` (images, entete, qr, filigrane).
	`date` (datetime.date) : celle imprimée en pied, aujourd'hui par défaut."""
	from aquaworld_ia.documents_produit import latex as L

	assets = assets or {}
	disposition = M.normaliser(ctx.get("mise_en_page"))
	labels = contenu["libelles"]
	mots = TEXTES.get((langue or "fr").split("-")[0], TEXTES["en"])
	fiche_variante = ctx.get("variante") or ""
	reference = fiche_variante or ctx["article"]["name"]
	g = geometrie(assets.get("entete"))

	def t(s):
		return L.texte(" ".join(str(s or "").split()))

	def tl(s, taille, largeur_max, fichier="Inter-Regular.ttf"):
		# Un paragraphe aux coupes de ligne imposées (voir `couper`).
		return r"\break ".join(t(ligne) for ligne in couper(s, taille, largeur_max, fichier))

	tex = (PREAMBULE.replace("MARGEbp", _bp(MARGE)).replace("HAUT", _bp(g["contenu_haut"]))
		.replace("BAS", _bp(PAGE_H - g["contenu_bas"])))
	tex += "".join("\\definecolor{%s}{HTML}{%s}\n" % c for c in COULEURS.items())
	# Sans crénage : la largeur d'un texte est la somme de ses caractères, comme dans le PDF d'origine — et comme
	# `largeur` la calcule, si bien que les coupes de ligne prévues ici sont celles de la page.
	tex += L.police_fontspec("inter", options=("Kerning=Off",)) or "\\setmainfont{Noto Sans}\n"
	tex += L.police_fontspec("manrope", r"\newfontfamily\dptitres", ("Kerning=Off",)) or "\\newcommand{\\dptitres}{}\n"
	if L.police_symboles():
		tex += "\\newfontfamily\\symbolfont{" + L.police_symboles() + "}\n"

	# --- En-tête et pied, posés à leur place sur chaque page -----------------------------------------------------
	def poser(x, y, quoi):
		return r"\put(\LenToUnit{" + _bp(x) + r"},\LenToUnit{-" + _bp(y) + "}){" + quoi + "}"

	def bandeau(b, y):
		x, ancre = {"Left": (MARGE, "lt"), "Right": (PAGE_L - MARGE, "rt")}.get(b["align"], (PAGE_L / 2, "t"))
		return poser(x, y, r"\makebox(0,0)[" + ancre + r"]{\includegraphics[width=" + _bp(b["largeur"]) + "]{" + b["fichier"] + "}}")

	fond = []
	if g["haut"]:
		fond.append(bandeau(g["haut"], BANDEAU_Y))
	if g["bas"]:
		fond.append(bandeau(g["bas"], g["bas_y"]))
	filet = g["filet"]
	fond.append(poser(MARGE, filet + 0.5, r"{\color{dpmarine}\rule{" + _bp(LARGEUR) + "}{1bp}}"))
	url = M.qr_valide(disposition)
	gauche_pied = MARGE                       # jusqu'où va ce qui est à gauche du pied (QR et sa légende)
	if url and assets.get("qr"):
		url_tex = url.replace("\\", "").replace("%", r"\%").replace("#", r"\#")
		legende = {**M.QR_DEFAUTS, **disposition}["qr_legende"] or M.LEGENDE_QR_SITE
		fond.append(poser(MARGE - 2, filet + 6, r"\makebox(0,0)[lt]{\href{" + url_tex + r"}{\includegraphics[width=" + _bp(QR) + "]{" + assets["qr"] + "}}}"))
		fond.append(poser(MARGE + 57, filet + 24, r"\href{" + url_tex + r"}{\fontsize{9.3bp}{11bp}\selectfont\bfseries\color{dpaccent}" + t(legende) + "}"))
		gauche_pied = MARGE + 57 + max(largeur(legende, 9.3, "Inter-Bold.ttf"), largeur(domaine(url), 8.7))
		if domaine(url):
			fond.append(poser(MARGE + 57, filet + 39, r"{\fontsize{8.7bp}{11bp}\selectfont\color{dpgris}" + t(domaine(url)) + "}"))
	droite = PAGE_L - MARGE
	date = date or datetime.date.today()
	etat = (mots["version"] + " " + str(numero)) if valide else mots["brouillon"]
	fond.append(poser(droite, filet + 24, r"\llap{\fontsize{9bp}{11bp}\selectfont\bfseries\color{dpgris}" + t(etat)
		+ r"\hskip4.26bp/\hskip4.26bp " + date.strftime("%d.%m.%Y") + "}"))
	# La source des données : la formule entière si elle tient à côté du QR, sinon la courte, sinon la référence seule.
	place = droite - gauche_pied - 14
	source_ = next((x for x in (mots["donnees"] + " " + reference, mots["donnees_court"] + " " + reference) if largeur(x, 8.1) <= place), reference)
	fond.append(poser(droite, filet + 39, r"\llap{\fontsize{8.1bp}{11bp}\selectfont\color{dpgris}" + t(source_) + "}"))
	corps = [tex, r"\begin{document}"]
	if assets.get("filigrane"):
		# Le sigle de l'entreprise, pâle, au milieu de chaque page et DERRIÈRE tout. Intensité, largeur, inclinaison et
		# gris sont ceux du réglage « Logo en filigrane » de la mise en page (8 % et 60 % de la page par défaut). Comme
		# dans la fiche détaillée : le contenu est dessiné en mode « produit » (/BM /Multiply), si bien que le fond
		# teinté des tableaux laisse voir le sigle ; les images, posées en mode normal, le recouvrent.
		image = r"\AWimage[width=" + f"{M.valeur(disposition, 'filigrane_largeur') / 100:.2f}" + r"\paperwidth]{" + assets["filigrane"] + "}"
		if M.valeur(disposition, "filigrane_rotation"):
			image = r"\rotatebox[origin=c]{" + str(M.valeur(disposition, "filigrane_rotation")) + "}{" + image + "}"
		corps += [
			r"\newcommand{\AWproduit}{\special{pdf:literal direct /AWproduit gs}}",
			r"\newcommand{\AWnormal}{\special{pdf:literal direct /AWnormal gs}}",
			r"\let\AWimage\includegraphics",
			r"\renewcommand{\includegraphics}[2][]{\AWnormal\AWimage[#1]{#2}\AWproduit}",
			r"\AddToShipoutPictureBG{\special{pdf:put @resources << /ExtGState << /AWproduit << /Type /ExtGState /BM /Multiply >> "
			r"/AWnormal << /Type /ExtGState /BM /Normal >> >> >>}\AWproduit}",
			r"\AddToShipoutPictureBG{\AWnormal\AtPageCenter{\makebox(0,0){" + image + r"}}\AWproduit}",
		]
	corps.append(r"\AddToShipoutPictureBG{\AtPageUpperLeft{" + "%\n".join(fond) + "}}")

	# --- Bloc de tête : sur-titre, titre, sous-titre, présentation, points clés ; photo à droite -------------------
	photo = (assets.get("images") or [None])[0]
	colonne_tete = TEXTE_TETE if photo else LARGEUR
	titre = titre_affiche(contenu["titre"], reference)
	corps_titre = taille_titre(titre, colonne_tete)
	tete = [r"\dpp{20bp}{9bp}{12bp}{\bfseries\color{dpaccent}}{" + t(mots["type"].upper()) + r"\hskip10.66bp/\hskip10.66bp " + t(reference) + "}",
		r"\dpp{%s}{%s}{%s}{\dptitres\bfseries\color{dpmarine}}{%s}" % (_bp(12 + 0.875 * corps_titre), _bp(corps_titre), _bp(1.125 * corps_titre), tl(titre, corps_titre, colonne_tete, "Manrope-Bold.ttf"))]
	if contenu.get("sous_titre"):
		tete.append(r"\dpp{27bp}{18bp}{22bp}{\dptitres\bfseries\color{dpaccent}}{" + tl(contenu["sous_titre"], 18, colonne_tete, "Manrope-Bold.ttf") + "}")
	for i, ligne in enumerate(l for l in str(contenu.get("resume") or "").split("\n") if l.strip()):
		tete.append(r"\dpp{%s}{11.1bp}{15.5bp}{\color{dptexte}}{%s}" % ("28bp" if not i else "21.5bp", tl(ligne, 11.1, INTRO if photo else LARGEUR)))
	points = [p for p in contenu.get("points_cles") or [] if str(p).strip()]
	if points:
		tete.append(r"\dpp{30bp}{11bp}{20bp}{\bfseries\color{dpmarine}}{" + r"\dpsep ".join(r"\mbox{" + t(p) + "}" for p in points) + "}")
	bloc = r"\vtop{\hsize=" + _bp(colonne_tete) + r"\dphaut" + "\n" + "\n".join(tete) + "\n" + r"\dpbase\kern17bp}"
	if photo:
		bloc += (r"\hfil\vtop{\hrule height0pt\nointerlineskip\vbox to" + _bp(PHOTO) + r"{\vss\hbox to" + _bp(PHOTO)
			+ r"{\hfil\includegraphics[width=%s,height=%s,keepaspectratio]{%s}\hfil}\vss}}\kern%s" % (_bp(PHOTO), _bp(PHOTO), photo, _bp(PHOTO_RETRAIT)))
	corps += [r"\dphaut", r"{\baselineskip=0pt\hbox to\hsize{" + bloc + "}}", r"\dpsol"]

	# --- Caractéristiques : deux tableaux côte à côte sur un fond teinté qui déborde de 9 points -------------------
	def rangee(nom, valeur):
		wn, wv = largeur(nom, 9.1), largeur(valeur, 9.2, "Inter-Bold.ttf")
		gauche = r"\fontsize{9.1bp}{12bp}\selectfont\color{dpgris}"
		droite_ = r"\fontsize{9.2bp}{12bp}\selectfont\bfseries\color{dptexte}"
		if wn + wv + 14 <= COLONNE:
			return r"\hbox to\hsize{{" + gauche + t(nom) + r"}\hfil{" + droite_ + t(valeur) + r"}\dpjambe}"
		# Trop long pour une ligne : le nom et la valeur se replient chacun dans sa part de la colonne.
		part_nom = min(wn + 4, COLONNE * 0.45)
		part_valeur = COLONNE - part_nom - 12
		return (r"\hbox to\hsize{\vtop{\hsize=" + _bp(part_nom) + r"\raggedright" + gauche + t(nom) + r"\dpjambe\par}\hfil"
			+ r"\vtop{\hsize=" + _bp(part_valeur) + r"\raggedleft" + droite_ + t(valeur) + r"\dpjambe\par}}")

	def tableau(titre_, lignes_):
		sortie = [r"\vtop{\hsize=" + _bp(COLONNE) + r"\dphaut",
			r"\dpp{23bp}{12bp}{15bp}{\dptitres\bfseries\color{dpmarine}}{" + (tl(titre_, 12, COLONNE, "Manrope-Bold.ttf") or r"\mbox{}") + "}",
			r"\dpfilet{10bp}{0.8bp}{dpfiletfort}"]
		for i, (nom, valeur) in enumerate(lignes_):
			if i:
				sortie.append(r"\dpfilet{6bp}{0.6bp}{dpfilet}")
			sortie.append(r"\dprangee{%s}{%s}" % ("28bp" if not i else "24bp", rangee(nom, valeur)))
		return "\n".join(sortie) + "\n" + r"\dpbase\kern13bp}"

	groupes = tableaux(contenu.get("caracteristiques") or [], labels, langue, reference)
	# Deux tableaux par rangée. Chaque rangée a son propre fond, collé au précédent : à l'œil un seul bloc, mais une
	# fiche trop chargée peut passer à la page suivante entre deux rangées au lieu de partir d'un bloc.
	for i in range(0, len(groupes), 2):
		paire = [tableau(*x) for x in groupes[i:i + 2]]
		corps += [r"\setbox\dpb=\vtop{\hsize=\textwidth\dphaut" + (r"\kern6bp" if i else "") + r"{\baselineskip=0pt\hbox to\hsize{"
				+ (r"\hfil" + "\n").join(paire) + (r"\hfil" if len(paire) == 1 else "") + r"}}\dpsol}",
			r"\dpboite{" + ("10bp" if not i else "0bp") + r"}{\hbox{\kern-9bp\rlap{\color{dpteinte}\vrule width" + _bp(LARGEUR + 18)
				+ r" height0pt depth\dp\dpb}\kern9bp\box\dpb}}",
			r"\dpsol" + (r"\penalty0" if i + 2 < len(groupes) else "")]

	# --- Rubriques sur deux colonnes ------------------------------------------------------------------------------
	sections = [s for s in contenu.get("sections") or [] if str(s.get("titre") or "").strip() or str(s.get("texte") or "").strip()]
	if sections:
		noms = []
		for i, s in enumerate(sections):
			nom = r"\dpsec" + chr(65 + i // 26) + chr(65 + i % 26)
			noms.append(nom)
			morceaux = [r"\dpp{#1}{13.2bp}{17bp}{\dptitres\bfseries\color{dpaccent}}{" + (tl(s.get("titre"), 13.2, COLONNE, "Manrope-Bold.ttf") or r"\mbox{}") + "}"]
			for j, (nature, morceau) in enumerate(paragraphes(s.get("texte"))):
				style = r"\bfseries\color{dpmarine}" if nature == "titre" else r"\color{dptexte}"
				morceaux.append(r"\dpp{%s}{10.1bp}{14.1bp}{%s}{%s}" % ("19bp" if not j else "20bp", style,
					tl(morceau, 10.1, COLONNE, "Inter-Bold.ttf" if nature == "titre" else "Inter-Regular.ttf")))
			corps.append(r"\newcommand{" + nom + "}[1]{" + "\n".join(morceaux) + "}")
		ecarts = [ecart_rubrique(s) for s in sections]
		k = repartir([hauteur_rubrique(s) for s in sections], ecarts)

		def colonne(debut, fin, registre):
			# Chaque rubrique après la première vient à l'écart que laisse la précédente, plus l'étirement de sa colonne.
			return r"\dphaut" + "".join(noms[i] + "{" + ("32bp" if i == debut else r"\dimexpr" + _bp(ecarts[i - 1]) + "+" + registre + r"\relax") + "}"
				for i in range(debut, fin)) + r"\dpbase"

		def boite(contenu_):
			return r"\vtop{\hsize=" + _bp(COLONNE) + contenu_ + "}"

		def etirer(registre, court, long_, ecarts):
			# La colonne la plus courte desserre ses rubriques, sans dépasser ETIREMENT_RUBRIQUES par écart.
			if not ecarts:
				return ""
			return (r"\ifdim\dp" + court + r"<\dp" + long_ + r"\dimen4=\dimexpr(\dp" + long_ + r"-\dp" + court + ")/" + str(ecarts) + r"\relax"
				+ r"\ifdim\dimen4>" + _bp(ETIREMENT_RUBRIQUES) + r"\dimen4=" + _bp(ETIREMENT_RUBRIQUES) + r"\fi\advance" + registre + r"\dimen4\fi")

		# Si les deux colonnes ne tiennent pas dans ce qui reste de la page, les rubriques passent deux par deux, en
		# rangées : la suite continue alors sur une deuxième page au lieu de déborder sur le pied.
		rangees = []
		for i in range(0, len(noms), 2):
			paire = [boite(r"\dphaut" + n + r"{32bp}\dpbase\kern3bp") for n in noms[i:i + 2]]
			rangees.append(r"{\baselineskip=0pt\hbox to\hsize{" + r"\hfil".join(paire) + (r"\hfil" if len(paire) == 1 else "") + r"}}\dpsol\penalty0")
		corps += [
			r"\dpgG=0pt\dpgD=0pt",
			r"\newcommand{\dpcolG}{" + colonne(0, k, r"\dpgG") + "}",
			r"\newcommand{\dpcolD}{" + colonne(k, len(noms), r"\dpgD") + "}",
			r"\setbox\dpbG=" + boite(r"\dpcolG") + r"\setbox\dpbD=" + boite(r"\dpcolD"),
			r"\dpbloc=\dp\dpbG\ifdim\dp\dpbD>\dpbloc\dpbloc=\dp\dpbD\fi",
			etirer(r"\dpgG", r"\dpbG", r"\dpbD", k - 1) + etirer(r"\dpgD", r"\dpbD", r"\dpbG", len(noms) - k - 1),
			r"\penalty0\dpplace=\dimexpr\pagegoal-\pagetotal\relax\ifdim\pagegoal=\maxdimen\dpplace=\textheight\fi",
			r"\ifdim\dpbloc>\dpplace",
			"\n".join(rangees),
			r"\else",
			r"{\baselineskip=0pt\hbox to\hsize{" + boite(r"\dpcolG") + r"\hfil" + boite(r"\dpcolD") + "}}",
			r"\fi",
		]
	corps.append(r"\end{document}")
	return "\n".join(corps) + "\n"
