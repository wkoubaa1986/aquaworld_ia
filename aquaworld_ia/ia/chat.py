"""L'unique point d'appel des complétions texte (JSON) — journalisé."""

from __future__ import annotations

import json
import time

import frappe
from frappe import _

from aquaworld_ia.ia import journal
from aquaworld_ia.ia.client import client_et_modele


def _completer(client, modele: str, temperature, messages: list):
	"""L'appel brut, avec le repli sans température des modèles raisonneurs."""
	params = {"model": modele, "messages": messages, "response_format": {"type": "json_object"}}
	# GPT-6 et GPT-5.6 raisonnent par défaut et refusent temperature dans ce mode.
	# On conserve leur effort par défaut et le contrat JSON existant.
	# https://developers.openai.com/api/docs/guides/latest-model (05/11/2026)
	if not modele.startswith(("gpt-6-", "gpt-6.1-", "gpt-5.6-")):
		params["temperature"] = temperature
	try:
		return client.chat.completions.create(**params)
	except Exception as e:
		if "temperature" in params and "temperature" in str(e):
			params.pop("temperature")
			return client.chat.completions.create(**params)
		raise


def chat_json_differe(contexte: tuple, system: str, user: str) -> dict:
	"""Un appel chat SANS toucher à Frappe (utilisable dans un thread) : `contexte` =
	(client, modèle, température) préparé par `client_et_modele` dans le thread principal.
	-> {"sortie": dict|None, "journal": {...}} ; le journal est à écrire ensuite par
	`journal.enregistrer(**journal)` depuis le thread principal (la connexion Frappe n'est pas
	partageable entre threads — parallélisation des lots de traduction, 25/09/2026)."""
	client, modele, temperature = contexte
	debut = time.monotonic()
	try:
		reponse = _completer(client, modele, temperature, [{"role": "system", "content": system}, {"role": "user", "content": user}])
	except Exception as e:
		return {"sortie": None, "journal": {"appel": "chat", "modele": modele, "duree_ms": (time.monotonic() - debut) * 1000, "erreur": str(e)}}
	entree = {"appel": "chat", "modele": modele, "usage": getattr(reponse, "usage", None), "duree_ms": (time.monotonic() - debut) * 1000}
	try:
		return {"sortie": json.loads(reponse.choices[0].message.content), "journal": entree}
	except Exception:
		return {"sortie": None, "journal": dict(entree, erreur="réponse illisible")}


def chat_json_image_differe(contexte: tuple, system: str, user: str, image_png: bytes, detail: str = "high") -> dict:
	"""Comme `chat_json_differe`, avec UNE image jointe (lecture des photos des variantes par paquets, 12/11/2026 :
	une photo après l'autre, douze photos prenaient 90 s). Même contrat : rien de Frappe ici, le journal est écrit
	ensuite par le thread principal."""
	import base64

	client, modele, temperature = contexte
	contenu = [
		{"type": "text", "text": user},
		{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(image_png).decode(), "detail": detail}},
	]
	debut = time.monotonic()
	try:
		reponse = _completer(client, modele, temperature, [{"role": "system", "content": system}, {"role": "user", "content": contenu}])
	except Exception as e:
		return {"sortie": None, "journal": {"appel": "chat", "modele": modele, "duree_ms": (time.monotonic() - debut) * 1000, "erreur": str(e)}}
	entree = {"appel": "chat", "modele": modele, "usage": getattr(reponse, "usage", None), "duree_ms": (time.monotonic() - debut) * 1000}
	try:
		return {"sortie": json.loads(reponse.choices[0].message.content), "journal": entree}
	except Exception:
		return {"sortie": None, "journal": dict(entree, erreur="réponse illisible")}


def chat_json(system: str, user: str, *, fonctionnalite: str, doc=None, modele: str | None = None) -> dict:
	"""Un appel chat.completions en mode JSON -> dict. Lève une erreur claire si la réponse
	n'est pas du JSON. Les modèles « raisonneurs » refusent une température : on la retire et
	on réessaie (même repli que liste_commande_import._chat_json)."""
	client, modele_defaut, temperature = client_et_modele("texte", fonctionnalite=fonctionnalite)
	modele = modele or modele_defaut
	debut = time.monotonic()
	try:
		reponse = _completer(client, modele, temperature, [
			{"role": "system", "content": system}, {"role": "user", "content": user},
		])
	except Exception as e:
		journal.enregistrer(fonctionnalite=fonctionnalite, appel="chat", modele=modele, doc=doc,
		                    duree_ms=(time.monotonic() - debut) * 1000, erreur=str(e))
		raise
	journal.enregistrer(fonctionnalite=fonctionnalite, appel="chat", modele=modele, doc=doc,
	                    usage=getattr(reponse, "usage", None), duree_ms=(time.monotonic() - debut) * 1000)
	contenu = reponse.choices[0].message.content
	try:
		return json.loads(contenu)
	except Exception:
		frappe.throw(_("Réponse IA illisible : {0}").format((contenu or "")[:300]))


def chat_json_image(system: str, user: str, image_png: bytes, *, fonctionnalite: str, doc=None,
                    modele: str | None = None, detail: str = "high") -> dict:
	"""Comme `chat_json`, avec UNE image jointe au message utilisateur (lecture d'une page de
	manuel par le modèle « vision »). Même modèle texte, même journal (appel « chat » : le Select du
	Journal IA ne connaît que chat / responses / images.* — « chat+image » y était refusé et les
	lectures vision n'étaient pas comptées, vu le 25/09/2026)."""
	import base64

	client, modele_defaut, temperature = client_et_modele("texte", fonctionnalite=fonctionnalite)
	modele = modele or modele_defaut
	contenu = [
		{"type": "text", "text": user},
		{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(image_png).decode(), "detail": detail}},
	]
	debut = time.monotonic()
	try:
		reponse = _completer(client, modele, temperature, [
			{"role": "system", "content": system}, {"role": "user", "content": contenu},
		])
	except Exception as e:
		journal.enregistrer(fonctionnalite=fonctionnalite, appel="chat", modele=modele, doc=doc,
		                    duree_ms=(time.monotonic() - debut) * 1000, erreur=str(e))
		raise
	journal.enregistrer(fonctionnalite=fonctionnalite, appel="chat", modele=modele, doc=doc,
	                    usage=getattr(reponse, "usage", None), duree_ms=(time.monotonic() - debut) * 1000)
	texte = reponse.choices[0].message.content
	try:
		return json.loads(texte)
	except Exception:
		frappe.throw(_("Réponse IA illisible : {0}").format((texte or "")[:300]))


#: Modèles qui raisonnent par défaut : l'assistant des écrans leur demande une réponse directe.
_PREFIXES_RAISONNEURS = ("gpt-6-", "gpt-6.1-", "gpt-5.6-")


def chat_outils(messages: list, *, fonctionnalite: str, modele: str, outils: list | None = None,
                choix: str = "auto", max_completion_tokens: int = 700, delai: float = 40.0, doc=None) -> dict:
	"""Un tour de conversation où le modèle peut demander des outils (assistant des écrans, 29/11/2026).

	-> {"content": texte ou None, "tool_calls": [{"id", "name", "arguments"}], "finish_reason"}.
	Le modèle est imposé par l'appelant (un modèle économique, jamais le modèle général de l'app), sans reprise
	automatique et avec une réponse bornée : le coût d'une question reste prévisible. Le journal ne garde que les
	compteurs et le type de l'erreur, jamais la question ni la réponse du fournisseur.
	`doc` : (type, nom) du document ouvert pendant la question — son coût s'ajoute à celui de ce document.
	"""
	client, _, _ = client_et_modele("texte", fonctionnalite=fonctionnalite)
	params = {"model": modele, "messages": messages, "store": False, "max_completion_tokens": max_completion_tokens}
	if outils:
		params.update(tools=outils, tool_choice=choix)
	if modele.startswith(_PREFIXES_RAISONNEURS):
		params["reasoning_effort"] = "none"
	debut = time.monotonic()
	reponse = None
	erreur = None
	try:
		reponse = client.with_options(timeout=delai, max_retries=0).chat.completions.create(**params)
		choisi = reponse.choices[0]
		return {
			"content": choisi.message.content,
			"finish_reason": choisi.finish_reason,
			"tool_calls": [{"id": a.id, "name": a.function.name, "arguments": a.function.arguments}
			               for a in (getattr(choisi.message, "tool_calls", None) or [])
			               if getattr(a, "function", None)],
		}
	except Exception as exc:
		erreur = type(exc).__name__
		raise
	finally:
		journal.enregistrer(fonctionnalite=fonctionnalite, appel="chat", modele=modele, doc=doc,
		                    usage=getattr(reponse, "usage", None),
		                    duree_ms=(time.monotonic() - debut) * 1000, erreur=erreur)
