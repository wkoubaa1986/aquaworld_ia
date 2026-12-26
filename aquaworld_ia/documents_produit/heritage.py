"""Comparaison à trois versions. La portée vide seule ne prouve pas une reprise."""

from collections import Counter, defaultdict
from copy import deepcopy

from . import plan, variantes as V

NOMS = {"sections": "titre", "caracteristiques": "nom"}


def cle(nature, row):
	return plan.cle(row.get("origine") or row[NOMS[nature]])


def identique(nature, a, b):
	champs = ("texte", "tableau", "graphe", "image_legende") if nature == "sections" else ("valeur", "unite")
	return (plan.cle(a[NOMS[nature]]) == plan.cle(b[NOMS[nature]])
		and all(a.get(k, "") == b.get(k, "") for k in champs))


def communes(mere, article, parent):
	return dict(zip(NOMS, V.partie_commune(mere, article, parent)))


def _index(lignes, nature):
	index = defaultdict(list)
	for row in lignes:
		index[cle(nature, row)].append(row)
	return index


def _correspondance(nature, ligne, index, citation):
	"""Les anciennes reprises par référence seule peuvent porter un titre abrégé ou au pluriel."""
	nom = cle(nature, ligne)
	if nom in index or not citation:
		return nom

	def mots(t):
		return {m.removesuffix("s") for m in t.split() if m != "et"}

	candidats = [k for k in index if mots(nom) and mots(nom) <= mots(k)]
	return candidats[0] if len(candidats) == 1 else nom


def reference_mere(ref, origine, dossier, cache):
	"""Un ancien nom désigne la lignée, jamais le contenu de l’ancienne version."""
	import frappe
	from . import service

	if ref == V.SOURCE_PRODUIT or (origine and ref == origine):
		return True
	if not dossier or not ref.startswith("DOC-P-"):
		return False
	cle = ("reference_mere", dossier, ref)
	if cle not in cache:
		try:
			m = service.document(ref)
			cache[cle] = (m.dossier == dossier and not m.variante and m.langue == "fr"
				and m.type_document == V.GENRE and m.name == ref)
		except (frappe.DoesNotExistError, frappe.PermissionError):
			cache[cle] = False
	return cache[cle]


def reprendre(contenu, ctx, origine, m0, m1, *, dossier=None, cache=None):
	"""Réintroduire les ajouts et adaptations à l'identique, même pour les anciens brouillons sans portée.
	Les retraits sont déduits des absences dans la variante, jamais du seul ordre des lignes.
	"""
	a, parent = ctx["variante"], ctx["article"]["name"]
	cache = {} if cache is None else cache
	avant, apres = communes(m0, a, parent), communes(m1, a, parent)
	spec = V.reprendre_specificites(contenu, a)
	# Dériver d'abord les lignes communes brutes. La fusion ci-dessous conserve aussi les tableaux,
	# images, catégories et sources propres que la rédaction d'une spécificité ne produit pas.
	spec.update(sections=[], caracteristiques=[], retirees=[])
	base = V.deriver(m1, ctx, spec)
	resultat = deepcopy(contenu)
	compte = dict(reprises=0, adaptees=0, ajoutees=0, retirees=0, a_revoir=0)
	changements, alertes = [], []
	for nature, champ in NOMS.items():
		anciens = _index(avant[nature], nature)
		nouveaux = _index(apres[nature], nature)
		vus, propres, ajouts = Counter(), defaultdict(list), []
		for row in contenu[nature]:
			citation = bool(origine and row.get("source", "").strip() == origine and not row.get("article"))
			k = _correspondance(nature, row, anciens, citation)
			candidats = anciens.get(k, [])
			commun = not row.get("article") and (citation or any(identique(nature, row, r) for r in candidats))
			if candidats:
				vus[k] += 1
			if commun:
				compte["reprises"] += 1
				if not candidats:
					changements.append(dict(nature=nature, avant=row, apres=None))
				continue
			ligne = dict(row, article=a)
			refs = [r.strip() for r in (row.get("source") or "").split(";")]
			stables = [V.SOURCE_PRODUIT if r.startswith("DOC-P-") and reference_mere(r, origine, dossier, cache) else r for r in refs]
			if refs != stables:
				ligne["source"] = " ; ".join(dict.fromkeys(stables))
			compte["adaptees" if candidats else "ajoutees"] += 1
			if k in nouveaux or candidats:
				propres[k].append(ligne)
			else:
				ajouts.append(ligne)

		retraits = Counter({k: max(0, len(rows) - vus[k]) for k, rows in anciens.items()})
		compte["retirees"] += sum(retraits.values())
		for k in dict.fromkeys([*anciens, *nouveaux]):
			l0, l1 = anciens.get(k, []), nouveaux.get(k, [])
			if l0 == l1:
				continue
			for i in range(max(len(l0), len(l1))):
				x, y = l0[i] if i < len(l0) else None, l1[i] if i < len(l1) else None
				if x == y:
					continue
				diff = dict(nature=nature, avant=x, apres=y, retiree=bool(retraits[k]))
				changements.append(diff)
				for ligne in propres.get(k, []):
					alertes.append(dict(diff, propre=ligne, avertissement="À revoir"))

		# Une adaptation a priorité même si la nouvelle mère vient d'ajouter la même ligne.
		fusion, places = [], set()
		for row in base[nature]:
			k = cle(nature, row)
			if k in propres:
				if k not in places:
					fusion.extend(propres[k])
					places.add(k)
			elif retraits[k]:
				retraits[k] -= 1
			else:
				fusion.append(row)
		ajouts.extend(r for k, lignes in propres.items() if k not in places for r in lignes)
		resultat[nature] = ajouts + fusion if nature == "sections" else fusion + ajouts
	compte["a_revoir"] = len(alertes)
	return resultat, dict(lignes=compte, changements=changements, a_revoir=alertes)


def justifications(contenu, nouveau, trace):
	"""Une justification suit uniquement sa ligne inchangée, pas son ancien indice."""
	for j in trace.get("justifications") or []:
		nature, _, pos = j["endroit"].partition(".")
		if nature not in NOMS:
			yield j
		elif pos.isdigit() and int(pos) < len(contenu[nature]):
			avant = contenu[nature][int(pos)]
			for i, row in enumerate(nouveau[nature]):
				if identique(nature, avant, row) and avant.get("source") == row.get("source"):
					yield dict(j, endroit=f"{nature}.{i}")
					break
