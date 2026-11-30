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
		                                              "en_tetes_des_pdf", "manuels_multilingues"]},
		        "recherche": _TEXTE_OU_RIEN}),
		_outil("couts_ia", "Dépense IA du mois, plafonds et budget de l’assistant. Pour expliquer un refus ou un coût.", {}),
	]
	if espace == "documents_produit":
		propres = [
			_outil("lister_dossiers", "Liste les dossiers produit (les plus récents d’abord), avec une recherche facultative.",
			       {"recherche": _TEXTE_OU_RIEN}),
			_outil("voir_dossier",
			       "Bilan d’un dossier produit : préparation, traitement en cours, dernières versions (avec leurs "
			       "points à vérifier), fiches par variante, coût.",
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
		       {"action": {"type": "string", "enum": A.actions_de(espace)},
		        "nom": {"type": ["string", "null"], "description": "Numéro du dossier (DPR-…) ou du design (EMB-…) concerné."},
		        "article": {"type": ["string", "null"], "description": "Référence de l’article (création, ou article de la copie)."},
		        "document": {"type": ["string", "null"], "description": "Version concernée (DOC-P-…) pour PDF, validation, traduction."},
		        "langue": {"type": ["string", "null"], "description": "Code de la langue cible d’une traduction : en, ar, de…"}}),
	]
	return communs + propres + agir


class Session:
	"""Ce qu'une question accumule pour l'écran : les boutons à afficher et l'action préparée."""

	def __init__(self, espace: str, ecran: dict | None = None):
		self.espace = espace
		self.ecran = ecran or {}
		self.boutons: list[dict] = []
		self.proposition: dict | None = None


def _arguments(brut) -> dict:
	try:
		valeurs = json.loads(brut) if isinstance(brut, str) else (brut or {})
	except (TypeError, ValueError):
		return {}
	if not isinstance(valeurs, dict):
		return {}
	return {k: (v.strip()[:200] if isinstance(v, str) else v) for k, v in valeurs.items()
	        if isinstance(v, (str, int, float, bool)) or v is None}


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
			return L.chercher_articles(a.get("recherche") or "")
		if nom == "voir_article":
			return L.voir_article(a.get("article") or "")
		if nom == "consulter_liste":
			return L.consulter(a.get("liste") or "", a.get("recherche"))
		if nom == "couts_ia":
			from aquaworld_ia.assistant import limites

			return L.couts_ia(limites.FONCTIONNALITES)
		if nom == "lister_dossiers":
			return L.lister_dossiers(a.get("recherche"))
		if nom == "voir_dossier":
			return L.voir_dossier(a.get("dossier") or "")
		if nom == "voir_version":
			return L.voir_version(a.get("document") or "")
		if nom == "lister_designs":
			return L.lister_designs(a.get("recherche"))
		if nom == "voir_design":
			return L.voir_design(a.get("design") or "")
		if nom == "voir_mise_en_page":
			return L.voir_mise_en_page(a.get("design") or "", a.get("face"))
		if nom == "proposer_bouton":
			b = bouton(espace, a.get("cible") or "", a.get("nom"), a.get("etape"), _existe)
			if b not in session.boutons and len(session.boutons) < 3:
				session.boutons.append(b)
			return {"ok": True, "bouton_affiche": b["libelle"]}
		if nom == "preparer_action":
			if session.proposition:
				return {"erreur": "Une action est déjà préparée dans cette réponse : une seule à la fois."}
			session.proposition = A.preparer(espace, a.get("action") or "", nom=a.get("nom"), article=a.get("article"),
			                                 document=a.get("document"), langue=a.get("langue"))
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
