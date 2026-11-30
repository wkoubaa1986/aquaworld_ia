"""La méthode des fiches techniques à variantes, et les actions de l'assistant qui la font suivre (30/11/2026)."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from aquaworld_ia.assistant import actions as A
from aquaworld_ia.assistant import lecture as L
from aquaworld_ia.assistant import methode as M
from aquaworld_ia.assistant import outils


def _ligne(article, *options, fiche=None, couverte=True):
	return {"article": article, "nom": "Adoucisseur " + article, "couverte": couverte,
	        "attributs": [{"nom": "Option %d" % i, "valeur": v} for i, v in enumerate(options)], "fiche": fiche}


def _fiche(statut="Brouillon", points=0, a_actualiser=False):
	return {"name": "DOC-V", "numero": 1, "statut": statut, "points": points, "a_actualiser": a_actualiser, "pdf": ""}


def _gamme(**fiches):
	"""Six variantes : deux têtes Keman, quatre Runxin avec ou sans bypass. fiches : article -> fiche."""
	lignes = [_ligne("K2", "Keman ASD2", "Inclus"), _ligne("K4", "Keman ASD4", "Inclus"), _ligne("R4", "Runxin F63", "Sans bypass"),
	          _ligne("R4-BP", "Runxin F63", "Avec bypass"), _ligne("R2", "Runxin F65", "Sans bypass"), _ligne("R2-BP", "Runxin F65", "Avec bypass")]
	for l in lignes:
		l["fiche"] = fiches.get(l["article"].replace("-", "_"))
	return lignes


def _etat(**k):
	e = {"variantes": 6, "gamme_possible": True, "sources": 1, "consignes": True, "en_cours": False,
	     "fiche": {"document": "DOC-P-1", "version": 3, "statut": "Validé", "points": 0, "pdf": True},
	     "lignes": _gamme(), "photos": {"total": 0, "lues": 0}}
	e.update(k)
	return e


class TestParcours(unittest.TestCase):
	def test_dossier_pas_pret_on_commence_par_preparer(self):
		p = M.parcours(_etat(fiche=None, sources=0, consignes=False))
		self.assertEqual(p["prochaine_etape"]["numero"], 1)
		self.assertIn("document source", p["prochaine_etape"]["quoi_faire"])
		self.assertIn("ce que change chaque option", p["prochaine_etape"]["quoi_faire"])
		self.assertEqual(len(p["etapes"]), 7)
		self.assertTrue(p["etapes"][0].endswith("À FAIRE MAINTENANT"))

	def test_dossier_pret_on_redige_d_abord_la_fiche_du_produit(self):
		etape = M.parcours(_etat(fiche=None))["prochaine_etape"]
		self.assertEqual((etape["numero"], etape["action"]), (2, "rediger_fiche"))

	def test_points_a_lever_puis_valider_avant_les_variantes(self):
		brouillon = {"document": "DOC-P-1", "version": 1, "statut": "Brouillon", "points": 4, "pdf": False}
		etape = M.parcours(_etat(fiche=brouillon))["prochaine_etape"]
		self.assertEqual((etape["numero"], etape["action"]), (3, "repondre_point"))
		self.assertIn("4 points à vérifier", etape["quoi_faire"])
		etape = M.parcours(_etat(fiche=dict(brouillon, points=0)))["prochaine_etape"]
		self.assertEqual((etape["numero"], etape["action"]), (3, "valider_version"))

	def test_photos_puis_essai_puis_le_reste_puis_validation(self):
		etape = M.parcours(_etat(photos={"total": 8, "lues": 3}))["prochaine_etape"]
		self.assertEqual((etape["numero"], etape["action"]), (4, "lire_photos"))
		self.assertIn("5 photos", etape["quoi_faire"])
		p = M.parcours(_etat())                                     # aucune photo : l'étape 4 est sans objet
		self.assertTrue(p["etapes"][3].endswith("sans objet"))
		self.assertEqual((p["prochaine_etape"]["numero"], p["prochaine_etape"]["action"]), (5, "fiches_variantes"))
		self.assertIn("3 fiches", p["prochaine_etape"]["quoi_faire"])
		p = M.parcours(_etat(lignes=_gamme(K2=_fiche())))            # l'essai est fait : relire, corriger, lancer le reste
		self.assertEqual(p["prochaine_etape"]["numero"], 6)
		self.assertIn("5 fiches restantes", p["prochaine_etape"]["quoi_faire"])
		self.assertIn("fiche du produit", p["regle"])
		toutes = {a: _fiche() for a in ("K2", "K4", "R4", "R4_BP", "R2", "R2_BP")}
		etape = M.parcours(_etat(lignes=_gamme(**toutes)))["prochaine_etape"]
		self.assertEqual((etape["numero"], etape["action"]), (7, "valider_fiches_variantes"))
		avec_points = dict(toutes, K2=_fiche(points=2), K4=_fiche(points=1), R4=_fiche(points=1), R4_BP=_fiche(points=1),
		                   R2=_fiche(points=1), R2_BP=_fiche(points=1))
		etape = M.parcours(_etat(lignes=_gamme(**avec_points)))["prochaine_etape"]
		self.assertEqual(etape["numero"], 7)
		self.assertNotIn("action", etape)                            # rien à valider tant que des points restent
		validees = {a: _fiche("Validé") for a in toutes}
		self.assertEqual(M.parcours(_etat(lignes=_gamme(**validees)))["prochaine_etape"]["titre"], "Tout est fait")

	def test_variante_cochee_apres_la_redaction(self):
		lignes = _gamme()
		lignes[5]["couverte"] = False
		etape = M.parcours(_etat(lignes=lignes))["prochaine_etape"]
		self.assertEqual((etape["numero"], etape["action"]), (2, "rediger_fiche"))
		self.assertIn("ne les couvre pas", etape["quoi_faire"])
		self.assertEqual(M.bilan_des_fiches(lignes)["hors"], 1)
		self.assertNotIn(lignes[5], M.a_produire(lignes))

	def test_traitement_en_cours_on_attend(self):
		etape = M.parcours(_etat(en_cours=True))["prochaine_etape"]
		self.assertIn("Attendre", etape["titre"])
		self.assertNotIn("action", etape)

	def test_produit_sans_variante_parcours_court(self):
		p = M.parcours(_etat(variantes=0, gamme_possible=False, lignes=[], sources=0, consignes=False,
		                     fiche={"document": "DOC-P-9", "version": 1, "statut": "Brouillon", "points": 4, "pdf": False}))
		self.assertEqual(len(p["etapes"]), 4)
		self.assertEqual(p["prochaine_etape"]["numero"], 3)
		self.assertIn("Préparation incomplète", p["a_savoir"])
		self.assertNotIn("variante cochée", p["a_savoir"])            # un article sans variante n'a rien à cocher

	def test_le_parcours_reste_court(self):
		self.assertLess(len(json.dumps(M.parcours(_etat(fiche=None, sources=0, consignes=False)), ensure_ascii=False)), 1800)


class TestDesigner(unittest.TestCase):
	def test_l_essai_prend_des_configurations_differentes(self):
		choisies = [l["article"] for l in M.essai(_gamme())]
		self.assertEqual(len(choisies), 3)
		self.assertEqual(choisies[0], "K2")
		options = {a["valeur"] for l in M.essai(_gamme()) for a in l["attributs"]}
		self.assertGreaterEqual(len(options), 5)                     # pas trois fois la même tête
		self.assertEqual(len(M.essai(_gamme()[:2])), 2)
		deja = _gamme(K2=_fiche(), K4=_fiche(), R4=_fiche(), R4_BP=_fiche())
		self.assertEqual([l["article"] for l in M.essai(deja)], ["R2", "R2-BP"])

	def test_variantes_demandees(self):
		lignes = _gamme(K2=_fiche())
		self.assertEqual(M.variantes_demandees(lignes, "essai")[1], "essai")
		toutes, genre = M.variantes_demandees(lignes, None)
		self.assertEqual((len(toutes), genre), (5, "toutes"))        # K2 a déjà sa fiche à jour
		choisies, genre = M.variantes_demandees(lignes, "r4-bp, K2 — Keman ASD2 · Inclus")
		self.assertEqual(([l["article"] for l in choisies], genre), (["K2", "R4-BP"], "choisies"))
		self.assertEqual(M.variantes_demandees(lignes, "keman asd4")[0][0]["article"], "K4")
		with self.assertRaises(M.Introuvable) as e:
			M.variantes_demandees(lignes, "runxin")
		self.assertIn("4 variantes", str(e.exception))
		with self.assertRaises(M.Introuvable):
			M.variantes_demandees(lignes, "ZZ-9")

	def test_trouver_une_rubrique(self):
		contenu = {"sections": [{"titre": "Principe de fonctionnement"}, {"titre": "Entretien et régénération"}, {"titre": "Installation"}]}
		self.assertEqual(M.trouver_rubrique(contenu, "la présentation"), ({"type": "resume"}, "Présentation"))
		self.assertEqual(M.trouver_rubrique(contenu, "Gamme")[0], {"type": "gamme"})
		self.assertEqual(M.trouver_rubrique(contenu, "entretien"), ({"type": "section", "index": 1}, "Entretien et régénération"))
		self.assertEqual(M.trouver_rubrique(contenu, "INSTALLATION")[0]["index"], 2)
		with self.assertRaises(M.Introuvable) as e:
			M.trouver_rubrique(contenu, "garantie")
		self.assertIn("Principe de fonctionnement", str(e.exception))

	def test_trouver_un_point(self):
		points = ["Le volume du réservoir de sel n’est pas indiqué par le fabricant.", "Pression d’entrée maximale à confirmer.",
		          "Dimensions du carton absentes des sources."]
		self.assertEqual(M.trouver_point(points, "2"), points[1])
		self.assertEqual(M.trouver_point(points, "point 3"), points[2])
		self.assertEqual(M.trouver_point(points, "1. Le volume du réservoir de sel n’est pas indiqué"), points[0])
		self.assertEqual(M.trouver_point(points, "la pression d'entrée"), points[1])
		self.assertEqual(M.trouver_point(points, "volume réservoir sel"), points[0])
		for demande in ("7", "la couleur du capot", ""):
			with self.assertRaises(M.Introuvable):
				M.trouver_point(points, demande)
		self.assertEqual(M.trouver_point(points[:1], ""), points[0])
		with self.assertRaises(M.Introuvable):
			M.trouver_point([], "1")


class TestCartes(unittest.TestCase):
	"""Les cartes de confirmation : ce qu'elles refusent, ce qu'elles annoncent, ce qu'elles gardent pour le clic."""

	def setUp(self):
		self.d = SimpleNamespace(name="DPR-1", titre="Adoucisseur", consignes="Mettre en avant la tête.", variantes=[1] * 6)
		for cible, valeur in ((A, "_plafond_libre"), (A, "_cout_moyen_par_fiche")):
			p = patch.object(cible, valeur, return_value=0.0)
			p.start()
			self.addCleanup(p.stop)

	def _variantes(self, action, etat, **p):
		with patch.object(L, "etat_pour_la_methode", return_value=etat):
			return A._carte_variantes(action, self.d, p, [], {"nom": "DPR-1"})

	def test_garde_fou_pas_toute_la_gamme_sur_une_fiche_non_validee(self):
		brouillon = {"document": "DOC-P-1", "version": 2, "statut": "Brouillon", "points": 3, "pdf": False}
		with self.assertRaises(A.Refus) as e:
			self._variantes("fiches_variantes", _etat(fiche=brouillon), variantes="toutes")
		for mot in ("n’est pas encore validée", "3 points à vérifier", "essai", "6 fiches"):
			self.assertIn(mot, str(e.exception))
		carte = self._variantes("fiches_variantes", _etat(fiche=brouillon), variantes="essai")   # l'essai reste possible
		self.assertEqual(len(carte["params"]["articles"]), 3)
		self.assertIn("À savoir", [l[0] for l in carte["lignes"]])

	def test_gamme_entiere_sans_essai_la_carte_conseille_l_essai(self):
		carte = self._variantes("fiches_variantes", _etat(photos={"total": 4, "lues": 1}))
		self.assertEqual(len(carte["params"]["articles"]), 6)
		lignes = dict(carte["lignes"])
		self.assertIn("un essai", lignes["Conseil"])
		self.assertIn("6 (un par variante)", lignes["Appels à l’IA"])
		self.assertIn("photos pas encore lues", lignes["Appels à l’IA"])
		apres_essai = self._variantes("fiches_variantes", _etat(lignes=_gamme(K2=_fiche())), variantes="toutes")
		self.assertNotIn("Conseil", dict(apres_essai["lignes"]))
		self.assertEqual(len(apres_essai["params"]["articles"]), 5)

	def test_le_cout_est_annonce_quand_il_est_connu(self):
		with patch.object(A, "_cout_moyen_par_fiche", return_value=0.04):
			carte = self._variantes("fiches_variantes", _etat(), variantes="essai")
		self.assertIn("environ 0.12 USD", dict(carte["lignes"])["Appels à l’IA"])
		self.assertIn("3 autres", dict(carte["lignes"])["Ensuite"])

	def test_refaire_une_fiche_a_jour_previent_que_les_corrections_sautent(self):
		carte = self._variantes("fiches_variantes", _etat(lignes=_gamme(K2=_fiche())), variantes="K2")
		self.assertEqual((carte["params"]["articles"], carte["params"]["forcer"]), (["K2"], 1))
		self.assertIn("seront remplacées", dict(carte["lignes"])["Attention"])
		with self.assertRaises(A.Refus):
			self._variantes("fiches_variantes", _etat(), variantes="ZZ")
		with self.assertRaises(A.Refus):                              # rien à faire : tout est à jour
			self._variantes("fiches_variantes", _etat(lignes=_gamme(**{a: _fiche() for a in ("K2", "K4", "R4", "R4_BP", "R2", "R2_BP")})))
		with self.assertRaises(A.Refus):                              # pas de fiche du produit
			self._variantes("fiches_variantes", _etat(fiche=None))

	def test_lire_les_photos(self):
		carte = self._variantes("lire_photos", _etat(photos={"total": 8, "lues": 3}))
		self.assertIn("5 sur 8", dict(carte["lignes"])["Photos à lire"])
		for photos in ({"total": 8, "lues": 8}, {"total": 0, "lues": 0}):
			with self.assertRaises(A.Refus):
				self._variantes("lire_photos", _etat(photos=photos))

	def test_valider_les_fiches_pretes(self):
		lignes = _gamme(K2=_fiche(), K4=_fiche(points=2), R4=_fiche("Validé"), R4_BP=_fiche(a_actualiser=True))
		carte = self._variantes("valider_fiches_variantes", _etat(lignes=lignes))
		self.assertEqual(carte["params"]["articles"], ["K2"])
		self.assertIn("1 avec des points à vérifier", dict(carte["lignes"])["Restent"])
		with self.assertRaises(A.Refus) as e:
			self._variantes("valider_fiches_variantes", _etat(lignes=_gamme(K4=_fiche(points=2))))
		self.assertIn("Aucune fiche prête", str(e.exception))

	def test_la_carte_de_redaction_dit_si_le_dossier_est_pret(self):
		with patch.object(L, "etat_pour_la_methode", return_value=_etat(fiche=None, sources=0, consignes=False)):
			carte = A._carte_redaction("rediger_fiche", SimpleNamespace(name="DPR-1", consignes=""), {}, [], {"nom": "DPR-1"})
			lignes = dict(carte["lignes"])
			self.assertTrue(lignes["Dossier prêt ?"].startswith("Pas tout à fait"))
			self.assertIn("document source", lignes["Dossier prêt ?"])
			self.assertNotIn("consigne", carte["params"])
			# une consigne dictée à l'assistant comble le manque, et part avec le clic
			carte = A._carte_redaction("rediger_fiche", SimpleNamespace(name="DPR-1", consignes=""),
			                           {"texte": "Commun : la bouteille. La tête change le mode de régénération."}, [], {"nom": "DPR-1"})
			self.assertEqual(carte["params"]["consigne"], "Commun : la bouteille. La tête change le mode de régénération.")
			self.assertNotIn("consignes de rédaction", dict(carte["lignes"])["Dossier prêt ?"])
		with patch.object(L, "etat_pour_la_methode", return_value=_etat(lignes=_gamme(K2=_fiche()))):
			carte = A._carte_redaction("rediger_fiche", self.d, {}, [], {"nom": "DPR-1"})
		self.assertEqual(dict(carte["lignes"])["Dossier prêt ?"], "Oui.")
		self.assertIn("à actualiser", dict(carte["lignes"])["Fiche actuelle"])

	def _version(self, **k):
		contenu = {"sections": [{"titre": "Entretien", "texte": "…"}], "points_a_verifier": ["Pression d’entrée maximale à confirmer."]}
		v = SimpleNamespace(name="DOC-P-5", dossier="DPR-1", langue="fr", type_document="Fiche technique", numero=5, variante=None,
		                    contenu_json=json.dumps(contenu))
		v.__dict__.update(k)
		return v

	def test_reecrire_et_repondre_se_font_sur_la_fiche_affichee(self):
		v = self._version()
		with patch.object(A, "_version", return_value=v), patch.object(A, "_derniere_de_sa_lignee", return_value="DOC-P-5"):
			with self.assertRaises(A.Refus) as e:                    # la fiche n'est pas à l'écran
				A._carte_sur_la_fiche("reecrire_rubrique", self.d, {"document": "DOC-P-5", "rubrique": "entretien", "texte": "plus court"}, [], {"nom": "DPR-1"})
			self.assertIn("Ouvrez d’abord", str(e.exception))
			p = {"document": "DOC-P-5", "affiche": "DOC-P-5"}
			carte = A._carte_sur_la_fiche("reecrire_rubrique", self.d, dict(p, rubrique="entretien", texte="plus court"), [], {"nom": "DPR-1"})
			self.assertEqual(carte["params"], {"nom": "DPR-1", "document": "DOC-P-5", "rubrique": "Entretien", "texte": "plus court"})
			self.assertIn("Rien n’est enregistré", dict(carte["lignes"])["Ensuite"])
			with self.assertRaises(A.Refus):                          # sans instruction
				A._carte_sur_la_fiche("reecrire_rubrique", self.d, dict(p, rubrique="entretien"), [], {"nom": "DPR-1"})
			carte = A._carte_sur_la_fiche("repondre_point", self.d, dict(p, point="1", texte="Jusqu’à 6 bar."), [], {"nom": "DPR-1"})
			self.assertEqual(carte["params"]["point"], "Pression d’entrée maximale à confirmer.")
			self.assertEqual(dict(carte["lignes"])["Votre information"], "« Jusqu’à 6 bar. »")
			with self.assertRaises(A.Refus):                          # l'IA n'invente pas l'information
				A._carte_sur_la_fiche("repondre_point", self.d, dict(p, point="1"), [], {"nom": "DPR-1"})
		with patch.object(A, "_version", return_value=self._version(langue="en")):
			with self.assertRaises(A.Refus):
				A._carte_sur_la_fiche("repondre_point", self.d, {"affiche": "DOC-P-5", "point": "1", "texte": "x"}, [], {"nom": "DPR-1"})
		with patch.object(A, "_version", return_value=v), patch.object(A, "_derniere_de_sa_lignee", return_value="DOC-P-6"):
			with self.assertRaises(A.Refus) as e:
				A._carte_sur_la_fiche("repondre_point", self.d, {"affiche": "DOC-P-5", "point": "1", "texte": "x"}, [], {"nom": "DPR-1"})
			self.assertIn("DOC-P-6", str(e.exception))


class TestExecution(unittest.TestCase):
	def setUp(self):
		self.service = MagicMock()
		import aquaworld_ia.documents_produit as dp

		for p in (patch.dict("sys.modules", {"aquaworld_ia.documents_produit.service": self.service}),
		          patch.object(dp, "service", self.service, create=True)):
			p.start()
			self.addCleanup(p.stop)

	def test_la_consigne_rejoint_celles_du_dossier_par_l_enregistrement_de_l_ecran(self):
		self.service.dossier.return_value = SimpleNamespace(consignes="Ton sobre.")
		A._executer("rediger_fiche", {"nom": "DPR-1", "consigne": "La tête change la régénération."})
		self.service.enregistrer.assert_called_once_with("DPR-1", {"consignes": "Ton sobre.\nLa tête change la régénération."})
		self.assertEqual(self.service.lancer.call_args.args, ("DPR-1", "fiche"))
		self.service.enregistrer.reset_mock()                        # déjà écrite : pas recopiée une seconde fois
		self.service.dossier.return_value = SimpleNamespace(consignes="Ton sobre.\nLa tête change la régénération.")
		A._executer("rediger_fiche", {"nom": "DPR-1", "consigne": "La tête change la régénération."})
		self.service.enregistrer.assert_not_called()

	def test_les_variantes_choisies_partent_avec_le_clic(self):
		r = A._executer("fiches_variantes", {"nom": "DPR-1", "articles": ["K2", "R4-BP"], "forcer": 1})
		self.assertEqual(self.service.lancer.call_args.kwargs["articles"], ["K2", "R4-BP"])
		self.assertEqual(self.service.lancer.call_args.kwargs["forcer"], 1)
		self.assertIn("2 variantes", r["message"])
		A._executer("valider_fiches_variantes", {"nom": "DPR-1", "articles": ["K2"]})
		self.assertEqual(self.service.lancer.call_args.args, ("DPR-1", "valider_variantes"))
		A._executer("lire_photos", {"nom": "DPR-1"})
		self.assertEqual(self.service.lancer.call_args.args, ("DPR-1", "photos"))
		self.assertNotIn("articles", self.service.lancer.call_args.kwargs)

	def test_le_resultat_de_l_ia_est_rendu_a_la_page_sans_etre_enregistre(self):
		contenu = {"sections": [{"titre": "Principe"}, {"titre": "Entretien", "texte": "…"}], "points_a_verifier": ["Pression à confirmer."]}
		v = SimpleNamespace(name="DOC-P-6", dossier="DPR-1", langue="fr", type_document="Fiche technique", numero=6, variante=None,
		                    contenu_json=json.dumps(contenu))
		self.service.document.return_value = v
		self.service.reecrire_partie.return_value = {"texte": "Nouveau texte.", "points_a_verifier": []}
		self.service.traiter_point.return_value = {"contenu": {"sections": []}, "changements": [{"type": "section", "index": 1, "libelle": "Entretien"}],
		                                           "action": "Pression ajoutée dans Entretien."}
		with patch.object(A, "_derniere_de_sa_lignee", return_value="DOC-P-6"):
			# préparée sur DOC-P-5 ; la page a enregistré avant le clic : c'est DOC-P-6 qui est à l'écran
			r = A._executer("reecrire_rubrique", {"nom": "DPR-1", "document": "DOC-P-5", "rubrique": "Entretien", "texte": "plus court"})
			self.service.reecrire_partie.assert_called_once_with("DPR-1", "DOC-P-6", {"type": "section", "index": 1}, "plus court")
			self.assertEqual(r["appliquer"]["document"], "DOC-P-6")
			self.assertEqual(r["appliquer"]["resultat"]["texte"], "Nouveau texte.")
			r = A._executer("repondre_point", {"nom": "DPR-1", "document": "DOC-P-5", "point": "Pression à confirmer.", "texte": "6 bar."})
			self.service.traiter_point.assert_called_once_with("DPR-1", "DOC-P-6", "Pression à confirmer.", "6 bar.")
			self.assertEqual(r["appliquer"]["genre"], "point")
			self.assertIn("rien n’est encore enregistré", r["message"])
		self.service.corriger.assert_not_called()
		self.service.enregistrer.assert_not_called()


class TestOutilsParEspace(unittest.TestCase):
	def test_chaque_outil_a_ses_parametres_d_action(self):
		def proprietes(espace):
			return next(d for d in outils.definitions(espace) if d["function"]["name"] == "preparer_action")["function"]["parameters"]

		dp, studio = proprietes("documents_produit"), proprietes("studio_emballage")
		for cle in ("variantes", "rubrique", "point", "texte", "document", "langue"):
			self.assertIn(cle, dp["properties"])
			self.assertNotIn(cle, studio["properties"])
		for cle in ("faces", "fond", "couleur", "taille_minimale"):
			self.assertNotIn(cle, dp["properties"])
		for p in (dp, studio):
			self.assertEqual(p["required"], list(p["properties"]))    # mode strict : tout est requis, null si inutile
		for action in ("lire_photos", "valider_fiches_variantes", "reecrire_rubrique", "repondre_point"):
			self.assertIn(action, dp["properties"]["action"]["enum"])
		for espace in ("documents_produit", "studio_emballage"):
			self.assertLessEqual(len(outils.definitions(espace)), 12)

	def test_une_consigne_longue_n_est_pas_coupee_a_200(self):
		a = outils._arguments(json.dumps({"texte": "x" * 600, "nom": "y" * 600}))
		self.assertEqual((len(a["texte"]), len(a["nom"])), (600, 200))

	def test_la_version_affichee_accompagne_la_demande(self):
		session = outils.Session("documents_produit", {"document": "DOC-P-5"})
		with patch.object(A, "preparer", return_value={"titre": "t"}) as preparer:
			outils.executer(session, "preparer_action", {"action": "repondre_point", "nom": "DPR-1", "article": None, "document": None,
			                                             "langue": None, "variantes": None, "rubrique": None, "point": "1", "texte": "6 bar"})
		self.assertEqual(preparer.call_args.kwargs["affiche"], "DOC-P-5")
		self.assertEqual(preparer.call_args.kwargs["texte"], "6 bar")
		self.assertNotIn("faces", preparer.call_args.kwargs)


if __name__ == "__main__":
	unittest.main()
