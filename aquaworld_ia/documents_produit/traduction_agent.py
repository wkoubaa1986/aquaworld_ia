"""Traductions du client MCP. Le français validé fixe les chemins modifiables et les données protégées."""

import copy
import json
import re

import frappe

from . import redaction, service, structure as S

# Garder également les références de composants (qui ne sont pas forcément des variantes du dossier).
REFERENCE = re.compile(r"(?<![\w-])(?=[A-Za-z0-9._/-]*[A-Za-z])(?=[A-Za-z0-9._/-]*[0-9])[A-Za-z0-9]+(?:[._/-][A-Za-z0-9]+)*(?![\w-])")
CODE = re.compile(r"(?<!\w)[A-Z]{2,}(?:[-/][A-Z]+)+(?!\w)")
NOMBRE = re.compile(r"[+−-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?")
UNITE = re.compile(r"(?<![a-zA-Z])(?:m[³3]/h|[lL]/(?:h|min|s)|[mµ]?[gG]/[lL]|[mkM]?Pa|bar[s]?|psi|"
	r"[mk][VAW]|Hz|k?Wh|[cmµ]m[²³]?|[mk]g|[mM][lL]|°[CF]|GPD|ppm|min|%|µS/cm|Nm)(?![a-zA-Z])")
AVERTISSEMENT = re.compile(r"⚠|\b(?:attention|danger|avertissement|mise en garde|précaution|interdit|"
	r"interdiction|ne jamais|ne pas|risque|impératif|obligatoire|ne\b[^.\n]*?\b(?:pas|jamais))\b", re.I)


def _unites(t):
	# Les symboles d’une lettre sont aussi des mots ou des élisions. Les isoler après un nombre.
	return UNITE.findall(t), re.findall(r"(?<=\d)\s*([VAWmgLlsh])(?![a-zA-Z])", t)


def _verifier_texte(chemin, avant, apres, ctx, securite):
	nom = ".".join(map(str, chemin))
	if not isinstance(apres, str) or not apres.strip():
		raise ValueError("Texte de traduction manquant dans " + nom)
	a, b = avant.splitlines(), apres.splitlines()
	if len(a) != len(b):
		raise ValueError("Conservez les lignes et sous-titres dans " + nom)
	for fr, cible in zip(a, b):
		if bool(fr.strip()) != bool(cible.strip()) or fr.startswith("##") != cible.startswith("##"):
			raise ValueError("Conservez les lignes et sous-titres dans " + nom)
		if (securite or AVERTISSEMENT.search(fr) or AVERTISSEMENT.search(cible)) and fr != cible:
			raise ValueError("Conservez l’avertissement français à l’identique dans " + nom)
		if (S.tokens_proteges(fr, ctx, mots_entiers=True) != S.tokens_proteges(cible, ctx, mots_entiers=True)
				or _unites(fr) != _unites(cible)
				or any(motif.findall(fr) != motif.findall(cible) for motif in (NOMBRE, REFERENCE, CODE))):
			raise ValueError("Nombre, unité, référence ou marque modifiés dans " + nom)


def verifier(contenu, original, ctx):
	"""Reconstruire depuis la source et exiger l’égalité de tout le reste, tableaux et graphes inclus."""
	if not isinstance(contenu, dict):
		raise ValueError("Fournissez le contenu complet traduit.")
	traduit = copy.deepcopy(original)
	for chemin in S.champs_traduisibles(original):
		try:
			t = S.lire_chemin(contenu, chemin)
		except (KeyError, IndexError, TypeError):
			raise ValueError("Structure différente de la version française.") from None
		securite = (chemin[0] == "sections" and chemin[2] == "texte" and
			re.search(r"\b(?:sécurité|avertissements?|précautions?)\b", original["sections"][chemin[1]]["titre"], re.I))
		_verifier_texte(chemin, S.lire_chemin(original, chemin), t, ctx, securite)
		S.poser_chemin(traduit, chemin, t)
	S.propager_categories(traduit, original)
	if S.empreinte(traduit) != S.empreinte(contenu) or S.normaliser(traduit, ctx) != traduit:
		raise ValueError("Structure, portée, source ou champ protégé modifié. Reprenez le contenu français complet.")
	return traduit


def source(d, genre, nom):
	if not d.name or not isinstance(nom, str) or not nom.strip():
		raise ValueError("Indiquez source_fr, la dernière version française validée.")
	v = service.document(nom)
	if (v.dossier != d.name or v.type_document != genre or v.langue != "fr" or v.statut != "Validé"
			or (genre == S.TYPES[1] and v.variante)):
		raise ValueError("Choisissez une source française validée de ce type et de ce dossier.")
	derniere = redaction.derniere(d, genre, variante=v.variante)
	if not derniere or derniere.name != v.name:
		raise ValueError("Repartez de la dernière version française validée.")
	if v.variante:
		from . import contexte as C, synchronisation, variantes as V

		C.article_lisible(v.variante)
		p = V.plan_suivi(d, [v.variante])
		ligne = p["lignes"].get(v.variante)
		actuel = redaction.contexte_fiche(d)
		if (not ligne or not p["mere"] or p["mere"].statut != "Validé" or v.version_mere != p["mere"].name
				or not synchronisation.mere_compatible(service.document(v.version_mere), actuel, v.variante)
				or (v.empreinte_variante != ligne["empreinte"] and not synchronisation.verifier_empreinte(
					v, p, synchronisation.cible(d, p, v.variante, actuel)))):
			raise ValueError("Actualisez les fiches françaises du produit et de la variante.")
	elif not service.contexte_a_jour(v, redaction.contexte_document(d, genre)):
		raise ValueError("Le dossier a changé. Actualisez le français avant de traduire.")
	ctx, original = json.loads(v.contexte_json), json.loads(v.contenu_json)
	if original.get("points_a_verifier") or service.presentation_actuelle(ctx, d, genre, v.variante) != ctx:
		raise ValueError("Actualisez la présentation et les points du français avant de traduire.")
	return v, ctx, S.normaliser(original, ctx)


def preparer(d, genre, nom, langue, contenu):
	code, libelle, rtl = service.langue_cible(langue)
	if code.split("-")[0] == "fr":
		raise ValueError("Choisissez une langue différente du français.")
	v, ctx, original = source(d, genre, nom)
	traduit = verifier(contenu, original, ctx)
	service.verifier_images(traduit, ctx, manuel=genre == S.TYPES[1])
	liens = dict(langue=code, libelle=libelle, rtl=rtl, source_fr=v.name, **service.lien_variante(v))
	return traduit, ctx, liens


def recalculer(v, contenu=None):
	d = service.dossier(v.dossier)
	_, ctx, liens = preparer(d, v.type_document, v.source_fr, v.langue,
		json.loads(v.contenu_json) if contenu is None else contenu)
	if (v.empreinte_context != S.empreinte(S.contexte_version(ctx)) or v.rtl != liens["rtl"]
			or S.contexte_version(json.loads(v.contexte_json)) != S.contexte_version(ctx)
			or service.lien_variante(v) != {k: liens[k] for k in service.lien_variante(v)}):
		raise ValueError("Contexte, variante ou sens de lecture différent de la source. Reprenez la traduction.")
	return {"constats": [], "leves": []}
