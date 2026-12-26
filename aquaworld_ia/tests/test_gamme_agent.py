import io
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

import frappe
import pymupdf
from PIL import Image

from aquaworld_ia.aquaworld_ia.doctype.document_produit.document_produit import DocumentProduit
from aquaworld_ia.documents_produit import gamme_agent as G, redaction as R, service, variantes as V


class TestGammeAgent(unittest.TestCase):
	def test_ecarts_et_regroupement(self):
		lignes, docs = {}, {}
		point = G.constats.constat("nombre_absent", "resume", "30", "Absent", "Retirer")
		for i in range(45):
			code = str(i)
			attr = {"nom": "Couleur", "valeur": "Bleu" if i else "Jaune"}
			lignes[code] = {"info": {"attributs": [attr]}, "protegee": False, "empreinte": code}
			c = {"sections": [{"titre": "Usage"}] if i else [],
				"caracteristiques": [{"nom": "Couleur", "valeur": "Bleu"}] if i != 1 else [],
				"variantes": [{"article": code, "attributs": [attr]}], "points_a_verifier": []}
			docs[code] = frappe._dict(name=code, pdf=None, pdf_agent_erreur="Erreur" if not i else "",
				statut="Brouillon", empreinte_variante=code, contenu_json=json.dumps(c),
				contexte_json=json.dumps({"redaction_agent": {"constats": [point]}}))
		lignes["X"] = {"protegee": False}
		cache = Mock()
		cache.get_value.return_value = None
		with patch.object(service, "dossier", return_value=frappe._dict(name="D", variantes=[frappe._dict(article=a) for a in lignes])), \
				patch.object(V, "plan", return_value={"mere": None, "lignes": lignes}), \
				patch.object(V, "dernieres_fiches", return_value=docs), patch.object(frappe, "cache", cache), \
				patch.object(service, "document", side_effect=docs.__getitem__):
			r = G.suivi("D")
		self.assertEqual(len(r["constats"]), 1)
		self.assertEqual(len(r["constats"][0]["variantes"]), 45)
		self.assertEqual(r["reste"]["échec"], ["0"])
		self.assertEqual(r["reste"]["à écrire"], ["X"])
		self.assertEqual({e["type"] for e in r["ecarts"]}, {"sections", "caracteristiques", "attribut"})
		self.assertEqual(len(r["ecarts"]), 3)

	def test_planche_de_pdf_et_droits(self):
		doc = frappe._dict(name="F", variante="A", type_document=V.GENRE, pdf="/private/files/F.pdf")
		with tempfile.NamedTemporaryFile(suffix=".pdf") as fichier, pymupdf.open() as pdf, \
				patch.object(service, "document", return_value=doc), patch.object(G.C, "article_lisible") as lire:
			pdf.new_page().insert_text((30, 30), "Fiche de test")
			pdf.save(fichier.name)
			ouvrir = Mock(return_value=frappe._dict(file_size=2000, get_full_path=lambda: fichier.name))
			infos, image = G.planche(["F", "F2"], ouvrir)
			self.assertEqual(len(infos["planche"]), 2)
			self.assertEqual(Image.open(io.BytesIO(image)).size, (800, 570))
			self.assertEqual(ouvrir.call_count, 2)
			lire.side_effect = frappe.PermissionError()
			with self.assertRaises(frappe.PermissionError):
				G.planche(["F"], ouvrir)
			self.assertEqual(ouvrir.call_count, 2)

	def test_lecture_paquet_sans_contexte_commun(self):
		d = frappe._dict(article="M", name="D", variantes=[frappe._dict(article="V1")])
		def lister(dt, **kw):
			return ["V1", "V2"] if dt == "Item" else []
		with patch.object(R, "ouvrir", return_value=(d, frappe._dict(name="M"))), \
				patch.object(frappe, "get_list", side_effect=lister), patch.object(R, "_article", side_effect=lambda a, s: a), \
				patch.object(G.C, "article_lisible", side_effect=lambda a: {"name": a}), \
				patch.object(G.medias, "photos", return_value={"V1": []}), patch.object(R, "contexte_fiche") as commun:
			r = R.dossier_redaction("M", limite=1, commun=0)
			commun.assert_not_called()
			self.assertEqual(r["debut_suivant"], 1)
			self.assertEqual(r["variantes"], [{"name": "V1", "photos": []}])
			self.assertNotIn("schema", r)

	def test_numero_verifie_apres_allocation_de_la_serie(self):
		v = frappe._dict(dossier="D", type_document=V.GENRE, langue="fr", variante="V", numero=2)
		with patch.object(frappe, "db", Mock()) as db:
			db.get_value.return_value = 1
			DocumentProduit._verifier_numero(v)
			self.assertTrue(db.get_value.call_args.kwargs["for_update"])
			self.assertEqual(db.get_value.call_args.args[1]["variante"], "V")
			db.get_value.return_value = 2
			with self.assertRaisesRegex(ValueError, "autre version"):
				DocumentProduit._verifier_numero(v)

	def test_un_meme_choix_de_gamme_decrit_de_deux_manieres(self):
		infos, contenus = {}, {}
		for code, valeur in (("A", "Bleu"), ("B", "Vert")):
			infos[code] = {"attributs": [{"nom": "Couleur", "valeur": "Bleu"}]}
			contenus[code] = {"sections": [], "caracteristiques": [],
				"variantes": [{"article": code, "attributs": [{"nom": "Couleur", "valeur": valeur}]}]}
		ecarts = G.comparer(contenus, infos)
		self.assertEqual(ecarts[-1]["type"], "attribut_gamme")
		self.assertEqual(ecarts[-1]["valeurs"], {"Bleu": ["A"], "Vert": ["B"]})
