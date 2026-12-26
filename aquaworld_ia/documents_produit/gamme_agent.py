"""Suivi compact de la dernière fiche française de chaque variante du dossier."""

import io
import json
from collections import defaultdict

import frappe
import pymupdf
from PIL import Image, ImageDraw

from . import constats, contexte as C, medias, plan as PL, service, structure as S, traitement, variantes as V


def _cle(dossier, code):
	return "echec-fiche-" + S.empreinte([dossier, code])


def memoriser(dossier, code, avant, resultat):
	"""Les refus précédant la création n’ont pas de Document Produit. Garder leur motif sept jours."""
	cle = _cle(dossier, code)
	if resultat.get("erreur"):
		valeur = {"document": avant.name if avant else None, "raison": resultat["erreur"]}
		frappe.db.after_commit.add(lambda: frappe.cache.set_value(cle, valeur, expires_in_sec=604800))
	else:
		oublier(dossier, code)


def oublier(dossier, code):
	"""La variante est enregistrée ou validée : le refus d’un essai d’avant (deux envois en même temps) n’a plus d’objet."""
	cle = _cle(dossier, code)
	frappe.db.after_commit.add(lambda: frappe.cache.delete_value(cle))


def comparer(contenus, infos):
	"""Les valeurs d’un même attribut peuvent varier entre deux configurations. Comparer à configuration égale."""
	lignes = defaultdict(set)
	attributs = defaultdict(lambda: defaultdict(set))
	choix = defaultdict(lambda: defaultdict(set))
	for code, contenu in contenus.items():
		for k, champ in (("sections", "titre"), ("caracteristiques", "nom")):
			for ligne in contenu[k]:
				lignes[k, PL.cle(ligne[champ])].add(code)
		attendus = {PL.cle(a["nom"]): a["valeur"] for a in infos[code]["attributs"]}
		for nom, valeur in attendus.items():
			attributs[code, nom][valeur].add("article")
		for v in contenu.get("variantes", []):
			if v["article"] == code:
				for a in v["attributs"]:
					nom = PL.cle(a["nom"])
					attributs[code, nom][a["valeur"]].add("fiche")
					choix[nom, attendus.get(nom)][a["valeur"]].add(code)
		for c in contenu["caracteristiques"]:
			nom = PL.cle(c["nom"])
			if (code, nom) in attributs:
				attributs[code, nom][c["valeur"]].add("tableau")
	ecarts = [dict(type=k, nom=nom, absente_de=sorted(set(contenus) - codes))
		for (k, nom), codes in lignes.items() if len(codes) != len(contenus)]
	for (code, nom), valeurs in attributs.items():
		if len(valeurs) > 1:
			ecarts.append(dict(type="attribut", code=code, nom=nom,
				valeurs={v: sorted(origines) for v, origines in valeurs.items()}))
	for (nom, attendu), valeurs in choix.items():
		if len(valeurs) > 1:
			ecarts.append(dict(type="attribut_gamme", nom=nom, valeur_article=attendu,
				valeurs={v: sorted(codes) for v, codes in valeurs.items()}))
	return ecarts


def preparer_plan(d, demandes, *, mere=None, suivi=False):
	def plan(articles):
		if suivi:
			return V.plan_suivi(d, articles)
		return V.plan(d, articles, mere=mere) if mere else V.plan(d, articles)

	erreurs = {}
	try:
		p = plan(demandes)
	except Exception:
		# Une photo ou un article devenu inaccessible ne doit pas faire échouer ses voisins.
		p = plan([])
		for a in demandes:
			try:
				p["lignes"].update(plan([a])["lignes"])
			except Exception as exc:
				erreurs[a] = traitement.message_echec(exc, "préparation de la variante")
	return p, erreurs


def suivi(dossier):
	from . import synchronisation

	d = service.dossier(dossier)
	p, erreurs = preparer_plan(d, [r.article for r in d.variantes], suivi=True)
	fiches = V.dernieres_fiches(d.name)
	infos, contenus, groupes = {}, {}, {}
	lignes, reste = [], defaultdict(list)
	for a, ligne in p["lignes"].items():
		f = fiches.get(a)
		r = dict(code=a, document=None, etat="à écrire", protegee=ligne["protegee"], constats=0, en_file=False,
			pdf_pret=False, validee=False, erreur=None)
		if f:
			v = service.document(f.name)
			ctx, contenu = json.loads(v.contexte_json), json.loads(v.contenu_json)
			infos[a], contenus[a] = ligne["info"], contenu
			trace = ctx.get("redaction_agent") or {}
			points = [constats.qualifier(e) for e in trace.get("constats", [])]
			if v.pdf and v.get("pdf_agent_pages"):
				points.extend(e for e in constats._presentation(contenu, ctx, v.pdf_agent_pages) if e not in points)
			for texte in contenu["points_a_verifier"]:
				points.append(constats.constat("point", "points_a_verifier", texte, texte, "Résolvez ce point."))
			for e in points:
				cle = (e["code"], e["valeur"], e["raison"])
				refs = groupes.setdefault(cle, dict(e, variantes=[]))["variantes"]
				if not refs or refs[-1] != a:
					refs.append(a)
			r.update(document=f.name, constats=len(points), pdf_pret=bool(v.pdf), validee=v.statut == "Validé",
				en_file=bool(v.get("pdf_agent_demande_par")), erreur=v.get("pdf_agent_erreur") if not v.pdf else None)
			if "redaction" in ligne:
				r.update(synchronisation.etat(d, p, a, ctx, ctx, historique=not v.get("empreintes_domaines")))
			else:
				r["a_actualiser"] = f.empreinte_variante != ligne["empreinte"] and not r["protegee"]
			if r["a_actualiser"]:
				r["etat"] = "à actualiser"
			elif r["erreur"]:
				r["etat"] = "échec"
			elif r["validee"]:
				r["etat"] = "validée"
			elif constats.trier(points)[0]:
				r["etat"] = "constats"
			else:
				r["etat"] = "PDF prêt" if r["pdf_pret"] else "enregistrée"
		echec = frappe.cache.get_value(_cle(dossier, a))
		if echec and echec["document"] == r["document"]:
			r.update(etat="échec", erreur=echec["raison"])
		if r["etat"] != "validée":
			reste[r["etat"]].append(a)
		lignes.append(r)
	for a, erreur in erreurs.items():
		lignes.append(dict(code=a, document=None, etat="échec", erreur=erreur))
		reste["échec"].append(a)
	return dict(dossier=dossier, mere=p["mere"], variantes=lignes, reste=dict(reste),
		constats=list(groupes.values()), ecarts=comparer(contenus, infos))


def planche(documents, fichier):
	"""Premières pages des PDF enregistrés, dans l’ordre demandé. Contrôle du rattachement par le lecteur MCP."""
	if (not isinstance(documents, list) or not 1 <= len(documents) <= 12
			or any(not isinstance(n, str) or not n for n in documents)):
		raise ValueError("Donnez de 1 à 12 identifiants de fiches avec PDF.")
	colonnes = min(3, len(documents))
	grille = Image.new("RGB", (colonnes * 400, ((len(documents) + colonnes - 1) // colonnes) * 570), "#e8edf2")
	dessin = ImageDraw.Draw(grille)
	legendes = []
	for i, nom in enumerate(documents):
		v = service.document(nom)
		if v.type_document != V.GENRE or not v.pdf:
			raise ValueError(f"{nom} doit être une fiche avec PDF prêt.")
		code = v.variante or service.dossier(v.dossier).article
		C.article_lisible(code)
		f = fichier(v.name, v.pdf)
		if (f.file_size or 0) > C.MAX_OCTETS:
			raise ValueError("PDF trop volumineux pour la planche.")
		with pymupdf.open(f.get_full_path(), filetype="pdf") as pdf:
			if not pdf.is_pdf or pdf.needs_pass or not len(pdf):
				raise ValueError("PDF illisible.")
			with Image.open(io.BytesIO(medias.page_image(pdf[0], 530))) as im:
				im.thumbnail((380, 530))
				x, y = 400 * (i % colonnes), 570 * (i // colonnes)
				grille.paste(im, (x + (400 - im.width) // 2, y + 8))
				dessin.text((x + 12, y + 544), f"{i + 1}. {nom}", fill="#122638")
			legendes.append(dict(position=i + 1, code=code, document=nom, pages=len(pdf)))
	sortie = io.BytesIO()
	grille.save(sortie, format="JPEG", quality=89)
	return {"planche": legendes}, sortie.getvalue()
