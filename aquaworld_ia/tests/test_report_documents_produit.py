"""Report entre deux sites simulés, avec de vrais fichiers temporaires et les empreintes du studio."""

import copy
import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.documents_produit import marques
from aquaworld_ia.documents_produit import report as R
from aquaworld_ia.documents_produit import report_fichiers as F
from aquaworld_ia.documents_produit import structure as S
from aquaworld_ia.documents_produit import variantes as V
from aquaworld_ia.documents_produit.contexte import DOSSIER, DOCUMENT

D, P, AUTRE = "DPR-2026-00002", "DPR-2026-00007", "DPR-2026-00008"
V20, MERE, FILLE, SUIVANTE = ("DOC-P-2026-%05d" % n for n in (1, 17, 22, 24))
PDF, IMAGE = f"/private/files/{MERE}-fr.pdf", "/files/logo été.png"
LOGO = "/private/files/Marque seule.png"


def _version(nom=MERE, parent=P, article="AP-P", numero=5, **kw):
	ctx = {"article": {"name": article, "item_name": article}, "variantes": [], "images": [],
		"preuves": [], "correction_humaine": False}
	v = dict.fromkeys(R.VERSION)
	v.update(name=nom, dossier=parent, type_document=S.TYPES[0], titre=article, langue="fr", libelle_langue="Français",
		rtl=0, statut="Brouillon", numero=numero, contenu_json={"titre": article}, contexte_json=ctx)
	v.update(kw)
	v["empreinte_context"] = R._empreinte(v["contexte_json"])
	return v


def _dossier(nom, article):
	d = dict.fromkeys(R.CHAMPS)
	d.update(name=nom, article=article, titre=article, variantes=[], images=[], sources=[], progression=0)
	return frappe._dict(d)


class TestLiens(unittest.TestCase):
	def test_champs_json_vides_restant_du_texte(self):
		self.assertEqual(R._valeurs({"plans": {}, "mises_en_page": None}), {"plans": "{}", "mises_en_page": None})

	def test_mere_modele_et_adresses_des_deux_json(self):
		v = _version(FILLE, variante="Var", version_mere=MERE, source_fr=V20, pdf=PDF, source_latex=IMAGE)
		v["contexte_json"]["fiche_variante"] = {"mere": MERE, "variante_modele": V20}
		v["contexte_json"]["images"] = [{"image": IMAGE}]
		v["contenu_json"]["sections"] = [{"image": IMAGE}]
		v["empreinte_context"] = R._empreinte(v["contexte_json"])
		noms = {FILLE: "Nouvelle", V20: MERE, MERE: FILLE, P: AUTRE}
		x = R._version(v, {}, noms, {IMAGE: "/files/b.png", PDF: "/private/files/x.pdf"})
		self.assertEqual((x["dossier"], x["source_fr"], x["version_mere"]), (AUTRE, MERE, FILLE))
		self.assertEqual(x["contexte_json"]["fiche_variante"], {"mere": FILLE, "variante_modele": MERE})
		self.assertEqual(F.urls(x), {"/files/b.png", "/private/files/x.pdf"})
		self.assertEqual(x["empreinte_context"], S.empreinte({k: val for k, val in x["contexte_json"].items()
			if k not in ("preuves", "correction_humaine")}))
		self.assertNotEqual(v["empreinte_context"], x["empreinte_context"])
		self.assertEqual(v["pdf"], PDF)

	def test_empreinte_courante_et_variante_deja_perimee(self):
		info = {"name": "Var"}
		spec = V.base_specifiques(info, [], {}, modele=V20)
		base = V.base_variante(MERE, True, S.empreinte(spec))
		v = _version(FILLE, variante="Var", version_mere=MERE, empreinte_variante=S.empreinte(base))
		v["contexte_json"]["fiche_variante"] = dict(mere=MERE, variante_modele=V20, empreinte_specifiques=S.empreinte(spec))
		noms = {P: AUTRE, FILLE: "V", MERE: "M", V20: "exemple"}
		bases = {"Var": {"spec": spec, "fiche": base}}
		x = R._version(v, bases, noms, {})
		self.assertEqual(x["empreinte_variante"], V.empreinte_variante("M", True, info, [], {}, modele="exemple"))
		self.assertEqual(x["contexte_json"]["fiche_variante"]["empreinte_specifiques"],
			V.empreinte_specifiques(info, [], {}, modele="exemple"))
		v.update(empreinte_variante="ancienne", empreinte_context="périmé")
		v["contexte_json"]["fiche_variante"]["empreinte_specifiques"] = "ancienne"
		x = R._version(v, bases, noms, {})
		self.assertEqual((x["empreinte_variante"], x["empreinte_context"]), ("ancienne", "périmé"))
		self.assertEqual(x["contexte_json"]["fiche_variante"]["empreinte_specifiques"], "ancienne")

	def test_modele_et_message_sans_double_substitution(self):
		d = {"champs": dict(variante_modele=MERE, message_traitement=f"Terminé {MERE}, {FILLE}.")}
		x = R._dossier(d, {MERE: FILLE, FILLE: V20}, {})
		self.assertEqual(x["variante_modele"], FILLE)
		self.assertEqual(x["message_traitement"], f"Terminé {FILLE}, {V20}.")

	def test_diagnostic_du_studio_pour_une_variante_restant_sur_une_ancienne_mere(self):
		def diagnostic(v, mere_actuelle):
			ligne = dict(protegee=False, empreinte="actuelle", empreinte_specifiques="spec", photos=[], lues=0)
			plan = dict(lignes={"Var": ligne}, mere=frappe._dict(name=mere_actuelle, statut="Validé"))
			lecture = frappe._dict(R._valeurs(v), name=v["name"])
			with patch.object(V, "plan", return_value=plan), patch.object(frappe, "get_list", return_value=[lecture]):
				R.service.actualisations({}, [lecture], {})
			return lecture.a_actualiser, lecture.raison_actualisation

		v = _version(FILLE, variante="Var", version_mere=MERE, empreinte_variante="ancienne")
		v["contexte_json"]["fiche_variante"] = dict(mere=MERE, empreinte_specifiques="spec")
		x = R._version(v, {}, {P: AUTRE, FILLE: "V", MERE: "M"}, {})
		self.assertEqual(x["contexte_json"]["fiche_variante"]["mere"], "M")
		self.assertEqual(diagnostic(x, "M2"), (True, "nouvelle version de la fiche du produit"))
		self.assertEqual(diagnostic(x, "M2"), diagnostic(v, SUIVANTE))

	def test_ordre_et_refus_des_cycles_et_liens_hors_dossier(self):
		mere, fille = _version(), _version(FILLE, version_mere=MERE)
		d = {"name": P, "champs": _dossier(P, "AP-P"), "versions": [fille, mere], "etats": {MERE: {}, FILLE: {}}}
		self.assertEqual(R._ordre(d), [mere, fille])
		for ref in (V20, FILLE):
			mere["source_fr"] = ref
			with self.assertRaises(ValueError):
				R._ordre(d)

	def test_pas_de_rattachement_a_un_autre_dossier(self):
		with self.assertRaisesRegex(ValueError, "hors du lot"):
			F.rattachements([dict(name=P, versions=[])],
				{PDF: dict(dossier=P, liens=[[DOSSIER, AUTRE, "", "x"]])}, {P: "OK"})

	def test_anciennes_pieces_et_champs_preserves(self):
		d = {"name": P, "versions": [_version(pdf=PDF)]}
		f = {PDF: dict(dossier=P, prive=1, liens=[[DOCUMENT, MERE, "", "x"], [DOCUMENT, MERE, "pdf", "x"]])}
		self.assertEqual(F.rattachements([d], f, {MERE: "M"})[PDF],
			[(DOCUMENT, "M", "", "x"), (DOCUMENT, "M", "pdf", "x")])
		f[PDF]["prive"] = 0
		with self.assertRaisesRegex(ValueError, "privés"):
			F.rattachements([d], f, {MERE: "M"})


class TestReport(unittest.TestCase):
	"""La base cible contient la version 20 commune, un autre dossier à la place de P et une photo homonyme."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.racine = Path(tmp.name)
		self.paquet = self.racine / "lot"
		self.site = Mock(request=None, session=frappe._dict(user="Administrator"), local=frappe._dict(site="dev"),
			_dict=frappe._dict)
		self.articles = {"AP-M": frappe._dict(brand=""), "AP-P": frappe._dict(brand="")}
		self.site.get_site_path.side_effect = lambda *p: str(self.racine.joinpath(self.site.local.site, *p))
		for site in ("dev", "copie"):
			for rep in ("private", "public"):
				(self.racine / site / rep / "files").mkdir(parents=True)
		self.site.db.get_value.side_effect = self._lire
		self.site.db.exists.side_effect = lambda dt, n: dt == "Item" or n in self.tables[dt]
		self.site.get_all.side_effect = self._liste
		self.site.get_meta.side_effect = lambda dt: frappe._dict(autoname=("DPR" if dt == DOSSIER else "DOC-P") + "-.YYYY.-.#####")
		self.site.new_doc.side_effect = lambda dt: self._doc(dict(doctype=dt))
		self.site.get_doc.side_effect = self._doc
		self.callbacks = []
		self.site.db.after_rollback.add.side_effect = self.callbacks.append
		self.site.db.rollback.side_effect = self._annuler
		for p in (patch.object(R, "frappe", self.site), patch.object(F, "frappe", self.site),
				patch.object(marques.C, "article_lisible", side_effect=self.articles.__getitem__),
				patch.object(R.service, "dossier", side_effect=lambda n, *a: self._doc(self.tables[DOSSIER][n])),
				patch.object(R.service, "charger", side_effect=self._charger),
				patch("frappe.model.naming.has_custom_parser", return_value=None),
				patch("frappe.model.naming.now_datetime", return_value=datetime.datetime(2026, 12, 15))):
			p.start()
			self.addCleanup(p.stop)
		self.ecritures = 0
		self.diagnostic_incorrect = False
		self.series = {"DPR-2026-": 7, "DOC-P-2026-": 10}
		self.commun = frappe._dict(dict(R._valeurs(_version(V20, D, "AP-M", 20)), name=V20))
		self.tables = {DOSSIER: {D: _dossier(D, "AP-M"), P: _dossier(P, "AP-P")},
			DOCUMENT: {V20: self.commun}, "Comment": {}, "File": {}}
		self.tables[DOSSIER][D].consignes = "Nouvelles consignes"
		self.tables[DOSSIER][P].images = [dict(article="", image=IMAGE, legende="Vue")]
		self.tables[DOSSIER][P].message_traitement = f"Terminé {MERE}"
		self.tables[DOCUMENT][MERE] = frappe._dict(dict(R._valeurs(_version(pdf=PDF, statut="Validé")), name=MERE))
		self.tables["File"]["a"] = frappe._dict(file_url=PDF, file_name="fiche.pdf", attached_to_doctype=DOCUMENT,
			attached_to_name=MERE, attached_to_field="pdf", is_private=1, is_folder=0)
		F._chemin(PDF).write_bytes(b"PDF")
		F._chemin(IMAGE).write_bytes(b"photo")
		self.export = R.exporter(self.paquet, ["AP-P", "AP-M"])
		self.source = self.tables
		self.site.local.site = "copie"
		self.tables = {DOSSIER: {D: _dossier(D, "AP-M"), P: _dossier(P, "S-S25")},
			DOCUMENT: {V20: self.commun}, "Comment": {}, "File": {}, "Brand": {}}
		self.avant = copy.deepcopy(self.tables)
		F._chemin(IMAGE).write_bytes(b"autre")

	def _lire(self, dt, cible, champ="name", **opts):
		if dt == "Series":
			return self.series[cible]
		if dt == "Brand" and isinstance(champ, str):
			return self.tables[dt].get(cible, {}).get(champ)
		if isinstance(cible, dict):
			return next((r.get(champ) for r in self._liste(dt, cible)), None)
		return self.tables[dt].get(cible)

	def _liste(self, dt, filters, **opts):
		def satisfait(r, k, v):
			return r.get(k) in v[1] if isinstance(v, list) else r.get(k) == v
		return [r for r in self.tables[dt].values() if all(satisfait(r, k, v) for k, v in filters.items())]

	def _charger(self, nom):
		return {"dossier": self.tables[DOSSIER][nom],
			"documents": [dict(name=v.name, statut=v.statut, a_actualiser=self.diagnostic_incorrect)
			for v in self.tables[DOCUMENT].values() if v.dossier == nom], "contexte": {}}

	def _doc(self, valeurs, nom=None, **options):
		if nom:
			valeurs = self.tables[valeurs][nom]
		doc = frappe._dict(valeurs)
		dt = doc.get("doctype", DOSSIER)
		if dt == DOSSIER:
			for k in R.TABLES:
				doc.setdefault(k, [])
		doc.flags = frappe._dict()

		def sauvegarder(set_name=None):
			if dt == DOCUMENT:
				self.assertTrue(doc.flags.document_produit_interne)
				self.assertIn(doc.dossier, self.tables[DOSSIER])
				S.normaliser(json.loads(doc.contenu_json), json.loads(doc.contexte_json))
			if not doc.name:
				if dt in (DOSSIER, DOCUMENT):
					prefixe = "DPR-2026-" if dt == DOSSIER else "DOC-P-2026-"
					self.series[prefixe] += 1
					doc.name = prefixe + str(self.series[prefixe]).zfill(5)
				else:
					doc.name = set_name or str(self.ecritures)
				self.assertNotIn(doc.name, self.tables[dt])
			self.ecritures += 1
			self.tables[dt][doc.name] = frappe._dict({k: v for k, v in doc.items() if k not in ("save", "insert", "flags")})
			return doc

		doc.insert = doc.save = sauvegarder
		return doc

	def _annuler(self):
		self.tables = copy.deepcopy(self.avant)
		for f in self.callbacks:
			f()
		self.callbacks.clear()

	def _logos(self, eco=IMAGE, aqua=LOGO, marque_article="AquaJad"):
		"""Marque du dossier AP-P prioritaire, marque de l’article pour AP-M."""
		self.articles["AP-P"].brand = "Autre"
		self.articles["AP-M"].brand = marque_article
		self.source[DOSSIER][P].marque_document = "ecoPurium"
		self.source["Brand"] = {nom: frappe._dict(doctype="Brand", name=nom, image=image)
			for nom, image in (("ecoPurium", eco), ("AquaJad", aqua))}
		self.tables["Brand"] = {n: frappe._dict(b, image="") for n, b in self.source["Brand"].items()}
		self.avant = copy.deepcopy(self.tables)
		self.site.local.site = "dev"
		self.tables, cible = self.source, self.tables
		F._chemin(LOGO).write_bytes(b"logo")
		self.paquet = self.racine / "lot-marques"
		R.exporter(self.paquet, ["AP-P", "AP-M"])
		self.site.local.site = "copie"
		self.tables = cible

	def test_logo_partage_renomme_et_logo_hors_galerie_avant_diagnostic_puis_relance(self):
		self._logos()
		paquet = F.lire(self.paquet)
		self.assertEqual(set(paquet["fichiers"]), {PDF, IMAGE, LOGO})
		self.assertEqual((self.paquet / paquet["fichiers"][LOGO]["sha256"]).read_bytes(), b"logo")
		F._chemin(LOGO).write_bytes(b"logo")
		self.tables["Brand"]["AquaJad"].image = LOGO
		apercu = R.importer(self.paquet)
		self.assertEqual(apercu["logos"], {"ecoPurium": "logo à poser", "AquaJad": "logo identique"})
		self.assertEqual(self.ecritures, 0)
		self.assertFalse(self.tables["Brand"]["ecoPurium"].image)
		self.assertEqual(apercu["copies"], 2)
		verifier = R._verifier

		def diagnostic(*args):
			image = self.tables[DOSSIER][AUTRE].images[0]["image"]
			self.assertNotEqual(image, IMAGE)
			self.assertEqual(self.tables["Brand"]["ecoPurium"].image, image)
			self.assertEqual(F._chemin(image).read_bytes(), b"photo")
			pieces = self._liste("File", {"attached_to_doctype": "Brand"})
			self.assertEqual([(r.attached_to_name, r.attached_to_field, r.file_url) for r in pieces],
				[("ecoPurium", "image", image)])
			verifier(*args)

		with patch.object(R, "_verifier", side_effect=diagnostic) as controle:
			self.assertEqual(R.importer(self.paquet, 1), dict(apercu, applique=True))
			controle.assert_called_once()
		avant = self.ecritures
		relance = R.importer(self.paquet, 1)
		self.assertTrue(relance["deja_applique"])
		self.assertEqual(relance["logos"], dict.fromkeys(apercu["logos"], "logo identique"))
		self.assertEqual(self.ecritures, avant)

	def test_une_marque_deux_dossiers_un_seul_logo_prive_et_annulation(self):
		self._logos(eco=LOGO, marque_article="ecoPurium")
		bilan = R.importer(self.paquet, 1)
		self.assertEqual(bilan["logos"], {"ecoPurium": "logo à poser"})
		self.assertEqual(self.tables["Brand"]["ecoPurium"].image, LOGO)
		pieces = self._liste("File", {"file_url": LOGO})
		self.assertEqual([(r.attached_to_doctype, r.attached_to_field, r.is_private) for r in pieces],
			[("Brand", "image", 1)])
		self.site.db.rollback()
		self.assertEqual(self.tables, self.avant)
		self.assertFalse(F._chemin(LOGO).exists())

	def test_logo_identique_sous_un_autre_nom_sans_recopie(self):
		self._logos(eco=None)
		ancienne = "/private/files/existant.png"
		F._chemin(ancienne).write_bytes(b"logo")
		self.tables["Brand"]["AquaJad"].image = ancienne
		self.assertEqual(R.importer(self.paquet, 1)["logos"], {"AquaJad": "logo identique"})
		self.assertEqual(self.tables["Brand"]["AquaJad"].image, ancienne)
		self.assertFalse(F._chemin(LOGO).exists())
		self.assertFalse(self._liste("File", {"attached_to_doctype": "Brand"}))

	def test_logo_identique_sous_un_autre_nom_dans_le_contexte_de_version(self):
		mere = self.source[DOCUMENT][MERE]
		ctx = json.loads(mere.contexte_json)
		ctx["logo"] = LOGO
		mere.update(contexte_json=json.dumps(ctx), empreinte_context=R._empreinte(ctx))
		self._logos(eco=LOGO, aqua=None)
		ancienne = "/private/files/existant.png"
		F._chemin(ancienne).write_bytes(b"logo")
		self.tables["Brand"]["ecoPurium"].image = ancienne
		self.tables["File"]["logo"] = frappe._dict(file_url=ancienne, is_private=1, file_name="existant.png",
			attached_to_doctype="Brand", attached_to_name="ecoPurium", attached_to_field="image")
		bilan = R.importer(self.paquet, 1)
		v = self.tables[DOCUMENT][bilan["correspondance"][MERE]]
		self.assertEqual(json.loads(v.contexte_json)["logo"], ancienne)
		self.assertFalse(F._chemin(LOGO).exists())
		self.assertTrue(R.importer(self.paquet, 1)["deja_applique"])

	def test_rattachement_de_marque_preexistant_avec_autre_nom_de_fichier(self):
		self._logos(eco=LOGO, aqua=None)
		F._chemin(LOGO).write_bytes(b"logo")
		self.tables["File"]["ancien"] = frappe._dict(file_url=LOGO, is_private=1, file_name="ancien.png",
			attached_to_doctype="Brand", attached_to_name="ecoPurium", attached_to_field="image")
		R.importer(self.paquet, 1)
		self.assertEqual(self.tables["Brand"]["ecoPurium"].image, LOGO)
		self.assertEqual(len(self._liste("File", {"file_url": LOGO})), 1)

	def test_logo_absent_du_disque_md5_requis_et_disque_prioritaire(self):
		self._logos(eco=None)
		self.tables["Brand"]["AquaJad"].image = LOGO
		with self.assertRaisesRegex(ValueError, "AquaJad"):
			R.importer(self.paquet)
		self.tables["File"]["ancien"] = frappe._dict(file_url=LOGO, is_private=1, content_hash=F.get_content_hash(b"x"))
		with self.assertRaisesRegex(ValueError, "AquaJad"):
			R.importer(self.paquet)
		self.tables["File"]["bon"] = frappe._dict(file_url=LOGO, is_private=1, content_hash=F.get_content_hash(b"logo"))
		self.assertEqual(R.importer(self.paquet)["logos"], {"AquaJad": "logo identique"})
		F._chemin(LOGO).write_bytes(b"different")
		with self.assertRaisesRegex(ValueError, "AquaJad"):
			R.importer(self.paquet)
		self.assertEqual(self.ecritures, 0)

	def test_marque_absente_ou_autre_logo_refuse_tout_le_lot_avant_ecriture(self):
		self._logos()
		for absent in (False, True):
			with self.subTest(absent=absent):
				if absent:
					del self.tables["Brand"]["ecoPurium"]
				else:
					self.tables["Brand"]["ecoPurium"].image = IMAGE
				self.avant = copy.deepcopy(self.tables)
				for action in (0, 1):
					with self.assertRaisesRegex(ValueError, "ecoPurium"):
						R.importer(self.paquet, action)
				self.assertEqual(self.ecritures, 0)
				self.assertEqual(self.tables, self.avant)
				self.assertFalse(F._chemin(LOGO).exists())

	def test_sans_marque_ou_sans_logo_aucune_action(self):
		self._logos(eco="", marque_article="")
		self.tables["Brand"]["ecoPurium"].image = IMAGE
		self.assertEqual(R.importer(self.paquet, 1)["logos"], {})
		self.assertEqual(self.tables["Brand"]["ecoPurium"].image, IMAGE)
		self.assertFalse(self._liste("File", {"attached_to_doctype": "Brand"}))

	def test_marque_de_l_article_modifiee_depuis_apercu(self):
		self._logos()
		self.assertEqual(R.importer(self.paquet)["logos"]["AquaJad"], "logo à poser")
		self.articles["AP-M"].brand = "Autre"
		with self.assertRaisesRegex(ValueError, "AquaJad"):
			R.importer(self.paquet, 1)
		self.assertEqual(self.ecritures, 0)

	def test_export_prive_et_apercu_sans_ecriture(self):
		self.assertEqual(self.export["versions"], {"AP-M": 1, "AP-P": 1})
		self.assertEqual(self.paquet.stat().st_mode & 0o077, 0)
		apercu = R.importer(self.paquet)
		self.assertFalse(apercu["applique"])
		self.assertEqual(apercu["correspondance"], {D: D, V20: V20, P: AUTRE, MERE: "DOC-P-2026-00011"})
		self.assertEqual(self.ecritures, 0)
		self.assertEqual(self.tables, self.avant)
		self.assertEqual(self.series["DOC-P-2026-"], 10)
		self.assertFalse(list((self.racine / "copie/private/files").iterdir()))

	def test_collision_fusion_relance_et_version_suivante(self):
		resultat = R.importer(self.paquet, 1)
		self.assertTrue(resultat["applique"])
		self.assertEqual(self.tables[DOSSIER][P], self.avant[DOSSIER][P])
		self.assertEqual(self.tables[DOCUMENT][V20], self.commun)
		self.assertEqual(self.tables[DOSSIER][D].consignes, "Nouvelles consignes")
		nom = resultat["correspondance"][MERE]
		self.assertEqual(self.tables[DOSSIER][AUTRE].message_traitement, "Terminé " + nom)
		pdf = self.tables[DOCUMENT][nom].pdf
		self.assertEqual(F._chemin(pdf).read_bytes(), b"PDF")
		self.assertIn(nom, pdf)
		self.assertTrue(self._liste("File", {"file_url": pdf, "attached_to_name": nom, "is_private": 1}))
		self.assertEqual(F._chemin(IMAGE).read_bytes(), b"autre")
		self.assertEqual(F._chemin(self.tables[DOSSIER][AUTRE].images[0]["image"]).read_bytes(), b"photo")
		avant = self.ecritures
		self.assertTrue(R.importer(self.paquet, 1)["deja_applique"])
		self.assertEqual(self.ecritures, avant)
		p = F.lire(self.paquet)
		d = p["dossiers"][1]
		d["versions"].append(_version(SUIVANTE, numero=6, source_fr=MERE))
		d["etats"][SUIVANTE] = dict(statut="Brouillon", a_actualiser=False, raison_actualisation=None)
		(self.paquet / "report.json").write_text(json.dumps(p))
		suite = R.importer(self.paquet, 1)
		self.assertEqual(suite["correspondance"][MERE], nom)
		self.assertEqual(len(suite["versions_a_creer"]), 1)
		self.assertEqual(self.tables[DOCUMENT][suite["correspondance"][SUIVANTE]].source_fr, nom)

	def test_echec_final_annule_les_deux_dossiers_et_les_fichiers(self):
		self._logos()
		self.diagnostic_incorrect = True
		with self.assertRaisesRegex(ValueError, "Diagnostic"):
			R.importer(self.paquet, 1)
		self.site.db.rollback.assert_called_once()
		self.assertEqual(self.tables, self.avant)
		self.assertEqual(list((self.racine / "copie/private/files").iterdir()), [])
		self.assertEqual(list((self.racine / "copie/public/files").iterdir()), [F._chemin(IMAGE)])
		self.assertEqual(F._chemin(IMAGE).read_bytes(), b"autre")

	def test_conflit_sur_une_version_locale(self):
		self.commun.titre = "Version distincte"
		with self.assertRaisesRegex(ValueError, "Conflit"):
			R.importer(self.paquet)
		self.assertEqual(self.ecritures, 0)

	def _fiches_photo(self, *contenus):
		for i, contenu in enumerate(contenus):
			self.tables["File"][f"photo-{i}"] = frappe._dict(file_url=IMAGE, file_name=Path(IMAGE).name,
				is_private=0, attached_to_doctype="Item", attached_to_name="AP-M",
				content_hash=F.get_content_hash(contenu))

	def _adresse_photo(self):
		return F.adresses(self.paquet, F.lire(self.paquet)["fichiers"], {})[IMAGE]

	def test_photo_identique_malgre_les_anciens_md5(self):
		F._chemin(IMAGE).write_bytes(b"photo")
		self._fiches_photo(b"original", b"retouche")
		self.assertEqual(self._adresse_photo(), IMAGE)

	def test_photo_differente_renommee_meme_si_le_md5_correspond(self):
		self._fiches_photo(b"photo")
		self.assertTrue(self._adresse_photo().startswith("/files/report-"))

	def test_photo_absente_un_md5_concordant_suffit(self):
		F._chemin(IMAGE).unlink()
		self._fiches_photo(b"original", b"photo", b"retouche")
		self.assertEqual(self._adresse_photo(), IMAGE)

	def test_photo_absente_renommee_si_aucun_md5_ne_correspond(self):
		F._chemin(IMAGE).unlink()
		self.assertEqual(self._adresse_photo(), IMAGE)
		self._fiches_photo(b"original", b"retouche")
		self.assertTrue(self._adresse_photo().startswith("/files/report-"))

	def test_photo_identique_refusee_si_adresse_reservee_ou_fiche_incoherente(self):
		F._chemin(IMAGE).write_bytes(b"photo")
		sha = F._sha(F._chemin(IMAGE))
		md5 = F.get_content_hash(b"photo")
		self.assertFalse(F._disponible(IMAGE, sha, md5, {IMAGE}))
		fiche = frappe._dict(file_url=IMAGE, is_private=0, content_hash=md5)
		for ecart in ({"file_url": IMAGE.upper()}, {"is_private": 1}):
			lignes = [fiche, frappe._dict(fiche, **ecart)]
			with self.subTest(ecart=ecart), patch.object(self.site, "get_all", return_value=lignes):
				self.assertFalse(F._disponible(IMAGE, sha, md5, set()))

	def test_v20_commune_avec_deux_md5_pour_la_photo_article(self):
		paquet = F.lire(self.paquet)
		v = next(v for d in paquet["dossiers"] for v in d["versions"] if v["name"] == V20)
		v["contexte_json"]["article"]["image"] = IMAGE
		v["empreinte_context"] = R._empreinte(v["contexte_json"])
		self.commun.update(R._valeurs(v))
		(self.paquet / "report.json").write_text(json.dumps(paquet))
		F._chemin(IMAGE).write_bytes(b"photo")
		self._fiches_photo(b"original", b"photo")

		apercu = R.importer(self.paquet)
		self.assertEqual(apercu["correspondance"][V20], V20)
		self.assertEqual(apercu["versions_a_mettre_a_jour"], [])
		self.assertEqual(len(apercu["versions_a_creer"]), sum(self.export["versions"].values()) - 1)
		self.assertEqual(self.ecritures, 0)

	def test_fichier_absent_du_disque_sur_copie_de_base(self):
		F._chemin(IMAGE).unlink()
		existant = frappe._dict(file_url=IMAGE, file_name="logo été.png", is_private=0,
			attached_to_doctype="Item", attached_to_name="AP-P", content_hash=F.get_content_hash(b"photo"))
		self.tables["File"]["origine"] = existant
		self.avant = copy.deepcopy(self.tables)
		R.importer(self.paquet, 1)
		self.assertEqual(F._chemin(IMAGE).read_bytes(), b"photo")
		self.assertEqual(self._liste("File", {"file_url": IMAGE}), [existant])
		self.site.db.rollback()
		self.assertFalse(F._chemin(IMAGE).exists())
		self.assertEqual(self.tables["File"]["origine"], existant)

	def test_deux_fiches_file_identiques_partagent_les_octets_sans_se_multiplier(self):
		p = F.lire(self.paquet)
		p["fichiers"][PDF]["liens"] *= 2
		(self.paquet / "report.json").write_text(json.dumps(p))
		resultat = R.importer(self.paquet, 1)
		pieces = self._liste("File", {"attached_to_name": resultat["correspondance"][MERE]})
		self.assertEqual(len(pieces), 2)
		self.assertEqual(pieces[0].file_url, pieces[1].file_url)
		self.assertTrue(R.importer(self.paquet, 1)["deja_applique"])

	def test_recu_rattache_a_un_autre_dossier(self):
		R.importer(self.paquet, 1)
		temoin = next(c for c in self.tables["Comment"].values() if c.reference_name == AUTRE)
		temoin.reference_name = P
		with self.assertRaisesRegex(ValueError, "destination a changé"):
			R.importer(self.paquet)

	def test_validation_native_qui_modifie_un_champ_annule_le_lot(self):
		charger = self._charger

		def changement(nom):
			lecture = charger(nom)
			lecture["dossier"].titre = "titre inattendu"
			return lecture

		with patch.object(R.service, "charger", side_effect=changement), self.assertRaisesRegex(ValueError, "titre"):
			R.importer(self.paquet, 1)
		self.assertEqual(self.tables, self.avant)

	def test_empreinte_incorrecte_avant_apercu_ou_ecriture(self):
		(self.paquet / F.lire(self.paquet)["fichiers"][PDF]["sha256"]).write_bytes(b"alteration")
		for action in (0, 1):
			with self.assertRaisesRegex(ValueError, "SHA-256"):
				R.importer(self.paquet, action)
		self.assertEqual(self.ecritures, 0)

	def test_adresse_interdite_ou_lien_symbolique(self):
		for url in ("/files/../x", "/files/%2e%2e%2fx", "/private/files//x", "https://exemple.invalid/image"):
			with self.assertRaises(ValueError):
				F._chemin(url)
		F._chemin(PDF).symlink_to(F._chemin(IMAGE))
		with self.assertRaises(ValueError):
			F._chemin(PDF)

	def test_confidentialite_et_manifeste_incomplet(self):
		p = F.lire(self.paquet)
		p["fichiers"][PDF]["prive"] = 0
		(self.paquet / "report.json").write_text(json.dumps(p))
		with self.assertRaisesRegex(ValueError, "Confidentialité"):
			R.importer(self.paquet)
		del p["fichiers"][PDF]
		(self.paquet / "report.json").write_text(json.dumps(p))
		with self.assertRaisesRegex(ValueError, "manque"):
			R.importer(self.paquet)

	def test_application_explicite_et_locale_seulement(self):
		with self.assertRaises(ValueError):
			R.importer(self.paquet, "oui")
		self.site.session.user = "Guest"
		with self.assertRaises(PermissionError):
			R.importer(self.paquet, 1)
		self.assertEqual(self.ecritures, 0)
