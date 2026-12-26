"""Illustrations d'une rubrique par IA (demande 07/11/2026) : graphe depuis les données, tableau rédigé, image
générée ou retouchée.

Règle : les NOMBRES ne viennent jamais du modèle. Un graphe ou un tableau proposé par l'IA n'est accepté que si
chaque valeur chiffrée figure déjà dans le document, le contexte (article, variantes, caractéristiques, preuves)
ou l'instruction de l'utilisateur ; sinon l'appel est refusé avec la liste des valeurs inconnues. Une image
générée ne porte ni chiffre ni texte : les libellés vont dans la légende, traduite avec la version.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import PurePosixPath
import json
import re
import unicodedata
from urllib.parse import unquote

import frappe

from aquaworld_ia.documents_produit import structure as S
from aquaworld_ia.documents_produit.traitement import REGLES_COMMUNES, fonctionnalite
from aquaworld_ia.ia import journal
from aquaworld_ia.ia.chat import chat_json

NOMBRE = re.compile(r"(?:(?<!\w)[+-])?\d+(?:[  \xa0]\d{3})*(?:[.,]\d+)?")
# Retirer les identifiants des affirmations ET des preuves. Ne pas englober 75GPD, 5-10 bar ou 1/4".
_FICHIER = re.compile(
	r'(?:«[^«»\n]+|"[^"\n]+|(?<![\w./-])[\w./-]+)\.(?:pdf|jpe?g|png|webp|gif|svg|tiff?|xlsx?|docx?|pptx?|csv|zip|dxf|dwg|step|stp)\b',
	re.I,
)
_RANG = re.compile(r"\b[ée]tape\s+(?:n[°ºo]\s*)?\d{1,3}\b(?=\s*(?:[:.)–—-](?!\d)|$))", re.I | re.M)
FORMATS = {"carre": "1024x1024", "paysage": "1536x1024", "portrait": "1024x1536"}
CLES_HORS_PROMPT = ("entete", "mise_en_page", "logo")
REGLE_NOMBRES = ("Chaque nombre que tu écris est recopié tel quel depuis la rubrique, le document, le contexte ou "
	"l'instruction : aucun calcul, aucune estimation, aucune valeur « typique ». Une valeur absente est omise et "
	"signalée dans points_a_verifier.")


# ---- nombres connus : pur, testé ----------------------------------------------------------------------------

def _noms_fichiers(ctx, champs):
	for champ in champs:
		for src in ctx.get(champ) or []:
			if not isinstance(src, dict):
				continue
			if isinstance(src.get("nom"), str):
				yield src["nom"]
			for k in ("fichier", "image"):
				if isinstance(src.get(k), str):
					yield unquote(src[k].rsplit("/", 1)[-1])


def noms_photos(ctx):
	"""Nom du fichier et légende de repli d'observations.choisir_photos."""
	if not isinstance(ctx, dict):
		return set()
	noms = noms_photos(ctx.get("contexte"))
	for nom in _noms_fichiers(ctx, ("images", "photos")):
		noms.update((nom.strip(), PurePosixPath(nom).stem.strip()))
	return noms


def identifiants(ctx, dossier=None, document=None):
	"""Codes effectivement présents dans le contexte ou la requête, sans consulter le site."""
	valeurs = set()

	def ajouter(valeur):
		if isinstance(valeur, str) and valeur.strip():
			valeurs.add(unicodedata.normalize("NFKC", valeur.strip()))

	def article(a):
		if not isinstance(a, dict):
			ajouter(a)
			return
		for champ in ("name", "item_code", "reference", "supplier_part_no", "manufacturer_part_no",
				"default_manufacturer_part_no", "reference_fournisseur", "reference_fabricant",
				"ref_fournisseur", "ref_fabricant", "code_fournisseur", "code_fabricant"):
			ajouter(a.get(champ))
		for fournisseur in a.get("supplier_items") or []:
			ajouter(fournisseur.get("supplier_part_no"))

	ajouter(dossier)
	ajouter(document)
	if not isinstance(ctx, dict):
		return frozenset(valeurs)
	if isinstance(ctx.get("contexte"), dict):
		valeurs.update(identifiants(ctx["contexte"]))
	# Dans les requêtes de rédaction, « document » peut aussi contenir du texte libre.
	for champ, prefixe in (("dossier", "DPR-"), ("document", "DOC-P-")):
		valeur = ctx.get(champ)
		if isinstance(valeur, str) and valeur.startswith(prefixe) and not re.search(r"\s", valeur):
			ajouter(valeur)
	for champ in ("source_fr", "version_mere"):
		ajouter(ctx.get(champ))
	ajouter((ctx.get("fiche_variante") or {}).get("mere"))
	article(ctx.get("article"))
	article(ctx.get("variante"))
	if isinstance(ctx.get("gamme"), dict):
		article(ctx["gamme"].get("article"))
	for a in ctx.get("variantes") or []:
		article(a)
	for nom in _noms_fichiers(ctx, ("sources", "preuves")):
		ajouter(nom)
	for nom in noms_photos(ctx):
		# « 6.jpg » peut donner la légende « 6 », sans masquer une pression de 6 bar.
		if not NOMBRE.fullmatch(unicodedata.normalize("NFKC", nom)):
			ajouter(nom)
	return frozenset(valeurs)


@lru_cache(maxsize=32)
def _motif_codes(codes):
	# Un code court ne doit pas masquer une partie d’un autre modèle.
	mots = [re.escape(code) for code in sorted(codes, key=len, reverse=True) if re.search(r"\d", code)]
	if mots:
		return re.compile(r"(?<![\w-])(?:" + "|".join(mots) + r")(?![\w-])", re.I)


def sans_identifiants(texte, codes=frozenset()):
	from .variantes import NUMERO_DE_LISTE

	texte = unicodedata.normalize("NFKC", str(texte or "")).replace("−", "-")
	if codes and (motif := _motif_codes(codes)):
		texte = motif.sub(" ", texte)
	texte = _FICHIER.sub(" ", texte)
	return _RANG.sub(" ", NUMERO_DE_LISTE.sub("", texte))


def _nombres(texte, codes=frozenset()):
	return valeurs_numeriques(sans_identifiants(texte, codes))


def valeurs_numeriques(texte):
	"""Lire le texte après retrait des codes et, dans une affirmation, des références déjà citées."""
	for m in NOMBRE.findall(texte):
		try:
			yield S.nombre(m)
		except ValueError:
			continue


def _textes(valeur, photos=(), champ=None):
	"""Tous les textes d'une structure JSON (dict / liste / scalaire)."""
	if isinstance(valeur, dict):
		for k, v in valeur.items():
			yield from _textes(v, photos, k)
	elif isinstance(valeur, (list, tuple)):
		for v in valeur:
			yield from _textes(v, photos, champ)
	elif valeur is not None and not isinstance(valeur, bool):
		if champ in ("nom", "legende", "legendes") and str(valeur).strip() in photos:
			return
		yield str(valeur)


def corpus_nombres(contenu, ctx, instruction=""):
	"""L'ensemble des nombres connus : document à l'écran, contexte (sans en-tête ni mise en page), instruction."""
	connus = set()
	base = ctx if ctx is not None else contenu
	codes = identifiants(base)
	donnees = [contenu, {k: v for k, v in (ctx or {}).items() if k not in CLES_HORS_PROMPT}, instruction]
	for t in _textes(donnees, noms_photos(base)):
		connus.update(_nombres(t, codes))
	return connus


def nombres_inconnus(valeurs, connus):
	"""Les valeurs absentes du corpus, dans l'ordre, sans doublon."""
	manquants = []
	for v in valeurs:
		if v not in connus and v not in manquants:
			manquants.append(v)
	return manquants


def nombres_du_tableau(tableau, ctx=None):
	codes = identifiants(ctx)
	return [n for ligne in tableau for c in ligne for n in _nombres(c, codes)]


def formater(n):
	return str(n).replace(".", ",")


# ---- prompts : purs, testés ---------------------------------------------------------------------------------

def _partie(contenu, index):
	if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(contenu["sections"]):
		raise ValueError("Rubrique introuvable.")
	return contenu["sections"][index]


def requete(genre, ctx, contenu, index, instruction, existant=None):
	"""Le message utilisateur commun aux appels texte : la rubrique, le document pour la cohérence, le contexte."""
	s = _partie(contenu, index)
	return {
		"type_document": genre,
		"instruction": instruction,
		"rubrique": {"titre": s["titre"], "texte": s["texte"], "article": s.get("article", ""), "source": s.get("source", "")},
		"document": {
			"titre": contenu["titre"], "resume": contenu["resume"][:600],
			"caracteristiques": contenu["caracteristiques"],
			"autres_rubriques": [{"titre": x["titre"], "texte": x["texte"][:300]} for i, x in enumerate(contenu["sections"]) if i != index],
		},
		"existant": existant,
		"contexte": {k: v for k, v in ctx.items() if k not in CLES_HORS_PROMPT},
	}


def prompt_image(genre, ctx, s, instruction, retouche=False):
	"""Le prompt d'image : sujet du produit, rubrique, instruction, style imprimable, sans texte ni chiffre."""
	article = ctx.get("article") or {}
	sujet = article.get("item_name") or article.get("name") or "le produit"
	marque = ctx.get("marque_document") or article.get("brand") or ""
	if marque:
		sujet += f" ({marque})"
	style = ("Style : schéma ou illustration technique épurée, fond blanc uni, traits nets, couleurs sobres, cadrage "
		"centré, adaptée à l'impression dans un document A4. Aucun texte, aucun chiffre, aucun logo, aucun filigrane "
		"dans l'image : les libellés vont dans la légende du document.")
	if retouche:
		return (f"Modifie l'image fournie (illustration de la rubrique « {s['titre']} » d'un document « {genre} » "
			f"sur {sujet}) en conservant son sujet, son style et son fond blanc. Modification demandée : {instruction}. {style}")
	return (f"Illustration pour la rubrique « {s['titre']} » d'un document « {genre} » sur {sujet}. "
		f"Contenu demandé : {instruction}. Contexte de la rubrique : {s['texte'][:500]}. {style}")


# ---- appels IA ----------------------------------------------------------------------------------------------

def _points(data):
	return [S.texte(str(x), 1000) for x in (data.get("points_a_verifier") or []) if x][:10]


def _refuser_inconnus(valeurs, contenu, ctx, instruction, quoi):
	manquants = nombres_inconnus(valeurs, corpus_nombres(contenu, ctx, instruction))
	if manquants:
		raise ValueError(f"Le {quoi} proposé contient des valeurs absentes des données : "
			+ ", ".join(formater(m) for m in manquants)
			+ ". Ajoutez-les dans l’article, les caractéristiques, le texte de la rubrique ou l’instruction, puis relancez.")


def graphe_ia(d, genre, ctx, contenu, index, instruction):
	"""Les données d'un graphe (catégories, séries) choisies par l'IA dans le document selon l'instruction, ou le
	graphe existant modifié. -> {graphe, legende, points_a_verifier}. Les valeurs sont vérifiées contre les données."""
	instruction = S.texte(instruction or "", 1500)
	if not instruction:
		raise ValueError("Indiquez ce que le graphe doit montrer.")
	s = _partie(contenu, index)
	system = ("Tu prépares les DONNÉES d'un graphe pour une rubrique d'un document produit technique, en français. "
		"Réponds uniquement en JSON {graphe:{type, titre, axe_x, axe_y, unite, categories:[texte], series:[{nom, valeurs:[nombre]}]}, "
		"legende, points_a_verifier:[texte]}. type vaut barres, barres_horizontales, courbe ou secteurs (secteurs : une seule série, "
		f"valeurs positives). Au plus {S.GRAPHE_MAX[0]} catégories et {S.GRAPHE_MAX[1]} séries, exactement une valeur numérique par "
		"catégorie (jamais de texte dans valeurs). Choisis les catégories et séries qui répondent à l'instruction (par exemple une "
		"variante par catégorie, une caractéristique par série) ; unite est l'unité des valeurs ; axe_x et axe_y nomment les axes horizontal et vertical du graphe. S'il existe un graphe (existant), "
		"pars de lui et applique l'instruction. legende : une phrase courte sous le graphe. " + REGLE_NOMBRES + "\n" + REGLES_COMMUNES)
	user = requete(genre, ctx, contenu, index, instruction, s.get("graphe"))
	with journal.suivre_generation(d.name, frappe.generate_hash(length=12), "illustrer", "fr"):
		data = chat_json(system, json.dumps(user, ensure_ascii=False), fonctionnalite=fonctionnalite(genre), doc=d)
	if not isinstance(data, dict) or not isinstance(data.get("graphe"), dict):
		raise ValueError("L’IA n’a pas renvoyé de graphe. Reformulez l’instruction.")
	spec = S.graphe(data["graphe"])
	_refuser_inconnus([v for serie in spec["series"] for v in serie["valeurs"]], contenu, ctx, instruction, "graphe")
	return {"graphe": spec, "legende": S.texte(str(data.get("legende") or ""), 300), "points_a_verifier": _points(data)}


def tableau_ia(d, genre, ctx, contenu, index, instruction):
	"""Un tableau (première ligne = en-têtes) rédigé par l'IA depuis le document selon l'instruction, ou le tableau
	existant modifié. -> {tableau, points_a_verifier}. Les nombres des cellules sont vérifiés contre les données."""
	instruction = S.texte(instruction or "", 1500)
	if not instruction:
		raise ValueError("Indiquez ce que le tableau doit présenter.")
	s = _partie(contenu, index)
	system = ("Tu prépares un tableau pour une rubrique d'un document produit technique, en français. Réponds uniquement en JSON "
		"{tableau:[[texte]], points_a_verifier:[texte]} : la première ligne contient les en-têtes, toutes les lignes ont le même "
		f"nombre de colonnes (au plus {S.TABLEAU_MAX[1]} colonnes, {S.TABLEAU_MAX[0]} lignes), cellules courtes (texte brut, pas de "
		"Markdown). Choisis lignes et colonnes qui répondent à l'instruction (par exemple une variante par ligne, une caractéristique "
		"par colonne ; ou une étape par ligne). S'il existe un tableau (existant), pars de lui et applique l'instruction. "
		+ REGLE_NOMBRES + "\n" + REGLES_COMMUNES)
	user = requete(genre, ctx, contenu, index, instruction, s.get("tableau"))
	with journal.suivre_generation(d.name, frappe.generate_hash(length=12), "illustrer", "fr"):
		data = chat_json(system, json.dumps(user, ensure_ascii=False), fonctionnalite=fonctionnalite(genre), doc=d)
	if not isinstance(data, dict) or not data.get("tableau"):
		raise ValueError("L’IA n’a pas renvoyé de tableau. Reformulez l’instruction.")
	tableau = S.rubrique({"titre": s["titre"], "tableau": data["tableau"]}, lambda v: v or "")["tableau"]
	_refuser_inconnus(nombres_du_tableau(tableau, ctx), contenu, ctx, instruction, "tableau")
	return {"tableau": tableau, "points_a_verifier": _points(data)}


def image_ia(d, genre, ctx, contenu, index, instruction, format="carre", retouche=False):
	"""Une illustration générée (ou l'image actuelle retouchée, qui sert de référence) par le modèle image, enregistrée
	comme pièce jointe privée du dossier. -> {image, legende}. Un appel image, compté dans les coûts du dossier."""
	from frappe.utils.file_manager import save_file

	from aquaworld_ia.documents_produit import contexte as C
	from aquaworld_ia.ia import images
	from aquaworld_ia.ia.client import qualite_image

	instruction = S.texte(instruction or "", 1500)
	if not instruction:
		raise ValueError("Décrivez l’illustration souhaitée." if not retouche else "Indiquez ce que l’IA doit changer dans l’image.")
	s = _partie(contenu, index)
	taille = FORMATS.get(format or "carre") or FORMATS["carre"]
	prompt = prompt_image(genre, ctx, s, instruction, retouche)
	with journal.suivre_generation(d.name, frappe.generate_hash(length=12), "illustrer", "fr"):
		if retouche:
			if not s.get("image"):
				raise ValueError("Cette rubrique n’a pas d’image à retoucher.")
			C.fichier_lisible(s["image"])
			pngs = images.editer(prompt, [("rubrique", C.octets(s["image"]))], taille=taille, qualite=qualite_image(),
				fonctionnalite=fonctionnalite(genre), doc=d)
		else:
			pngs = images.generer(prompt, taille=taille, qualite=qualite_image(), fonctionnalite=fonctionnalite(genre), doc=d)
	fichier = save_file(f"{d.name}-rubrique-{index + 1}-ia.png", pngs[0], "Dossier Produit", d.name, is_private=1)
	return {"image": fichier.file_url, "legende": S.texte(s["titre"], 300)}
