"""Composition des fiches en mémoire pour la relecture depuis le MCP Articles."""

import hashlib
import io
import json
import zipfile

import frappe
import pymupdf

from . import contexte as C, formats, medias, mise_en_page as M, redaction, service, structure as S, une_page as UP, variantes as V


def _nouvelle(d, article):
	ctx = redaction.contexte_fiche(d)
	variante = article.name if article.variant_of else ""
	if variante:
		mere = V.mere_courante(d.name) if d.name else None
		base = json.loads(service.document(mere.name).contexte_json) if mere else ctx
		photos = medias.photos([variante])[variante][:V.MAX_PHOTOS]
		logo = V.logo_de_galerie(ctx["images"], ctx.get("logo"), ctx.get("logo_hash"))
		ctx = V.contexte_variante(base, C.info_article(article), photos, mere.name if mere else "", "", logo=logo)
		ctx = service.presentation_actuelle(ctx, d, V.GENRE, variante)
	numero = 1
	if d.name:
		precedents = frappe.get_list(C.DOCUMENT, filters={"dossier": d.name, "langue": "fr",
			"type_document": V.GENRE, "variante": variante or ["is", "not set"]},
			pluck="numero", order_by="numero desc", limit_page_length=1)
		if precedents:
			numero += precedents[0]
	return ctx, numero


def _preparer(document, code, contenu):
	if bool(document) == bool(code):
		raise ValueError("Indiquez soit une version, soit un code avec le contenu complet.")
	if contenu is not None and not isinstance(contenu, dict):
		raise ValueError("Contenu JSON invalide.")
	if document:
		if not isinstance(document, str) or not document.strip():
			raise ValueError("Identifiant de version invalide.")
		v = service.document(document)
		if v.type_document != V.GENRE:
			raise ValueError("Choisissez une fiche technique.")
		d = service.dossier(v.dossier)
		if v.variante:
			C.article_lisible(v.variante)
		if contenu is not None:
			contenu = S.normaliser(contenu, json.loads(v.contexte_json))
		c, ctx = service.contenu_apercu(v, d, contenu)
		return d, c, ctx, v.langue, v.rtl, v.numero, v.statut == "Validé" and contenu is None
	if contenu is None:
		raise ValueError("Fournissez le contenu de la première fiche.")
	d, a = redaction.ouvrir(code)
	ctx, numero = _nouvelle(d, a)
	return d, S.normaliser(contenu, ctx), ctx, "fr", False, numero, False


def empreinte_apercu(contenu, ctx, tex, archive):
	"""Contenu intégral, présentation et ressources effectivement composées. Ignorer les horodatages du ZIP/PDF."""
	with zipfile.ZipFile(io.BytesIO(archive)) as fichiers:
		return empreinte_sources(contenu, ctx, tex, {nom: fichiers.read(nom)
			for nom in fichiers.namelist() if nom.startswith("images/")})


def empreinte_sources(contenu, ctx, tex, fichiers):
	images = {nom: hashlib.sha256(octets).hexdigest() for nom, octets in fichiers.items()}
	return S.empreinte({"contenu": contenu, "presentation": M.normaliser(ctx.get("mise_en_page")),
		**({"format_fiche": ctx["format_fiche"]} if ctx.get("format_fiche") else {}),
		"article": ctx["article"]["name"], "variante": ctx.get("variante"), "tex": tex, "images": images})


def _pages(pdf_par_modele, debut):
	for demande, donnees in pdf_par_modele:
		with pymupdf.open(stream=donnees, filetype="pdf") as pdf:
			for i in range(debut, len(pdf)):
				yield f"{M.MODELES[demande]} p.{i + 1}", medias.page_image(pdf[i])
			debut = max(0, debut - len(pdf))


def apercu_fiche(document=None, code=None, contenu=None, modele="les_deux", debut=0, empreinte_attendue=None):
	if modele not in ("les_deux", "detaillee", UP.CLE, "actuel"):
		raise ValueError("Modèle de fiche inconnu.")
	if type(debut) is not int or debut < 0:
		raise ValueError("Position d’image invalide.")
	d, c, ctx, langue, rtl, numero, valide = _preparer(document, code, contenu)
	disposition = M.pour_document(d, V.GENRE)
	actuel = disposition.get("modele", "")
	choix = {"les_deux": ["", UP.CLE], "detaillee": [""], UP.CLE: [UP.CLE], "actuel": [actuel]}
	f = formats.lire(d.get("format_fiche")) if d.get("format_fiche") else None
	pdf_par_modele, compositions = [], []
	for demande in choix[modele]:
		presentation, (tex, pdf, archive) = service.composer_apercu(
			c, ctx, langue, rtl, numero, valide, {**disposition, "modele": demande})
		mise = presentation["mise_en_page"]
		with pymupdf.open(stream=pdf, filetype="pdf") as doc:
			nombre = len(doc)
		compositions.append({
			"demande": demande, "modele": UP.CLE if UP.compose(mise, langue, rtl) else "",
			"pages": nombre, "alerte": UP.alerte(mise, langue, rtl, nombre),
			"empreinte": empreinte_apercu(c, presentation, tex, archive),
		})
		if langue == "fr":
			from . import constats

			trace = presentation.get("redaction_agent") or {}
			compositions[-1].update(constats.examiner(c, presentation, d.get("consignes_variantes"), nombre,
				trace.get("justifications")))
		if f:
			compositions[-1]["conformite"] = formats.conformite(f, c, presentation, nombre, langue, rtl)
		pdf_par_modele.append((demande, pdf))
	total = sum(x["pages"] for x in compositions)
	if debut >= total:
		raise ValueError("Position hors de l’aperçu.")
	lot = S.empreinte(compositions)
	if empreinte_attendue is not None and lot != empreinte_attendue:
		raise ValueError("La fiche a changé. Reprendre l’aperçu à la première page.")
	infos = dict(document=document, code=ctx.get("variante") or ctx["article"]["name"], langue=langue,
		numero=numero, modele_dossier=actuel, compositions=compositions, empreinte_lot=lot,
		empreinte=next((x["empreinte"] for x in compositions if x["demande"] == actuel), None))
	return infos, _pages(pdf_par_modele, debut), total
