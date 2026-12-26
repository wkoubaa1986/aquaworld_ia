"""Synchroniser les fiches françaises sur la dernière mère validée. Aucun appel de rédaction."""

from collections import Counter
from copy import deepcopy
import json

import frappe

from . import actualisation, constats, contexte as C, domaines as D, gamme_agent, heritage, photos
from . import service, structure as S, traitement, variantes as V

CHOIX = ("rattachement", "commune", "specificites", "photos", "legendes", "mise_en_page")
ACTIONS = {
	"a_jour": "À jour",
	"rattachement": "Rattacher à la fiche du produit sans réécriture",
	"presentation": "Présentation à actualiser sans réécriture",
	"commune": "Reprendre les lignes communes et conserver les adaptations",
	"specificites": "Relire dossier_redaction et rédiger les spécificités avec enregistrer_fiches",
}


def diagnostic(avant, cible, ligne, mere, observations=None):
	"""Pur. Le nom de la mère ne contribue à aucune empreinte de domaine."""
	f, actuel = avant.get("fiche_variante") or {}, ligne["redaction"]
	raisons, modifies = [], []
	rattachement = f.get("mere") != mere.name
	statut = f.get("mere_validee", True) != (mere.statut == "Validé")
	if rattachement or statut:
		modifies.append("rattachement")
	infos = avant.get("variantes") or []
	if len(infos) != 1 or D.article(infos[0]) != D.article(ligne["info"]):
		raisons.append("données de la variante")
	for k, libelle in (("variante_modele", "variante modèle"), ("consignes_variantes", "consignes des variantes")):
		if (f.get(k) or "") != (actuel.get(k) or ""):
			raisons.append(libelle)
	if "observations" in f:
		# L'ancienne somme inclut les clés des photos même sans observation. Reconstituer
		# la somme sur l'ancienne sélection pour isoler un simple changement de galerie.
		anciennes, nouvelles = set(f.get("photos", [])), set(actuel["photos"])
		change = f["observations"] != actuel["observations"]
		if anciennes != nouvelles:
			obs = observations or {}
			communes = {k: V.O.empreinte_observation(obs.get(k)) if k in nouvelles else "" for k in anciennes}
			change = f["observations"] != S.empreinte(communes) or any(obs.get(k) for k in nouvelles - anciennes)
		if change:
			raisons.append("observations des photos")
	elif f.get("empreinte_specifiques") != ligne["empreinte_specifiques"]:
		raisons.append("anciennes spécificités non vérifiables")
	if raisons:
		modifies.append("specificites")
	if f.get("commune", actuel["commune"]) != actuel["commune"]:
		modifies.append("commune")
	if (D.fichiers(avant.get("images", [])) != D.fichiers(cible.get("images", []))
			or f.get("observations", actuel["observations"]) != actuel["observations"]):
		modifies.append("photos")
	if any(avant.get(k) != cible.get(k) for k, domaine in D.CLASSEMENT["contexte"].items() if domaine == "mise_en_page"):
		modifies.append("mise_en_page")
	if ligne["protegee"]:
		modifies, raisons = [], []
	classe = ("specificites" if raisons else "commune" if "commune" in modifies else
		"presentation" if set(modifies).intersection(D.PRESENTATION) else "rattachement" if modifies else "a_jour")
	return dict(classe=classe, domaines_modifies=modifies, appel_ia=bool(raisons),
		a_actualiser=bool(modifies and (classe != "rattachement" or statut)),
		actualisation="Modèle protégé" if ligne["protegee"] else ACTIONS[classe],
		raison_actualisation=", ".join(raisons or [k.replace("_", " ") for k in modifies]))


def cible(d, p, a, ctx_mere):
	"""Même présentation que preparer_fiche, commune au lot sauf la grille dépendant des photos."""
	ligne, mere = p["lignes"][a], p["mere"]
	ctx = V.contexte_variante(ctx_mere, ligne["info"], ligne["photos"], mere.name, ligne["empreinte_specifiques"],
		logo=p["logo_galerie"])
	ctx["fiche_variante"].update(ligne["redaction"], mere_validee=mere.statut == "Validé")
	# Un seul instantané d'en-tête et de logo par lot. La grille automatique,
	# elle, dépend du nombre de vues de chaque variante.
	if "_presentation" not in p:
		modele = service.presentation_actuelle(dict(ctx, images=[]), d, V.GENRE, a)
		p["_presentation"] = {k: v for k, v in modele.items() if D.CLASSEMENT["contexte"].get(k) == "mise_en_page"}
	for k, domaine in D.CLASSEMENT["contexte"].items():
		if domaine == "mise_en_page":
			ctx.pop(k, None)
	return V.mise_en_page_variante(dict(ctx, **p["_presentation"]))


def etat(d, p, a, avant, ctx_mere, historique=False):
	ligne = p["lignes"].get(a)
	if not ligne or not p["mere"] or "redaction" not in ligne:
		raison, action, ia = V.diagnostic_variante(avant, ligne, p["mere"])
		return dict(a_actualiser=True, raison_actualisation=raison, actualisation=action,
			domaines_modifies=["selection" if not ligne else "rattachement"], appel_ia=ia)
	actuel = cible(d, p, a, ctx_mere)
	comparable = C.comparer_fichiers(avant, actuel, historique, p.setdefault("alias", {}))
	return diagnostic(comparable, actuel, ligne, p["mere"], p.get("observations"))


def mere_compatible(mere, actuel, article):
	"""Les photos de la mère et les changements propres à une autre variante ne bloquent pas celle-ci."""
	if service.contexte_a_jour(mere, actuel):
		return True
	if not mere.get("contexte_json"):
		return False
	avant = json.loads(mere.contexte_json)
	if S.empreinte(S.contexte_version(avant)) != mere.empreinte_context:
		return False

	def utiles(ctx):
		parent = ctx["article"]["name"]
		# Conserver l'indice de la source, qui fait partie de la référence S<n>.
		return {**{k: v for k, v in ctx.items() if D.CLASSEMENT["contexte"].get(k) == "technique"},
			"sources": [dict(s, rang=i) for i, s in enumerate(ctx.get("sources", []))
				if constats.portee_admise(s.get("article"), parent, article)]}

	return (all(any(v["name"] == article for v in ctx.get("variantes", [])) for ctx in (avant, actuel))
		and not D.modifications(utiles(avant), utiles(actuel)))


def verifier_empreinte(v, p, cible):
	"""Ne tolérer une ancienne somme différente que si la filiation reste vérifiable."""
	avant = json.loads(v.contexte_json)
	ligne, mere = p["lignes"][v.variante], p["mere"]
	comparable = C.comparer_fichiers(avant, cible, not v.get("empreintes_domaines"))
	if diagnostic(comparable, cible, ligne, mere, p.get("observations"))["a_actualiser"]:
		return False
	if ligne["empreinte"] == v.empreinte_variante:
		return True
	fiche = avant.get("fiche_variante") or {}
	if (v.get("empreintes_domaines") or comparable == avant or fiche.get("mere") != mere.name
			or S.empreinte(S.contexte_version(avant)) != v.empreinte_context):
		return False
	base = V.base_variante(mere.name, mere.statut == "Validé", fiche.get("empreinte_specifiques"),
		p["logo_galerie"], ligne.get("format_fiche"))
	return S.empreinte(base) == v.empreinte_variante


def _origine(v, cache):
	nom = v.version_mere
	if not nom:
		raise ValueError("Mère d’origine inconnue.")
	if nom not in cache:
		m = service.document(nom)
		if m.dossier != v.dossier or m.variante or m.type_document != V.GENRE or m.langue != "fr":
			raise ValueError("Mère d’origine hors dossier.")
		cache[nom] = m
	return cache[nom]


def _preparer(d, p, v, mere, choix, cache):
	a = v.variante
	ligne = p["lignes"][a]
	avant, contenu = json.loads(v.contexte_json), json.loads(v.contenu_json)
	ctx_mere, m1 = json.loads(mere.contexte_json), json.loads(mere.contenu_json)
	if not any(info["name"] == a for info in ctx_mere.get("variantes", [])):
		raise ValueError("Cette variante est absente de la mère validée.")
	actuel = cible(d, p, a, ctx_mere)
	comparable = C.comparer_fichiers(avant, actuel, not v.get("empreintes_domaines"), p.setdefault("alias", {}))
	r = diagnostic(comparable, actuel, ligne, mere, p.get("observations"))
	r.update(code=a, document=v.name, precedente=v.name, protegee=ligne["protegee"], identique=True)
	if ligne["protegee"]:
		return r, None
	try:
		m = _origine(v, cache)
		m0 = json.loads(m.contenu_json)
	except (frappe.DoesNotExistError, frappe.PermissionError, ValueError, TypeError):
		r.update(classe="specificites", origine_illisible=True, raison_actualisation="Mère d’origine absente ou illisible",
			domaines_modifies=["specificites"], a_actualiser=True, appel_ia=True, actualisation=ACTIONS["specificites"])
		return r, None
	if r["classe"] in ("a_jour", "specificites"):
		return r, None
	modifies = set(r["domaines_modifies"])
	# La filiation ne change jamais sans les lignes qu'elle justifie. Une reprise
	# partielle de la galerie peut au contraire rester attachée à la mère précédente.
	rattacher = ("commune" in choix if "commune" in modifies else "rattachement" in choix or "commune" in choix)
	reprendre = rattacher and bool(modifies & {"rattachement", "commune"})
	ctx = actualisation.presentation(comparable, actuel, choix)
	fiche = ctx["fiche_variante"]
	nouveau = photos.legendes(contenu, comparable, ctx)
	if "photos" in choix:
		# Une vue déplacée ou renommée peut conserver les mêmes octets.
		corrections = V.corrections_legendes(contenu, avant)
		for i, vue in enumerate(ctx["images"]):
			if vue.get("hash") in corrections:
				nouveau["legendes"][i] = corrections[vue["hash"]]
	if reprendre:
		for k in ("article", "consignes", "connaissances_generales", "plan", "sources", "marque_document"):
			ctx.pop(k, None)
			if k in actuel:
				ctx[k] = deepcopy(actuel[k])
		fiche.update(mere=mere.name, mere_validee=True, commune=ligne["redaction"]["commune"])
		if m.name != mere.name or "commune" in modifies:
			nouveau, rapport = heritage.reprendre(nouveau, ctx, m.name, m0, m1, dossier=d.name, cache=cache)
			r.update(rapport)
		nouveau["points_a_verifier"] = [t for t in nouveau["points_a_verifier"] if t != V.point_mere(m.numero)]
	if "photos" in choix:
		ctx["variantes"] = actuel["variantes"]
		fiche.update({k: ligne["redaction"][k] for k in ("photos", "observations")})
	if not reprendre and not D.modifications(comparable, ctx):
		return r, None
	reste = diagnostic(ctx, actuel, ligne, mere, p.get("observations"))
	if not reste["domaines_modifies"]:
		fiche.update(ligne["redaction"], empreinte_specifiques=ligne["empreinte_specifiques"])
		empreinte = ligne["empreinte"]
	else:
		# Une mise à jour partielle ne doit jamais satisfaire l'ancien contrôle global.
		empreinte = v.empreinte_variante
	nouveau = S.normaliser(nouveau, ctx)
	service.verifier_images(nouveau, ctx)
	trace = ctx.get("redaction_agent") or {}
	justifications = list(heritage.justifications(contenu, nouveau, trace))
	controles = constats.examiner(nouveau, ctx, d.get("consignes_variantes"), justifications=justifications,
		cache=p.setdefault("_preuves", {}), dossier=d.name, document=v.name)
	ctx["redaction_agent"] = dict(trace, justifications=justifications, **controles)
	r.update(identique=False, domaines_restants=reste["domaines_modifies"], **controles)
	r["contradictions"] = [c for c in controles["constats"] if c["code"] == "contradiction_mere"]
	liens = dict(variante=a, version_mere=fiche["mere"], empreinte_variante=empreinte)
	return r, (nouveau, ctx, liens)


def selection(d, variantes):
	if variantes is None or variantes == []:
		return [r.article for r in d.variantes]
	if (not isinstance(variantes, list) or not all(isinstance(a, str) and a for a in variantes)
			or len(set(variantes)) != len(variantes) or len(variantes) > 250):
		raise ValueError("Indiquez une liste de références distinctes du dossier.")
	return variantes


def synchroniser_variantes(code, variantes=None, domaines=None, appliquer=0):
	d = actualisation.ouvrir(code, None, appliquer)
	return synchroniser(d, selection(d, variantes), actualisation.selection(domaines, CHOIX), appliquer)


def attente_mere(d, selection=None):
	"""Ne pas traiter la génération précédente quand une nouvelle mère attend sa validation."""
	from . import diagnostic as controles

	courante = V.mere_courante(d.name)
	if not courante or courante.statut != "Brouillon":
		return
	if selection is not None:
		# La validation explicite de la mère seule reste possible. L'absence de toute
		# mère antérieure garde le contrôle unitaire des variantes du premier brouillon.
		fiches = V.dernieres_fiches(d.name)
		if "documents" in selection:
			noms = set(selection["documents"])
			cibles = (v for v in fiches.values() if v.name in noms)
		else:
			codes = selection.get("variantes") or [r.article for r in d.variantes]
			cibles = (fiches[a] for a in codes if a in fiches)
		if not any(v.version_mere and v.version_mere != courante.name for v in cibles):
			return
	ancienne = V.derniere_validee(d.name)
	if not ancienne or ancienne.name == courante.name:
		return
	service.document(ancienne.name)
	bilan = controles.diagnostiquer_fiche(document=courante.name)
	attente = dict(document=courante.name, numero=courante.numero, bloquants=bilan["bloquants"],
		resume=bilan["resume"], avertissements=bilan["avertissements"])
	return dict(mere_en_attente=attente, dossier=d.name, mere=ancienne.name, applique=False,
		pret_a_valider=False, resume={"mere_non_validee": 1}, bloquants=1, avertissements=0,
		succes=[], echecs=[], variantes=[], inchangees=[], documents=[], suivant="diagnostiquer_fiche",
		suite=dict(outil="diagnostiquer_fiche", arguments=dict(document=courante.name)))


def synchroniser(d, variantes, choix, appliquer, *, bilan=None):
	if attente := attente_mere(d):
		return attente
	cochees = {r.article for r in d.variantes}
	m = V.derniere_validee(d.name)
	if not m:
		raise ValueError("Validez d’abord la fiche du produit.")
	mere = service.document(m.name)
	p, erreurs = gamme_agent.preparer_plan(d, [a for a in variantes if a in cochees], mere=m)
	fiches, cache = V.dernieres_fiches(d.name), {m.name: mere}
	resultats, succes, inchangees, echecs = [], [], [], []
	for a in variantes:
		if appliquer:
			frappe.db.savepoint("synchroniser_fiche")
		try:
			if a in erreurs or a not in cochees:
				raise ValueError(erreurs.get(a, "Variante non sélectionnée."))
			if a not in fiches:
				raise ValueError("Aucune fiche à reprendre. Rédigez la variante.")
			v = service.document(fiches[a].name, "write" if appliquer else "read")
			if appliquer or bilan:
				C.article_lisible(a).check_permission("write")
			r, pret = _preparer(d, p, v, mere, choix, cache)
			if pret and appliquer:
				contenu, ctx, liens = pret
				nouv = service.nouvelle_version(d.name, V.GENRE, contenu, ctx, **liens)
				r.update(document=nouv.name, numero=nouv.numero)
				gamme_agent.oublier(d.name, a)
			r["applique"] = bool(pret and appliquer)
			if bilan:
				bilan(r, v, pret, nouv if r["applique"] else None)
			if r["classe"] == "specificites":
				echecs.append(dict(code=a, raison=r["raison_actualisation"]))
			else:
				(succes if pret else inchangees).append(a)
		except Exception as exc:
			if appliquer:
				frappe.db.rollback(save_point="synchroniser_fiche")
			r = dict(code=a, applique=False, erreur=traitement.message_echec(exc, "synchronisation")[:500])
			echecs.append(dict(code=a, raison=r["erreur"]))
		resultats.append(r)
	return dict(dossier=d.name, mere=m.name, applique=bool(appliquer), variantes=resultats,
		resume=dict(Counter(r.get("classe", "echec") for r in resultats)),
		succes=succes, inchangees=inchangees, echecs=echecs)
