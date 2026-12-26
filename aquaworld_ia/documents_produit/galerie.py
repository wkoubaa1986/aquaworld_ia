"""Galerie du PDF détaillé. Python prépare les rangées, XeLaTeX mesure les boîtes sur la page réelle."""

from . import mise_en_page as M

MINIMUM = 20  # hauteur de case en mm, hors légende
LARGEUR = 174  # A4, deux marges de 18 mm
ECART = 3

# Les essais sont des boîtes jetables, sans pages ni liens ajoutés au PDF. Le titre (sommaire
# et ancre compris) est composé une seule fois. La mesure inclut les légendes sur plusieurs
# lignes, les portées et la taille fixe du QR. Une seule boîte est finalement imprimée.
MESURE = r"""
\par\begingroup
\newbox\dptitre \newbox\dpbloc \newbox\dpdroite
\newdimen\dpmini \newdimen\dpmaxi \newdimen\dpmain \newdimen\dpbase
\newdimen\dpbas \newdimen\dphaut
\def\dpplace{%
  \par\penalty0\relax
  \ifdim\pagegoal=\maxdimen \dpreste=\textheight
  \else \dpreste=\dimexpr\pagegoal-\pagetotal-\pagedepth\relax\fi
  \advance\dpreste by -3mm}
\def\dpmesurer#1{%
  \dpmain=\dimexpr\dpbase+2\dppetite-2\dpmini\relax
  \ifdim\dpmain>\dpprincipale \dpmain=\dpprincipale\relax\fi
  \setbox\dpbloc=\vbox{\dpintro\nointerlineskip\copy\dptitre\nointerlineskip#1}}
\long\def\dptenter#1#2{%
  \ifx\dpchoix\empty
    \dppetite=\dpmini \dpmesurer{#1}%
    \ifdim\dimexpr\ht\dpbloc+\dp\dpbloc\relax>\dpreste\else
      \def\dpchoix{#1}\def\dpsuite{#2}%
    \fi
  \fi}
% Le plus grand réglage qui tient (précision inférieure à 1 mm).
\def\dpagrandir{%
  \dpbas=\dpmini \dphaut=\dpmaxi \dppetite=\dphaut
  \loop
    \dpmesurer{\dpchoix}%
    \ifdim\dimexpr\ht\dpbloc+\dp\dpbloc\relax>\dpreste
      \dphaut=\dppetite
    \else \dpbas=\dppetite\fi
    \dppetite=\dimexpr(\dpbas+\dphaut)/2\relax
  \ifdim\dimexpr\dphaut-\dpbas\relax>0.8mm\repeat
  \dppetite=\dpbas \dpmesurer{\dpchoix}}
\let\dpchoix\empty
"""


def _case(largeur, contenu, ancre="t", sur_axe=False):
	debut = r"\vspace{0pt}" if ancre == "t" and not sur_axe else ""
	return (r"\begin{minipage}[" + ancre + "]{" + f"{largeur:.3f}" + r"mm}" + debut
		+ contenu + r"\end{minipage}")


def _ligne(cases, centre=True):
	return (r"\hbox to\linewidth{" + (r"\hfil" if centre else "")
		+ r"\hskip3mm ".join(cases) + r"\hfil}")


def _pile(lignes):
	return r"\vskip3mm\nointerlineskip ".join(lignes)


def _presentation(m, resume, photo):
	position, part = m["position_photo"], m["largeur_photo"] / 100
	if position in ("avant", "apres"):
		image = photo(0, part, r"\dpmain")
		return (image + resume if position == "avant" else resume + image) + r"\vskip3mm"
	centre = M.valeur(m, "alignement_vertical_photo") == "centre"
	# La photo et le texte partagent un espace de 6 mm dans la présentation.
	image = _case((LARGEUR - 6) * part, photo(0, 1, r"\dpmain", sur_axe=centre), sur_axe=centre)
	texte = _case((LARGEUR - 6) * (1 - part), resume, "c" if centre else "t")
	if position == "droite":
		image, texte = texte, image
	return r"\hbox to\linewidth{" + image + r"\hfil" + texte + r"}\vskip3mm"


def composer(m, ctx, indices, titre, qr, photo, resume, empaqueter):
	"""Le logo de la galerie et le QR font partie du premier groupe, même si les vues ont une suite."""
	from .variantes import logo_de_galerie

	images = ctx.get("images", [])
	logo = logo_de_galerie([images[i] for i in indices], ctx.get("logo"), ctx.get("logo_hash"))
	marque = next((i for i in indices if logo and images[i]["image"] == logo["image"]), None)
	vues = [i for i in indices if i != marque]
	style = M.valeur(m, "style_galerie")
	if style == "mosaique" and m.get("photo_grande"):
		vues.sort(key=lambda i: images[i]["image"] != m["photo_grande"])
	fixes = ([marque] if marque is not None else []) + [None]
	centre = M.valeur(m, "alignement_galerie") == "centre"
	taille = m.get("qr_taille", 22)
	maximum = M.valeur(m, "hauteur_vignettes")
	largeur = LARGEUR * M.valeur(m, "largeur_galerie") / 100
	colonnes = M.valeur(m, "colonnes_photos")
	ensemble = M.valeur(m, "conserver_galerie_sur_une_page")
	intro = _presentation(m, resume, photo) if resume else ""
	tex = [MESURE, rf"\dpmini={MINIMUM}mm \dpmaxi={maximum}mm",
		r"\def\dpprincipale{" + str(m["hauteur_photo"]) + "mm}",
		r"\long\def\dpintro{" + intro + "}",
		r"\setbox\dptitre=\vbox{\docsection{" + titre + "}}",
		r"\def\dpQR{" + qr + "}"]
	# Une définition par image, quel que soit le nombre de dispositions essayées.
	def vue(i, hauteur=r"\dppetite"):
		return r"\csname dpvue" + str(i) + r"\endcsname{" + hauteur + "}"

	for i in indices:
		tex.append(r"\expandafter\def\csname dpvue" + str(i) + r"\endcsname#1{" + photo(i, 1, "#1") + "}")

	def cellule(i, mm):
		if i is None:
			return _case(mm, r"\dpQR")
		return _case(mm, vue(i, f"{min(32, maximum)}mm" if i == marque else r"\dppetite"))

	def grille(items, nb, total=LARGEUR):
		# La taille du QR est impérative, même dans une grille étroite de quatre colonnes.
		minimum = max(MINIMUM, taille) if None in items else MINIMUM
		nb = max(1, min(nb, int((total + ECART) // (minimum + ECART))))
		mm = (total - ECART * (nb - 1)) / nb
		rangs = [items[i:i + nb] for i in range(0, len(items), nb)]
		if nb >= 2 and len(rangs) > 1 and len(rangs[-1]) == 1:
			# Le QR reste aux côtés de la marque, y compris avec 4, 8 ou 12 photos.
			rangs[-2:] = [rangs[-2][:-1], rangs[-2][-1:] + rangs[-1]]
		lignes = []
		for rang in rangs:
			cases = [cellule(i, mm) for i in rang]
			if not centre and len(cases) < nb:
				cases += [_case(mm, r"\strut")] * (nb - len(cases))
			lignes.append(_ligne(cases))
		return lignes

	def mosaique(items):
		total = LARGEUR * M.valeur(m, "largeur_mosaique") / 100
		gauche = min(total * M.valeur(m, "largeur_grande") / 100, total - ECART - max(taille, MINIMUM))
		droite = total - gauche - ECART
		# Jusqu'à trois rangs à droite. Avec plus de vues, partager le dernier entre marque et QR.
		cote = items[1:1 + 3 - len(fixes)]
		if len(items) + len(fixes) > 4 and droite >= max(taille, MINIMUM) * 2 + ECART:
			cote = items[1:3]
			rangs = grille(cote, 1, droite) + grille(fixes, 2, droite)
		else:
			rangs = grille(cote + fixes, 1, droite)
		pile = r"\setbox\dpdroite=\vbox{\linewidth=" + f"{droite:.3f}mm" + _pile(rangs) + "}"
		pile += r"\dpcolonne=\dimexpr\ht\dpdroite+\dp\dpdroite\relax "
		ligne = _ligne([_case(gauche, vue(items[0], r"\dpcolonne"), "c"),
			_case(droite, r"\unvbox\dpdroite", "c")])
		return [pile + ligne, *grille(items[1 + len(cote):], max(3, colonnes), largeur)]

	def libre(items):
		choix = m.get("largeurs_photos", {})
		parts = [(i, choix.get(images[i]["image"], 100)) for i in items]
		parts.extend((i, 25) for i in fixes)
		resultat = []
		for ligne in empaqueter(parts):
			unite = (largeur - ECART * (len(ligne) - 1)) / 100
			if any(p * unite < (taille if i is None else MINIMUM) for i, p in ligne):
				return []
			cases = [cellule(i, p * unite) for i, p in ligne]
			resultat.append(_ligne([_case(largeur, _ligne(cases, centre))]))
		return resultat

	def essai(lignes, suite=""):
		return r"\dptenter{" + _pile(lignes) + "}{" + suite + "}" if lignes else ""

	# Essayer le style demandé puis une grille plus dense, avant de réduire la photo principale.
	choix = []
	if ensemble:
		if style == "mosaique" and vues:
			choix.append(essai(mosaique(vues)))
		elif style == "libre":
			choix.append(essai(libre(vues)))
		elif style == "grille":
			choix.append(essai(grille(vues + fixes, colonnes, largeur)))
		choix.append(essai(grille(vues + fixes, min(4, len(vues + fixes)), largeur)))
	# Si le premier groupe ne suffit pas, conserver au moins deux vues pour la suite si possible.
	suites = []
	for n in range(min(len(vues) - 2, 8), 0, -1):
		if not ensemble and n > 4 - len(fixes):
			continue
		reste = vues[n:]
		nb = min(len(reste), colonnes if colonnes > 1 else 3)
		suite = r"\clearpage " if ensemble else r"\par "
		suite += r"\dppetite=\dpmaxi " + r"\par\penalty0\vskip4mm\nointerlineskip ".join(grille(reste, nb, largeur))
		suites.append(essai(grille(vues[:n] + fixes, min(4, n + len(fixes))), suite))
	if not choix:
		choix.append(essai(grille(vues + fixes, min(4, len(vues + fixes)), largeur)))
	tex.extend([r"\def\dptout{" + "\n".join(dict.fromkeys(choix)) + "}",
		r"\def\dppartie{" + "\n".join(suites) + "}",
		r"\vskip2mm\dpplace\dpbase=\dpprincipale\relax",
		r"\dptout" if ensemble else r"\dppartie\dptout",
		r"\ifx\dpchoix\empty \dpbase=\dpmini \dptout\dppartie\fi"])
	if intro:
		# Un résumé exceptionnellement long doit pouvoir se couper. Garder la photo avec la galerie.
		tex.append(r"\ifx\dpchoix\empty " + resume + r"\dpplace\def\dpintro{"
			+ photo(0, m["largeur_photo"] / 100, r"\dpmain") + r"}\dptout\dppartie\fi")
	tex.extend([r"\ifx\dpchoix\empty \clearpage\dpplace\dptout\dppartie\fi",
		r"\ifx\dpchoix\empty \errmessage{Legendes trop longues pour la page A4}\fi",
		r"\dpagrandir\nointerlineskip\box\dpbloc\dpsuite\par\endgroup"])
	return "\n".join(tex)
