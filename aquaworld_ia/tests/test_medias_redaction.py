import io
import unittest
from unittest.mock import patch

import frappe
import pymupdf
from PIL import Image

from aquaworld_ia.documents_produit import contexte as C, medias, redaction


def photo():
	b = io.BytesIO()
	Image.new("RGB", (850, 500), "teal").save(b, "PNG")
	return b.getvalue()


class TestMediasRedaction(unittest.TestCase):
	def setUp(self):
		self.d = frappe._dict(article="A", images=[], sources=[frappe._dict(fichier="/files/test.pdf", pages="2,4")])
		self.enterContext(patch.object(redaction, "ouvrir", return_value=(self.d, frappe._dict(name="A"))))
		self.fichier = self.enterContext(patch.object(C, "fichier_lisible")).return_value
		self.enterContext(patch.object(C, "chat_json_image", side_effect=AssertionError))
		self.enterContext(patch.object(medias.O, "lire_manquantes", side_effect=AssertionError))

	def test_texte_et_scan_selection_originale(self):
		with pymupdf.open() as pdf:
			for i in range(4):
				p = pdf.new_page()
				if i == 1:
					p.insert_text((20, 50), "Texte technique " * 7, fontsize=8)
				if i == 3:
					p.insert_image(p.rect, stream=photo())
			self.fichier.get_content.return_value = pdf.tobytes()
		infos, image = medias.voir("A", "S1")
		self.assertEqual(infos["source"], "S1 p.2")
		self.assertIn("Texte technique", infos["texte"])
		self.assertFalse(infos["a_lire_en_image"])
		self.assertEqual(infos["page_suivante"], 4)
		self.assertGreater(len(image), 500)
		with patch.object(medias, "TAILLE_TEXTE", 20):
			suite, _ = medias.voir("A", "S1", debut_texte=20)
			self.assertEqual(suite["texte"], infos["texte"][20:40])
			self.assertEqual(suite["debut_texte_suivant"], 40)
		scan, _ = medias.voir("A", "S1", page=4)
		self.assertTrue(scan["a_lire_en_image"])
		self.assertEqual(scan["texte"], "")
		self.assertEqual(scan["source"], "S1 p.4")
		self.assertIsNone(scan["page_suivante"])
		for page in (1, 3, 5, True):
			with self.assertRaises(ValueError):
				medias.voir("A", "S1", page=page)

	def test_photos_et_illustrations(self):
		self.fichier.get_content.return_value = photo()
		self.d.images = [frappe._dict(image="/files/test.png", legende="Vue")]
		lot = {"A": [{"image": "/files/test.png", "nom": "test.png", "empreinte": "hash"}]}
		with patch.object(medias.O, "photos_articles", return_value=lot), patch.object(medias.O, "charger", return_value={}):
			a = {"name": "A"}
			medias.inventaire({"images": [], "sources": []}, [a])
			self.assertEqual(a["photos"][0]["id"], "P1")
			for media in ("P1", "I1"):
				for taille, largeur in ((None, 360), ("grand", 850)):
					infos, b = medias.voir("A", media, taille)
					with Image.open(io.BytesIO(b)) as im:
						self.assertEqual(im.width, largeur)
		self.assertEqual(medias.voir("A", "S1")[0]["source"], "S1 photo")

	def test_refus_hors_perimetre_et_fichier_interdit(self):
		for ref in ("/files/test.pdf", "I1", "S0", "S2", ["S1"]):
			with self.assertRaises(ValueError):
				medias.voir("A", ref)
		self.fichier.get_content.assert_not_called()
		with patch.object(C, "fichier_lisible", side_effect=frappe.PermissionError), self.assertRaises(frappe.PermissionError):
			medias.voir("A", "S1")
		self.fichier.get_content.return_value = b"%PDF-1.6"
		with patch.object(C, "MAX_OCTETS", 2), patch.object(frappe, "throw", side_effect=ValueError), self.assertRaises(ValueError):
			medias.voir("A", "S1")
