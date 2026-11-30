"""Ce que l'assistant sait d'un outil : sa notice, et le mode d'emploi détaillé de l'app (README) où il cherche.

Fonctions PURES (aucun appel à Frappe) : elles se testent sans site.

La notice (`notices/<espace>.md`) part à chaque question : elle est courte et rédigée pour un employé. Le README, que
chaque évolution de l'app met à jour, sert de bibliothèque : l'assistant y cherche le passage utile quand la notice
ne suffit pas. C'est ce qui le tient à jour sans rien réécrire — voir « Tenir l'assistant à jour » dans le README.
"""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache

DOSSIER = os.path.dirname(os.path.abspath(__file__))
NOTICES = os.path.join(DOSSIER, "notices")
README = os.path.normpath(os.path.join(DOSSIER, "..", "..", "README.md"))

#: Un espace = un écran de l'app qui a son assistant. `sections` : les titres « ## » du README qui le concernent
#: (début du titre, sans la numérotation) ; `sources` : les fichiers de l'écran, où chaque bouton cité par la notice
#: doit se retrouver (tests/test_assistant_notices.py).
ESPACES = {
	"documents_produit": {
		"outil": "Documents produit IA",
		"fonctionnalite": "Assistant — Documents produit",
		"doctype": "Dossier Produit",
		"sections": ("Documents produit IA", "Réglages et coûts"),
		"sources": ("aquaworld_ia/page/documents_produit", "public/js/documents_produit_photos.js",
		            "public/js/documents_produit_entete.js"),
		"amorces": ("Guide-moi : quelle est la prochaine étape ?", "Où en est ce dossier ?",
		            "Comment traiter les points à vérifier ?", "Comment traduire une fiche ?"),
	},
	"studio_emballage": {
		"outil": "Studio emballage",
		"fonctionnalite": "Assistant — Studio emballage",
		"doctype": "Design Emballage",
		"sections": ("Design d'emballage", "Impression en aplats", "Résolution des images et export groupé",
		             "Réglages et coûts"),
		"sources": ("aquaworld_ia/page/studio_emballage", "public/js/studio_emballage", "public/js/item.js",
		            "aquaworld_ia/doctype/design_emballage/design_emballage.js"),
		"amorces": ("Je débute : par où commencer ?", "Que manque-t-il à ce design ?",
		            "Comment mettre un autre logo sur un côté ?", "Comment sortir le PDF pour l’imprimeur ?"),
	},
}

#: Passages du README écrits pour les développeurs : jamais montrés à l'assistant.
_TITRES_ECARTES = ("developpement", "installation", "transfert", "emporter", "organisation du code")
_MOTS_VIDES = set(
	"les des une aux par pour avec sans dans sur sous est sont que qui quoi quel quelle quels quelles comment "
	"pourquoi faire fait dois doit peux peut veux veut mon mes ton tes son ses mettre avoir etre cette ces "
	"plus tout tous toute toutes bien alors aussi mais donc car pas ne je tu il elle on nous vous ils elles "
	"moi toi lui leur leurs entre vers chez comme ou et de du la le un ce se sa en au".split()
)


def sans_accent(texte: str) -> str:
	return "".join(c for c in unicodedata.normalize("NFKD", str(texte or "").casefold()) if not unicodedata.combining(c))


def mots(texte: str) -> list[str]:
	"""Les mots utiles d'une question, sans accent, au singulier approximatif."""
	vus = []
	for mot in re.findall(r"[a-z0-9]+", sans_accent(texte)):
		if len(mot) < 3 or mot in _MOTS_VIDES:
			continue
		mot = mot[:-1] if len(mot) > 4 and mot.endswith(("s", "x")) else mot
		if mot not in vus:
			vus.append(mot)
	return vus


def notice(espace: str) -> str:
	"""Les consignes communes suivies de la notice de l'espace : le début, stable, de chaque conversation."""
	return _notice(espace)


@lru_cache(maxsize=None)
def _notice(espace: str) -> str:
	infos = ESPACES[espace]
	with open(os.path.join(NOTICES, "commun.md"), encoding="utf-8") as f:
		commun = f.read().replace("{outil}", infos["outil"])
	with open(os.path.join(NOTICES, espace + ".md"), encoding="utf-8") as f:
		return commun.strip() + "\n\n" + f.read().strip()


def _nettoyer(texte: str) -> str:
	"""Retire ce qui ne parle qu'aux développeurs : noms de fichiers, de fonctions et de champs entre accents graves."""
	texte = re.sub(r"\s*\(`[^`\n]*`(?:\s*,\s*`[^`\n]*`)*\)", "", texte)
	texte = re.sub(r"`([^`\n]*)`", lambda m: "" if re.search(r"[._/()=]", m.group(1)) else m.group(1), texte)
	return re.sub(r"[ \t]{2,}", " ", texte).strip()


def passages(markdown: str, sections: tuple) -> list[dict]:
	"""Découpe le README en passages {titre, texte} pour les sections « ## » demandées. Un passage = un paragraphe,
	une liste ou un tableau sous son titre « ### » ; les blocs de code et les parties pour développeurs sont écartés."""
	voulues = tuple(sans_accent(s) for s in sections)
	resultat, retenue, titre2, titre3, bloc, dans_code = [], False, "", "", [], False

	def vider():
		# Une liste de fichiers du code (« - `emballage/studio.py` : … ») ne dit rien à un employé.
		technique = bool(bloc) and all(re.match(r"^(- `|\s)", l) for l in bloc) and any(re.search(r"\.(py|js)\b|/", l) for l in bloc)
		texte = "" if technique else _nettoyer("\n".join(bloc))
		bloc.clear()
		titre = titre3 or titre2
		if retenue and len(texte) >= 40 and not any(x in sans_accent(titre) or sans_accent(texte).startswith("**" + x)
		                                             for x in _TITRES_ECARTES):
			resultat.append({"titre": titre, "texte": texte})

	for ligne in markdown.splitlines():
		if ligne.strip().startswith("```"):
			dans_code = not dans_code
			continue
		if dans_code:
			continue
		if ligne.startswith("## ") or ligne.startswith("# "):
			vider()
			titre2 = re.sub(r"^\d+\.\s*", "", ligne.lstrip("# ").strip())
			titre2 = re.sub(r"\s*\(`[^)]*\)|\s+—\s+v\d.*$", "", titre2)
			titre3 = ""
			retenue = ligne.startswith("## ") and any(sans_accent(titre2).startswith(v) for v in voulues)
		elif ligne.startswith("### "):
			vider()
			titre3 = re.sub(r"\s*\((?:\d{2}/\d{2}/\d{4})?[^)]*v?\d+\.\d+[^)]*\)\s*$|\s*\(\d{2}/\d{2}/\d{4}\)\s*$", "",
			                ligne[4:].strip())
		elif not ligne.strip():
			vider()
		else:
			bloc.append(ligne.rstrip())
	vider()
	return resultat


def chercher(question: str, liste: list[dict], nombre: int = 3, taille: int = 1600) -> list[dict]:
	"""Les passages qui répondent le mieux aux mots de la question. Un mot du titre ou d'un intitulé en gras compte
	triple. Aucun mot retrouvé : liste vide (l'assistant doit alors dire qu'il ne sait pas)."""
	cherches = mots(question)
	if not cherches:
		return []
	notes = []
	for rang, p in enumerate(liste):
		corps = sans_accent(p["texte"])
		entete = sans_accent(p["titre"] + " " + " ".join(re.findall(r"\*\*([^*]+)\*\*", p["texte"])))
		trouves = [m for m in cherches if m in corps or m in entete]
		if not trouves:
			continue
		note = sum(3 if m in entete else 0 for m in trouves) + sum(min(corps.count(m), 3) for m in trouves)
		# Un passage qui répond à plusieurs mots de la question vaut mieux qu'un passage qui répète un seul mot.
		notes.append((-(note + 4 * len(trouves)), rang, p))
	return [{"titre": p["titre"], "texte": p["texte"][:taille]} for _, _, p in sorted(notes, key=lambda n: n[:2])[:nombre]]


@lru_cache(maxsize=None)
def _passages_du_readme(espace: str, chemin: str, modifie: float) -> tuple:
	with open(chemin, encoding="utf-8") as f:
		return tuple(passages(f.read(), ESPACES[espace]["sections"]))


def passages_espace(espace: str, chemin: str | None = None) -> list[dict]:
	"""Les passages du mode d'emploi pour un espace ; liste vide si le README n'est pas livré avec l'app."""
	chemin = chemin or README
	try:
		return list(_passages_du_readme(espace, chemin, os.path.getmtime(chemin)))
	except OSError:
		return []


def chercher_dans_le_guide(espace: str, question: str, chemin: str | None = None) -> list[dict]:
	return chercher(question, passages_espace(espace, chemin))
