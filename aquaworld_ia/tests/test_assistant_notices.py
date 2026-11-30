"""L'assistant reste à jour avec les écrans : ces tests cassent quand un écran change sans que sa notice suive.

Règle du projet (README, « Tenir l'assistant à jour ») : toute correction ou amélioration de Documents produit IA ou
du Studio emballage se reporte dans la notice de l'assistant. Trois verrous la rendent difficile à oublier :
1. chaque bouton cité en gras par une notice doit exister tel quel dans les fichiers de l'écran ;
2. chaque fonction que l'écran peut appeler sur le serveur doit être classée dans `assistant/couverture.py` ;
3. la notice porte la version de l'app pour laquelle elle a été relue.
"""

import ast
import os
import re
import unittest

from aquaworld_ia.assistant import couverture
from aquaworld_ia.assistant import guide as G

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sources(espace: str) -> str:
	textes = []
	for chemin in G.ESPACES[espace]["sources"]:
		complet = os.path.join(APP, chemin)
		fichiers = [complet] if os.path.isfile(complet) else [
			os.path.join(racine, f) for racine, _, noms in os.walk(complet) for f in noms if f.endswith((".js", ".html"))]
		if not fichiers or not all(os.path.exists(f) for f in fichiers):
			raise AssertionError("fichier d’écran introuvable (déplacé ?) : %s — corriger ESPACES dans assistant/guide.py" % chemin)
		for f in fichiers:
			with open(f, encoding="utf-8") as fh:
				textes.append(fh.read())
	return "\n".join(textes)


def _fonctions_exposees(module: str) -> set:
	"""Les fonctions `@frappe.whitelist` d'un module, lues dans le code sans l'importer."""
	with open(os.path.join(APP, *module.split(".")[1:]) + ".py", encoding="utf-8") as f:
		arbre = ast.parse(f.read())
	exposees = set()
	for noeud in arbre.body:
		if isinstance(noeud, ast.FunctionDef) and any("whitelist" in ast.unparse(d) for d in noeud.decorator_list):
			exposees.add(noeud.name)
	return exposees


class TestNotices(unittest.TestCase):
	def test_notice_presente_et_courte(self):
		for espace in G.ESPACES:
			with self.subTest(espace=espace):
				notice = G.notice(espace)
				self.assertIn(G.ESPACES[espace]["outil"], notice)
				self.assertNotIn("{outil}", notice)
				# Elle part à chaque question : au-delà, chaque question coûte plus et le petit modèle s'y perd.
				# 9 000 jusqu'au 30/11/2026 ; relevé une fois, pour les règles du fond et de la recherche que le modèle
				# ne retrouvait pas seul. Ne pas relever de nouveau : retirer un détail à chaque ajout.
				self.assertLess(len(notice), 10000, "notice trop longue : déplacer le détail dans le README")

	def test_les_boutons_cites_existent_dans_l_ecran(self):
		communs = {"Confirmer", "Annuler", "Enregistrer"}
		for espace in G.ESPACES:
			with open(os.path.join(G.NOTICES, espace + ".md"), encoding="utf-8") as f:
				cites = set(re.findall(r"\*\*([^*\n]+)\*\*", f.read()))
			sources = _sources(espace)
			absents = sorted(b for b in cites - communs if b.rstrip("…") not in sources and b not in sources)
			with self.subTest(espace=espace):
				self.assertTrue(cites, "la notice doit citer les boutons en gras")
				self.assertEqual(absents, [], "boutons cités par la notice mais absents de l’écran (renommés ?) — "
				                 "corriger aquaworld_ia/assistant/notices/%s.md" % espace)

	def test_chaque_action_de_l_assistant_est_annoncee_dans_sa_notice(self):
		from aquaworld_ia.assistant import actions as A

		for espace in G.ESPACES:
			self.assertIn("preparer_action", G.notice(espace))
			self.assertTrue(A.actions_de(espace))

	def test_toute_fonction_de_l_ecran_est_classee(self):
		"""Une nouvelle fonction côté serveur = une nouveauté de l'écran : décider ce que l'assistant en dit."""
		for espace, modules in couverture.MODULES.items():
			classees = couverture.FONCTIONS[espace]
			for module in modules:
				exposees = {module.rsplit(".", 1)[1] + "." + f for f in _fonctions_exposees(module)}
				connues = {f for f in classees if f.startswith(module.rsplit(".", 1)[1] + ".")}
				with self.subTest(module=module):
					self.assertEqual(sorted(exposees - connues), [],
					                 "nouvelles fonctions de l’écran : mettre à jour la notice de l’assistant "
					                 "(assistant/notices/%s.md) puis les classer dans assistant/couverture.py" % espace)
					self.assertEqual(sorted(connues - exposees), [], "fonctions disparues : les retirer de couverture.py")
			self.assertTrue(set(classees.values()) <= set(couverture.NIVEAUX), "niveau inconnu dans couverture.py")

	def test_notices_relues_pour_cette_version(self):
		with open(os.path.join(APP, "public", "version.txt"), encoding="utf-8") as f:
			version = f.read().strip()
		self.assertEqual(couverture.NOTICES_RELUES_POUR, version,
		                 "la version de l’app a changé : relire les notices de l’assistant (assistant/notices/), les "
		                 "corriger si un écran a changé, puis mettre NOTICES_RELUES_POUR à %s dans couverture.py" % version)


class TestBranchement(unittest.TestCase):
	"""Le panneau est inclus dans le script des deux pages par la directive d'inclusion de Frappe."""

	PAGES = ("aquaworld_ia/page/documents_produit/documents_produit.js", "aquaworld_ia/page/studio_emballage/studio_emballage.js")
	DIRECTIVE = "{" + "% include"

	def test_chaque_page_inclut_le_panneau_une_fois(self):
		for page in self.PAGES:
			with open(os.path.join(APP, page), encoding="utf-8") as f:
				script = f.read()
			with self.subTest(page=page):
				self.assertEqual(script.count(self.DIRECTIVE + ' "aquaworld_ia/public/js/assistant_outils.js" %}'), 1)
				self.assertIn("new aquaworld_ia.AssistantOutil(", script)

	def test_aucun_fichier_inclus_ne_cite_la_directive(self):
		"""Frappe remplace toute directive d'inclusion, même dans un commentaire : la citer sans chemin dans un fichier
		inclus fait échouer le chargement de la page entière (« Invalid include path », vu le 29/11/2026)."""
		inclus = []
		for page in self.PAGES:
			with open(os.path.join(APP, page), encoding="utf-8") as f:
				inclus += re.findall(re.escape(self.DIRECTIVE) + r' "aquaworld_ia/([^"]+)" %}', f.read())
		self.assertIn("public/js/assistant_outils.js", inclus)
		for chemin in sorted(set(inclus)):
			with open(os.path.join(APP, chemin), encoding="utf-8") as f:
				with self.subTest(fichier=chemin):
					self.assertNotIn(self.DIRECTIVE, f.read())

	def test_le_panneau_se_charge_sans_le_bureau(self):
		"""Les tests Node des pages chargent leur script hors du navigateur : le panneau ne doit rien exiger à son
		chargement (ni `frappe.provide`, ni `window`, ni `document`)."""
		with open(os.path.join(APP, "public/js/assistant_outils.js"), encoding="utf-8") as f:
			script = f.read()
		self.assertFalse('frappe.provide("' in script, "le panneau ne doit pas appeler frappe.provide à son chargement")
		self.assertTrue("globalThis.aquaworld_ia = " in script, "le panneau doit créer son espace de noms lui-même")


class TestGuide(unittest.TestCase):
	README = """# App

## 1. Design d'emballage (`Design Emballage`)

**Centrage du logo visible** : dans les réglages d’une zone Logo, **Centrer le logo visible** mesure les contours.

**Organisation du code** :

- `emballage/studio.py` : lecture groupée, sauvegarde et compatibilité des routes anciennes.
- `public/js/studio_emballage/` : état, édition du plan, médias et éditeur de lignes du studio.

```sh
bench --site x reload-doc aquaworld_ia doctype design_emballage
```

## Développement

Lancer les tests unitaires de l’application depuis le dossier de l’app, sans site.

## Documents produit IA

### Logo en filigrane (13/11/2026, v0.57.0)

Case dans la carte Mise en page (`latex.detourer_fond_blanc`) : le logo de la marque en fond de page, très transparent.

### Installation

Appliquer le schéma avec bench migrate avant d’utiliser les nouveaux scripts de la page.
"""

	def test_decoupe_par_espace_sans_les_parties_pour_developpeurs(self):
		studio = G.passages(self.README, G.ESPACES["studio_emballage"]["sections"])
		self.assertEqual([p["titre"] for p in studio], ["Design d'emballage"])
		self.assertIn("Centrer le logo visible", studio[0]["texte"])
		produit = G.passages(self.README, G.ESPACES["documents_produit"]["sections"])
		self.assertEqual([p["titre"] for p in produit], ["Logo en filigrane"])   # ni date, ni version, ni « Installation »
		self.assertNotIn("latex", produit[0]["texte"])                             # les noms de fonctions sont retirés
		tout = " ".join(p["texte"] for p in studio + produit)
		for interdit in ("studio.py", "bench", "tests unitaires", "migrate"):
			self.assertNotIn(interdit, tout)

	def test_recherche(self):
		liste = G.passages(self.README, ("Design d'emballage", "Documents produit IA"))
		self.assertEqual(G.chercher("comment centrer mon logo ?", liste)[0]["titre"], "Design d'emballage")
		self.assertEqual(G.chercher("LOGO en filigrane transparent", liste)[0]["titre"], "Logo en filigrane")
		self.assertEqual(G.chercher("facture client", liste), [])
		self.assertEqual(G.chercher("le la les", liste), [])
		self.assertEqual(G.mots("Les Étiquettes des Côtés ?"), ["etiquette", "cote"])

	def test_le_readme_de_l_app_alimente_les_deux_assistants(self):
		for espace in G.ESPACES:
			with self.subTest(espace=espace):
				self.assertGreater(len(G.passages_espace(espace)), 10)
		self.assertEqual(G.passages_espace("documents_produit", "/chemin/absent/README.md"), [])


if __name__ == "__main__":
	unittest.main()


class TestBoutonsDesImages(unittest.TestCase):
	"""30/11/2026 — l'assistant a envoyé un employé vers « Améliorer la résolution », absent de sa fenêtre : sa photo
	était un dessin vectoriel. L'assistant reçoit désormais la liste des boutons de « Modifier l'image » ; elle doit
	rester celle de l'écran."""

	def test_les_boutons_annonces_sont_ceux_de_l_ecran(self):
		from aquaworld_ia.assistant import plan as P

		with open(os.path.join(APP, "public/js/studio_emballage/medias.js"), encoding="utf-8") as f:
			ecran = f.read()
		fonction = ecran[ecran.index("async modifier_media(champ)"):ecran.index("dlg.show();", ecran.index("async modifier_media(champ)"))]
		cas = [(champ, url) for champ in P.IMAGES_DU_DESIGN for url in ("/private/files/a.png", "/private/files/a.svg")]
		annonces = {b for champ, url in cas for b in P.boutons_modifier_image(champ, url)}
		for bouton in annonces:
			self.assertIn('__("%s")' % bouton, fonction, "bouton annoncé par l’assistant mais absent de « Modifier l’image » : " + bouton)
		# Et dans l'autre sens : un bouton ajouté à l'écran doit être connu de l'assistant.
		for libelle in re.findall(r'label: __\("([^"]+)"\)', fonction):
			self.assertIn(libelle, annonces, "bouton de « Modifier l’image » inconnu de l’assistant (plan.boutons_modifier_image) : " + libelle)

	def test_une_image_vectorielle_n_a_pas_de_resolution_a_ameliorer(self):
		from aquaworld_ia.assistant import plan as P

		svg, png = P.boutons_modifier_image("photo_produit", "/private/files/photo-vectorise.svg"), P.boutons_modifier_image("photo_produit", "/files/photo.PNG?x=1")
		self.assertNotIn("Améliorer la résolution · gratuit", svg)
		self.assertNotIn("SVG couleur · gratuit", svg)
		self.assertIn("Améliorer la résolution · gratuit", png)
		self.assertEqual(svg, ["Voir et prélever une couleur", "Préparer ou retoucher par IA…", "Composer une mosaïque",
		                       "Garder en bibliothèque", "Retirer du design"])     # la fenêtre de la capture
		self.assertIn("Recolorer le logo", P.boutons_modifier_image("logo", "/files/logo.svg"))
		self.assertIn("Nettoyer le fond blanc", P.boutons_modifier_image("image_fond", "/files/fond.png"))
		self.assertEqual(P.boutons_modifier_image("photo_produit", None), [])
		fiche = P.image_du_design("photo_produit", "/private/files/photo-vectorise.svg", ["photo.png"])
		self.assertIn("pas de résolution à améliorer", fiche["nature"])
		# La fenêtre « Modifier l'image » le dit elle-même, pour une image vectorielle seulement.
		with open(os.path.join(APP, "public/js/studio_emballage/medias.js"), encoding="utf-8") as f:
			ecran = f.read()
		self.assertRegex(ecran, r'test\(url\) \? `<p[^`]*data-role="note-vectorielle"[^`]*il n’y a donc pas de résolution à améliorer')
		self.assertEqual(fiche["autres_versions_dans_la_mediatheque"], ["photo.png"])
		self.assertEqual(P.image_du_design("logo", ""), "aucune")

