"""La méthode pour faire une bonne fiche technique — surtout quand le produit a des variantes.

Demande du 30/11/2026 : « une méthodologie pour guider les employés à mieux faire des fiches techniques,
principalement lorsqu'il y a des variantes ». L'écran laisse tout faire dans n'importe quel ordre ; l'ordre qui
économise du travail et des appels à l'IA est toujours le même :

  1. préparer le dossier ;                 5. essayer sur deux ou trois variantes ;
  2. rédiger d'abord la fiche du produit ;  6. corriger au bon endroit, puis lancer le reste ;
  3. lever ses points et la valider ;       7. valider les fiches prêtes.
  4. faire lire les photos des variantes ;

Pourquoi cet ordre : une fiche de variante est la fiche du produit adaptée à une configuration. Tout ce qui est faux
ou flou dans la fiche du produit se retrouve dans chaque variante ; tant qu'elle n'est pas validée, aucune fiche de
variante ne peut l'être. Et une consigne mal comprise coûte un appel par variante : mieux vaut le voir sur trois
fiches que sur quarante-cinq.

Ce module CALCULE l'étape où en est un dossier, à partir de son état relu par le serveur — le modèle n'a pas à le
deviner. Pur : aucune lecture, aucun appel.
"""

from __future__ import annotations

import re

#: Au-delà, une demande de fiches par variante est « toute une gamme » : l'essai est conseillé (ou exigé, tant que la
#: fiche du produit n'est pas validée).
ESSAI = 3

FAIT, A_FAIRE, PLUS_TARD, SANS_OBJET = "fait", "À FAIRE MAINTENANT", "plus tard", "sans objet"

CORRIGER_AU_BON_ENDROIT = (
	"Corriger au bon endroit : ce qui vaut pour toute la gamme se corrige dans la fiche du produit (toutes les fiches "
	"de variante suivent, sans nouvel appel à l’IA) ; ce qui est propre à une variante se corrige dans sa fiche.")


def _s(n: int, mot: str, pluriel: str | None = None) -> str:
	return "%d %s" % (n, mot if n < 2 else (pluriel or mot + "s"))


def manques_de_preparation(e: dict) -> list[str]:
	"""Ce qui manque au dossier avant une rédaction. Le premier est bloquant pour un produit à variantes ; les autres
	sont des conseils : la rédaction part quand même, mais ce qui manque ressortira en « points à vérifier »."""
	manques = []
	if not e.get("variantes") and e.get("gamme_possible"):
		manques.append("aucune variante cochée alors que l’article en a (étape Préparer) : la fiche ne couvrira que "
		               "l’article du dossier")
	if not e.get("sources"):
		manques.append("aucun document source (fiche ou notice du fabricant) : l’IA part des seules données de l’article, "
		               "ce qui manque restera « à vérifier »")
	if not e.get("consignes"):
		manques.append("pas de consignes de rédaction : y écrire ce qui est commun à toute la gamme, et ce que change "
		               "chaque option" if e.get("variantes", 0) > 1 else
		               "pas de consignes de rédaction : y écrire à qui s’adresse la fiche et ce qu’il faut mettre en avant")
	return manques


def hors_de_la_fiche(ligne: dict) -> bool:
	"""Variante cochée APRÈS la rédaction de la fiche du produit : celle-ci ne la couvre pas (« Hors de la fiche du
	produit » à l'écran). Il faut une nouvelle rédaction de la fiche du produit."""
	return ligne.get("couverte") is False


def bilan_des_fiches(lignes: list[dict]) -> dict:
	"""Les fiches par variante, comptées comme le fait l'écran : hors fiche, à créer, à actualiser, prêtes, validées,
	avec points."""
	b = {"variantes": len(lignes), "hors": 0, "sans_fiche": 0, "a_actualiser": 0, "pretes": 0, "validees": 0, "avec_points": 0}
	for l in lignes:
		f = l.get("fiche")
		if l.get("protegee"):
			b["validees"] += 1
		elif hors_de_la_fiche(l):
			b["hors"] += 1
		elif not f:
			b["sans_fiche"] += 1
		elif f.get("a_actualiser"):
			b["a_actualiser"] += 1
		elif f.get("statut") == "Validé":
			b["validees"] += 1
		elif f.get("points"):
			b["avec_points"] += 1
		else:
			b["pretes"] += 1
	b["a_produire"] = b["sans_fiche"] + b["a_actualiser"]
	return b


def a_produire(lignes: list[dict]) -> list[dict]:
	"""Les variantes dont la fiche est à créer ou à actualiser, dans l'ordre du dossier."""
	return [l for l in lignes if not l.get("protegee") and not hors_de_la_fiche(l)
		and (not l.get("fiche") or l["fiche"].get("a_actualiser"))]


def _configuration(ligne: dict) -> set:
	return {(a.get("nom"), a.get("valeur")) for a in ligne.get("attributs") or [] if isinstance(a, dict) and a.get("valeur")}


def essai(lignes: list[dict], combien: int = ESSAI) -> list[dict]:
	"""Les variantes d'un essai : `combien` au plus, parmi celles à produire, aussi DIFFÉRENTES que possible (options
	qui ne se recoupent pas), pour qu'un défaut de consigne se voie tout de suite. La première du dossier d'abord."""
	candidates = a_produire(lignes)
	if len(candidates) <= combien:
		return candidates
	choisies = [candidates[0]]
	while len(choisies) < combien:
		vues = set().union(*(_configuration(c) for c in choisies))
		reste = [c for c in candidates if c not in choisies]
		# la plus dépaysante : le plus d'options pas encore vues ; à égalité, la plus éloignée dans la liste
		choisies.append(max(reste, key=lambda c: (len(_configuration(c) - vues), candidates.index(c))))
	return [c for c in candidates if c in choisies]


def libelle_variante(ligne: dict) -> str:
	options = " · ".join(a["valeur"] for a in ligne.get("attributs") or [] if isinstance(a, dict) and a.get("valeur"))
	return "%s — %s" % (ligne["article"], options or " ".join(str(ligne.get("nom") or "").split())[:60])


def parcours(e: dict) -> dict:
	"""-> {"methode", "etapes": ["1. … — fait", …], "prochaine_etape": {numero, titre, quoi_faire, action?, ou?}}.

	`e` : {variantes, gamme_possible, sources, consignes, en_cours, fiche: {document, statut, points, pdf}|None,
	       lignes: [{article, nom, attributs, fiche: {statut, points, a_actualiser}|None}], photos: {total, lues}}.
	"""
	fiche = e.get("fiche")
	lignes = e.get("lignes") or []
	gamme = e.get("variantes", 0) > 1
	manques = manques_de_preparation(e)
	validee = bool(fiche) and fiche.get("statut") == "Validé"
	points = (fiche or {}).get("points") or 0
	etapes: list[tuple[str, str, dict]] = []      # (titre, état, que faire)

	# 1. préparer
	if fiche or not manques:
		etat = FAIT
	else:
		etat = A_FAIRE
	etapes.append(("Préparer le dossier (%sdocument du fabricant, consignes)" % ("variantes cochées, " if gamme else ""), etat, {
		"quoi_faire": "Compléter l’étape Préparer : " + " ; ".join(manques) + ". Ensuite, rédiger la fiche du produit.",
		"ou": "preparer"}))

	# 2. rédiger la fiche du produit
	hors = sum(1 for l in lignes if hors_de_la_fiche(l)) if fiche else 0
	etapes.append(("Rédiger d’abord la fiche du produit" if gamme else "Rédiger la fiche technique",
	               FAIT if fiche and not hors else PLUS_TARD, {
		"quoi_faire": ("%s cochée%s après la rédaction de la fiche du produit : elle ne les couvre pas. Rédiger de nouveau la "
		               "fiche du produit avant de continuer." % (_s(hors, "variante a été", "variantes ont été"), "s" if hors > 1 else ""))
		              if hors else
		              "Lancer la rédaction de la fiche technique du produit (une à quelques minutes)."
		              + (" Les fiches par variante viendront après : elles la reprennent." if gamme else ""),
		"action": "rediger_fiche", "ou": "rediger"}))

	# 3. points à vérifier, puis valider
	if points:
		quoi = ("La fiche du produit (%s) a %s : pour chacun, donner l’information manquante (action repondre_point, "
		        "ou « Traiter avec l’IA » à l’écran) ou le cliquer s’il est déjà réglé ; relire, Enregistrer, puis valider."
		        % (fiche["document"], _s(points, "point à vérifier", "points à vérifier")))
		action = "repondre_point"
	else:
		quoi = "Relire la fiche du produit%s, puis la valider : c’est elle que chaque fiche de variante reprend." % (
			" (%s)" % fiche["document"] if fiche else "")
		action = "valider_version"
	etapes.append(("Lever les points à vérifier, puis valider la fiche du produit" if gamme else
	               "Lever les points à vérifier, puis valider la fiche", FAIT if validee else PLUS_TARD,
	               {"quoi_faire": quoi, "action": action, "ou": "relire"}))

	if not gamme:
		etapes.append(("Sortir le PDF, puis traduire si besoin", FAIT if validee and (fiche or {}).get("pdf") else PLUS_TARD, {
			"quoi_faire": "La fiche est validée : générer son PDF, puis la traduire si elle doit exister dans une autre langue.",
			"action": "generer_pdf", "ou": "relire"}))
	else:
		b = bilan_des_fiches(lignes)
		photos = e.get("photos") or {}
		non_lues = max(0, (photos.get("total") or 0) - (photos.get("lues") or 0))
		# 4. photos des variantes
		etapes.append(("Faire lire les photos des variantes, et relire ce que l’IA y a vu",
		               SANS_OBJET if not photos.get("total") else (FAIT if not non_lues else PLUS_TARD), {
			"quoi_faire": "%s pas encore lue%s par l’IA (un appel par photo, une seule fois). Les faire lire, puis ouvrir la "
			              "fenêtre des photos lues et corriger une observation fausse AVANT de créer les fiches : une "
			              "erreur de lecture se retrouverait dans la fiche de la variante."
			              % (_s(non_lues, "photo"), "s" if non_lues > 1 else ""),
			"action": "lire_photos", "ou": "relire"}))
		# 5. essai
		a_essayer = essai(lignes)
		etapes.append(("Essayer sur deux ou trois variantes bien différentes", FAIT if b["variantes"] > b["sans_fiche"] else PLUS_TARD, {
			"quoi_faire": "Créer d’abord %s (variantes « essai » : %s) plutôt que les %d d’un coup : un appel IA par "
			              "variante. On vérifie sur l’essai que l’IA a bien compris ce que change chaque option."
			              % (_s(len(a_essayer), "fiche"), " ; ".join(libelle_variante(l) for l in a_essayer), b["variantes"]),
			"action": "fiches_variantes", "ou": "relire"}))
		# 6. corriger au bon endroit, lancer le reste
		etapes.append(("Relire l’essai, corriger au bon endroit, puis créer les autres fiches",
		               FAIT if b["variantes"] and not b["a_produire"] else PLUS_TARD, {
			"quoi_faire": "Relire les fiches déjà créées. %s Quand l’essai est bon : créer ou actualiser les %s restantes "
			              "(variantes « toutes »)." % (CORRIGER_AU_BON_ENDROIT, _s(b["a_produire"], "fiche")),
			"action": "fiches_variantes", "ou": "relire"}))
		# 7. valider les fiches prêtes
		if b["pretes"]:
			quoi, action = "%s prête%s (à jour, sans point à vérifier) : les valider ; le PDF de chacune est joint à " \
			               "l’article de sa variante." % (_s(b["pretes"], "fiche"), "s" if b["pretes"] > 1 else ""), "valider_fiches_variantes"
			if b["avec_points"]:
				quoi += " %s encore des points à vérifier : les ouvrir une à une." % (
					"%d autres ont" % b["avec_points"] if b["avec_points"] > 1 else "1 autre a")
		else:
			quoi, action = ("%s encore des points à vérifier : ouvrir chacune (bouton Ouvrir de sa ligne), lever ses "
			                "points, Enregistrer ; elles deviennent « prêtes » et se valident ensemble."
			                % ("%d fiches ont" % b["avec_points"] if b["avec_points"] > 1 else "1 fiche a")), None
		etapes.append(("Valider les fiches prêtes", FAIT if b["variantes"] and b["validees"] == b["variantes"] else PLUS_TARD,
		               {"quoi_faire": quoi, "action": action, "ou": "relire"}))

	# l'étape du moment : la première qui n'est pas faite
	rang = next((i for i, (_t, etat, _q) in enumerate(etapes) if etat not in (FAIT, SANS_OBJET)), None)
	sortie = {"methode": "fiche technique d’un produit à variantes (%d variantes)" % e["variantes"] if gamme else "fiche technique d’un produit"}
	if rang is not None:
		titre, _etat, quoi = etapes[rang]
		etapes[rang] = (titre, A_FAIRE, quoi)
		sortie["prochaine_etape"] = dict({"numero": rang + 1, "titre": titre}, **{k: v for k, v in quoi.items() if v})
	else:
		sortie["prochaine_etape"] = {"numero": None, "titre": "Tout est fait",
		                             "quoi_faire": "La fiche du produit et toutes les fiches de variante sont validées." if gamme
		                             else "La fiche est validée et son PDF est fait. Reste à la traduire si besoin."}
	if e.get("en_cours"):
		sortie["prochaine_etape"] = {"numero": sortie["prochaine_etape"]["numero"], "titre": "Attendre la fin du traitement en cours",
		                             "quoi_faire": "Un traitement tourne sur ce dossier : rien d’autre ne peut être lancé. "
		                                           "Ensuite : " + sortie["prochaine_etape"]["titre"] + "."}
	sortie["etapes"] = ["%d. %s — %s" % (i + 1, titre, etat) for i, (titre, etat, _q) in enumerate(etapes)]
	if fiche and manques and not validee:
		sortie["a_savoir"] = "Préparation incomplète : " + " ; ".join(manques) + "."
	if gamme and fiche:
		sortie["regle"] = CORRIGER_AU_BON_ENDROIT
	return sortie


# ------------------------------------------------------------------ désigner : des variantes, une rubrique, un point
class Introuvable(Exception):
	"""Ce que la personne désigne n'a pas été reconnu : le message dit quoi, et ce qui existe."""


def _cle(texte) -> str:
	from aquaworld_ia.assistant.guide import sans_accent

	return " ".join(re.sub(r"[^a-z0-9]+", " ", sans_accent(str(texte or "")).lower()).split())


def variantes_demandees(lignes: list[dict], demande) -> tuple[list[dict], str]:
	"""« essai », « toutes » (ou rien), ou des variantes nommées -> (les lignes, le genre : essai | toutes | choisies).

	« toutes » = celles dont la fiche est à créer ou à actualiser, comme le bouton de l'écran sans case cochée. Une
	variante se nomme par sa référence, ou par des mots de ses options s'ils n'en désignent qu'une."""
	cle = _cle(demande)
	if cle in ("essai", "un essai", "test", "echantillon"):
		return essai(lignes), "essai"
	if cle in ("", "toutes", "tout", "toutes les variantes", "reste", "le reste", "les autres", "restantes"):
		return a_produire(lignes), "toutes"
	choisies = []
	for morceau in re.split(r"\s*(?:,|;|\n|\bet\b)\s*", str(demande)):
		m = _cle(morceau.split(" — ")[0])
		if not m:
			continue
		exactes = [l for l in lignes if _cle(l["article"]) == m]
		if not exactes:
			mots = set(m.split())
			exactes = [l for l in lignes if mots <= set(_cle(libelle_variante(l) + " " + str(l.get("nom") or "")).split())]
		if len(exactes) != 1:
			raise Introuvable(("Je ne reconnais pas la variante « %s »." % morceau.strip()) if not exactes else
			                  ("« %s » désigne %d variantes : précisez par la référence (%s…)."
			                   % (morceau.strip(), len(exactes), ", ".join(l["article"] for l in exactes[:4]))))
		if exactes[0].get("protegee"):
			raise Introuvable("Cette variante est protégée comme modèle. Choisissez une autre variante.")
		if exactes[0] not in choisies:
			choisies.append(exactes[0])
	if not choisies:
		raise Introuvable("Il faut dire quelles variantes : « essai », « toutes », ou leurs références.")
	return [l for l in lignes if l in choisies], "choisies"


def trouver_rubrique(contenu: dict, demande) -> tuple[dict, str]:
	"""« présentation », « gamme », ou le titre d'une rubrique -> (la cible {type, index?}, son titre affiché)."""
	cle = _cle(demande)
	if not cle:
		raise Introuvable("Il faut dire quelle partie réécrire : la présentation, ou le titre d’une rubrique.")
	if cle in ("presentation", "la presentation", "resume", "le resume", "introduction"):
		return {"type": "resume"}, "Présentation"
	if cle in ("gamme", "la gamme", "gamme et configurations"):
		return {"type": "gamme"}, "Gamme et configurations"
	sections = [s for s in contenu.get("sections") or [] if isinstance(s, dict)]
	titres = [_cle(s.get("titre")) for s in sections]
	trouvees = [i for i, t in enumerate(titres) if t == cle] or [i for i, t in enumerate(titres) if cle in t] \
		or [i for i, t in enumerate(titres) if t and set(cle.split()) & set(t.split()) and len(set(cle.split()) & set(t.split())) >= max(1, len(cle.split()) - 1)]
	if len(trouvees) != 1:
		raise Introuvable("%s Rubriques de cette version : %s." % (
			"Je ne trouve pas la rubrique « %s »." % str(demande).strip() if not trouvees else "Plusieurs rubriques répondent à « %s »." % str(demande).strip(),
			" ; ".join(str(s.get("titre") or "sans titre") for s in sections) or "aucune"))
	return {"type": "section", "index": trouvees[0]}, str(sections[trouvees[0]].get("titre") or "sans titre")


def trouver_point(points: list[str], demande) -> str:
	"""Le point à vérifier désigné : par son numéro dans la liste (1, 2…), par son texte, ou par quelques mots."""
	if not points:
		raise Introuvable("Cette version n’a aucun point à vérifier.")
	texte = str(demande or "").strip()
	if re.fullmatch(r"(?:n[°o]\s*|point\s*)?\d{1,2}", texte.lower()):
		rang = int(re.sub(r"\D", "", texte))
		if 1 <= rang <= len(points):
			return points[rang - 1]
		raise Introuvable("Cette version a %s : il n’y a pas de point n° %d." % (_s(len(points), "point à vérifier", "points à vérifier"), rang))
	numerote = re.match(r"^\s*(\d{1,2})\s*[.):\-]\s+(.+)$", texte, re.S)
	if numerote:      # « 2. Le volume du réservoir… » : la ligne recopiée de la liste numérotée
		rang, suite = int(numerote.group(1)), _cle(numerote.group(2))
		if 1 <= rang <= len(points) and suite[:40] and suite[:40] in _cle(points[rang - 1]):
			return points[rang - 1]
		texte = numerote.group(2)
	cle = _cle(texte)
	if not cle:
		if len(points) == 1:
			return points[0]
		raise Introuvable("Il faut dire quel point (son numéro dans la liste, ou son début).")
	cles = [_cle(p) for p in points]
	trouves = [i for i, c in enumerate(cles) if c == cle] or [i for i, c in enumerate(cles) if cle in c or (len(c) > 12 and c in cle)]
	if not trouves:
		mots = {m for m in cle.split() if len(m) > 3}
		notes = [len(mots & set(c.split())) for c in cles]
		meilleur = max(notes)
		if mots and meilleur >= max(2, (len(mots) + 1) // 2) and notes.count(meilleur) == 1:
			trouves = [notes.index(meilleur)]
	if len(trouves) != 1:
		raise Introuvable("Je ne reconnais pas ce point. Donnez son numéro dans la liste des points à vérifier (1 à %d)." % len(points))
	return points[trouves[0]]
