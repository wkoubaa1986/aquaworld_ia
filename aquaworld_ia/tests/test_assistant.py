"""L'assistant des outils : conversation, outils, actions à confirmer, garde-fous — sans site ni appel IA."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from aquaworld_ia.assistant import actions as A
from aquaworld_ia.assistant import guide as G
from aquaworld_ia.assistant import limites, moteur, outils
from aquaworld_ia.ia import chat, client


def _reponse(texte=None, appels=()):
	return {"content": texte, "tool_calls": [{"id": "a%d" % i, "name": n, "arguments": json.dumps(a)}
	                                         for i, (n, a) in enumerate(appels)]}


class TestConversation(unittest.TestCase):
	def _jouer(self, reponses, executer=None, horloge=None):
		recus = []

		def appeler(messages, definitions, choix):
			recus.append((json.loads(json.dumps(messages)), choix))
			return reponses[len(recus) - 1]

		messages = moteur.messages_initiaux("NOTICE", {"page": "liste"}, [], "Bonjour")
		kw = {"horloge": horloge} if horloge else {}
		sortie = moteur.converser(messages, [{"type": "function"}], appeler, executer or (lambda n, a: {"ok": True}), **kw)
		return sortie, recus

	def test_reponse_directe(self):
		sortie, recus = self._jouer([_reponse("Cliquez sur **Enregistrer**.")])
		self.assertEqual(sortie, {"reponse": "Cliquez sur **Enregistrer**.", "tours": 1, "outils": []})
		self.assertEqual([m["role"] for m in recus[0][0]], ["system", "system", "user"])
		self.assertEqual(recus[0][0][0]["content"], "NOTICE")   # la notice d'abord : préfixe stable, mis en cache

	def test_un_outil_puis_la_reponse(self):
		vus = []
		sortie, recus = self._jouer(
			[_reponse(appels=[("voir_dossier", {"dossier": "DPR-1"})]), _reponse("Le dossier est prêt.")],
			executer=lambda n, a: vus.append((n, a)) or {"dossier": "DPR-1"})
		self.assertEqual(sortie["reponse"], "Le dossier est prêt.")
		self.assertEqual(sortie["outils"], ["voir_dossier"])
		self.assertEqual(vus, [("voir_dossier", '{"dossier": "DPR-1"}')])
		suite = recus[1][0]
		self.assertEqual(suite[-2]["tool_calls"][0]["function"]["name"], "voir_dossier")
		self.assertEqual(suite[-1], {"role": "tool", "tool_call_id": "a0", "content": '{"dossier": "DPR-1"}'})

	def test_le_dernier_tour_interdit_les_outils(self):
		boucle = [_reponse(appels=[("lister_dossiers", {"recherche": None})])] * (moteur.MAX_TOURS - 1) + [_reponse("Voilà.")]
		sortie, recus = self._jouer(boucle)
		self.assertEqual(len(recus), moteur.MAX_TOURS)
		self.assertEqual([c for _, c in recus], ["auto"] * (moteur.MAX_TOURS - 1) + ["none"])
		self.assertEqual(sortie["reponse"], "Voilà.")

	def test_modele_qui_insiste_au_dernier_tour(self):
		boucle = [_reponse(appels=[("lister_dossiers", {"recherche": None})])] * moteur.MAX_TOURS
		sortie, _ = self._jouer(boucle)
		self.assertEqual(sortie["reponse"], moteur.SANS_REPONSE)

	def test_trop_d_outils_a_la_fois_recoivent_tous_une_reponse(self):
		nombreux = [("chercher_articles", {"recherche": "x%d" % i}) for i in range(moteur.MAX_OUTILS_PAR_TOUR + 2)]
		executes = []
		_, recus = self._jouer([_reponse(appels=nombreux), _reponse("ok")], executer=lambda n, a: executes.append(a) or {})
		self.assertEqual(len(executes), moteur.MAX_OUTILS_PAR_TOUR)
		reponses_outils = [m for m in recus[1][0] if m["role"] == "tool"]
		self.assertEqual(len(reponses_outils), len(nombreux))   # sinon l'API refuse le tour suivant
		self.assertIn("Trop de demandes", reponses_outils[-1]["content"])

	def test_duree_bornee(self):
		temps = iter([0, 0, 1000, 1000])
		sortie, recus = self._jouer([_reponse(appels=[("couts_ia", {})]), _reponse("jamais")], horloge=lambda: next(temps))
		self.assertEqual(sortie["reponse"], moteur.TROP_LONG)
		self.assertEqual(len(recus), 1)

	def test_reponse_nettoyee(self):
		brut = "## Titre\nVoir [le guide](https://exemple.test/x) ou https://exemple.test/y\n```js\nalert(1)\n```\n\n\n\nFin"
		self.assertEqual(moteur.nettoyer_reponse(brut), "Titre\nVoir le guide ou \n\nFin")
		self.assertEqual(len(moteur.nettoyer_reponse("a" * 9000)), moteur.MAX_REPONSE)

	def test_entrees_refusees(self):
		for mauvaise in ("", "   ", None, 12, "x" * (moteur.MAX_QUESTION + 1)):
			with self.assertRaises(moteur.EntreeInvalide):
				moteur.question_valide(mauvaise)
		for mauvais in ("pas du json", '{"role": "user"}', [{"role": "system", "content": "x"}], [{"role": "user", "content": 3}]):
			with self.assertRaises(moteur.EntreeInvalide):
				moteur.historique_valide(mauvais)

	def test_historique_borne(self):
		long = [{"role": "user" if i % 2 == 0 else "assistant", "content": "m%d " % i + "x" * 2500} for i in range(12)]
		propre = moteur.historique_valide(json.dumps(long))
		self.assertEqual(len(propre), moteur.MAX_HISTORIQUE)
		self.assertTrue(propre[-1]["content"].startswith("m11"))
		with self.assertRaises(moteur.EntreeInvalide):   # une discussion énorme est refusée avant d'être lue
			moteur.historique_valide(json.dumps(long * 4))
		self.assertTrue(all(len(m["content"]) <= moteur.MAX_MESSAGE for m in propre))
		self.assertEqual(moteur.historique_valide(None), [])


class TestOutils(unittest.TestCase):
	def test_definitions_au_format_strict(self):
		for espace in G.ESPACES:
			noms = set()
			for d in outils.definitions(espace):
				f = d["function"]
				self.assertTrue(f["strict"])
				self.assertFalse(f["parameters"]["additionalProperties"])
				self.assertEqual(sorted(f["parameters"]["required"]), sorted(f["parameters"]["properties"]))
				self.assertNotIn(f["name"], noms)
				noms.add(f["name"])
			self.assertLessEqual(len(noms), 12, "trop d'outils : le petit modèle s'y perd")

	def test_chaque_espace_ne_propose_que_ses_actions(self):
		def actions(espace):
			d = next(d for d in outils.definitions(espace) if d["function"]["name"] == "preparer_action")
			return set(d["function"]["parameters"]["properties"]["action"]["enum"])

		self.assertEqual(actions("documents_produit") | actions("studio_emballage"), set(A.ACTIONS))
		self.assertFalse(actions("documents_produit") & actions("studio_emballage"))
		self.assertIn("traduire", actions("documents_produit"))
		self.assertIn("composer_pdf", actions("studio_emballage"))

	def test_aucun_outil_n_ecrit(self):
		"""Le modèle n'a que des lectures, des boutons et des préparations : jamais d'exécution directe."""
		for espace in G.ESPACES:
			for d in outils.definitions(espace):
				nom = d["function"]["name"]
				self.assertTrue(nom.startswith(("chercher_", "voir_", "lister_", "consulter_", "couts_", "proposer_", "preparer_")), nom)

	def test_boutons(self):
		b = outils.bouton("documents_produit", "dossier", "DPR-2026-00002", "relire")
		self.assertEqual(b, {"libelle": "Ouvrir le dossier DPR-2026-00002 — Relire et produire", "cible": "dossier",
		                     "nom": "DPR-2026-00002", "route": ["documents-produit", "DPR-2026-00002"], "etape": "relire"})
		# Une étape inventée est ignorée, le bouton reste.
		self.assertNotIn("etape", outils.bouton("studio_emballage", "design", "EMB-1", "9"))
		self.assertEqual(outils.bouton("studio_emballage", "design", "EMB-1", "4")["etape"], "4")
		self.assertEqual(outils.bouton("documents_produit", "article", "AP-M", None)["route"], ["Form", "Item", "AP-M"])
		for cible, nom, espace in (("dossier", None, "documents_produit"), ("guide", None, "studio_emballage"),
		                           ("ailleurs", "x", "documents_produit")):
			with self.assertRaises(ValueError):
				outils.bouton(espace, cible, nom, None)
		with self.assertRaises(ValueError):   # document que l'utilisateur ne peut pas ouvrir : pas de bouton
			outils.bouton("documents_produit", "dossier", "DPR-9", None, existe=lambda genre, nom: False)

	def test_executer_ne_leve_jamais(self):
		session = outils.Session("documents_produit")
		self.assertEqual(outils.executer(session, "supprimer_tout", "{}"), {"erreur": "Outil inconnu."})
		# Un outil de l'autre espace est inconnu ici.
		self.assertEqual(outils.executer(session, "voir_design", '{"design": "EMB-1"}'), {"erreur": "Outil inconnu."})
		with patch("aquaworld_ia.assistant.lecture.voir_dossier", side_effect=frappe.PermissionError):
			self.assertIn("pas le droit", outils.executer(session, "voir_dossier", '{"dossier": "DPR-1"}')["erreur"])
		with patch("aquaworld_ia.assistant.lecture.voir_dossier", side_effect=frappe.DoesNotExistError):
			self.assertIn("Introuvable", outils.executer(session, "voir_dossier", "pas du json")["erreur"])
		with patch("aquaworld_ia.assistant.lecture.voir_dossier", side_effect=RuntimeError("boum")), \
		     patch.object(frappe, "log_error"), patch.object(frappe, "get_traceback", return_value=""):
			self.assertIn("raison technique", outils.executer(session, "voir_dossier", '{"dossier": "DPR-1"}')["erreur"])

	def test_une_seule_action_par_reponse_et_trois_boutons(self):
		session = outils.Session("documents_produit")
		carte = {"jeton": "j", "titre": "Rédiger la fiche technique par l’IA", "lignes": [], "cout": A.PAYANT, "action": "rediger_fiche"}
		with patch.object(A, "preparer", return_value=carte) as preparer:
			premier = outils.executer(session, "preparer_action", json.dumps({"action": "rediger_fiche", "nom": "DPR-1", "article": None, "document": None, "langue": None}))
			second = outils.executer(session, "preparer_action", json.dumps({"action": "rediger_manuel", "nom": "DPR-1", "article": None, "document": None, "langue": None}))
		self.assertTrue(premier["ok"])
		self.assertIn("Rien n’est encore fait", premier["a_dire"])
		self.assertIn("une seule", second["erreur"])
		self.assertEqual(preparer.call_count, 1)
		self.assertEqual(session.proposition, carte)
		with patch.object(outils, "_existe", return_value=True):
			for i in range(5):
				outils.executer(session, "proposer_bouton", json.dumps({"cible": "dossier", "nom": "DPR-%d" % i, "etape": None}))
		self.assertEqual(len(session.boutons), 3)

	def test_refus_d_une_action_explique_au_modele(self):
		session = outils.Session("studio_emballage")
		with patch.object(A, "preparer", side_effect=A.Refus("Le PDF ne peut pas encore être composé. Renseignez les dimensions : hauteur.")):
			r = outils.executer(session, "preparer_action", json.dumps({"action": "composer_pdf", "nom": "EMB-1", "article": None, "document": None, "langue": None}))
		self.assertEqual(r, {"erreur": "Le PDF ne peut pas encore être composé. Renseignez les dimensions : hauteur."})
		self.assertIsNone(session.proposition)


class TestActions(unittest.TestCase):
	def setUp(self):
		self.cache = {}
		faux = SimpleNamespace(
			set_value=lambda cle, valeur, expires_in_sec=None: self.cache.__setitem__(cle, valeur),
			get_value=lambda cle, expires=False: self.cache.get(cle),
			delete_value=lambda cle: self.cache.pop(cle, None))
		for p in (patch.object(frappe, "cache", return_value=faux),
		          patch.object(frappe, "session", SimpleNamespace(user="salma@exemple.test"), create=True),
		          patch.object(frappe, "local", SimpleNamespace(site="essai"), create=True),
		          patch.object(frappe, "generate_hash", side_effect=lambda length=40: "J" * length),
		          patch.object(frappe, "clear_messages"),
		          patch.object(A, "_", lambda texte: texte),   # sans site, la traduction cherche un cache absent
		          patch.object(frappe, "throw", side_effect=lambda msg, exc=frappe.ValidationError, **k: (_ for _ in ()).throw(exc(msg)))):
			p.start()
			self.addCleanup(p.stop)

	def test_action_d_un_autre_espace_refusee(self):
		with self.assertRaises(A.Refus):
			A.preparer("studio_emballage", "rediger_fiche", nom="DPR-1")
		with self.assertRaises(A.Refus):
			A.preparer("documents_produit", "effacer", nom="DPR-1")

	def test_preparer_garde_la_demande_puis_confirmer_l_execute_une_fois(self):
		verifie = {"titre": "Composer le PDF pour l’imprimeur", "lignes": [["Design", "EMB-1"]], "params": {"nom": "EMB-1"}}
		with patch.object(A, "_verifier", return_value=verifie) as verifier:
			carte = A.preparer("studio_emballage", "composer_pdf", nom=" EMB-1 ", article=None)
		verifier.assert_called_once_with("composer_pdf", {"nom": "EMB-1"})
		self.assertEqual(carte["cout"], A.GRATUIT)
		self.assertNotIn("params", carte)                      # le navigateur ne reçoit que le jeton et le texte
		self.assertEqual(len(self.cache), 1)
		self.assertNotIn(carte["jeton"], next(iter(self.cache)))   # la clé du cache ne contient pas le jeton en clair
		with patch.object(A, "_executer", return_value={"message": "lancé"}) as executer:
			self.assertEqual(A.confirmer(carte["jeton"]), {"message": "lancé"})
			executer.assert_called_once_with("composer_pdf", {"nom": "EMB-1"})
			with self.assertRaises(frappe.ValidationError):    # une confirmation ne sert qu'une fois
				A.confirmer(carte["jeton"])
			self.assertEqual(executer.call_count, 1)

	def test_confirmation_d_un_autre_utilisateur_refusee(self):
		with patch.object(A, "_verifier", return_value={"titre": "t", "lignes": [], "params": {"nom": "DPR-1"}}):
			carte = A.preparer("documents_produit", "rediger_fiche", nom="DPR-1")
		frappe.session.user = "jamel@exemple.test"
		with patch.object(A, "_executer") as executer:
			with self.assertRaises(frappe.PermissionError):
				A.confirmer(carte["jeton"])
			A.annuler(carte["jeton"])                           # l'annulation d'un autre ne supprime rien non plus
		executer.assert_not_called()
		self.assertEqual(len(self.cache), 1)

	def test_jeton_invalide_ou_expire(self):
		for jeton in ("", None, "court", "x" * 30 + "; drop"):
			with self.assertRaises(frappe.ValidationError):
				A.confirmer(jeton)
		with self.assertRaises(frappe.ValidationError):
			A.confirmer("Z" * 40)

	def test_annuler_efface_la_demande(self):
		with patch.object(A, "_verifier", return_value={"titre": "t", "lignes": [], "params": {"nom": "DPR-1"}}):
			carte = A.preparer("documents_produit", "rediger_fiche", nom="DPR-1")
		A.annuler(carte["jeton"])
		self.assertEqual(self.cache, {})

	def test_cache_indisponible_pas_de_bouton_confirmer(self):
		frappe.cache.return_value.set_value = lambda *a, **k: None   # Redis muet : rien n'est gardé
		with patch.object(A, "_verifier", return_value={"titre": "t", "lignes": [], "params": {}}):
			with self.assertRaises(A.Refus):
				A.preparer("documents_produit", "rediger_fiche", nom="DPR-1")

	def test_chaque_action_appelle_la_fonction_de_l_ecran(self):
		service, studio, resolution, textes = MagicMock(), MagicMock(), MagicMock(), MagicMock()
		service.creer.return_value = {"name": "DPR-9"}
		studio.nouveau.return_value = {"name": "EMB-9"}
		studio.dupliquer.return_value = {"name": "EMB-10"}
		modules = {"aquaworld_ia.documents_produit.service": service, "aquaworld_ia.emballage.studio": studio,
		           "aquaworld_ia.emballage.resolution": resolution, "aquaworld_ia.emballage.textes": textes}
		import aquaworld_ia.documents_produit as dp
		import aquaworld_ia.emballage as em

		with patch.dict("sys.modules", modules), patch.object(dp, "service", service, create=True), \
		     patch.object(em, "studio", studio, create=True), patch.object(em, "resolution", resolution, create=True), \
		     patch.object(em, "textes", textes, create=True):
			self.assertEqual(A._executer("creer_dossier", {"article": "AP-M"})["ouvrir"], {"cible": "dossier", "nom": "DPR-9", "etape": "preparer"})
			service.creer.assert_called_once_with("AP-M")
			for action, attendu in (("rediger_fiche", "fiche"), ("rediger_manuel", "manuel"), ("rediger_les_deux", "les_deux"),
			                        ("generer_pdf", "pdf"), ("valider_version", "valider"), ("fiches_variantes", "variantes")):
				service.lancer.reset_mock()
				A._executer(action, {"nom": "DPR-1", "document": "DOC-1"})
				self.assertEqual(service.lancer.call_args.args, ("DPR-1", attendu))
			A._executer("traduire", {"nom": "DPR-1", "document": "DOC-1", "langue": "en", "libelle": "Anglais"})
			self.assertEqual(service.lancer.call_args.kwargs, {"document_name": "DOC-1", "langue": "en", "libelle": "Anglais"})
			self.assertEqual(A._executer("creer_design", {"article": "Rob-LI"})["ouvrir"]["nom"], "EMB-9")
			self.assertEqual(A._executer("dupliquer_design", {"nom": "EMB-1", "article": "Rob-LC"})["ouvrir"]["nom"], "EMB-10")
			studio.dupliquer.assert_called_once_with("EMB-1", "Rob-LC")
			A._executer("composer_pdf", {"nom": "EMB-1"})
			resolution.lancer_pdf.assert_called_once_with("EMB-1")
			A._executer("proposer_textes", {"nom": "EMB-1"})
			textes.preparer.assert_called_once_with("EMB-1")

	def test_toutes_les_actions_sont_executables(self):
		"""Une action ajoutée au catalogue sans branche d'exécution se verrait ici."""
		for action in A.ACTIONS:
			with self.subTest(action=action):
				self.assertTrue("lancer" in A.ACTIONS[action] or action in (
					"creer_dossier", "creer_design", "dupliquer_design", "composer_pdf", "proposer_textes"))


class TestLimites(unittest.TestCase):
	def test_defauts_quand_rien_n_est_enregistre(self):
		self.assertEqual(limites.lire({}), {"actif": True, "modele": "gpt-6-luna", "plafond_usd": 5.0,
		                                    "questions_heure": 30, "questions_jour": 100})

	def test_valeurs_saisies(self):
		r = limites.lire({"assistant_actif": 0, "modele_assistant": " gpt-6.1-terra ", "assistant_plafond_usd": 0,
		                  "assistant_questions_heure": 0, "assistant_questions_jour": 99999})
		self.assertEqual(r, {"actif": False, "modele": "gpt-6.1-terra", "plafond_usd": 0.0, "questions_heure": 1, "questions_jour": 5000})
		self.assertEqual(limites.lire(SimpleNamespace(assistant_actif="1", assistant_plafond_usd=-3))["plafond_usd"], 5.0)

	def test_le_modele_par_defaut_est_le_moins_cher(self):
		from aquaworld_ia.ia import couts

		prix = {m: sum(couts.tarifs_texte(m)) for m in couts.TARIFS_TEXTE_PAR_MODELE if m.startswith("gpt-6")}
		self.assertEqual(min(prix, key=prix.get), limites.MODELE_DEFAUT)

	def test_budget(self):
		r = limites.lire({})
		traduction = patch.object(limites, "_", lambda texte: texte)   # sans site, la traduction cherche un cache absent
		traduction.start()
		self.addCleanup(traduction.stop)
		with patch.object(limites, "depense_assistant", return_value=4.995), \
		     patch.object(frappe, "throw", side_effect=frappe.ValidationError):
			with self.assertRaises(frappe.ValidationError):
				limites.verifier_budget(r)
		with patch.object(limites, "depense_assistant", return_value=1.0), \
		     patch("aquaworld_ia.ia.client.reglages", return_value={"plafond_mensuel_usd": 50}), \
		     patch("aquaworld_ia.ia.journal.cout_du_mois", return_value=49.999), \
		     patch.object(frappe, "throw", side_effect=frappe.ValidationError):
			with self.assertRaises(frappe.ValidationError):
				limites.verifier_budget(r)
		with patch.object(limites, "depense_assistant", return_value=1.0), \
		     patch("aquaworld_ia.ia.client.reglages", return_value={"plafond_mensuel_usd": 0}), \
		     patch("aquaworld_ia.ia.journal.cout_du_mois", return_value=900):
			limites.verifier_budget(r)   # pas de plafond général : seul le budget de l'assistant compte


class TestAppelModele(unittest.TestCase):
	def setUp(self):
		self.api = MagicMock()
		message = SimpleNamespace(content=None, tool_calls=[SimpleNamespace(id="c1", function=SimpleNamespace(name="voir_dossier", arguments='{"dossier":"DPR-1"}'))])
		self.api.with_options.return_value.chat.completions.create.return_value = SimpleNamespace(
			usage=SimpleNamespace(prompt_tokens=100, completion_tokens=7),
			choices=[SimpleNamespace(message=message, finish_reason="tool_calls")])
		for p in (patch.object(client, "reglages", return_value=SimpleNamespace(modele_texte="texte-general")),
		          patch.object(client, "_ai_settings", return_value=None),
		          patch.object(client, "cle_api", return_value="cle-factice-test"),
		          patch("openai.OpenAI", return_value=self.api)):
			p.start()
			self.addCleanup(p.stop)
		p = patch("aquaworld_ia.ia.journal.enregistrer")
		self.journal = p.start()
		self.addCleanup(p.stop)

	def test_modele_impose_reponse_bornee_et_journal(self):
		definitions = outils.definitions("documents_produit")
		r = chat.chat_outils([{"role": "user", "content": "x"}], fonctionnalite="Assistant — Documents produit",
		                     modele="gpt-6-luna", outils=definitions)
		self.assertEqual(r["tool_calls"], [{"id": "c1", "name": "voir_dossier", "arguments": '{"dossier":"DPR-1"}'}])
		self.assertEqual(self.api.with_options.call_args.kwargs, {"timeout": 40.0, "max_retries": 0})
		envoye = self.api.with_options.return_value.chat.completions.create.call_args.kwargs
		self.assertEqual(envoye["model"], "gpt-6-luna")           # jamais le modèle général de l'app
		self.assertEqual(envoye["max_completion_tokens"], 700)
		self.assertEqual(envoye["reasoning_effort"], "none")
		self.assertIs(envoye["store"], False)
		self.assertEqual(envoye["tool_choice"], "auto")
		self.assertEqual(self.journal.call_args.kwargs["fonctionnalite"], "Assistant — Documents produit")
		self.assertEqual(self.journal.call_args.kwargs["modele"], "gpt-6-luna")
		self.assertIsNone(self.journal.call_args.kwargs["erreur"])

	def test_modele_classique_sans_reglage_de_raisonnement(self):
		chat.chat_outils([{"role": "user", "content": "x"}], fonctionnalite="Assistant — Studio emballage", modele="gpt-4o-mini")
		envoye = self.api.with_options.return_value.chat.completions.create.call_args.kwargs
		self.assertNotIn("reasoning_effort", envoye)
		self.assertNotIn("tools", envoye)

	def test_erreur_journalisee_sans_son_contenu(self):
		self.api.with_options.return_value.chat.completions.create.side_effect = RuntimeError("clé sk-secret refusée")
		with self.assertRaises(RuntimeError):
			chat.chat_outils([{"role": "user", "content": "x"}], fonctionnalite="Assistant — Documents produit", modele="gpt-6-luna")
		self.assertEqual(self.journal.call_args.kwargs["erreur"], "RuntimeError")


if __name__ == "__main__":
	unittest.main()
