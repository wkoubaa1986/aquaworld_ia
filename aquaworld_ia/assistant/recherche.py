"""Retrouver ce dont parle l'employé : « le design double », « le dossier du robinet inox ».

Retour du 30/11/2026 : à « je veux utiliser le même logo que le design double », l'assistant a répondu « je ne trouve
pas de design nommé double, donnez-moi son numéro ». Le design existait — « Dual Stage Water Filter », pour l'article
« Porte filtre, double bleu » — mais la recherche ne regardait ni le nom de l'article ni mot par mot. Et, faute de
résultat, il ne montrait rien : un employé ne connaît pas les numéros, il reconnaît une ligne dans une liste.

Ici : tous les mots de la demande doivent se retrouver quelque part dans la ligne (numéro, nom, article, nom de
l'article, marque), sans tenir compte des accents ni des majuscules ; à défaut, les lignes les plus proches. Pur.
"""

from __future__ import annotations

import difflib
import re

from aquaworld_ia.assistant.guide import sans_accent

#: Les mots qui ne désignent rien : « le design du robinet » se cherche par « robinet ».
MOTS_VIDES = frozenset("""le la les l un une des du de d au aux et ou en pour sur avec dans ce cet cette ces mon ma mes
son sa ses qui que quel quelle est design designs dossier dossiers article articles produit produits emballage
emballages fiche fiches celui celle nomme nommee appele appelee appelle meme comme""".split())


def mots(recherche) -> list[str]:
	bruts = re.findall(r"[a-z0-9][a-z0-9'’+./-]*", sans_accent(str(recherche or "")).lower())
	utiles = [m for m in dict.fromkeys(bruts) if m not in MOTS_VIDES and (len(m) > 1 or m.isdigit())]
	return utiles[:8]


def _texte(ligne: dict, champs) -> str:
	return sans_accent(" ".join(str(ligne.get(c) or "") for c in champs)).lower()


def classer(lignes: list[dict], recherche, champs, pertinence: bool = False) -> tuple[list[dict], list[dict]]:
	"""-> (les lignes qui contiennent TOUS les mots, sinon les plus proches d'abord). Sans mot utile : tout, tel quel.
	`pertinence` : parmi les lignes exactes, celles où le mot arrive tôt dans un nom court passent devant
	(« Robinet, Luxe Inox » avant « Echange, Robinet Luxe Inox -> … ») — pour les articles, qui sont des milliers."""
	demandes = mots(recherche)
	if not demandes:
		return list(lignes), []
	exactes, notees = [], []
	for rang, ligne in enumerate(lignes):
		texte = _texte(ligne, champs)
		trouves = sum(1 for m in demandes if m in texte)
		if trouves == len(demandes):
			exactes.append(ligne)
			continue
		# Faute de frappe ou mot voisin (« dual » pour « duel », « tripple » pour « triple ») : ressemblance mot à mot.
		jetons = set(re.findall(r"[a-z0-9]{3,}", texte))
		voisins = sum(1 for m in demandes if m not in texte and len(m) >= 4 and difflib.get_close_matches(m, jetons, n=1, cutoff=0.8))
		if trouves or voisins:
			notees.append((-(trouves + 0.5 * voisins), rang, ligne))
	if exactes:
		if pertinence:
			def rang(ligne):
				texte = _texte(ligne, champs[1:] or champs)
				places = [texte.find(m) for m in demandes if m in texte]
				return (min(places) if places else 999, len(texte))
			exactes = sorted(exactes, key=rang)
		return exactes, []
	return [], [ligne for _note, _rang, ligne in sorted(notees, key=lambda t: t[:2])]


def reponse(cle: str, lignes: list[dict], recherche, champs, limite: int, montrer, pertinence: bool = False) -> dict:
	"""Le résultat d'une recherche, prêt pour le modèle. Sans résultat exact, il reçoit quand même de quoi PROPOSER :
	les lignes proches, sinon les plus récentes — et la consigne de les montrer au lieu de demander un numéro."""
	exactes, proches = classer(lignes, recherche, champs, pertinence)
	if exactes:
		out = {cle: [montrer(l) for l in exactes[:limite]], "autres_resultats": len(exactes) > limite}
		if mots(recherche) and len(exactes) > 1:
			out["a_faire"] = "Plusieurs résultats : montre-les avec proposer_choix pour que la personne clique sur le bon."
		return out
	return {
		"aucun_resultat_exact_pour": " ".join(mots(recherche)),
		("les_plus_proches" if proches else "les_plus_recents"): [montrer(l) for l in (proches or lignes)[:min(limite, 6)]],
		"a_faire": "Ne demande pas de numéro : montre ces lignes avec proposer_choix (une par choix, libellé tel quel) "
		           "et demande laquelle est la bonne.",
	}
