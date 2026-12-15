"""Recette des reports n° 66 à 68 sur le DEV et une copie de travail isolée, sans commit ni service externe.

Depuis frappe-bench/sites, sans -O, avec la copie migrée et sans utilisateur ni tâche de fond sur la copie
../env/bin/python ../apps/aquaworld_ia/aquaworld_ia/tests/check_report_documents_produit.py
"""

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import frappe

from aquaworld_ia.documents_produit import report as R
from aquaworld_ia.documents_produit import service
from aquaworld_ia.documents_produit.contexte import DOSSIER, DOCUMENT

SITES = Path("/workspace/development/frappe-bench/sites")
DEV, COPIE = "mysite.localhost", "prodcopie.localhost"
COMMUN, COLLISION = "DPR-2026-00002", "DPR-2026-00007"
ARTICLES = ["AP-M", "AP-P"]


@contextmanager
def _site(site):
	if site not in (DEV, COPIE) or (SITES / site).resolve() != SITES / site:
		raise RuntimeError("Réservé aux deux sites locaux de recette.")
	frappe.init(site=site, sites_path=str(SITES))
	try:
		if frappe.local.site != site or frappe.conf.get("articles_session_id"):
			raise RuntimeError("Site local inattendu.")
		frappe.connect()
		interdit = AssertionError("Appel externe interdit.")
		with (
			patch.object(frappe.local.db, "commit", side_effect=AssertionError("Commit interdit.")),
			patch.dict(frappe.local.flags, in_test=True, mute_emails=True),
			patch.object(frappe, "enqueue"), patch.object(frappe, "sendmail"), patch.object(frappe, "publish_realtime"),
			patch.object(frappe, "log_error") as erreurs,
			patch("frappe.model.document.Document.run_notifications"),
			patch("frappe.model.document.run_webhooks"),
			patch("frappe.utils.sentry.capture_exception"),
			patch("requests.sessions.Session.send", side_effect=interdit) as requetes,
			patch("httpx.Client.send", side_effect=interdit) as http,
			patch("httpx.AsyncClient.send", side_effect=interdit) as asynchrone,
		):
			try:
				yield
				assert not any(m.called for m in (requetes, http, asynchrone, erreurs)), "Appel externe ou Error Log."
			finally:
				if frappe.db._conn:
					frappe.db.rollback()
	finally:
		frappe.destroy()


def _diagnostics(nom):
	return {v.name: (v.statut, v.a_actualiser, v.get("raison_actualisation")) for v in service.charger(nom)["documents"]}


def _instantane():
	tables = (DOSSIER, DOCUMENT, "Dossier Produit Variante", "Dossier Produit Image", "Dossier Produit Source")
	return {
		"produit": {dt: frappe.db.sql(f"select * from `tab{dt}` order by name") for dt in tables},
		"series": frappe.db.sql("select name, `current` from `tabSeries` order by name"),
		"fichiers": frappe.db.sql("select name, modified, file_url, attached_to_name, is_private from `tabFile` order by name"),
		"articles": frappe.db.sql("select name, modified from `tabItem` order by name"),
		"marques": frappe.db.sql("select name, modified, image from `tabBrand` order by name"),
		"comptes": [frappe.db.count(dt) for dt in ("Comment", "Version", "Error Log")],
		"disque": {p: (p.stat().st_size, p.stat().st_mtime_ns) for sous in ("private", "public")
			for p in (SITES / COPIE / sous / "files").iterdir()},
	}


def _verifier_pieces(chemin, noms):
	paquet = json.loads((chemin / "report.json").read_text(encoding="utf-8"))
	adresses = R.F.adresses(chemin, paquet["fichiers"], noms)
	for url, f in paquet["fichiers"].items():
		cible = adresses[url]
		assert cible.startswith("/private/files/") == bool(f["prive"])
		p = SITES / COPIE / ("private" if f["prive"] else "public") / "files" / Path(cible).name
		with p.open("rb") as entree:
			assert hashlib.file_digest(entree, "sha256").hexdigest() == f["sha256"]
		liens = frappe.get_all("File", filters={"file_url": cible},
			fields=["attached_to_doctype", "attached_to_name", "attached_to_field", "is_private"])
		assert liens and all(r.is_private == f["prive"] for r in liens)
		trouves = {(r.attached_to_doctype, r.attached_to_name, r.attached_to_field or "") for r in liens}
		for dt, origine, champ, _ in f["liens"]:
			assert (dt, noms[origine], champ) in trouves, (dt, origine, champ)
	for d in paquet["dossiers"]:
		parent = frappe.get_doc(DOSSIER, noms[d["name"]])
		assert parent.article == d["champs"]["article"]
		assert (parent.variante_modele or None) == noms.get(d["champs"]["variante_modele"])
		assert [r.image for r in parent.images] == [adresses[r["image"]] for r in d["champs"]["images"]]
		if parent.article == "AP-P":
			assert d["marque_effective"] == "ecoPurium"
			logo = adresses[d["logo_marque"]]
			assert frappe.db.get_value("Brand", "ecoPurium", "image") == logo
			assert logo in [r.image for r in parent.images]
			assert frappe.db.count("File", {"file_url": logo, "attached_to_doctype": "Brand",
				"attached_to_name": "ecoPurium", "attached_to_field": "image"}) == 1
		for v in d["versions"]:
			doc = frappe.get_doc(DOCUMENT, noms[v["name"]])
			assert doc.dossier == parent.name and doc.numero == v["numero"] and doc.statut == v["statut"]
			for k in ("version_mere", "source_fr"):
				assert (doc.get(k) or None) == noms.get(v[k])
			for k in ("pdf", "archive_latex", "source_latex"):
				assert (doc.get(k) or None) == adresses.get(v[k])
			ctx = json.loads(doc.contexte_json)
			for k in ("mere", "variante_modele"):
				origine = v["contexte_json"].get("fiche_variante", {}).get(k)
				if origine:
					assert ctx["fiche_variante"][k] == noms[origine]
			for k in ("contexte_json", "contenu_json"):
				assert R.F.urls(json.loads(doc.get(k))) == {adresses[u] for u in R.F.urls(v[k])}


def _recette(chemin, attendus):
	assert frappe.local.site == COPIE
	assert frappe.db.get_value(DOSSIER, COMMUN, "article") == "AP-M"
	assert frappe.db.get_value(DOSSIER, COLLISION, "article") == "S-S25"
	assert not frappe.db.exists(DOSSIER, {"article": "AP-P"})
	assert not frappe.get_doc("Brand", "ecoPurium").image
	avant = _instantane()
	try:
		ecritures = frappe.db.transaction_writes
		apercu = R.importer(chemin)
		assert not apercu["applique"] and not apercu["deja_applique"]
		assert apercu["logos"] == {"AquaJad": "logo identique", "ecoPurium": "logo à poser"}
		assert frappe.db.transaction_writes == ecritures and avant == _instantane(), "L’aperçu a écrit."
		noms = apercu["correspondance"]
		assert noms[COMMUN] == COMMUN and noms[COLLISION] != COLLISION
		assert noms["DOC-P-2026-00001"] == "DOC-P-2026-00001"
		assert len(apercu["versions_a_creer"]) == sum(map(len, attendus.values())) - 1
		bilan = R.importer(chemin, appliquer=1)
		assert bilan == dict(apercu, applique=True)
		for parent, attendu in attendus.items():
			obtenu = _diagnostics(noms[parent])
			assert {noms[n]: info for n, info in attendu.items()} == obtenu, parent
			print(parent, "→", noms[parent], len(obtenu), "versions dont",
				sum(bool(info[1]) for info in obtenu.values()), "à actualiser, diagnostics identiques.")
		_verifier_pieces(chemin, noms)
		apres = _instantane()
		assert avant["articles"] == apres["articles"]
		assert set(avant["produit"][DOCUMENT]) <= set(apres["produit"][DOCUMENT])
		assert frappe.db.sql("select * from `tabDossier Produit` where name=%s", COLLISION)[0] in avant["produit"][DOSSIER]
		ecritures = frappe.db.transaction_writes
		relance = R.importer(chemin, appliquer=1)
		assert relance["deja_applique"] and not relance["applique"] and relance["correspondance"] == noms
		assert relance["logos"] == dict.fromkeys(apercu["logos"], "logo identique")
		assert frappe.db.transaction_writes == ecritures and apres == _instantane(), "Écriture à la relance."
		print(bilan["copies"], "fichiers copiés,", bilan["rattachements"], "File ajoutés. Relance sans écriture.")
	finally:
		frappe.db.rollback()
		assert not frappe.get_doc("Brand", "ecoPurium").image, "Logo ecoPurium encore présent après annulation."
		assert avant == _instantane(), "État initial non retrouvé après annulation."


def main():
	if not __debug__ or Path.cwd().resolve() != SITES:
		raise RuntimeError("Lancer sans -O depuis frappe-bench/sites.")
	with TemporaryDirectory() as temporaire:
		chemin = Path(temporaire) / "paquet"
		with _site(DEV):
			base_dev = frappe.conf.db_name
			ecritures = frappe.db.transaction_writes
			attendus = {n: _diagnostics(n) for n in (COMMUN, COLLISION)}
			print("Export DEV", R.exporter(chemin, ARTICLES), flush=True)
			assert frappe.db.transaction_writes == ecritures, "Écriture pendant l’export."
		with _site(COPIE):
			if not base_dev or not frappe.conf.db_name or base_dev == frappe.conf.db_name:
				raise RuntimeError("Il faut deux bases distinctes.")
			_recette(chemin, attendus)
	print("OK · versions, diagnostics, pièces, logos, collision et relance. Annulation vérifiée, paquet supprimé.")


if __name__ == "__main__":
	main()
