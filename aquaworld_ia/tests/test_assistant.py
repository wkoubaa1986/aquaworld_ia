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
				self.assertTrue("lancer" in A.ACTIONS[action] or A.ACTIONS[action].get("retouche")
				                or A.ACTIONS[action].get("sur_la_fiche") or action in (
					"appliquer_format", "creer_dossier", "creer_design", "dupliquer_design", "composer_pdf", "proposer_textes"))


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


class TestPlan(unittest.TestCase):
	"""30/11/2026 — « le dessus n'a pas les mêmes couleurs… je parle du texte » : l'assistant répondait qu'il ne
	voyait pas les couleurs. Il lit maintenant le plan, et surtout ce qui diffère d'une face à l'autre."""

	def faces(self):
		from aquaworld_ia.assistant import plan as P

		nom = lambda x, y, couleur: {"zone": "nom", "libelle": "Nom du produit", "x": x, "y": y, "w": 224.6, "h": 29.6,
		                             "style": {"texte": couleur}, "typo": {"police": "Poppins", "taille": 60, "gras": True, "align": "center"}}
		apercu = [
			{"code": "avant", "libelle": "Face avant", "x": 148, "y": 153, "w": 335, "h": 430, "copie_de": None, "personnalisee": True,
			 "zones": [{"zone": "logo", "libelle": "Logo", "x": 192.7, "y": 159.9, "w": 244, "h": 92}, nom(205.2, 259.9, "#245c89")]},
			{"code": "dessus", "libelle": "Dessus", "x": 148, "y": 23, "w": 335, "h": 130, "copie_de": None, "personnalisee": True,
			 "zones": [nom(192.3, 129.5, "#113c5f")]},
			{"code": "arriere", "libelle": "Face arrière", "x": 613, "y": 153, "w": 335, "h": 430, "copie_de": "avant", "personnalisee": False,
			 "zones": [nom(670.2, 259.9, "#245c89")]},
			{"code": "cote_droit", "libelle": "Côté droit", "x": 483, "y": 153, "w": 130, "h": 430, "copie_de": None, "personnalisee": False,
			 "zones": [{"zone": "caracteristiques", "libelle": "Caractéristiques", "x": 490, "y": 261, "w": 114, "h": 232}]},
		]
		return P, P.decrire(apercu, fonds={"avant": {"mode": "blanc"}, "dessus": {"mode": "couleur", "couleur": "#0b1f3a"}},
		                    image_fond=True, nom_produit="TRIPLE STAGE WATER FILTER", textes={"caracteristiques": ["3 étages", "10 pouces"]},
		                    defauts={"caracteristiques": ("Poppins", 12.0)})

	def test_la_difference_de_couleur_entre_deux_faces_est_nommee(self):
		P, faces = self.faces()
		self.assertEqual(P.differences(faces), [{"element": "Nom du produit", "reglage": "couleur du texte",
		                                         "par_face": {"Face avant": "#245c89 (bleu foncé)", "Dessus": "#113c5f (bleu très foncé)"}}])
		# La face copiée n'est pas comparée : elle suit sa source, on la dit telle.
		arriere = P.trouver_face(faces, "face arrière")
		self.assertIn("copie de « Face avant »", arriere["mise_en_page"])

	def test_chaque_texte_dit_sa_couleur_sa_police_et_sa_taille(self):
		P, faces = self.faces()
		nom = P.trouver_face(faces, "dessus")["elements"][0]
		self.assertEqual((nom["couleur_du_texte"], nom["police"], nom["taille_pt"], nom["alignement"], nom["texte"]),
		                 ("#113c5f (bleu très foncé), imposée sur cet élément", "Poppins", 60, "centré", "TRIPLE STAGE WATER FILTER"))
		self.assertEqual(nom["position_mm"], "à 44 mm du bord gauche et 106 mm du haut de la face")
		# Rien d'imposé : la couleur vient du fond de la face quand il est uni, la police et la taille du design.
		libre = P.element({"zone": "accroche", "libelle": "Accroche", "x": 0, "y": 0, "w": 10, "h": 10},
		                  {"x": 0, "y": 0}, P.texte_sur("#0b1f3a"), defauts={"accroche": (None, 11)})
		self.assertEqual((libre["couleur_du_texte"], libre["police"], libre["taille_pt"]),
		                 ("#ffffff (blanc), par défaut selon le fond de la face", "celle du design (par défaut)", "11 (par défaut)"))
		# Sur une image, la couleur par défaut dépend de l'image : l'assistant ne l'invente pas.
		cote = P.trouver_face(faces, "Côté droit")
		self.assertEqual(cote["fond"], "Automatique : l’image de fond du design")
		self.assertIn("dépend de l’image de fond", cote["elements"][0]["couleur_du_texte"])
		self.assertEqual(cote["elements"][0]["taille_pt"], "12 (par défaut)")
		self.assertEqual(cote["elements"][0]["texte"], "3 étages · 10 pouces")

	def test_le_bilan_du_fond_dit_ou_l_image_est_imprimee_et_pourquoi_pas_ailleurs(self):
		"""30/11/2026 — « pourquoi dans Édition je ne vois pas l'image de fond ? … elle n'est pas appliquée » : les
		six faces étaient réglées sur « Blanc », et la vue Édition ne dessine de toute façon pas le fond du design."""
		P, faces = self.faces()     # avant : Blanc ; dessus : Couleur ; arrière (copie) et côté droit : Automatique
		bilan = P.bilan_fond(faces, image_fond=True, continu=True)
		self.assertEqual(bilan["reglage_fond_de_chaque_face"],
		                 {"Face avant": "Blanc", "Dessus": "Couleur #0b1f3a", "Face arrière": "Automatique", "Côté droit": "Automatique"})
		self.assertEqual(bilan["image_de_fond_imprimee_sur"], ["Face arrière", "Côté droit"])
		self.assertIn("Face avant = Blanc", bilan["pourquoi_pas_ailleurs"])
		self.assertIn("« Automatique » ou « Image de fond »", bilan["pourquoi_pas_ailleurs"])
		self.assertIn("ne dessine PAS", bilan["dans_la_vue_edition"])
		self.assertIn("DERNIER PDF", bilan["dans_la_vue_edition"])
		# « C'est déjà le cas » : la colonne de gauche parle de la couleur du design, pas des faces.
		self.assertIn("Ne suppose pas un défaut d’enregistrement", bilan["si_la_personne_dit_que_c_est_deja_regle"])
		# Une face copiée garde son propre fond : l'arrière imprime l'image alors que l'avant est blanc.
		self.assertIn("son fond, lui, se règle sur elle-même", P.trouver_face(faces, "arriere")["mise_en_page"])
		# Toutes les faces sur Blanc : le cas de la capture.
		blanches = P.decrire([{"code": c, "libelle": c, "x": 0, "y": 0, "w": 10, "h": 10, "zones": []} for c in ("avant", "dessus")],
		                     fonds={"avant": {"mode": "blanc"}, "dessus": {"mode": "blanc"}}, image_fond=True)
		self.assertEqual(P.bilan_fond(blanches, True)["image_de_fond_imprimee_sur"], "aucune face")
		# Sans image de fond : rien à expliquer.
		self.assertEqual(set(P.bilan_fond(faces, image_fond=False)), {"image_de_fond_du_design", "fond_continu_sur_toutes_les_faces", "reglage_fond_de_chaque_face"})
		# L'image est imprimée partout : rien à contredire.
		partout = P.decrire([{"code": "avant", "libelle": "Face avant", "x": 0, "y": 0, "w": 10, "h": 10, "zones": []}], image_fond=True)
		self.assertNotIn("si_la_personne_dit_que_c_est_deja_regle", P.bilan_fond(partout, True))

	def test_une_valeur_par_defaut_identique_n_est_pas_une_difference(self):
		from aquaworld_ia.assistant import plan as P

		face = lambda nom, typo: {"face": nom, "elements": [P.element(
			{"zone": "caracteristiques", "libelle": "Caractéristiques", "x": 0, "y": 0, "w": 10, "h": 10, "typo": typo},
			{"x": 0, "y": 0}, P.SOMBRE, defauts={"caracteristiques": ("Poppins", 8.5)})]}
		self.assertEqual(P.differences([face("A", {}), face("B", {"police": "Poppins", "taille": 8.5})]), [])
		self.assertEqual([d["reglage"] for d in P.differences([face("A", {}), face("B", {"taille": 9})])], ["taille (pt)"])

	def test_vue_d_ensemble_courte_et_face_retrouvee_par_son_nom(self):
		P, faces = self.faces()
		vue = P.vue_d_ensemble(faces)
		self.assertEqual(vue["faces"][1]["elements"], ["Nom du produit — texte #113c5f (bleu très foncé) imposé, police Poppins, taille 60 pt"])
		self.assertEqual(vue["faces"][0]["elements"][0], "Logo — aucun logo choisi")
		# Le résultat d'un outil est coupé à 6 000 caractères : six faces chargées doivent tenir.
		self.assertLess(len(json.dumps(P.vue_d_ensemble(faces * 3), ensure_ascii=False)), 6000)
		for demande, code in (("Dessus", "dessus"), ("dessus", "dessus"), ("cote_droit", "cote_droit"), ("côté droit", "cote_droit"),
		                      ("FACE AVANT", "avant"), ("arriere", "arriere")):
			self.assertEqual(P.trouver_face(faces, demande)["code"], code, demande)
		self.assertIsNone(P.trouver_face(faces, "face"))        # deux faces possibles : on ne devine pas
		self.assertIsNone(P.trouver_face(faces, "rabat"))

	def test_noms_des_couleurs(self):
		from aquaworld_ia.assistant import plan as P

		for hexa, nom in (("#ffffff", "blanc"), ("#000000", "noir"), ("#111827", "bleu très foncé"), ("#245c89", "bleu foncé"),
		                  ("#113c5f", "bleu très foncé"), ("#dc2626", "rouge"), ("#16a34a", "vert foncé"), ("#9ca3af", "gris"),
		                  ("#fde68a", "jaune clair")):
			self.assertEqual(P.nom_couleur(hexa), nom, hexa)
		self.assertIsNone(P.nom_couleur("bleu"))
		self.assertIsNone(P.nom_couleur(None))
		# Un logo en image donne dix bleus à un point d'écart : un seul est gardé ; le blanc n'est pas proposé.
		self.assertEqual(P.couleurs_distinctes(["#124573", "#114573", "#114572", "#104371", "#FFFFFF", "#dceff8", "#2c89c7", None, "bleu"]),
		                 ["#124573", "#2c89c7"])


class TestEcranEtCout(unittest.TestCase):
	def test_la_selection_du_plan_est_reduite_a_des_valeurs_sures(self):
		from aquaworld_ia.assistant import api

		e = api._ecran("studio_emballage", json.dumps({"nom": "EMB-1", "etape": "3", "vue": "plan", "face": "dessus", "zone": 1}))
		self.assertEqual((e["face"], e["zone"]), ("dessus", 1))
		for face, zone in (("Dessus'; drop", 1), (None, 1), ("dessus", -1), ("dessus", "1"), ("dessus", True), ("x" * 41, 0)):
			e = api._ecran("studio_emballage", {"nom": "EMB-1", "face": face, "zone": zone})
			self.assertFalse(e["face"] and e["zone"] is not None and (face, zone) != (e["face"], e["zone"]))
		self.assertEqual(api._ecran("studio_emballage", {"face": "rabat#h_avant", "zone": 0})["face"], "rabat#h_avant")
		self.assertIsNone(api._ecran("studio_emballage", {"face": "Dessus'; drop", "zone": 1})["face"])
		self.assertIsNone(api._ecran("studio_emballage", {"face": "dessus", "zone": True})["zone"])

	def test_la_fenetre_ouverte_est_transmise_bornee(self):
		"""30/11/2026 — « l'assistant doit être disponible à n'importe quelle fenêtre » : il sait aussi laquelle."""
		from aquaworld_ia.assistant import api

		e = api._ecran("studio_emballage", json.dumps({"nom": "EMB-1", "fenetre": {
			"titre": "  Améliorer la photo\n du produit par IA ", "boutons": ["Générer", "Générer", "", 7, "x" * 200] + ["b%d" % i for i in range(30)],
			"champs": ["Que changer ?", None, {"a": 1}], "autre": "ignoré"}}))
		f = e["fenetre"]
		self.assertEqual((f["titre"], f["champs"]), ("Améliorer la photo du produit par IA", ["Que changer ?"]))
		self.assertEqual((f["boutons"][0], len(f["boutons"]), max(len(b) for b in f["boutons"])), ("Générer", 14, 60))
		self.assertNotIn("autre", f)
		self.assertNotIn("message_affiche", f)
		erreur = api._ecran("studio_emballage", {"fenetre": {"titre": "Message", "boutons": [], "message": "  La hauteur\n manque. " + "x" * 900}})["fenetre"]
		self.assertTrue(erreur["message_affiche"].startswith("La hauteur manque."))
		self.assertEqual(len(erreur["message_affiche"]), 400)
		for brut in (None, "texte", [], {}, {"titre": 5}, {"boutons": "Générer"}):
			self.assertIsNone(api._ecran("studio_emballage", {"fenetre": brut})["fenetre"], brut)
		# Elle arrive au modèle avec sa consigne, même sans document ouvert.
		with patch.object(frappe, "db", MagicMock()), patch.object(frappe, "session", SimpleNamespace(user="s@x.test"), create=True), \
		     patch.object(frappe, "has_permission", return_value=True), patch.object(api, "nowdate", return_value="2026-11-30"):
			faits = api._faits("studio_emballage", {"nom": None, "fenetre": f})
		self.assertEqual(faits["fenetre_ouverte_devant_la_personne"]["titre"], "Améliorer la photo du produit par IA")
		self.assertIn("ne citant que ces boutons", faits["fenetre_ouverte_devant_la_personne"]["consigne"])
		with patch.object(frappe, "db", MagicMock()), patch.object(frappe, "session", SimpleNamespace(user="s@x.test"), create=True), \
		     patch.object(frappe, "has_permission", return_value=True), patch.object(api, "nowdate", return_value="2026-11-30"):
			self.assertNotIn("fenetre_ouverte_devant_la_personne", api._faits("studio_emballage", {"nom": None, "fenetre": None}))

	def test_le_cout_va_au_document_que_le_serveur_a_relu(self):
		from aquaworld_ia.assistant import api

		self.assertEqual(api._document_ouvert("studio_emballage", {"design_ouvert": {"design": "EMB-2026-0013"}}), "EMB-2026-0013")
		self.assertEqual(api._document_ouvert("documents_produit", {"dossier_ouvert": {"dossier": "DPR-2026-00004"}}), "DPR-2026-00004")
		# Liste, document supprimé ou non autorisé : aucun bilan relu, donc aucun rattachement.
		self.assertIsNone(api._document_ouvert("studio_emballage", {"page": "aucun design ouvert"}))
		self.assertIsNone(api._document_ouvert("documents_produit", {"page": "document illisible (supprimé ou non autorisé)"}))
		# Le nom envoyé par le navigateur ne suffit pas.
		self.assertIsNone(api._document_ouvert("studio_emballage", {"dossier_ouvert": {"dossier": "DPR-1"}}))

	def test_l_appel_au_modele_porte_le_document(self):
		api_openai = MagicMock()
		api_openai.with_options.return_value.chat.completions.create.return_value = SimpleNamespace(
			choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None), finish_reason="stop")],
			usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2))
		with patch.object(chat, "client_et_modele", return_value=(api_openai, "x", None)), \
		     patch.object(chat.journal, "enregistrer") as enregistrer:
			chat.chat_outils([{"role": "user", "content": "?"}], fonctionnalite="Assistant — Studio emballage",
			                 modele="gpt-6-luna", doc=("Design Emballage", "EMB-2026-0013"))
			chat.chat_outils([{"role": "user", "content": "?"}], fonctionnalite="Assistant — Studio emballage", modele="gpt-6-luna")
		self.assertEqual(enregistrer.call_args_list[0].kwargs["doc"], ("Design Emballage", "EMB-2026-0013"))
		self.assertIsNone(enregistrer.call_args_list[1].kwargs["doc"])


class TestRetrouver(unittest.TestCase):
	"""30/11/2026 — « le même logo que le design double » : « je ne trouve pas de design nommé double, donnez-moi son
	numéro ». Le design existait sous le nom de son article, et l'assistant ne proposait rien."""

	DESIGNS = [
		{"name": "EMB-2026-0013", "nom_produit": "TRIPLE STAGE WATER FILTER", "article": "P-F-T-10'-O-SC", "nom_article": "Porte filtre, triple bleu, 10'"},
		{"name": "EMB-2026-0010", "nom_produit": "Dual Stage Water Filter", "article": "P-F-D-10'-O-SC", "nom_article": "Porte filtre, double bleu, 10'"},
		{"name": "EMB-2026-0009", "nom_produit": "DRINKING WATER FAUCET", "article": "Rob-LI", "nom_article": "Robinet, Luxe Inox"},
		{"name": "EMB-2026-0008", "nom_produit": "DRINKING WATER FAUCET", "article": "Rob-LC", "nom_article": "Robinet, Luxe Chromé"},
	]
	CHAMPS = ("name", "nom_produit", "article", "nom_article")

	def noms(self, recherche):
		from aquaworld_ia.assistant import recherche as R

		exactes, proches = R.classer(self.DESIGNS, recherche, self.CHAMPS)
		return [l["name"] for l in exactes], [l["name"] for l in proches]

	def test_un_design_se_retrouve_par_le_nom_de_son_article(self):
		self.assertEqual(self.noms("double"), (["EMB-2026-0010"], []))
		self.assertEqual(self.noms("le design double"), (["EMB-2026-0010"], []))        # les mots vides ne comptent pas
		self.assertEqual(self.noms("Dual"), (["EMB-2026-0010"], []))
		self.assertEqual(self.noms("robinet chrome"), (["EMB-2026-0008"], []))           # sans accent, mot par mot
		self.assertEqual(self.noms("filtre triple"), (["EMB-2026-0013"], []))            # dans le désordre
		self.assertEqual(self.noms("0009"), (["EMB-2026-0009"], []))
		self.assertEqual(self.noms("robinet")[0], ["EMB-2026-0009", "EMB-2026-0008"])    # plusieurs : l'ordre reçu est gardé
		self.assertEqual(self.noms(""), ([d["name"] for d in self.DESIGNS], []))

	def test_sans_resultat_exact_les_plus_proches(self):
		self.assertEqual(self.noms("robinet doré"), ([], ["EMB-2026-0009", "EMB-2026-0008"]))   # un mot sur deux
		self.assertEqual(self.noms("tripple"), ([], ["EMB-2026-0013"]))                         # faute de frappe
		self.assertEqual(self.noms("zorglub"), ([], []))

	def test_la_reponse_donne_toujours_de_quoi_proposer(self):
		from aquaworld_ia.assistant import recherche as R

		montrer = lambda l: {"design": l["name"], "libelle": l["name"] + " — " + l["nom_produit"]}
		un = R.reponse("designs", self.DESIGNS, "double", self.CHAMPS, 12, montrer)
		self.assertEqual([d["design"] for d in un["designs"]], ["EMB-2026-0010"])
		self.assertNotIn("a_faire", un)                    # un seul candidat : l'assistant continue avec lui
		deux = R.reponse("designs", self.DESIGNS, "robinet", self.CHAMPS, 12, montrer)
		self.assertIn("proposer_choix", deux["a_faire"])
		aucun = R.reponse("designs", self.DESIGNS, "zorglub", self.CHAMPS, 12, montrer)
		self.assertEqual(aucun["aucun_resultat_exact_pour"], "zorglub")
		self.assertEqual(len(aucun["les_plus_recents"]), 4)
		self.assertIn("Ne demande pas de numéro", aucun["a_faire"])
		proche = R.reponse("designs", self.DESIGNS, "robinet doré", self.CHAMPS, 12, montrer)
		self.assertEqual([d["design"] for d in proche["les_plus_proches"]], ["EMB-2026-0009", "EMB-2026-0008"])
		# Liste sans recherche : pas de consigne de choix.
		self.assertNotIn("a_faire", R.reponse("designs", self.DESIGNS, None, self.CHAMPS, 12, montrer))

	def test_articles_le_nom_court_qui_commence_par_le_mot_passe_devant(self):
		from aquaworld_ia.assistant import recherche as R

		articles = [{"name": "Acc020-C", "item_name": "Robinet d'entrée Osmoseur Plastique (Filetage -F 3/8)"},
		            {"name": "E-LI-LC", "item_name": "Echange, Robinet Luxe Inox -> Luxe Chromé"},
		            {"name": "Rob-LI", "item_name": "Robinet, Luxe Inox"}]
		exactes, _ = R.classer(articles, "robinet", ("name", "item_name"), pertinence=True)
		self.assertEqual([a["name"] for a in exactes], ["Rob-LI", "Acc020-C", "E-LI-LC"])

	def test_les_candidats_deviennent_des_choix_a_cliquer(self):
		session = outils.Session("studio_emballage")
		lignes = [{"design": "EMB-2026-0009", "libelle": "EMB-2026-0009 — DRINKING WATER FAUCET (Robinet, Luxe Inox)"},
		          {"design": "EMB-2026-0008", "libelle": "EMB-2026-0008 — DRINKING WATER FAUCET (Robinet, Luxe Chromé)"}]
		with patch("aquaworld_ia.assistant.lecture.lister_designs", return_value={"designs": lignes, "a_faire": "…"}):
			outils.executer(session, "lister_designs", '{"recherche": "robinet"}')
		libelles = [l["libelle"] for l in lignes]
		# Le modèle pose une question sans appeler proposer_choix : les lignes trouvées sont montrées d'office.
		self.assertEqual(outils.choix_a_montrer(session, "J’ai trouvé deux designs. Lequel ?"), libelles)
		# Il a conclu tout seul (pas de question) : aucun bouton parasite.
		self.assertEqual(outils.choix_a_montrer(session, "Le design du robinet inox est prêt."), [])
		# Une recherche suivante qui tranche efface les candidats.
		with patch("aquaworld_ia.assistant.lecture.lister_designs", return_value={"designs": lignes[:1]}):
			outils.executer(session, "lister_designs", '{"recherche": "inox"}')
		self.assertEqual(outils.choix_a_montrer(session, "Lequel ?"), [])
		# Les choix demandés par le modèle priment ; six au plus, sans doublon.
		r = outils.executer(session, "proposer_choix", json.dumps({"choix": ["A", "A", "B", "", "C", "D", "E", "F", "G"]}))
		self.assertEqual((r["ok"], session.choix), (True, ["A", "B", "C", "D", "E", "F"]))
		self.assertEqual(outils.choix_a_montrer(session, "sans question"), ["A", "B", "C", "D", "E", "F"])
		self.assertIn("erreur", outils.executer(outils.Session("studio_emballage"), "proposer_choix", '{"choix": []}'))

	def test_la_liste_recopiee_dans_le_texte_est_retiree(self):
		choix = ["EMB-2026-0009 — DRINKING WATER FAUCET (Robinet, Luxe Inox)", "EMB-2026-0008 — DRINKING WATER FAUCET (Robinet, Luxe Chromé)"]
		texte = "J’ai trouvé deux designs. Lequel ?\n\n- EMB-2026-0009 — DRINKING WATER FAUCET (Robinet, Luxe Inox)\n- **EMB-2026-0008** — DRINKING WATER FAUCET"
		self.assertEqual(outils.sans_la_liste(texte, choix), "J’ai trouvé deux designs. Lequel ?")
		self.assertEqual(outils.sans_la_liste("Lequel ?", []), "Lequel ?")
		# Une réponse faite seulement de la liste reste entière : mieux vaut un doublon qu'une bulle vide.
		self.assertEqual(outils.sans_la_liste("- EMB-2026-0009 — x", choix), "- EMB-2026-0009 — x")


class TestRetouches(unittest.TestCase):
	"""30/11/2026 — « est-ce que l'assistant peut exécuter une procédure pour moi ? … vas-y » : le fond des faces,
	la couleur d'un texte, le logo d'un autre design. Ce qui s'écrit est ce que l'écran aurait écrit."""

	def setUp(self):
		from aquaworld_ia.assistant import retouches as R

		self.R = R
		logo = {"zone": "logo", "libelle": "Logo", "x": 190, "y": 160, "w": 240, "h": 90}
		nom = lambda couleur: {"zone": "nom", "libelle": "Nom du produit", "x": 205, "y": 260, "w": 224, "h": 30,
		                       "style": {"texte": couleur}, "typo": {"police": "Poppins"}, "apercu_texte": "<b>x</b>"}
		self.apercu = [
			{"code": "avant", "libelle": "Face avant", "copie_de": None, "zones": [dict(logo), nom("#245c89"), {"zone": "photo", "auto": 1, "x": 0, "y": 0, "w": 9, "h": 9}]},
			{"code": "dessus", "libelle": "Dessus", "copie_de": None, "zones": [dict(logo, logo="/private/files/simple.svg", centre_visuel={"x": 1}), nom("#113c5f")]},
			{"code": "arriere", "libelle": "Face arrière", "copie_de": "avant", "zones": [dict(logo), nom("#245c89")]},
			{"code": "dessous", "libelle": "Dessous", "copie_de": None, "zones": []},
		]
		self.decrites = [{"face": f["libelle"], "code": f["code"]} for f in self.apercu]

	def test_faces_demandees(self):
		codes = lambda demande: [f["code"] for f in self.R.faces_demandees(self.decrites, demande)]
		tout = ["avant", "dessus", "arriere", "dessous"]
		for demande in (None, "", "toutes", "Toutes les faces", "partout"):
			self.assertEqual(codes(demande), tout, demande)
		self.assertEqual(codes("Dessus"), ["dessus"])
		self.assertEqual(codes("face arrière et face avant"), ["avant", "arriere"])      # dans l'ordre du plan
		self.assertEqual(codes("dessus, dessous"), ["dessus", "dessous"])
		with self.assertRaises(self.R.Impossible) as refus:       # une face inconnue arrête tout
			codes("dessus et couvercle")
		self.assertIn("Face avant, Dessus", str(refus.exception))

	def test_fond_comme_les_boutons_de_l_ecran(self):
		actuels = {"avant": {"mode": "blanc"}, "dessus": {"mode": "blanc", "couleur": "#1e5a8a"}, "arriere": {"mode": "couleur", "couleur": "#dceff8"}}
		fonds, changements = self.R.regler_fonds(actuels, self.decrites, "automatique")
		self.assertEqual(fonds, {})                                   # « Automatique » retire le réglage de la face
		self.assertEqual(changements, [["Face avant", "Blanc → Automatique"], ["Dessus", "Blanc → Automatique"],
		                               ["Face arrière", "Couleur → Automatique"]])   # le dessous y était déjà
		self.assertEqual(actuels["avant"], {"mode": "blanc"})         # l'original n'est pas touché
		fonds, changements = self.R.regler_fonds(actuels, self.decrites[1:2], "image_de_fond")
		self.assertEqual(fonds["dessus"], {"mode": "fond", "couleur": "#1e5a8a"})   # la couleur d'avant est gardée
		self.assertEqual(fonds["avant"], {"mode": "blanc"})           # les autres faces ne bougent pas
		self.assertEqual(self.R.regler_fonds(actuels, self.decrites[:1], "blanc")[1], [])   # déjà le cas
		self.assertEqual(self.R.regler_fonds(None, self.decrites[:1], "blanc")[0], {"avant": {"mode": "blanc"}})
		with self.assertRaises(self.R.Impossible):
			self.R.regler_fonds(actuels, self.decrites, "rose")

	def test_couleur_d_un_texte(self):
		mep = {"dessus": [{"zone": "logo", "x": 1, "y": 1, "w": 5, "h": 5}, {"zone": "nom", "x": 1, "y": 9, "w": 5, "h": 2, "style": {"texte": "#113c5f", "rayon": 2}}]}
		apres, avant, face = self.R.colorer_texte(mep, self.apercu, "dessus", "nom", "#245C89")
		self.assertEqual((avant, face["code"]), (["#113c5f"], "dessus"))
		self.assertEqual(apres["dessus"][1]["style"], {"texte": "#245c89", "rayon": 2})   # le reste du style est gardé
		self.assertEqual(mep["dessus"][1]["style"]["texte"], "#113c5f")                    # l'original n'est pas touché
		# Face copiée : c'est sa source qui est modifiée. Face encore automatique : elle devient « placée à la main »,
		# sans la photo automatique ni ce qui ne sert qu'à l'affichage.
		apres, avant, face = self.R.colorer_texte({}, self.apercu, "arriere", "nom", "#000000")
		self.assertEqual(face["code"], "avant")
		self.assertEqual([z["zone"] for z in apres["avant"]], ["logo", "nom"])
		self.assertNotIn("apercu_texte", apres["avant"][1])
		self.assertNotIn("libelle", apres["avant"][0])
		self.assertEqual(apres["avant"][1]["typo"], {"police": "Poppins"})
		for code, genre, couleur, attendu in (("dessus", "nom", "#113c5f", "déjà de cette couleur"), ("dessous", "nom", "#000000", "ne porte pas"),
		                                      ("dessus", "nom", "bleu", "par son code"), ("dessus", "logo", "#000000", "Je sais changer"),
		                                      ("toit", "nom", "#000000", "n’existe pas")):
			with self.assertRaises(self.R.Impossible, msg=(code, genre, couleur)) as refus:
				self.R.colorer_texte(mep if code == "dessus" else {}, self.apercu, code, genre, couleur)
			self.assertIn(attendu, str(refus.exception))
		for demande, genre in (("Nom du produit", "nom"), ("le nom", "nom"), ("Caractéristiques", "caracteristiques"),
		                       ("texte libre", "texte_libre"), ("accroche", "accroche"), ("logo", None), ("", None)):
			self.assertEqual(self.R.genre_d_element(demande), genre, demande)

	def test_la_meme_couleur_sur_plusieurs_faces(self):
		"""« Uniformise la couleur du nom » : toutes les faces qui portent l'élément, une fois chacune."""
		mep = {"dessus": [{"zone": "nom", "x": 1, "y": 9, "w": 5, "h": 2, "style": {"texte": "#113c5f"}}]}
		apres, faites = self.R.colorer_textes(mep, self.apercu, ["avant", "dessus", "arriere", "dessous"], "nom", "#1e5a8a")
		# L'arrière copie l'avant (une seule écriture) ; le dessous n'a pas de nom (laissé de côté).
		self.assertEqual([(f["code"], a) for f, a in faites], [("avant", ["#245c89"]), ("dessus", ["#113c5f"])])
		self.assertEqual({c: [z["style"]["texte"] for z in zs if z["zone"] == "nom"] for c, zs in apres.items()},
		                 {"avant": ["#1e5a8a"], "dessus": ["#1e5a8a"]})
		# Une face déjà à la bonne couleur n'est pas réécrite.
		_, faites = self.R.colorer_textes(mep, self.apercu, ["avant", "dessus"], "nom", "#245c89")
		self.assertEqual([f["code"] for f, _ in faites], ["dessus"])
		with self.assertRaises(self.R.Impossible) as refus:       # rien à changer nulle part : la raison est dite
			self.R.colorer_textes({}, self.apercu, ["avant", "arriere"], "nom", "#245c89")
		self.assertIn("déjà de cette couleur", str(refus.exception))
		with self.assertRaises(self.R.Impossible) as refus:       # une couleur invalide arrête tout, tout de suite
			self.R.colorer_textes(mep, self.apercu, ["dessous", "dessus"], "nom", "bleu")
		self.assertIn("par son code", str(refus.exception))

	def test_palette_comme_la_pipette(self):
		palette, avant, nouvelles = self.R.ajouter_a_la_palette("#dceff8, #8cc9e8;#1E5A8A", "#245C89 113c5f, #1e5a8a")
		self.assertEqual((palette, avant, nouvelles), ("#dceff8, #8cc9e8, #1e5a8a, #245c89, #113c5f",
		                                               ["#dceff8", "#8cc9e8", "#1e5a8a"], ["#245c89", "#113c5f"]))
		self.assertEqual(self.R.ajouter_a_la_palette(None, "#abc")[0], "#aabbcc")
		for actuelle, demande, attendu in (("#245c89", "#245C89", "déjà dans la palette"), ("", "bleu foncé", "au moins une couleur"),
		                                   (", ".join("#0000%02x" % i for i in range(12)), "#ffffff", "plus de 12")):
			with self.assertRaises(self.R.Impossible) as refus:
				self.R.ajouter_a_la_palette(actuelle, demande)
			self.assertIn(attendu, str(refus.exception))

	def test_logo_d_une_face(self):
		# Le logo qu'une face MONTRE : le sien s'il en a un, sinon le logo principal.
		self.assertEqual(self.R.logo_de_la_face(self.apercu, "dessus", "/files/principal.png"), "/private/files/simple.svg")
		self.assertEqual(self.R.logo_de_la_face(self.apercu, "avant", "/files/principal.png"), "/files/principal.png")
		self.assertEqual(self.R.logo_de_la_face(self.apercu, "dessous", "/files/principal.png"), "/files/principal.png")
		self.assertEqual(self.R.logo_de_la_face(self.apercu, None, "/files/principal.png"), "/files/principal.png")
		apres, face = self.R.poser_logo({}, self.apercu, "arriere", "/private/files/dual.svg")
		self.assertEqual((face["code"], apres["avant"][0]["logo"]), ("avant", "/private/files/dual.svg"))
		apres, face = self.R.poser_logo({}, self.apercu, "dessus", "/private/files/dual.svg")
		self.assertNotIn("centre_visuel", apres["dessus"][0])       # le recadrage de l'ancien logo est abandonné
		with self.assertRaises(self.R.Impossible) as refus:
			self.R.poser_logo({}, self.apercu, "dessous", "/private/files/dual.svg")
		self.assertIn("pas de zone Logo", str(refus.exception))

	def test_les_retouches_passent_par_l_enregistrement_de_l_ecran_et_le_pdf_suit(self):
		doc = MagicMock(); doc.name = "EMB-1"
		doc.get.side_effect = lambda champ: {"fonds_faces": '{"avant": {"mode": "blanc"}, "dessus": {"mode": "blanc"}}', "image_fond": "/f.png",
		                                     "mise_en_page": '{"dessus": [{"zone": "nom", "x": 1, "y": 1, "w": 5, "h": 2, "style": {"texte": "#113c5f"}}]}'}.get(champ)
		studio, resolution = MagicMock(), MagicMock()
		import aquaworld_ia.emballage as em

		communs = (patch.object(frappe, "get_doc", return_value=doc), patch.object(A, "_plan", return_value=(self.apercu, self.decrites)),
		           patch.dict("sys.modules", {"aquaworld_ia.emballage.studio": studio, "aquaworld_ia.emballage.resolution": resolution}),
		           patch.object(em, "studio", studio, create=True), patch.object(em, "resolution", resolution, create=True),
		           patch.object(frappe, "parse_json", side_effect=json.loads))
		for p in communs:
			p.start(); self.addCleanup(p.stop)
		r = A._executer("fond_des_faces", {"nom": "EMB-1", "codes": ["avant", "dessus", "arriere", "dessous"], "fond": "automatique"})
		studio.enregistrer.assert_called_once_with("EMB-1", {"fonds_faces": {}})
		resolution.lancer_pdf.assert_called_once_with("EMB-1")
		self.assertEqual((r["suivre"], r["ouvrir"]["etape"]), (True, "4"))
		self.assertIn("2 faces", r["message"])
		doc.check_permission.assert_called_with("write")
		# Le PDF ne peut pas partir : le fond reste enregistré, et l'employé le sait.
		studio.reset_mock(); resolution.lancer_pdf.side_effect = frappe.ValidationError("La hauteur manque.")
		with patch.object(frappe, "clear_messages"):
			r = A._executer("fond_des_faces", {"nom": "EMB-1", "codes": ["dessus"], "fond": "image_de_fond"})
		studio.enregistrer.assert_called_once()
		self.assertIn("La hauteur manque.", r["message"])
		self.assertNotIn("suivre", r)
		studio.reset_mock()
		A._executer("couleur_texte", {"nom": "EMB-1", "codes": ["dessus"], "genre": "nom", "couleur": "#245c89"})
		self.assertEqual(studio.enregistrer.call_args.args[1]["mise_en_page"]["dessus"][0]["style"], {"texte": "#245c89"})
		studio.reset_mock()
		doc.get.side_effect = lambda champ: {"palette": "#dceff8, #1e5a8a"}.get(champ)
		r = A._executer("ajouter_a_la_palette", {"nom": "EMB-1", "couleur": "#245c89, #1E5A8A"})
		studio.enregistrer.assert_called_once_with("EMB-1", {"palette": "#dceff8, #1e5a8a, #245c89"})
		self.assertIn("1 couleur ajoutée", r["message"])

	def test_une_retouche_impossible_est_un_refus_explique(self):
		doc = MagicMock(); doc.name = "EMB-1"; doc.nom_produit = "Triple"
		doc.get.side_effect = lambda champ: {"fonds_faces": None, "mise_en_page": None, "image_fond": None}.get(champ)
		with patch.object(A, "_plan", return_value=(self.apercu, self.decrites)), \
		     patch.dict("sys.modules", {"aquaworld_ia.emballage.exports": MagicMock(), "aquaworld_ia.emballage.variantes": MagicMock()}):
			for action, p, attendu in (("fond_des_faces", {"faces": "toutes", "fond": "automatique"}, "déjà le cas"),
			                           ("fond_des_faces", {"faces": "dessus", "fond": "image_de_fond"}, "pas d’image de fond"),
			                           ("fond_des_faces", {"faces": "couvercle"}, "ne reconnais pas la face"),
			                           ("couleur_texte", {"faces": "dessus", "element": "logo", "couleur": "#000000"}, "Il faut l’élément"),
			                           ("couleur_texte", {"element": "nom", "couleur": "#000000"}, "Il faut la ou les faces"),
			                           ("ajouter_a_la_palette", {"couleur": "bleu"}, "au moins une couleur"),
			                           ("reprendre_logo", {}, "Il faut le design")):
				with self.assertRaises(A.Refus, msg=(action, p)) as refus:
					A._verifier_retouche(action, doc, p, [])
				self.assertIn(attendu, str(refus.exception))


class TestTaillesDesCaracteristiques(unittest.TestCase):
	"""30/11/2026 — « tu peux ajuster les tailles de chaque ligne pour qu'elles soient bien visibles dans le
	packaging » : la plus grande échelle commune qui tient, puis les petites lignes relevées s'il reste de la place."""

	LIGNES = ["{16pt, gras, sans puce, police: Poppins} SPECIFICATIONS", "{gras, sans puce} Housing:", "Plastic wrench",
	          "{11pt} Maximum operating pressure: 6 bar", "{7pt, italique} Do not exceed the limits.", ""]

	def setUp(self):
		from aquaworld_ia.assistant import textes_emballage as T

		self.T = T

	def test_toutes_les_tailles_suivent_la_meme_echelle(self):
		lignes, bloc = self.T.a_l_echelle(self.LIGNES, 12, 1.25)
		self.assertEqual(bloc, 15.0)
		self.assertEqual(lignes, ["{20pt, gras, sans puce, police: Poppins} SPECIFICATIONS", "{gras, sans puce} Housing:", "Plastic wrench",
		                          "{14pt} Maximum operating pressure: 6 bar", "{9pt, italique} Do not exceed the limits.", ""])
		# Une ligne sans taille propre n'est pas réécrite : elle suit le bloc. Les tailles vont au demi-point.
		self.assertEqual(self.T.tailles(lignes, bloc), [20.0, 15.0, 15.0, 14.0, 9.0])
		self.assertEqual(self.T.a_l_echelle(["{7pt} x"], 8.5, 1.02), (["{7pt} x"], 8.5))
		self.assertEqual(self.T.a_l_echelle(["{70pt} x"], 60, 2)[0], ["{72pt} x"])       # bornes de l'éditeur
		self.assertEqual(self.T.a_l_echelle(["{5pt} x"], 5, 0.5), (["{4pt} x"], 4.0))

	def test_le_plancher_releve_les_petites_lignes_sans_toucher_les_grandes(self):
		lignes, bloc = self.T.a_l_echelle(self.LIGNES, 12, 1.0, minimum=12)
		self.assertEqual(self.T.tailles(lignes, bloc), [16.0, 12.0, 12.0, 12.0, 12.0])
		self.assertIn("{12pt, italique} Do not exceed the limits.", lignes)
		self.assertEqual(self.T.a_l_echelle(self.LIGNES, 8, 1.0, minimum=9)[1], 9.0)       # le bloc aussi

	def test_une_ligne_decrite_comme_un_employe_la_lirait(self):
		self.assertEqual(self.T.decrire_ligne(self.LIGNES[0], 12), "SPECIFICATIONS — 16 pt, gras, Poppins")
		self.assertEqual(self.T.decrire_ligne("Plastic wrench", 12), "Plastic wrench — 12 pt")
		self.assertEqual(self.T.decrire_ligne("WARNINGS", 8.5), "WARNINGS — 8.5 pt, gras")      # intertitre automatique
		self.assertEqual(self.T.decrire_ligne("{7pt, italique} Mention", 12), "Mention — 7 pt, italique")

	def mesure(self, hauteur_max, largeur_ok=lambda k, m: True, lignes=None, bloc=12.0):
		"""Une mesure dont la mise en page est simulée : le texte tient en hauteur jusqu'à `hauteur_max` (échelle, ou
		échelle et plancher), et en largeur selon `largeur_ok`."""
		T = self.T
		m = T.Mesure.__new__(T.Mesure)
		m.minimum, m.lignes, m.zones, m.imprimes = None, list(lignes or self.LIGNES[:5]), [({"libelle": "Côté droit", "code": "cote_droit"}, {})], {"en": {}}
		m.bloc = lambda zone=None: bloc
		essais = []

		def essayer(k):
			essais.append((k, m.minimum))
			haut = hauteur_max(k, m.minimum) if callable(hauteur_max) else k <= hauteur_max
			return [{"face": "Côté droit", "tient_en_hauteur": haut, "tient": haut and largeur_ok(k, m.minimum), "occupe": min(1.0, k / 2), "echelle_imposee": 1.0}]
		m.essayer, m.essais = essayer, essais
		return m

	def test_la_plus_grande_echelle_qui_tient(self):
		self.assertAlmostEqual(self.mesure(1.37).meilleure_echelle(), 1.37, delta=0.011)
		self.assertEqual(self.mesure(9).meilleure_echelle(), self.T.ECHELLE_MAX)
		self.assertIsNone(self.mesure(0.2).meilleure_echelle())                     # ne tient même pas réduit
		# La largeur ne suit pas l'échelle régulièrement (une ligne qui passe à la ligne, un contenu décalé coupé au
		# cadre) : on redescend pas à pas depuis l'échelle qui tient en hauteur jusqu'à la première qui tient aussi en largeur.
		m = self.mesure(1.19, lambda k, mini: k <= 1.02 or 1.10 <= k <= 1.12)
		self.assertEqual(m.meilleure_echelle(), 1.12)
		self.assertEqual(self.mesure(1.19, lambda k, mini: k <= 1.02).meilleure_echelle(), 1.02)

	def test_les_petites_lignes_sont_relevees_s_il_reste_de_la_place(self):
		# Échelle commune bloquée à 1 ; il reste de la hauteur jusqu'à un plancher de 10 pt.
		m = self.mesure(lambda k, mini: k <= 1.0 and (mini or 0) <= 10)
		r = m.meilleur_reglage()
		self.assertEqual((r["echelle"], r["minimum"], r["bloc"]), (1.0, 10.0, 12.0))
		self.assertEqual(self.T.tailles(r["lignes"], r["bloc"]), [16.0, 12.0, 12.0, 11.0, 10.0])
		# Aucune place : seule l'échelle joue.
		r = self.mesure(lambda k, mini: k <= 1.0 and not mini).meilleur_reglage()
		self.assertEqual((r["echelle"], r["minimum"]), (1.0, None))
		# Un minimum demandé est un AU MOINS : 9 demandé, 10 possible -> 10 (et non un refus).
		self.assertEqual(self.mesure(lambda k, mini: k <= 1.0 and (mini or 0) <= 10).meilleur_reglage(9)["minimum"], 10.0)
		# Minimum déjà respecté par toutes les lignes : rien à relever, pas de refus.
		r = self.mesure(lambda k, mini: k <= 1.0 and not mini, lignes=["{11pt} a", "b"]).meilleur_reglage(9)
		self.assertEqual((r["echelle"], r["minimum"]), (1.0, None))
		# Minimum impossible : rien n'est proposé.
		self.assertIsNone(self.mesure(lambda k, mini: k <= 1.0 and not mini).meilleur_reglage(9))
		# Minimum au-dessus du bloc : tout le bloc est recalculé avec ce plancher.
		r = self.mesure(lambda k, mini: (mini or 0) <= 14 and k <= 0.9).meilleur_reglage(14)
		self.assertEqual((r["minimum"], min(self.T.tailles(r["lignes"], r["bloc"]))), (14.0, 14.0))

	def test_la_retouche_enregistre_par_l_ecran_et_refuse_quand_rien_ne_change(self):
		from aquaworld_ia.assistant import retouches as R

		doc = MagicMock(); doc.name = "EMB-1"
		doc.get.side_effect = lambda champ: {"mise_en_page": '{"cote_droit": [{"zone": "caracteristiques", "typo": {"taille": 10}}]}'}.get(champ)
		mesure = self.mesure(lambda k, mini: k <= 1.0 and (mini or 0) <= 10)
		deja = self.mesure(lambda k, mini: k <= 1.0 and not mini)       # construite avant que `Mesure` soit remplacée
		studio = MagicMock()
		import aquaworld_ia.emballage as em

		with patch.object(frappe, "get_doc", return_value=doc), patch.object(self.T, "Mesure", return_value=mesure), \
		     patch.dict("sys.modules", {"aquaworld_ia.emballage.studio": studio}), patch.object(em, "studio", studio, create=True), \
		     patch.object(frappe, "parse_json", side_effect=json.loads):
			r = A._executer("taille_des_caracteristiques", {"nom": "EMB-1"})
			valeurs = studio.enregistrer.call_args.args[1]
			self.assertEqual(valeurs["taille_caracteristiques"], 12.0)
			self.assertEqual(valeurs["caracteristiques"].splitlines()[-1], "{10pt, italique} Do not exceed the limits.")
			# La zone qui imposait sa propre taille suit le même plancher.
			self.assertEqual(valeurs["mise_en_page"]["cote_droit"][0]["typo"]["taille"], 10.0)
			self.assertIn("la plus petite ligne est à 10 pt", r["message"])
			# Déjà au mieux : un refus expliqué, pas une carte vide.
			with patch.object(self.T, "Mesure", return_value=deja), self.assertRaises(R.Impossible) as refus:
				A._retouche_tailles(doc, {})
			self.assertIn("déjà aux plus grandes tailles", str(refus.exception))
			for p, attendu in (({"taille_minimale": "gros"}, "en points"), ({"taille_minimale": 90}, "entre 4 et 40")):
				with self.assertRaises(R.Impossible) as refus:
					A._retouche_tailles(doc, p)
				self.assertIn(attendu, str(refus.exception))
