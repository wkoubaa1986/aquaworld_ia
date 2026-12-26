"""Recette A4 du moteur détaillé, sans site, à partir de vues carrées identifiables dans le PDF."""

import io
import shutil
import unittest

import pymupdf
from PIL import Image

from aquaworld_ia.documents_produit import latex as L, mise_en_page as M, structure as S
from aquaworld_ia.tests.test_documents_produit import contexte_simple

MM = 72 / 25.4
URL = "https://example.invalid/produit?id=724&vue=photo"
LEGENDE = "Voir le produit en ligne"


def png(taille, couleur):
	b = io.BytesIO()
	Image.new("RGB", taille, couleur).save(b, format="PNG")
	return b.getvalue()


def composer(n, style="mosaique", variante=False, legendes=True, longue=False, **choix):
	"""n vues, logo en dernier, en-tête et pied. Les largeurs natives servent d'identifiants."""
	ctx = contexte_simple()
	ctx.update(logo="/files/marque.png", logo_hash="marque", ordre_attributs={})
	if variante:
		ctx["variante"] = ctx["variantes"][0]["name"]
	ctx["images"] = [dict(image=f"/files/vue{i}.png", legende=f"Photo {i:02}", article="") for i in range(n)]
	ctx["images"].append(dict(image="/files/copie.png", hash="marque", legende="Marque", article=""))
	if longue:
		for im in ctx["images"]:
			im["legende"] += " — Accessoires et éléments complémentaires du produit"
	ctx["mise_en_page"] = M.normaliser(dict(qr_url=URL, qr_legende=LEGENDE, style_galerie=style,
		legendes_galerie=int(legendes), position_photo="droite", largeur_photo=55,
		hauteur_photo=100, alignement_vertical_photo="centre", qr_alignement="centre") | choix)
	c = S.normaliser(dict(titre="Fiche technique de la gamme",
		resume="Présentation du produit et de ses accessoires. " * 5), ctx)
	c["variantes"] = []  # Mesurer le bloc seul, sans le tableau qui suit.
	assets = {"images": [], "qr": "images/qr.png", "entete": {}}
	fichiers = {"images/qr.png": L.qr_png(URL)}
	for i in range(n + 1):
		nom = f"images/image-{i}.png"
		assets["images"].append(nom)
		fichiers[nom] = png((300 + i, 300 + i) if i < n else (500, 220), (11 * i, 108, 132))
	for cle, hauteur in (("haut", 17), ("bas", 9)):
		nom = "images/entete-" + cle + ".png"
		assets["entete"][cle] = dict(hauteur=hauteur, largeur=174, fichier=nom)
		fichiers[nom] = png((1740, hauteur * 10), (40, 100, 110))
	tex = L.source(c, ctx, assets=assets, valide=True)
	pdf, _ = L.compiler(tex, fichiers)
	return pymupdf.open(stream=pdf, filetype="pdf")


class TestReglages(unittest.TestCase):
	def test_alias_et_empreintes(self):
		m = dict(hauteur_photo=41, largeur_photo=42, colonnes_photos=3, qr_taille=35)
		alias = {nom: m[cle] for nom, cle in M.ALIAS.items()}
		self.assertEqual(M.normaliser(alias), M.normaliser(m))
		with self.assertRaises(ValueError):
			M.normaliser({**alias, **m})
		for cle in ("regrouper_photos_qr", "conserver_galerie_sur_une_page"):
			self.assertEqual(M.normaliser({**alias, cle: 1}), M.normaliser(m))
			self.assertNotIn(cle, M.normaliser())
			self.assertEqual(M.normaliser({cle: 0})[cle], 0)
			for invalide in (2, "oui", 1.0, False):
				with self.assertRaises(ValueError):
					M.normaliser({cle: invalide})


@unittest.skipUnless(shutil.which("xelatex"), "XeLaTeX requis")
class TestGalerie(unittest.TestCase):
	def verifier_qr(self, page, taille):
		liens = [l for l in page.get_links() if l.get("uri")]
		self.assertEqual([l["uri"] for l in liens], [URL])
		rect, = [pymupdf.Rect(im["bbox"]) for im in page.get_image_info()
			if liens[0]["from"].contains(pymupdf.Rect(im["bbox"]).tl + (1, 1))]
		self.assertAlmostEqual(rect.width, taille * MM, delta=.2)
		self.assertGreaterEqual(rect.width, 15 * MM - .2)
		self.assertAlmostEqual(rect.width, rect.height, delta=.2)
		self.assertTrue(page.search_for(LEGENDE))
		pix = page.get_pixmap(matrix=pymupdf.Matrix(6, 6), clip=rect, colorspace=pymupdf.csGRAY)
		try:
			import cv2
			import numpy as np
		except ImportError:
			import segno

			matrice = list(segno.make(URL, error="m").matrix_iter(border=2))
			image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
			for y, ligne in enumerate(matrice):
				for x, noir in enumerate(ligne):
					point = (int((x + .5) * pix.width / len(ligne)), int((y + .5) * pix.height / len(matrice)))
					self.assertEqual(image.getpixel(point) < 128, bool(noir))
		else:
			image = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width))
			self.assertEqual(cv2.QRCodeDetector().detectAndDecode(image)[0], URL)

	def verifier(self, pdf, n, legendes, taille=22, debut=0):
		self.verifier_qr(pdf[debut], taille)
		self.assertTrue(pdf[debut].search_for("Présentation du produit"))
		vues = {}
		for page in list(pdf)[debut:]:
			self.assertAlmostEqual(page.rect.width / MM, 210, delta=.1)
			self.assertAlmostEqual(page.rect.height / MM, 297, delta=.1)
			rects = []
			for im in page.get_image_info():
				if im["width"] == 1740:
					continue
				rect = pymupdf.Rect(im["bbox"])
				self.assertGreaterEqual(rect.y0, 35 * MM - 1)
				self.assertLessEqual(rect.y1, 266 * MM + 1)
				self.assertFalse(any(rect.intersects(autre) for autre in rects))
				rects.append(rect)
				i = im["width"] - 300
				if i == 200:
					self.assertEqual(page.number, debut)
					self.assertAlmostEqual(rect.width / rect.height, 500 / 220, delta=.01)
				elif 0 <= i < n:
					self.assertAlmostEqual(rect.width, rect.height, delta=.2)
					self.assertGreaterEqual(rect.height, 20 * MM - .2)
				else:
					continue
				self.assertNotIn(i, vues)
				vues[i] = page.number
				texte = "Marque" if i == 200 else f"Photo {i:02}"
				self.assertEqual(bool(page.search_for(texte)), legendes)
			self.assertGreaterEqual(len(rects), 2)
		self.assertEqual(set(vues), set(range(n)) | {200})
		self.assertEqual([vues[0], vues[1]], [debut, debut])

	def test_galerie_complete_avec_entete_et_pied(self):
		for n in (3, 4, 5, 6, 8, 12):
			for variante in (False, True):
				for legendes in (False, True):
					style = ("mosaique", "grille", "libre")[(n + variante) % 3] if not legendes else "mosaique"
					with self.subTest(n=n, variante=variante, legendes=legendes, style=style):
						with composer(n, style, variante, legendes) as pdf:
							self.assertEqual(len(pdf), 1)
							self.verifier(pdf, n, legendes)

	def test_suite_quand_la_largeur_et_le_qr_limitent_les_colonnes(self):
		with composer(12, "grille", True, True, largeur_galerie=50, qr_taille=40,
				taille_police=12, position_photo="apres", colonnes_photos=4) as pdf:
			self.assertEqual(len(pdf), 2)
			self.verifier(pdf, 12, True, 40)

	def test_sommaire_sur_sa_page_et_legendes_sur_plusieurs_lignes(self):
		with composer(5, variante=True, longue=True, sommaire=2, style_titres="fond",
				position_photo="gauche", filigrane=0) as pdf:
			self.assertEqual(len(pdf), 2)
			self.assertTrue(pdf[0].search_for("Le produit en images"))
			self.verifier(pdf, 5, True, debut=1)

	def test_libre_et_saut_explicite(self):
		with composer(4, "libre", False, False, qr_taille=15, position_photo="avant",
				largeurs_photos={"/files/vue1.png": 40, "/files/vue2.png": 60}) as pdf:
			self.assertEqual(len(pdf), 1)
			self.verifier(pdf, 4, False, 15)
		with composer(3, sauts_page=["illustrations"]) as pdf:
			self.assertEqual(len(pdf), 2)
			self.assertTrue(pdf[0].search_for("Photo 00"))
			self.verifier_qr(pdf[1], 22)
