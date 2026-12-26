import json
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import formats as F, mise_en_page as M, structure as S
from aquaworld_ia.patches import formats_manuel

MANUEL = S.TYPES[1]


class TestFormatManuel(unittest.TestCase):
	def setUp(self):
		self.f = {**F.normaliser(dict(nom="Guide", type_document=MANUEL, plan=["Pose"])), **F.reference("Guide · v1")}
		self.enterContext(patch.object(F, "lire", return_value=self.f))
		self.enterContext(patch.object(F, "dernier", return_value=self.f))

	def test_application_isolee(self):
		d = frappe._dict(name="D", article="A", modified="m", entete="En-tête", format_fiche="F · v1",
			mises_en_page={"fiche": {"modele": "une_page"}, "manuel": {"qr_url": "https://example.invalid/a"}},
			plans={"fiche": ["Usage"]}, variantes=[], check_permission=Mock(), save=Mock(), categories_caracteristiques="A")
		avant = M.appliquer({}, d, S.TYPES[0])
		ancien = M.appliquer({}, d, MANUEL)
		self.assertNotIn("format_manuel", ancien)
		with self.assertRaises(ValueError):
			F.appliquer(d, self.f["id"], 1, "m")
		F.appliquer(d, self.f["id"], 1, "m", MANUEL)
		self.assertEqual(F.diagnostic(d, MANUEL)["ecarts"], {})
		self.assertEqual(avant, M.appliquer({}, d, S.TYPES[0]))
		self.assertEqual((d.entete, d.categories_caracteristiques), ("En-tête", "A"))
		self.assertEqual(json.loads(d.plans)["fiche"][0]["titre"], "Usage")
		nouveau = M.appliquer({}, d, MANUEL)
		self.assertNotEqual(ancien, nouveau)
		self.assertEqual(nouveau["format_manuel"]["id"], d.format_manuel)
		self.assertIn("qr_url", nouveau["mise_en_page"])

	def test_revision_et_refus_de_melange(self):
		for valeurs in (dict(modele="une_page"), dict(mise_en_page={"modele": "une_page"}, modele=""),
				dict(categories=["X"]), dict(entete="En-tête"), dict(type_document="autre")):
			with self.assertRaises(ValueError):
				F.normaliser({"nom": "Guide", "type_document": MANUEL, **valeurs})
		with self.assertRaises(ValueError):
			F.enregistrer({"actif": 0}, self.f["id"])
		with patch.object(frappe, "has_permission"):
			r = F.enregistrer({"actif": 0}, self.f["id"], type_document=MANUEL)
		self.assertEqual(r["format"]["version"], 2)
		self.assertEqual(r["format"]["type_document"], MANUEL)
		lignes = [frappe._dict(name="F · v1", nom="F", actif=1),
			frappe._dict(name="Guide · v1", nom="Guide", actif=1, type_document=MANUEL)]
		with patch.object(frappe, "get_list", return_value=lignes):
			self.assertEqual([x["nom"] for x in F.catalogue()], ["F"])
			self.assertEqual([x["nom"] for x in F.catalogue(type_document=MANUEL)], ["Guide"])

	def test_depart_rejouable(self):
		base = {"mises_en_page": {"manuel": {"taille_police": 12}, "fiche": {"modele": "une_page"}}}
		with patch.object(formats_manuel.service, "presentation_base", return_value=base), \
				patch.object(F, "version_suivante") as ajouter:
			F.dernier.side_effect = [None, self.f]
			formats_manuel.execute()
			formats_manuel.execute()
			ajouter.assert_called_once()
			f = F.normaliser(ajouter.call_args.args[0])
			self.assertEqual(len(f["plan"]), 7)
			self.assertEqual(f["mise_en_page"]["taille_police"], 12)
			self.assertEqual(f["modele"], "")
			self.assertEqual(F.valeurs_doc(frappe._dict(F.champs_doc(f))), f)
