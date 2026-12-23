"""Modèle « Fiche 1 page » (demande du 23/12/2026 : « un autre modèle qui peut avoir des fiches techniques comme
ça » — la fiche S-S25 composée avec ChatGPT —, puis « exactement le même rendu, juste ajoute le sigle en bas », et
enfin, à la vue du premier rendu : « le sigle Aqua World en léger derrière toute la fiche technique »).

Les cotes attendues dans `TestRenduIdentique` sont celles relevées sur le PDF d'origine, en points."""

import datetime
import io
import re
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from aquaworld_ia.documents_produit import latex as L
from aquaworld_ia.documents_produit import mise_en_page as M
from aquaworld_ia.documents_produit import structure as S
from aquaworld_ia.documents_produit import traitement as T
from aquaworld_ia.documents_produit import une_page as UP
from aquaworld_ia.documents_produit import variantes as V
from aquaworld_ia.tests.test_documents_produit import contenu_simple, contexte_simple
from aquaworld_ia.tests.test_fiches_variantes import contenu_mere, contexte_mere, specificites

APPLICATIONS = ("Dans les logements, les immeubles collectifs et les hôtels, l’adoucissement limite le tartre dans les circuits d’eau chaude. "
	"En blanchisserie et dans l’industrie, il peut servir à préparer l’eau de lavage ou de rinçage. Vérifiez que votre installation "
	"accepte les pastilles et que la qualité du sel répond aux exigences du procédé.")
RUBRIQUES = (
	("Applications", APPLICATIONS),
	("Régénération de la résine", "La résine retient les ions calcium et magnésium responsables de la dureté de l’eau. Pendant la régénération, les ions "
		"sodium de la saumure prennent leur place. Le rinçage évacue le calcium, le magnésium et l’excès de sel. La résine peut alors reprendre son rôle."),
	("Remplissage du bac à sel", "Vérifiez régulièrement le niveau de sel. Avant que le bac ne soit vide, versez les pastilles dans le compartiment à sel "
		"en respectant le niveau indiqué dans la notice de l’adoucisseur."),
	("Consommation et autonomie", "La consommation dépend de la dureté de l’eau, du volume traité et des réglages de l’appareil. À dose fixe, estimez le "
		"nombre de cycles par sac en divisant 25 kg par la masse de sel utilisée à chaque régénération, en kg."),
	("Stockage et précautions", "Gardez le sac au frais et au sec. Refermez-le après usage pour protéger les pastilles de l’humidité et éviter qu’elles ne "
		"s’agglomèrent."),
)
CARACTERISTIQUES = (
	("Composition et pureté", "Composé", "Chlorure de sodium"), ("Composition et pureté", "Formule chimique", "NaCl"),
	("Composition et pureté", "Pureté déclarée", "> 99,4 %"), ("Composition et pureté", "Norme indiquée sur le sac", "EN 973A"),
	("Format et conditionnement", "Forme", "Pastilles bombées"), ("Format et conditionnement", "Dimensions par pastille", "12 × 24 mm"),
	("Format et conditionnement", "Masse par pastille", "10 g"), ("Format et conditionnement", "Conditionnement", "Sac de 25 kg"),
)
SITE = "https://www.aquaworldservicing.com/produit/sel-adoucisseur-25kg/"


def contexte_sel(**mise_en_page):
	return {"article": {"name": "S-S25", "item_name": "Sel pour adoucisseur – Sac de 25 kg", "brand": "", "attributs": []}, "variantes": [],
		"images": [], "sources": [], "consignes": "", "logo": "",
		"mise_en_page": M.normaliser({"modele": "une_page", "qr_url": SITE, "qr_legende": "Voir le produit en ligne", **mise_en_page})}


def contenu_sel(ctx=None, **autres):
	ctx = ctx or contexte_sel()
	return S.normaliser({
		"titre": "AQUA soft", "sous_titre": "Sel régénérant en pastilles",
		"resume": "Les pastilles se dissolvent dans le bac à sel pour former la saumure qui régénère la résine de votre adoucisseur d’eau.",
		"points_cles": ["Sac de 25 kg", "NaCl > 99,4 %", "EN 973A"],
		"sections": [{"titre": a, "texte": b, "article": "", "source": "Article S-S25"} for a, b in RUBRIQUES],
		"caracteristiques": [{"nom": n, "valeur": v, "unite": "", "article": "", "source": "Article S-S25", "categorie": c} for c, n, v in CARACTERISTIQUES],
		"points_a_verifier": [], **autres}, ctx)


def png(largeur, hauteur, couleur="white"):
	b = io.BytesIO()
	Image.new("RGB", (largeur, hauteur), couleur).save(b, "PNG")
	return b.getvalue()


class TestReglage(unittest.TestCase):
	def test_la_fiche_detaillee_reste_le_defaut_et_ne_s_enregistre_pas(self):
		self.assertNotIn("modele", M.normaliser())
		self.assertEqual(M.normaliser({"modele": ""}), M.normaliser())
		self.assertEqual(M.normaliser({"modele": "une_page"})["modele"], "une_page")
		self.assertEqual({k: v for k, v in M.normaliser({"modele": "une_page"}).items() if k != "modele"}, M.normaliser())

	def test_modele_inconnu_refuse(self):
		for invalide in ("deux_pages", 1, "Une_page"):
			with self.subTest(invalide=invalide), self.assertRaises(ValueError):
				M.normaliser({"modele": invalide})

	def test_le_manuel_n_a_pas_de_modele(self):
		self.assertEqual(M.configuration('{"fiche": {"modele": "une_page"}}')["fiche"]["modele"], "une_page")
		with self.assertRaisesRegex(ValueError, "fiche technique"):
			M.configuration({"manuel": {"modele": "une_page"}})

	def test_le_modele_suit_la_mise_en_page_de_base_et_le_dossier(self):
		self.assertEqual(M.de_base({"modele": "une_page", "qr_url": SITE})["modele"], "une_page")
		self.assertEqual(M.pour_document({"mises_en_page": '{"fiche": {"modele": "une_page"}}'}, "Fiche technique")["modele"], "une_page")
		self.assertNotIn("modele", M.pour_document({"mises_en_page": '{"fiche": {"modele": "une_page"}}'}, "Manuel d'utilisation"))

	def test_polices_du_modele_livrees_et_proposees(self):
		for cle, famille in (("inter", "Inter"), ("manrope", "Manrope")):
			self.assertEqual(L.POLICES_LIVREES[cle], famille)
			self.assertIn(cle, M.POLICES)
			self.assertIn(cle, L.POLICES_LIBELLES)
			self.assertTrue((L.DOSSIER_POLICES / f"{famille}-Regular.ttf").is_file() and (L.DOSSIER_POLICES / f"{famille}-Bold.ttf").is_file())
		self.assertIn("Kerning=Off", L.police_fontspec("inter", options=("Kerning=Off",)))
		self.assertNotIn("Kerning", L.police_fontspec("inter"))


class TestContenu(unittest.TestCase):
	def test_sous_titre_et_points_cles_n_existent_que_remplis(self):
		ctx = contexte_simple()
		sans = contenu_simple(ctx)
		self.assertNotIn("sous_titre", sans)
		self.assertNotIn("points_cles", sans)
		vides = S.normaliser({**sans, "sous_titre": "  ", "points_cles": ["", "  "]}, ctx)
		self.assertEqual(S.empreinte(vides), S.empreinte(sans), "une version d'avant garde son empreinte")
		avec = S.normaliser({**sans, "sous_titre": " Sel  régénérant ", "points_cles": ["Sac de 25 kg", " NaCl  > 99,4 % "]}, ctx)
		self.assertEqual((avec["sous_titre"], avec["points_cles"]), ("Sel régénérant", ["Sac de 25 kg", "NaCl > 99,4 %"]))
		self.assertEqual(S.normaliser(avec, ctx), avec, "stable d'un enregistrement à l'autre")

	def test_limites(self):
		ctx, base = contexte_simple(), contenu_simple()
		for invalide in ({"points_cles": ["a", "b", "c", "d", "e"]}, {"points_cles": ["x" * 61]}, {"points_cles": "Sac de 25 kg"},
				{"points_cles": [25]}, {"sous_titre": "x" * 121}, {"sous_titre": 3}):
			with self.subTest(invalide=invalide), self.assertRaises(ValueError):
				S.normaliser({**base, **invalide}, ctx)

	def test_reponse_de_l_ia_ramenee_aux_limites(self):
		data = S.depuis_ia({"titre": "T", "sous_titre": None, "points_cles": ["Sac de 25 kg", {"texte": "EN 973A"}, "x" * 80, 12, "a", "b", "c"]})
		self.assertEqual(data["sous_titre"], "")
		self.assertEqual(data["points_cles"], ["Sac de 25 kg", "EN 973A", "12", "a"])

	def test_traduits_avec_le_reste(self):
		chemins = S.champs_traduisibles(contenu_sel())
		self.assertIn(("sous_titre",), chemins)
		self.assertEqual([c for c in chemins if c[0] == "points_cles"], [("points_cles", 0), ("points_cles", 1), ("points_cles", 2)])
		self.assertFalse([c for c in S.champs_traduisibles(contenu_simple()) if c[0] in ("sous_titre", "points_cles")])

	def test_fiche_de_variante_herite_du_sous_titre_pas_des_points_cles(self):
		ctx_mere = contexte_mere()
		mere = S.normaliser({**contenu_mere(ctx_mere), "sous_titre": "Fontaine à eau", "points_cles": ["75 GPD"]}, ctx_mere)
		ctx = V.contexte_variante(ctx_mere, ctx_mere["variantes"][1], [], "DOC-1", "emp")
		derivee = V.deriver(mere, ctx, specificites())
		self.assertEqual(derivee["sous_titre"], "Fontaine à eau")
		self.assertNotIn("points_cles", derivee, "un point clé du produit peut être faux pour ce modèle")
		# Ce qui a été saisi sur la fiche de la variante lui reste quand elle est actualisée.
		saisie = S.normaliser({**derivee, "sous_titre": "Fontaine sans débit", "points_cles": ["Sans débitmètre"]}, ctx)
		reprise = {**specificites(), **{k: v for k, v in V.reprendre_specificites(saisie, "FF-ND", ctx).items() if k in ("sous_titre", "points_cles")}}
		actualisee = V.deriver(mere, ctx, reprise)
		self.assertEqual((actualisee["sous_titre"], actualisee["points_cles"]), ("Fontaine sans débit", ["Sans débitmètre"]))


class TestMiseEnPlace(unittest.TestCase):
	"""Les choix calculés ici, sans TeX : coupes de ligne, taille du titre, colonnes, tableaux, cotes."""

	def test_largeurs_du_pdf_d_origine(self):
		self.assertAlmostEqual(UP.largeur("AQUA soft", 32, "Manrope-Bold.ttf"), 159.5, delta=0.2)
		self.assertAlmostEqual(UP.largeur("Les pastilles se dissolvent dans le bac à sel pour", 11.1), 254.8, delta=0.1)
		self.assertAlmostEqual(UP.largeur("Sac de 25 kg", 11, "Inter-Bold.ttf"), 68.5, delta=0.1)

	def test_coupes_de_ligne_du_pdf_d_origine(self):
		self.assertEqual(UP.couper(APPLICATIONS, 10.1, UP.COLONNE), [
			"Dans les logements, les immeubles collectifs et les", "hôtels, l’adoucissement limite le tartre dans les",
			"circuits d’eau chaude. En blanchisserie et dans", "l’industrie, il peut servir à préparer l’eau de lavage",
			"ou de rinçage. Vérifiez que votre installation", "accepte les pastilles et que la qualité du sel", "répond aux exigences du procédé."])
		self.assertEqual(UP.couper(contenu_sel()["resume"], 11.1, UP.INTRO), ["Les pastilles se dissolvent dans le bac à sel pour",
			"former la saumure qui régénère la résine de votre", "adoucisseur d’eau."])
		self.assertEqual([UP.lignes_rubrique({"texte": t}) for _titre, t in RUBRIQUES], [7, 6, 4, 5, 3])
		self.assertEqual(UP.couper("", 10, 100), [])
		self.assertEqual(UP.couper("unmotbeaucouptroplongpourlacolonne suite", 10, 40), ["unmotbeaucouptroplongpourlacolonne", "suite"])

	def test_sans_la_police_une_estimation_prudente(self):
		with patch.object(UP, "_avances", return_value=None):
			self.assertAlmostEqual(UP.largeur("abcd", 10), 22.4)
			self.assertGreaterEqual(UP.lignes(APPLICATIONS, 10.1, UP.COLONNE), 7)

	def test_taille_du_titre(self):
		self.assertEqual(UP.taille_titre("AQUA soft"), 32)
		self.assertEqual(UP.taille_titre("Osmoseur compact"), 32)
		moyen, long_ = UP.taille_titre("Sel pour adoucisseur – Sac de 25 kg"), UP.taille_titre("Osmoseur domestique cinq étapes avec pompe de surpression et réservoir")
		self.assertTrue(32 > moyen >= long_ >= 18)
		self.assertLessEqual(UP.lignes("Sel pour adoucisseur – Sac de 25 kg", moyen, UP.TEXTE_TETE, "Manrope-Bold.ttf"), 2)
		self.assertEqual(UP.taille_titre("x" * 300), 18)

	def test_titre_sans_la_reference_deja_ecrite_au_dessus(self):
		self.assertEqual(UP.titre_affiche("S-S25 — Sel pour adoucisseur – Sac de 25 kg", "S-S25"), "Sel pour adoucisseur – Sac de 25 kg")
		self.assertEqual(UP.titre_affiche("s-s25 : Sel", "S-S25"), "Sel")
		self.assertEqual(UP.titre_affiche("AQUA soft", "S-S25"), "AQUA soft")
		self.assertEqual(UP.titre_affiche("S-S25", "S-S25"), "S-S25")
		self.assertEqual(UP.titre_affiche("S-S250 Sel", "S-S25"), "S-S250 Sel", "une autre référence qui commence pareil")

	def test_rubriques_reparties_comme_dans_le_pdf_d_origine(self):
		sections = [{"titre": a, "texte": b} for a, b in RUBRIQUES]
		ecarts = [UP.ecart_rubrique(s) for s in sections]
		self.assertEqual(UP.repartir([UP.hauteur_rubrique(s) for s in sections], ecarts), 2)
		# D'un titre au suivant : 98 points après une rubrique de 4 lignes, 114 après 5 lignes (colonne de droite).
		self.assertAlmostEqual(UP.hauteur_rubrique(sections[2]) + ecarts[2], 98, delta=0.1)
		self.assertAlmostEqual(UP.hauteur_rubrique(sections[3]) + ecarts[3], 114, delta=0.1)
		self.assertEqual((UP.repartir([]), UP.repartir([50]), UP.repartir([50, 50]), UP.repartir([10, 10, 100])), (0, 1, 1, 2))

	def test_sous_titres_et_paragraphes_d_une_rubrique(self):
		self.assertEqual(UP.paragraphes("Un.\n\nDeux  mots.\n## Entretien\nTrois."), [("texte", "Un."), ("texte", "Deux mots."), ("titre", "Entretien"), ("texte", "Trois.")])

	def test_tableaux_par_categorie(self):
		c = contenu_sel()
		t = UP.tableaux(c["caracteristiques"], c["libelles"])
		self.assertEqual([(titre, len(lignes)) for titre, lignes in t], [("Composition et pureté", 4), ("Format et conditionnement", 4)])
		self.assertEqual(t[0][1][2], ("Pureté déclarée", "> 99,4 %"))
		# Une seule catégorie (ou aucune) : deux moitiés, la seconde sans titre.
		sans = [{**x, "categorie": ""} for x in c["caracteristiques"][:5]]
		self.assertEqual([(titre, len(lignes)) for titre, lignes in UP.tableaux(sans, c["libelles"])], [(c["libelles"]["caracteristiques"], 3), ("", 2)])
		# Des lignes sans catégorie à côté d'une catégorie : « Autres caractéristiques ».
		mixte = [c["caracteristiques"][0], {**c["caracteristiques"][1], "categorie": ""}]
		self.assertEqual([titre for titre, _l in UP.tableaux(mixte, c["libelles"])], ["Composition et pureté", c["libelles"]["autres"]])
		self.assertEqual(UP.tableaux([], c["libelles"]), [])
		# Une caractéristique propre à une variante garde sa référence sur la fiche du produit, pas sur la sienne.
		portee = [{"nom": "Débit", "valeur": "75", "unite": "GPD", "article": "TEST-P-V", "source": ""}]
		self.assertEqual(UP.tableaux(portee, c["libelles"], reference="TEST-P")[0][1][0][0], "Débit — TEST-P-V")
		self.assertEqual(UP.tableaux(portee, c["libelles"], reference="TEST-P-V")[0][1][0][0], "Débit")

	def test_cotes_de_la_page_avec_l_en_tete_officiel(self):
		g = UP.geometrie({"haut": {"fichier": "h.png", "largeur": 174.0, "hauteur": 17.1, "rapport": 97 / 987, "align": "Center"},
			"bas": {"fichier": "b.png", "largeur": 174.0, "hauteur": 9.0, "rapport": 51 / 987}})
		self.assertAlmostEqual(g["contenu_haut"], 79.0, delta=0.05)
		self.assertAlmostEqual(g["filet"], 733.0, delta=0.05)
		self.assertAlmostEqual(g["bas_y"], 795.0, delta=0.05)
		self.assertAlmostEqual(g["contenu_bas"], 724.0, delta=0.05)
		self.assertAlmostEqual(g["haut"]["largeur"], 517.28, delta=0.01)
		sans = UP.geometrie()
		self.assertEqual((sans["haut"], sans["bas"], sans["contenu_haut"]), (None, None, 39.0))
		self.assertAlmostEqual(sans["filet"], 841.89 - 20.16 - 62, delta=0.01)
		# Un petit bandeau (logo seul) garde sa taille relative au lieu d'être étiré sur toute la largeur.
		self.assertAlmostEqual(UP.geometrie({"haut": {"fichier": "h.png", "largeur": 60.0, "hauteur": 20.0, "align": "Left"}})["haut"]["largeur"], 60 * 517.28 / 174, delta=0.01)

	def test_domaine_du_site(self):
		self.assertEqual(UP.domaine(SITE), "aquaworldservicing.com")
		self.assertEqual(UP.domaine("http://Boutique.exemple.tn:8080/p?a=1"), "boutique.exemple.tn")
		self.assertEqual(UP.domaine("pas un lien"), "")

	def test_quand_le_modele_s_applique(self):
		une_page = {"modele": "une_page"}
		self.assertTrue(UP.demande(une_page) and UP.compose(une_page, "fr") and UP.compose(une_page, "en-GB") and UP.compose(une_page, "ru"))
		self.assertFalse(UP.compose(une_page, "ar", True) or UP.compose(une_page, "zh") or UP.compose(une_page, "fr", True))
		self.assertFalse(UP.demande({}) or UP.demande(None) or UP.compose({}, "fr"))

	def test_alerte(self):
		une_page = {"modele": "une_page"}
		self.assertEqual(UP.alerte({}, "fr", False, 3), "")
		self.assertEqual(UP.alerte(une_page, "fr", False, 1), "")
		self.assertIn("2 pages", UP.alerte(une_page, "fr", False, 2))
		self.assertIn("fiche détaillée", UP.alerte(une_page, "ar", True, 1))


class TestSource(unittest.TestCase):
	def source(self, contenu=None, ctx=None, **options):
		ctx = ctx or contexte_sel()
		options.setdefault("date", datetime.date(2026, 12, 23))
		options.setdefault("assets", {"qr": "images/qr.png", "filigrane": "images/filigrane.png"})
		return UP.source(contenu or contenu_sel(ctx), ctx, **options)

	def test_ce_que_la_page_porte(self):
		tex = self.source()
		for attendu in ("FICHE TECHNIQUE", "S-S25", "AQUA soft", "Sel régénérant en pastilles", r"\mbox{Sac de 25 kg}\dpsep \mbox{NaCl > 99,4 \%}",
				"Composition et pureté", "Format et conditionnement", "Stockage et précautions", "Voir le produit en ligne", "aquaworldservicing.com",
				"Brouillon", "23.12.2026", "Données produit issues du catalogue Aqua World, réf. S-S25", "images/filigrane.png", "images/qr.png", "Kerning=Off"):
			self.assertIn(attendu, tex, attendu)
		self.assertNotIn(r"\setRTL", tex)
		self.assertNotIn("images/image-0.png", tex, "sans photo, pas d'image")
		self.assertEqual(tex.count(r"\begin{document}"), 1)

	def test_etat_du_document(self):
		self.assertIn("Version 7", self.source(numero=7, valide=True))
		self.assertNotIn("Brouillon", self.source(numero=7, valide=True))
		self.assertIn("Draft", self.source(langue="en"))
		self.assertIn("TECHNICAL DATA SHEET", self.source(langue="en"))
		self.assertIn("Draft", self.source(langue="sv"), "une langue sans texte propre lit l'anglais")

	def test_sigle_en_filigrane_derriere_toute_la_page(self):
		tex = self.source()
		# Posé en fond de chaque page, avant l'en-tête et le pied ; le contenu en mode « produit » le laisse voir.
		self.assertIn(r"\AddToShipoutPictureBG{\AWnormal\AtPageCenter{\makebox(0,0){\AWimage[width=0.60\paperwidth]{images/filigrane.png}}}\AWproduit}", tex)
		self.assertLess(tex.index("images/filigrane.png"), tex.index(r"\AtPageUpperLeft"))
		self.assertIn("/BM /Multiply", tex)
		# Largeur et inclinaison : celles du réglage « Logo en filigrane » du dossier, même s'il n'est pas coché.
		ctx = contexte_sel(filigrane_largeur=85, filigrane_rotation=30)
		tex = self.source(ctx=ctx)
		self.assertIn(r"\rotatebox[origin=c]{30}{\AWimage[width=0.85\paperwidth]{images/filigrane.png}}", tex)

	def test_sans_qr_ni_filigrane_ni_points_cles(self):
		ctx = contexte_sel(qr_url="")
		tex = self.source(contenu_sel(ctx, points_cles=[], sous_titre=""), ctx, assets={})
		for absent in (r"\href", "images/qr.png", "images/filigrane.png", "AWproduit", r"\dpsep ", "Voir le produit en ligne"):
			self.assertNotIn(absent, tex, absent)
		self.assertIn("Brouillon", tex)

	def test_photo_et_bandeaux(self):
		tex = self.source(assets={"images": ["images/image-0.png"], "entete": {
			"haut": {"fichier": "images/entete-haut.png", "largeur": 174.0, "hauteur": 17.1, "rapport": 97 / 987, "align": "Center"},
			"bas": {"fichier": "images/entete-bas.png", "largeur": 174.0, "hauteur": 9.0, "rapport": 51 / 987, "align": "Center"}}})
		self.assertIn("top=79bp", tex)
		self.assertIn(r"keepaspectratio]{images/image-0.png}", tex)
		self.assertIn("{images/entete-haut.png}", tex)
		self.assertIn("{images/entete-bas.png}", tex)

	def test_fiche_d_une_variante_porte_sa_reference(self):
		ctx = {**contexte_simple(), "variante": "TEST-P-V", "mise_en_page": {"modele": "une_page"}}
		contenu = S.normaliser({**contenu_simple(ctx), "titre": "TEST-P-V — Osmoseur avec membrane Vontron"}, ctx)
		tex = self.source(contenu, ctx)
		self.assertIn(r"/\hskip10.66bp TEST-P-V}", tex)
		self.assertIn("réf. TEST-P-V", tex)
		self.assertIn("{Osmoseur avec membrane", tex)
		self.assertNotIn("{TEST-P-V — Osmoseur", tex)

	def test_les_points_a_verifier_ne_sont_pas_imprimes(self):
		ctx = contexte_sel()
		tex = self.source(contenu_sel(ctx, points_a_verifier=["Faire confirmer la masse des pastilles."]), ctx)
		self.assertNotIn("Faire confirmer", tex)

	def test_consigne_de_redaction(self):
		for mot in ("UNE SEULE page", "sous_titre", "points_cles", "DEUX catégories"):
			self.assertIn(mot, UP.CONSIGNE)


class TestEcran(unittest.TestCase):
	"""Le réglage « Modèle » de l'étape Présenter ne doit pas être pris pour la liste « Variante modèle » de l'étape
	Préparer (23/12/2026 : même classe « dp-modele », l'enregistrement envoyait « une_page » comme variante modèle —
	« Impossible de trouver Variante modèle: une_page » — et, en fiche détaillée, une variante modèle vide)."""

	JS = (Path(__file__).resolve().parents[1] / "aquaworld_ia" / "page" / "documents_produit" / "documents_produit.js").read_text()

	def test_le_modele_de_fiche_a_son_propre_nom(self):
		self.assertEqual(len(re.findall(r'class="[^"]*\bdp-modele(?![\w-])', self.JS)), 1, "une seule liste « dp-modele » : la variante modèle")
		self.assertEqual(len(re.findall(r'class="[^"]*\bdp-modele-fiche(?![\w-])', self.JS)), 1)
		self.assertIn('<select id="dp-modele" class="form-control dp-modele">', self.JS)

	def test_l_enregistrement_lit_la_variante_modele_par_son_identifiant(self):
		(ligne,) = [l for l in self.JS.split("\n") if "variante_modele:" in l and "consignes_variantes:" in l]
		self.assertIn("select#dp-modele", ligne)
		self.assertNotIn("'.dp-modele'", ligne)


class TestRedaction(unittest.TestCase):
	"""L'IA écrit court quand le DOSSIER a choisi la fiche 1 page : le contexte de rédaction ne porte pas la mise en
	page (elle n'entre dans le contexte de la version qu'après), c'est donc dans le dossier qu'elle se lit."""

	REPONSE = {"titre": "Sel", "sous_titre": "Sel régénérant en pastilles", "points_cles": ["Sac de 25 kg", "EN 973A"], "resume": "Un produit.",
		"sections": [{"titre": "Utilisation", "texte": "Texte.", "article": "", "source": "Article TEST-P"}],
		"caracteristiques": [{"nom": "Masse", "valeur": "25", "unite": "kg", "article": "", "source": "Article TEST-P", "categorie": ""}], "points_a_verifier": []}

	def rediger(self, mises_en_page, genre="Fiche technique", ctx=None):
		dossier = type("D", (), {"name": "DPR-TEST", "categories_caracteristiques": "", "mises_en_page": mises_en_page})()
		with patch.object(T, "chat_json", return_value=dict(self.REPONSE)) as chat, patch("aquaworld_ia.ia.client.reglages", return_value={}):
			contenu = T.generer(dossier, genre, ctx or contexte_simple())
		return contenu, chat.call_args.args[0]

	def test_la_consigne_part_quand_le_dossier_a_choisi_la_fiche_1_page(self):
		contenu, systeme = self.rediger('{"fiche": {"modele": "une_page"}}')
		self.assertIn(UP.CONSIGNE, systeme)
		self.assertEqual((contenu["sous_titre"], contenu["points_cles"]), ("Sel régénérant en pastilles", ["Sac de 25 kg", "EN 973A"]))
		self.assertNotIn("mise_en_page", contexte_simple(), "le contexte de rédaction ne porte pas la mise en page")

	def test_pas_de_consigne_pour_la_fiche_detaillee_ni_pour_le_manuel(self):
		for mises_en_page, genre in ((None, "Fiche technique"), ("", "Fiche technique"), ('{"fiche": {"largeur_photo": 40}}', "Fiche technique"),
				('{"fiche": {"modele": "une_page"}}', "Manuel d'utilisation"), ("{pas du json", "Fiche technique")):
			with self.subTest(mises_en_page=mises_en_page, genre=genre):
				self.assertNotIn(UP.CONSIGNE, self.rediger(mises_en_page, genre)[1])

	def test_dossier_frappe_dictionnaire_ou_absent(self):
		une_page = {"mises_en_page": '{"fiche": {"modele": "une_page"}}'}
		self.assertTrue(T.fiche_une_page(une_page, "Fiche technique", {}))                          # un document Frappe se lit par .get
		self.assertFalse(T.fiche_une_page(None, "Fiche technique", {}))
		self.assertTrue(T.fiche_une_page(None, "Fiche technique", {"mise_en_page": {"modele": "une_page"}}))
		self.assertFalse(T.fiche_une_page(une_page, "Manuel d'utilisation", {}))


@unittest.skipUnless(shutil.which("xelatex"), "XeLaTeX requis")
class TestRenduIdentique(unittest.TestCase):
	"""La fiche S-S25 recomposée : chaque ligne à la place qu'elle a dans le PDF d'origine, à 0,3 point près."""

	FICHIERS = {"images/entete-haut.png": png(987, 97), "images/entete-bas.png": png(987, 51), "images/image-0.png": png(400, 400, "lightblue"),
		"images/qr.png": png(370, 370, "black"), "images/filigrane.png": png(400, 300, "#EAF4FB")}
	ASSETS = {"images": ["images/image-0.png"], "qr": "images/qr.png", "filigrane": "images/filigrane.png", "entete": {
		"haut": {"fichier": "images/entete-haut.png", "largeur": 174.0, "hauteur": 17.1, "rapport": 97 / 987, "align": "Center"},
		"bas": {"fichier": "images/entete-bas.png", "largeur": 174.0, "hauteur": 9.0, "rapport": 51 / 987, "align": "Center"}}}

	def composer(self, contenu=None, ctx=None, assets=None, **options):
		import pymupdf

		ctx = ctx or contexte_sel()
		assets = self.ASSETS if assets is None else assets
		tex = UP.source(contenu or contenu_sel(ctx), ctx, assets=assets, date=datetime.date(2026, 12, 23), **options)
		fichiers = {k: v for k, v in self.FICHIERS.items() if k in tex}
		pdf, _zip = L.compiler(tex, fichiers)
		return pymupdf.open(stream=pdf, filetype="pdf")

	@staticmethod
	def lignes(page):
		sortie = {}
		for bloc in page.get_text("dict")["blocks"]:
			for ligne in bloc.get("lines", []):
				texte = " ".join(" ".join(s["text"] for s in ligne["spans"]).split())
				if texte:
					sortie.setdefault(texte, []).append((ligne["bbox"], ligne["spans"][0]["font"], ligne["spans"][0]["size"]))
		return sortie

	def test_chaque_ligne_a_sa_place(self):
		with self.composer() as doc:
			self.assertEqual(len(doc), 1)
			page = doc[0]
			lignes = self.lignes(page)
			# texte : (x gauche, y haut, police, corps) relevés sur le PDF d'origine
			attendu = {
				"AQUA soft": (39.0, 104.9, "Manrope-Bold", 32.0),
				"Sel régénérant en pastilles": (39.0, 146.8, "Manrope-Bold", 18.0),
				"Les pastilles se dissolvent dans le bac à sel pour": (39.0, 183.2, "Inter-Regular", 11.1),
				"adoucisseur d’eau.": (39.0, 214.2, "Inter-Regular", 11.1),
				"Sac de 25 kg": (39.0, 244.3, "Inter-Bold", 11.0),
				"EN 973A": (244.0, 244.3, "Inter-Bold", 11.0),
				"Composition et pureté": (39.0, 292.2, "Manrope-Bold", 12.0),
				"Format et conditionnement": (312.6, 292.2, "Manrope-Bold", 12.0),
				"Composé": (39.0, 324.1, "Inter-Regular", 9.1),
				"Norme indiquée sur le sac": (39.0, 396.1, "Inter-Regular", 9.1),
				"Conditionnement": (312.6, 396.1, "Inter-Regular", 9.1),
				"Applications": (39.0, 435.9, "Manrope-Bold", 13.2),
				"Dans les logements, les immeubles collectifs et les": (39.0, 459.2, "Inter-Regular", 10.1),
				"répond aux exigences du procédé.": (39.0, 543.8, "Inter-Regular", 10.1),
				"Régénération de la résine": (39.0, 588.9, "Manrope-Bold", 13.2),
				"alors reprendre son rôle.": (39.0, 682.7, "Inter-Regular", 10.1),
				"Remplissage du bac à sel": (312.6, 435.9, "Manrope-Bold", 13.2),
				"Consommation et autonomie": (312.6, 533.9, "Manrope-Bold", 13.2),
				"Stockage et précautions": (312.6, 647.9, "Manrope-Bold", 13.2),
				"l’humidité et éviter qu’elles ne s’agglomèrent.": (312.6, 699.4, "Inter-Regular", 10.1),
				"Voir le produit en ligne": (96.0, 748.0, "Inter-Bold", 9.3),
				"aquaworldservicing.com": (96.0, 763.6, "Inter-Regular", 8.7),
			}
			for texte, (x, y, police, corps) in attendu.items():
				with self.subTest(texte=texte):
					self.assertIn(texte, lignes)
					(x0, y0, _x1, _y1), police_lue, corps_lu = lignes[texte][0]
					self.assertAlmostEqual(x0, x, delta=0.3)
					self.assertAlmostEqual(y0, y, delta=0.3)
					self.assertTrue(police_lue.endswith(police), police_lue)
					self.assertAlmostEqual(corps_lu, corps, delta=0.05)
			# Les valeurs des tableaux, alignées à droite de leur colonne.
			for texte, x1, y0 in (("Chlorure de sodium", 282.6, 324.0), ("EN 973A", 282.6, 396.0), ("Pastilles bombées", 556.3, 324.0), ("Sac de 25 kg", 556.3, 396.0)):
				with self.subTest(valeur=texte):
					self.assertTrue([1 for (bx0, by0, bx1, _by1), _p, _c in lignes[texte] if abs(bx1 - x1) < 0.3 and abs(by0 - y0) < 0.3], lignes[texte])
			# L'état et la source des données, au bout du pied à droite.
			for texte, y in (("Données produit issues du catalogue Aqua World, réf. S-S25", 764.2), ("Brouillon / 23.12.2026", 748.3)):
				(_x0, y0, x1, _y1), _police, _corps = lignes[texte][0]
				self.assertAlmostEqual(y0, y, delta=0.3)
				self.assertAlmostEqual(x1, 556.3, delta=0.3)

	def test_fond_filets_et_images(self):
		with self.composer() as doc:
			page = doc[0]
			traces = [(t["type"], [round(v, 1) for v in t["rect"]], round(t.get("width") or 0, 1)) for t in page.get_drawings()]
			self.assertIn(("f", [30.0, 282.0, 565.3, 418.0], 0), traces, "le fond teinté des tableaux")
			for filet in (("s", [39.0, 733.0, 556.3, 733.0], 1.0), ("s", [39.0, 315.0, 282.6, 315.0], 0.8), ("s", [312.6, 387.0, 556.3, 387.0], 0.6),
					("s", [229.7, 244.0, 229.7, 258.0], 0.9)):
				self.assertIn(filet, traces)
			self.assertEqual(len([t for t in traces if t[0] == "s"]), 11, "2 séparateurs de points clés, 8 filets de tableau, le filet du pied")
			images = sorted([round(v, 1) for v in im["bbox"]] for im in page.get_image_info())
			# En-tête, photo, QR, bandeau de pied à leur place d'origine — plus le sigle : 60 % de la largeur de la page
			# (357,2 points ; l'image d'essai est en 4 × 3), au milieu de la page, derrière tout.
			self.assertEqual(images, sorted([[39.0, 20.0, 556.3, 70.8], [361.0, 79.0, 554.0, 272.0], [37.0, 739.0, 87.0, 789.0], [39.0, 795.0, 556.3, 821.7],
				[119.1, 287.0, 476.2, 554.9]]))

	def test_le_fond_teinte_des_tableaux_laisse_voir_le_sigle(self):
		"""Un sigle bleu vif derrière le fond teinté : le bleu se voit à travers ; hors du sigle, le fond garde sa teinte."""
		import pymupdf

		ctx = contexte_sel()
		tex = UP.source(contenu_sel(ctx), ctx, assets=self.ASSETS, date=datetime.date(2026, 12, 23))
		pdf, _zip = L.compiler(tex, {**{k: v for k, v in self.FICHIERS.items() if k in tex}, "images/filigrane.png": png(400, 300, "#3060FF")})
		with pymupdf.open(stream=pdf, filetype="pdf") as doc:
			pix = doc[0].get_pixmap(dpi=72)
			dans = pix.pixel(297, 350)[:3]          # dans le fond teinté ET dans le sigle, entre les deux tableaux
			hors = pix.pixel(34, 350)[:3]           # dans le fond teinté, hors du sigle (le débord de 9 points)
			for lu, attendu in zip(hors, (236, 246, 247)):                           # ECF6F7, à l'arrondi du rendu près
				self.assertAlmostEqual(lu, attendu, delta=2)
			self.assertLess(dans[0], 80, dans)
			self.assertGreater(dans[2], 200, dans)

	def test_contenu_ordinaire_sans_rien_de_facultatif(self):
		"""Titre à rallonge avec la référence, caractères spéciaux, une seule rubrique, ni photo, ni QR, ni en-tête."""
		ctx = {**contexte_simple(), "mise_en_page": {"modele": "une_page"}}
		contenu = S.normaliser({**contenu_simple(ctx), "titre": "TEST-P — Osmoseur compact 5 étapes & pompe 100 % silencieuse_v2 #1",
			"caracteristiques": [{"nom": "Pression d’alimentation minimale et maximale admise à l’entrée", "valeur": "de 1 à 6 (selon le modèle et la température de l’eau)",
				"unite": "bar", "article": "", "source": "S1"}, {"nom": "Débit", "valeur": "75", "unite": "GPD", "article": "TEST-P-V", "source": "S1"},
				{"nom": "Raccord", "valeur": "1/4\"", "unite": "", "article": "", "source": "S1"}]}, ctx)
		with self.composer(contenu, ctx, assets={}) as doc:
			self.assertEqual(len(doc), 1)
			texte = doc[0].get_text()
			for attendu in ("Osmoseur compact", "100 % silencieuse_v2 #1", "Utilisation", "Débit — TEST-P-V", "Brouillon"):
				self.assertIn(attendu, texte)
			self.assertNotIn("TEST-P —", texte)

	def test_trop_de_texte_la_suite_passe_en_page_2_sans_recouvrir_le_pied(self):
		ctx = contexte_sel()
		contenu = contenu_sel(ctx, sections=[{"titre": f"Rubrique {i}", "texte": " ".join([APPLICATIONS] * 2), "article": "", "source": "Article S-S25"} for i in range(8)])
		with self.composer(contenu, ctx) as doc:
			self.assertGreaterEqual(len(doc), 2)
			self.assertTrue(UP.alerte(ctx["mise_en_page"], "fr", False, len(doc)))
			for page in doc:
				bas = max((b[3] for b in page.get_text("blocks") if "Rubrique" in b[4] or "logements" in b[4]), default=0)
				self.assertLess(bas, 733, "aucune rubrique sous le filet du pied")
			self.assertIn("Rubrique 7", "".join(p.get_text() for p in doc), "rien n'est perdu")

	def test_trois_categories_et_validation(self):
		ctx = contexte_sel()
		lignes = [{"nom": f"Ligne {c}{i}", "valeur": str(i), "unite": "", "article": "", "source": "Article S-S25", "categorie": c}
			for c in ("Performances", "Hydraulique", "Matériaux") for i in range(3)]
		with self.composer(contenu_sel(ctx, caracteristiques=lignes, sections=contenu_sel(ctx)["sections"][:2]), ctx, numero=4, valide=True) as doc:
			self.assertEqual(len(doc), 1)
			texte = doc[0].get_text()
			for attendu in ("Performances", "Hydraulique", "Matériaux", "Ligne Matériaux2", "Version 4"):
				self.assertIn(attendu, texte)
			self.assertNotIn("Brouillon", texte)


@unittest.skipUnless(shutil.which("xelatex"), "XeLaTeX requis")
class TestComposer(unittest.TestCase):
	"""Par `latex.composer`, comme l'écran : le sigle est celui des Réglages (ou la goutte livrée), très pâle."""

	def test_sigle_en_filigrane_et_repli_sur_la_fiche_detaillee(self):
		import pymupdf

		ctx = contexte_sel(qr_url="")
		contenu = contenu_sel(ctx)
		self.assertNotIn("filigrane", ctx["mise_en_page"], "le réglage « Logo en filigrane » du dossier n'est pas coché")
		with patch("aquaworld_ia.ia.client.reglages", return_value={}):
			tex, pdf, _zip = L.composer(contenu, ctx, date=datetime.date(2026, 12, 23))
			self.assertIn("images/filigrane.png", tex)
			self.assertIn(r"\dpp{", tex)
			with pymupdf.open(stream=pdf, filetype="pdf") as doc:
				self.assertEqual(len(doc), 1)
				sigle = [im["bbox"] for im in doc[0].get_image_info()]
				self.assertEqual(len(sigle), 1)
				self.assertAlmostEqual(sigle[0][2] - sigle[0][0], 0.6 * 595.28, delta=0.5)   # 60 % de la largeur de la page
				self.assertAlmostEqual((sigle[0][0] + sigle[0][2]) / 2, 595.28 / 2, delta=0.5)  # au milieu
				self.assertAlmostEqual((sigle[0][1] + sigle[0][3]) / 2, 841.89 / 2, delta=0.5)
				# Léger : entre les deux colonnes de rubriques, où il n'y a que lui, rien de plus foncé qu'une teinte très pâle.
				pix = doc[0].get_pixmap(dpi=40, clip=pymupdf.Rect(288, 470, 307, 560))
				self.assertGreater(min(pix.samples), 200)
			# Un sigle illisible ne bloque pas la fiche.
			with patch.object(L, "logo_filigrane", return_value=b"pas une image"):
				tex, _pdf, _zip = L.composer(contenu, ctx)
				self.assertNotIn("images/filigrane.png", tex)
			# Une langue qui s'écrit de droite à gauche garde la fiche détaillée, sans filigrane s'il n'est pas coché.
			tex, _pdf, _zip = L.composer(contenu, ctx, "ar", True)
			self.assertNotIn(r"\dpp{", tex)
			self.assertNotIn("images/filigrane.png", tex)
			self.assertIn(r"\setRTL", tex)


if __name__ == "__main__":
	unittest.main()
