"""Photos et pages choisies du dossier. Les identifiants sont locaux à chaque article ou dossier."""

import io
import re

import pymupdf
from PIL import Image

from . import contexte as C, latex, observations as O

TAILLE_TEXTE = 50_000
GRAND = 2000
MINIATURE = 360


def photos(codes):
	"""Même ordre et mêmes P1, P2… que les variantes, y compris sans observation préalable."""
	lots = O.photos_articles(codes)
	observations = O.charger([p["empreinte"] for lot in lots.values() for p in lot])
	return {code: O.choisir_photos(lot, observations, len(lot)) for code, lot in lots.items()}


def inventaire(ctx, articles):
	lots = photos([a["name"] for a in articles])
	for a in articles:
		a["photos"] = [{k: p[k] for k in ("id", "nom", "legende")} for p in lots[a["name"]]]
	return {
		"sources": [dict(id=f"S{i}", nom=s["nom"], article=s["article"], pages=s["pages"])
			for i, s in enumerate(ctx["sources"], 1)],
		"illustrations": [dict(id=f"I{i}", nom=p["nom"], article=p["article"], legende=p["legende"])
			for i, p in enumerate(ctx["images"], 1)],
	}


def image_bornee(png, cote=GRAND):
	"""Garder le PNG si possible. Une seule grande photo tient aussi dans la réponse base64."""
	with Image.open(io.BytesIO(png)) as im:
		if max(im.size) <= cote and len(png) <= 4 * 1024 * 1024:
			return png
		im.thumbnail((cote, cote))
		rgba = im.convert("RGBA")
		fond = Image.new("RGB", im.size, "white")
		fond.paste(rgba, mask=rgba.getchannel("A"))
		out = io.BytesIO()
		fond.save(out, format="JPEG", quality=88)
		return out.getvalue()


def page_image(page, cote=GRAND):
	zoom = min(3, cote / max(page.rect.width, page.rect.height))
	return image_bornee(page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png"), cote)


def _page_pdf(b, infos, selection, page, cote, debut_texte):
	with pymupdf.open(stream=b, filetype="pdf") as pdf:
		if not pdf.is_pdf or pdf.needs_pass:
			raise ValueError("Le PDF est illisible ou protégé par un mot de passe.")
		pages = C.pages_selection(selection, len(pdf))
		if not pages or (page is not None and page - 1 not in pages):
			raise ValueError("Page hors de la sélection du dossier.")
		index = pages.index(page - 1) if page else 0
		p = pdf[pages[index]]
		texte, a_voir = C.texte_page(p)
		if debut_texte and debut_texte >= len(texte):
			raise ValueError("Position hors du texte de la page.")
		fin = debut_texte + TAILLE_TEXTE
		infos.update(source=f"{infos['id']} p.{p.number + 1}", page=p.number + 1, pages_pdf=len(pdf),
			page_suivante=pages[index + 1] + 1 if index + 1 < len(pages) else None,
			texte=texte[debut_texte:fin], debut_texte_suivant=fin if fin < len(texte) else None,
			a_lire_en_image=a_voir, avertissement="Page scannée ou illustrée, vérifier l’image. Aucun OCR." if a_voir else "")
		return infos, page_image(p, cote)


def voir(code, media, taille=None, page=None, debut_texte=0):
	from .redaction import ouvrir

	if not isinstance(media, str) or not re.fullmatch(r"[PSI][1-9][0-9]{0,5}", media):
		raise ValueError("Choisissez un identifiant P…, I… ou S… de dossier_redaction.")
	if taille not in (None, "miniature", "grand") or (page is not None and (type(page) is not int or page < 1)):
		raise ValueError("Taille ou numéro de page invalide.")
	if type(debut_texte) is not int or debut_texte < 0:
		raise ValueError("Position de texte invalide.")
	d, a = ouvrir(code)
	source = media.startswith("S")
	if media.startswith("P"):
		liste = photos([a.name])[a.name]
	else:
		liste = d.sources if source else d.images
	index = int(media[1:]) - 1
	if index >= len(liste):
		raise ValueError("Média absent de cet article ou dossier.")
	ligne = liste[index]
	article = ligne.get("article") or (d.article if media[0] != "P" else a.name)
	if article not in (a.name, d.article):
		C.article_lisible(article)
	b = C.octets(ligne.get("fichier" if source else "image"))
	taille = taille or ("grand" if source else "miniature")
	cote = GRAND if taille == "grand" else MINIATURE
	infos = dict(code=a.name, article=article, id=media, taille=taille)
	if source and b.lstrip().startswith(b"%PDF"):
		return _page_pdf(b, infos, ligne.get("pages"), page, cote, debut_texte)
	if page is not None or debut_texte:
		raise ValueError("Seul un PDF accepte une page ou une position de texte.")
	if source:
		infos.update(source=media + " photo", texte="", a_lire_en_image=True, avertissement="Photo à lire en image. Aucun OCR.")
	return infos, image_bornee(latex.image_png(b, max_cote=cote), cote)
