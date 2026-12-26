"""Les outils que le modèle peut demander : leur description (ce que le modèle lit) et leur exécution.

Trois familles : LIRE (lecture.py, guide.py), MONTRER un bouton qui ouvre un écran, PRÉPARER une action que l'employé
confirmera (actions.py). Aucun outil n'écrit dans la base.

La partie « descriptions » est pure (testable sans site) ; l'exécution appelle Frappe avec les droits de
l'utilisateur. Une erreur d'outil n'interrompt jamais la conversation : elle revient au modèle sous la forme
{"erreur": "…"}, qu'il explique à l'employé.
"""

from __future__ import annotations

import json

from aquaworld_ia.assistant import actions as A
from aquaworld_ia.assistant import guide as G

TAILLE_RESULTAT = 6000

ETAPES = {
	"documents_produit": {"preparer": "Préparer", "presenter": "Présenter", "rediger": "Rédiger", "relire": "Relire et produire"},
	"studio_emballage": {"1": "Produit et format", "2": "Contenus", "3": "Mise en page", "4": "Vérifier et exporter"},
}
CIBLES = ("liste", "dossier", "design", "article", "guide", "reglages_ia")

_TEXTE = {"type": "string"}
_TEXTE_OU_RIEN = {"type": ["string", "null"]}


def _outil(nom: str, description: str, proprietes: dict) -> dict:
	return {"type": "function", "function": {
		"name": nom, "description": description, "strict": True,
		"parameters": {"type": "object", "additionalProperties": False, "required": list(proprietes),
		               "properties": proprietes}}}


#: Les paramètres de `preparer_action`, propres à chaque outil : le modèle ne voit que ceux qui le concernent.
PARAMETRES_D_ACTION = {
	"documents_produit": {
		"nom": {"type": ["string", "null"], "description": "Numéro du dossier concerné (DPR-…)."},
		"format_fiche": {"type": ["string", "null"], "description": "appliquer_format uniquement, identifiant exact dans voir_dossier.formats_disponibles."},
		"article": {"type": ["string", "null"], "description": "creer_dossier : référence de l’article."},
		"document": {"type": ["string", "null"],
		             "description": "Version concernée (DOC-P-…) : PDF, validation, traduction, reecrire_rubrique, repondre_point."},
		"langue": {"type": ["string", "null"], "description": "traduire : code de la langue cible (en, ar, de…)."},
		"variantes": {"type": ["string", "null"],
		              "description": "fiches_variantes : « essai » (2 ou 3 variantes bien différentes, choisies par le serveur), "
		                             "« toutes » (celles à créer ou à actualiser), ou les références des variantes voulues, "
		                             "séparées par des virgules."},
		"rubrique": {"type": ["string", "null"],
		             "description": "reecrire_rubrique : le titre de la rubrique, ou « présentation », ou « gamme »."},
		"point": {"type": ["string", "null"],
		          "description": "repondre_point : le point à vérifier, par son numéro dans la liste (1, 2…) ou son texte."},
		"texte": {"type": ["string", "null"],
		          "description": "Les mots de la personne, sans rien ajouter. rediger_* : une consigne de rédaction à ajouter "
		                         "(facultatif). reecrire_rubrique : ce que l’IA doit changer. repondre_point : l’information qui "
		                         "répond au point."},
	},
	"studio_emballage": {
		"nom": {"type": ["string", "null"], "description": "Numéro du design concerné (EMB-…)."},
		"article": {"type": ["string", "null"], "description": "Référence de l’article (création, ou article de la copie)."},
		"faces": {"type": ["string", "null"],
		          "description": "Retouche d’un design : la ou les faces concernées (« Dessus », « Face avant et Face arrière »), ou « toutes »."},
		"fond": {"type": ["string", "null"], "enum": ["automatique", "image_de_fond", "blanc", None],
		         "description": "fond_des_faces : le réglage à poser. automatique = l’image de fond du design."},
		"element": {"type": ["string", "null"],
		            "description": "couleur_texte : nom du produit, accroche, caractéristiques, avertissements, contact ou texte libre."},
		"couleur": {"type": ["string", "null"],
		            "description": "couleur_texte : la couleur voulue, en code #rrggbb. ajouter_a_la_palette : un ou plusieurs codes."},
		"source": {"type": ["string", "null"], "description": "reprendre_logo : numéro (EMB-…) du design dont on reprend le logo."},
		"taille_minimale": {"type": ["number", "null"],
		                    "description": "taille_des_caracteristiques : taille (pt) en dessous de laquelle aucune ligne ne doit "
		                                   "rester, si la personne en donne une ; sinon null (calculée)."},
	},
}

#: Ce que la personne dicte peut dépasser la longueur d'un nom ou d'une référence.
LONGUEUR_ARGUMENT = {"texte": 900, "variantes": 900, "point": 400}


def definitions(espace: str) -> list[dict]:
	"""Les outils proposés au modèle pour un espace, au format de l'API (mode strict). PUR."""
	communs = [
		_outil("chercher_dans_le_guide",
		       "Cherche dans le mode d’emploi détaillé de l’outil. À appeler quand la notice ne suffit pas pour "
		       "expliquer un réglage, un bouton ou un comportement précis.",
		       {"question": {"type": "string", "description": "Les mots-clés de ce qu’on cherche, en français."}}),
		_outil("chercher_articles", "Cherche des articles par référence ou par nom (12 résultats au plus).",
		       {"recherche": _TEXTE}),
		_outil("voir_article",
		       "Fiche d’un article : nom, marque, famille, variantes, attributs, et ses dossier produit / designs "
		       "d’emballage existants.", {"article": {"type": "string", "description": "Référence exacte de l’article."}}),
		_outil("consulter_liste",
		       "Consulte une liste de référence de la base.",
		       {"liste": {"type": "string", "enum": ["marques", "familles_d_articles", "langues", "pictogrammes",
		                                              "en_tetes_des_pdf", "manuels_multilingues", "bibliotheque_du_studio"]},
		        "recherche": _TEXTE_OU_RIEN}),
		_outil("couts_ia", "Dépense IA du mois, plafonds et budget de l’assistant. Pour expliquer un refus ou un coût.", {}),
	]
	if espace == "documents_produit":
		propres = [
			_outil("lister_dossiers", "Liste les dossiers produit (les plus récents d’abord), avec une recherche facultative.",
			       {"recherche": _TEXTE_OU_RIEN}),
			_outil("voir_dossier",
			       "Bilan d’un dossier produit : préparation, traitement en cours, dernières versions (avec leurs "
			       "points à vérifier), fiches par variante (la liste des variantes et l’état de chaque fiche), coût, et "
			       "`parcours_conseille` : la méthode en étapes et l’étape à faire maintenant.",
			       {"dossier": {"type": "string", "description": "Numéro du dossier, DPR-…"}}),
			_outil("voir_version", "Détail d’une version : titre, rubriques, points à vérifier, statut, PDF.",
			       {"document": {"type": "string", "description": "Numéro de la version, DOC-P-…"}}),
		]
	else:
		propres = [
			_outil("lister_designs", "Liste les designs d’emballage (les plus récents d’abord), avec une recherche facultative.",
			       {"recherche": _TEXTE_OU_RIEN}),
			_outil("voir_design",
			       "Bilan d’un design : forme, dimensions, contenus renseignés, ce qui bloque le PDF, état du PDF et de la 3D, coût.",
			       {"design": {"type": "string", "description": "Numéro du design, EMB-…"}}),
			_outil("voir_textes",
			       "Ce qui est ÉCRIT sur un design : les caractéristiques ligne par ligne (texte, taille, gras), l’accroche, "
			       "les avertissements, le contact, et si le bloc des caractéristiques tient dans sa zone. À appeler pour "
			       "« qu’est-ce qui est écrit… », une faute, une ligne trop petite ou illisible.",
			       {"design": {"type": "string", "description": "Numéro du design, EMB-…"}}),
			_outil("voir_mise_en_page",
			       "Ce que montre le plan d’un design, face par face : le fond de chaque face et ses éléments (logo, nom, "
			       "textes, pictogrammes…) avec, pour chaque texte, sa couleur, son cartouche, sa police et sa taille ; et la "
			       "liste des DIFFÉRENCES entre faces (couleur, police, taille d’un même élément). À appeler pour toute "
			       "question sur les couleurs, les polices, les tailles, la place d’un élément, ou « pourquoi telle face "
			       "n’est pas comme les autres ». Avec face : le détail de cette face (positions, début des textes).",
			       {"design": {"type": "string", "description": "Numéro du design, EMB-…"},
			        "face": {"type": ["string", "null"],
			                 "description": "Nom de la face (Face avant, Dessus, Côté droit…), ou null pour toutes les faces."}}),
		]
	agir = [
		_outil("proposer_choix",
		       "Affiche sous ta réponse des choix à cliquer (6 au plus) : la personne clique au lieu de taper. À utiliser "
		       "dès que tu hésites entre plusieurs designs, dossiers, articles, faces ou versions, ou quand une recherche "
		       "ne donne pas de résultat exact : propose les lignes trouvées (leur « libelle »). Le choix cliqué devient "
		       "le message suivant de la personne.",
		       {"choix": {"type": "array", "items": {"type": "string"},
		                  "description": "Un libellé court par choix, par exemple « EMB-2026-0010 — Dual Stage Water Filter »."}}),
		_outil("proposer_bouton",
		       "Affiche sous ta réponse un bouton qui ouvre un écran. cible : liste (la liste de cet outil), dossier "
		       "(un dossier produit), design (un design d’emballage), article (la fiche de l’article), guide (le mode "
		       "d’emploi complet de la page ouverte), reglages_ia (Aquaworld IA Réglages).",
		       {"cible": {"type": "string", "enum": list(CIBLES)},
		        "nom": {"type": ["string", "null"], "description": "Numéro du dossier ou du design, ou référence de l’article."},
		        "etape": {"type": ["string", "null"],
		                  "description": "Étape à ouvrir : " + ", ".join(ETAPES[espace]) + ". null si indifférent."}}),
		_outil("preparer_action",
		       "Prépare UNE action que l’employé devra confirmer par un clic. Rien n’est exécuté par cet appel. "
		       "Paramètres inutiles pour l’action : null.",
		       dict({"action": {"type": "string", "enum": A.actions_de(espace)}}, **PARAMETRES_D_ACTION[espace])),
	]
	return communs + propres + agir


MAX_CHOIX = 6
MAX_CHOIX_LIBELLE = 90


class Session:
	"""Ce qu'une question accumule pour l'écran : les boutons à afficher et l'action préparée."""

	def __init__(self, espace: str, ecran: dict | None = None):
		self.espace = espace
		self.ecran = ecran or {}
		self.boutons: list[dict] = []
		self.proposition: dict | None = None
		self.choix: list[str] = []
		#: Les lignes de la dernière recherche restée ambiguë : montrées d'office si le modèle pose une question
		#: sans appeler `proposer_choix` (un petit modèle recopie volontiers la liste dans son texte).
		self.candidats: list[str] = []


def _arguments(brut) -> dict:
	try:
		valeurs = json.loads(brut) if isinstance(brut, str) else (brut or {})
	except (TypeError, ValueError):
		return {}
	if not isinstance(valeurs, dict):
		return {}
	def propre(k, v):
		if isinstance(v, str):
			return v.strip()[:LONGUEUR_ARGUMENT.get(k, 200)]
		if isinstance(v, list):       # les libellés de `proposer_choix` : des textes courts, rien d'autre
			return [x.strip()[:200] for x in v[:12] if isinstance(x, str)]
		return v

	return {k: propre(k, v) for k, v in valeurs.items() if isinstance(v, (str, int, float, bool, list)) or v is None}


def bouton(espace: str, cible: str, nom: str | None, etape: str | None, existe=lambda genre, nom: True) -> dict:
	"""Le bouton {libelle, cible, nom, etape, route} pour une demande du modèle, ou lève ValueError. PUR : `existe`
	(genre, nom) -> bool dit si l'utilisateur peut ouvrir le document."""
	nom = (nom or "").strip() or None
	if cible == "liste":
		if espace == "documents_produit":
			return {"libelle": "Ouvrir la liste des dossiers", "cible": "liste", "route": ["documents-produit"]}
		return {"libelle": "Ouvrir la liste des designs", "cible": "liste", "route": ["List", "Design Emballage"]}
	if cible == "reglages_ia":
		if not existe("reglages", None):
			raise ValueError("Les réglages IA sont réservés au responsable.")
		return {"libelle": "Ouvrir les réglages IA", "cible": "reglages_ia", "route": ["Form", "Aquaworld IA Reglages"]}
	if cible == "guide":
		if espace != "documents_produit":
			raise ValueError("Le bouton Guide n’existe que dans Documents produit.")
		return {"libelle": "Ouvrir le guide de la page", "cible": "guide"}
	if not nom:
		raise ValueError("Il faut le numéro du document ou la référence de l’article.")
	if cible == "article":
		if not existe("article", nom):
			raise ValueError("Article introuvable ou non autorisé.")
		return {"libelle": "Ouvrir l’article " + nom, "cible": "article", "nom": nom, "route": ["Form", "Item", nom]}
	if cible in ("dossier", "design"):
		if not existe(cible, nom):
			raise ValueError("Document introuvable ou non autorisé.")
		autre = "documents_produit" if cible == "dossier" else "studio_emballage"
		etape = etape if etape in ETAPES[autre] else None
		b = {"libelle": ("Ouvrir le dossier " if cible == "dossier" else "Ouvrir le design ") + nom
		     + (" — " + ETAPES[autre][etape] if etape else ""),
		     "cible": cible, "nom": nom, "route": ["documents-produit" if cible == "dossier" else "studio-emballage", nom]}
		if etape:
			b["etape"] = etape
		return b
	raise ValueError("Cible inconnue.")


def _existe(genre: str, nom: str | None) -> bool:
	import frappe

	doctype = {"article": "Item", "dossier": "Dossier Produit", "design": "Design Emballage"}.get(genre)
	if genre == "reglages":
		return bool(frappe.has_permission("Aquaworld IA Reglages", "write"))
	try:
		return bool(doctype and frappe.db.exists(doctype, nom) and frappe.has_permission(doctype, "read", doc=nom))
	except Exception:
		return False


def _noter_candidats(session: Session, resultat: dict) -> dict:
	"""Retient les lignes d'une recherche restée ambiguë (plusieurs résultats, ou aucun résultat exact)."""
	lignes = next((v for v in resultat.values() if isinstance(v, list)), []) if isinstance(resultat, dict) else []
	session.candidats = [l["libelle"][:MAX_CHOIX_LIBELLE] for l in lignes if isinstance(l, dict) and l.get("libelle")][:MAX_CHOIX] \
		if resultat.get("a_faire") else []
	return resultat


def choix_a_montrer(session: Session, reponse: str) -> list[str]:
	"""Les choix cliquables de la réponse : ceux que le modèle a demandés, sinon — s'il pose une question après une
	recherche ambiguë — les lignes de cette recherche. Rien quand une action est déjà préparée. PUR."""
	if session.choix:
		return list(session.choix)
	if session.candidats and not session.proposition and "?" in (reponse or ""):
		return list(session.candidats)
	return []


def sans_la_liste(reponse: str, choix: list[str]) -> str:
	"""La réponse sans les lignes qui recopient les choix affichés en boutons juste dessous. PUR."""
	references = [c.split(" — ")[0].strip().lower() for c in choix if c.strip()]
	if not references:
		return reponse
	gardees = [ligne for ligne in (reponse or "").split("\n")
	           if not any(ligne.strip().lstrip("-•*0123456789. ").replace("**", "").lower().startswith(r) for r in references)]
	propre = "\n".join(gardees).strip()
	while "\n\n\n" in propre:
		propre = propre.replace("\n\n\n", "\n\n")
	return propre or reponse


def executer(session: Session, nom: str, arguments) -> dict:
	"""Exécute un outil demandé par le modèle et rend un résultat sérialisable. Ne lève jamais."""
	import frappe

	from aquaworld_ia.assistant import lecture as L

	a = _arguments(arguments)
	espace = session.espace
	connus = {d["function"]["name"] for d in definitions(espace)}
	if nom not in connus:
		return {"erreur": "Outil inconnu."}
	try:
		if nom == "chercher_dans_le_guide":
			trouves = G.chercher_dans_le_guide(espace, a.get("question") or "")
			return {"extraits": trouves} if trouves else {"extraits": [], "note": "Rien dans le guide sur ces mots : "
			                                              "dis que tu ne sais pas, ou essaie d’autres mots."}
		if nom == "chercher_articles":
			return _noter_candidats(session, L.chercher_articles(a.get("recherche") or ""))
		if nom == "voir_article":
			return L.voir_article(a.get("article") or "")
		if nom == "consulter_liste":
			return L.consulter(a.get("liste") or "", a.get("recherche"))
		if nom == "couts_ia":
			from aquaworld_ia.assistant import limites

			return L.couts_ia(limites.FONCTIONNALITES)
		if nom == "lister_dossiers":
			return _noter_candidats(session, L.lister_dossiers(a.get("recherche")))
		if nom == "voir_dossier":
			return L.voir_dossier(a.get("dossier") or "")
		if nom == "voir_version":
			return L.voir_version(a.get("document") or "")
		if nom == "lister_designs":
			return _noter_candidats(session, L.lister_designs(a.get("recherche")))
		if nom == "voir_design":
			return L.voir_design(a.get("design") or "")
		if nom == "voir_textes":
			return L.voir_textes(a.get("design") or "")
		if nom == "voir_mise_en_page":
			return L.voir_mise_en_page(a.get("design") or "", a.get("face"))
		if nom == "proposer_choix":
			choix = a.get("choix") if isinstance(a.get("choix"), list) else []
			for libelle in choix:
				libelle = " ".join(str(libelle or "").split())[:MAX_CHOIX_LIBELLE]
				if libelle and libelle not in session.choix and len(session.choix) < MAX_CHOIX:
					session.choix.append(libelle)
			if not session.choix:
				return {"erreur": "Aucun choix à afficher : donne au moins un libellé."}
			return {"ok": True, "choix_affiches": len(session.choix),
			        "a_dire": "Demande en une phrase lequel est le bon ; ne recopie pas la liste dans ta réponse."}
		if nom == "proposer_bouton":
			b = bouton(espace, a.get("cible") or "", a.get("nom"), a.get("etape"), _existe)
			if b not in session.boutons and len(session.boutons) < 3:
				session.boutons.append(b)
			return {"ok": True, "bouton_affiche": b["libelle"]}
		if nom == "preparer_action":
			if session.proposition:
				return {"erreur": "Une action est déjà préparée dans cette réponse : une seule à la fois."}
			# `affiche` : la version que la page montre (dite par le navigateur). Elle ne sert qu'à refuser une action
			# « sur la fiche » quand cette fiche n'est pas à l'écran ; les droits sont relus sur le document lui-même.
			session.proposition = A.preparer(espace, a.get("action") or "", affiche=session.ecran.get("document"),
			                                 **{k: a.get(k) for k in PARAMETRES_D_ACTION[espace]})
			return {"ok": True, "carte_affichee": session.proposition["titre"],
			        "a_dire": "L’action est prête : il reste à cliquer sur Confirmer dans la carte. Rien n’est encore fait."}
	except (A.Refus, ValueError) as e:
		return {"erreur": str(e)}
	except frappe.DoesNotExistError:
		frappe.clear_messages()
		return {"erreur": "Introuvable : vérifier la référence ou le numéro (chercher d’abord dans la liste)."}
	except frappe.PermissionError:
		frappe.clear_messages()
		return {"erreur": "L’utilisateur n’a pas le droit de voir ou de faire cela."}
	except frappe.ValidationError as e:
		frappe.clear_messages()
		return {"erreur": frappe.utils.strip_html(str(e))[:300] or "Demande refusée par l’outil."}
	except Exception:
		frappe.log_error(title="Assistant : outil " + nom, message=frappe.get_traceback())
		return {"erreur": "Cette lecture a échoué pour une raison technique. Propose de réessayer ou de regarder dans l’écran."}
	return {"erreur": "Outil inconnu."}


def resultat_texte(resultat) -> str:
	return json.dumps(resultat, ensure_ascii=False, default=str)[:TAILLE_RESULTAT]
