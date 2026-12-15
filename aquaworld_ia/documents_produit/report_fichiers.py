"""Paquet privé du report manuel. Un seul exemplaire de chaque suite d’octets, même pour plusieurs File."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import frappe
from frappe.core.doctype.file.utils import get_content_hash

from aquaworld_ia.documents_produit.contexte import DOSSIER, DOCUMENT

PIECES = ("pdf", "source_latex", "archive_latex")
_URL = re.compile(r"""(?<![\w/])/(?:private/)?files/[^"'<>\r\n\\]+""")
_LOCAL = re.compile(r"/(private/)?files/([^/\\\x00-\x1f]+)")
_CHAMPS = ["file_url", "file_name", "is_private", "attached_to_name", "attached_to_doctype", "attached_to_field"]


def _chemin(url):
	m = _LOCAL.fullmatch(url)
	if not m or m[2] in (".", "..") or unquote(url) != url or "?" in url or "#" in url:
		raise ValueError("Adresse de fichier local invalide.")
	p = Path(frappe.get_site_path("private" if m[1] else "public", "files", m[2]))
	if p.is_symlink() or p.parent.is_symlink():
		raise ValueError("Lien symbolique interdit pour un fichier du report.")
	return p


def urls(obj):
	"""Les instantanés, les plans et les mises en page sont déjà décodés."""
	if isinstance(obj, dict):
		return set().union(*(urls(v) for v in obj.values()))
	if isinstance(obj, list):
		return set().union(*(urls(v) for v in obj))
	if isinstance(obj, str):
		if obj.startswith(("/files/", "/private/files/")):
			return {obj}
		return set(_URL.findall(obj))
	return set()


def remplacer(obj, liens):
	"""Une seule passe, même si une adresse de destination est elle-même une adresse source."""
	if isinstance(obj, dict):
		return {k: remplacer(v, liens) for k, v in obj.items()}
	if isinstance(obj, list):
		return [remplacer(v, liens) for v in obj]
	if isinstance(obj, str):
		if obj in liens:
			return liens[obj]
		if "/files/" in obj:
			return _URL.sub(lambda m: liens[m[0]], obj)
	return obj


def _sha(p):
	with p.open("rb") as f:
		return hashlib.file_digest(f, "sha256").hexdigest()


def _inventaire(dossiers):
	"""Tous les rattachements propres, même les anciennes pièces. Les ressources partagées sont lues seules."""
	fichiers = {}
	for d in dossiers:
		noms = [v["name"] for v in d["versions"]]
		for dt, cibles in ((DOSSIER, [d["name"]]), (DOCUMENT, noms)):
			if not cibles:
				continue
			for r in frappe.get_all("File", filters={"attached_to_doctype": dt, "attached_to_name": ["in", cibles],
					"is_folder": 0}, fields=_CHAMPS, order_by="name"):
				url = r.file_url
				if bool(r.is_private) != url.startswith("/private/"):
					raise ValueError("Confidentialité incohérente sur un fichier source.")
				f = fichiers.setdefault(url, {"liens": [], "dossier": d["name"], "nom": r.file_name})
				f["liens"].append([dt, r.attached_to_name, r.attached_to_field or "", r.file_name])
		for url in sorted(urls(d)):
			if url not in fichiers:
				pieces = frappe.get_all("File", filters={"file_url": url}, fields=["file_name", "is_private"])
				if any(bool(r.is_private) != url.startswith("/private/") for r in pieces):
					raise ValueError("Confidentialité incohérente sur une ressource partagée.")
				nom = pieces[0].file_name if pieces else Path(url).name
				fichiers[url] = {"liens": [], "dossier": d["name"], "nom": nom}
	return fichiers


def ecrire(chemin, paquet):
	"""Publier le manifeste seulement après la copie des fichiers dans un répertoire neuf et privé."""
	cible = Path(chemin).resolve()
	if cible.exists() or "public" in cible.parts:
		raise ValueError("Indiquez un nouveau répertoire privé hors du web.")
	fichiers = paquet["fichiers"] = _inventaire(paquet["dossiers"])
	with tempfile.TemporaryDirectory(dir=cible.parent) as tmp:
		racine = Path(tmp)
		for url, f in fichiers.items():
			source = _chemin(url)
			f.update(sha256=_sha(source), prive=int(url.startswith("/private/")))
			p = racine / f["sha256"]
			if not p.exists():
				p.write_bytes(source.read_bytes())
				if _sha(p) != f["sha256"]:
					raise ValueError("Une pièce source a changé pendant la copie.")
		(racine / "report.json").write_text(json.dumps(paquet, ensure_ascii=False, sort_keys=True), encoding="utf-8")
		racine.rename(cible)


def _verifier(p, sha):
	if p.is_symlink() or not p.is_file() or _sha(p) != sha:
		raise ValueError("Pièce absente ou empreinte SHA-256 incorrecte.")


def lire(chemin):
	racine = Path(chemin)
	manifeste = racine / "report.json"
	if manifeste.is_symlink() or not manifeste.is_file():
		raise ValueError("Manifeste absent.")
	paquet = json.loads(manifeste.read_text(encoding="utf-8"))
	if paquet.get("format") != 1 or not paquet.get("dossiers") or not paquet.get("origine"):
		raise ValueError("Format du paquet inconnu ou vide.")
	fichiers = paquet["fichiers"]
	if urls(paquet["dossiers"]) - fichiers.keys():
		raise ValueError("Une adresse du dossier manque au manifeste.")
	for url, f in fichiers.items():
		_chemin(url)
		if f["prive"] != int(url.startswith("/private/")) or not re.fullmatch("[0-9a-f]{64}", f["sha256"]):
			raise ValueError("Confidentialité ou empreinte invalide.")
		_verifier(racine / f["sha256"], f["sha256"])
	return paquet


def _contenu_compatible(url, sha, md5, *, accepter_libre):
	"""Une retouche en place peut laisser d’anciens MD5 sur les fiches File d’une même photo."""
	p = _chemin(url)
	lignes = frappe.get_all("File", filters={"file_url": url}, fields=["file_url", "content_hash", "is_private"])
	if any(r.file_url != url or bool(r.is_private) != url.startswith("/private/") for r in lignes):
		return False
	if p.exists():
		return p.is_file() and _sha(p) == sha
	# Une copie de base peut contenir les fiches sans le fichier correspondant.
	return (accepter_libre and not lignes) or any(r.content_hash == md5 for r in lignes)


def _disponible(url, sha, md5, reserves):
	return url not in reserves and _contenu_compatible(url, sha, md5, accepter_libre=True)


def logo_identique(chemin, sha, url):
	"""Une adresse libre ne prouve pas l’identité du logo déjà renseigné sur la marque."""
	md5 = get_content_hash((Path(chemin) / sha).read_bytes())
	try:
		return _contenu_compatible(url, sha, md5, accepter_libre=False)
	except (OSError, ValueError):
		return False


def adresses(chemin, fichiers, noms, logos_conserves=None):
	"""Conserver le chemin si possible. En cas de collision, suffixer sans changer l’espace privé ou public."""
	resultat = {}
	for url, f in fichiers.items():
		sha = f["sha256"]
		md5 = get_content_hash((Path(chemin) / sha).read_bytes())
		prefixe, nom = url.rsplit("/", 1)
		nom = re.sub(r"^(?:DOC-P|DPR)-\d{4}-\d+(?=-)", lambda m: noms.get(m[0], m[0]), nom)
		cible = prefixe + "/" + nom
		# Le studio compare aussi l’URL du logo dans les versions. Garder celle de la marque si elle est
		# dans le même espace et ne prend pas l’adresse d’une autre pièce du paquet.
		logo = (logos_conserves or {}).get(url)
		if (logo and logo.startswith(prefixe + "/") and (logo == url or logo not in fichiers)
				and logo not in resultat.values()):
			cible = logo
		if not _disponible(cible, sha, md5, resultat.values()):
			cible = f"{prefixe}/report-{sha[:24]}-{hashlib.sha256(url.encode()).hexdigest()[:12]}{Path(nom).suffix}"
			if not _disponible(cible, sha, md5, resultat.values()):
				raise ValueError("Collision sur le fichier de remplacement.")
		resultat[url] = cible
	return resultat


def _poser(source, cible, sha):
	if not cible.exists():
		# L'ouverture exclusive ne remplace jamais un fichier apparu après l'aperçu.
		with cible.open("xb") as sortie:
			inode = cible.stat().st_ino

			def retirer():
				if cible.exists() and cible.stat().st_ino == inode:
					cible.unlink()

			frappe.db.after_rollback.add(retirer)
			sortie.write(source.read_bytes())
	_verifier(cible, sha)


def rattachements(dossiers, fichiers, noms):
	"""Compléter les champs Attach avant de les enregistrer pour éviter une recopie automatique de Frappe."""
	cibles = {DOSSIER: {d["name"] for d in dossiers}, DOCUMENT: {v["name"] for d in dossiers for v in d["versions"]}}
	liens = {}
	for url, f in fichiers.items():
		if f["dossier"] not in cibles[DOSSIER]:
			raise ValueError("Dossier de la pièce hors du lot.")
		liens[url] = []
		for dt, cible, champ, nom in f["liens"]:
			if dt not in cibles or cible not in cibles[dt]:
				raise ValueError("Rattachement hors du lot.")
			liens[url].append((dt, noms[cible], champ, nom))
	for d in dossiers:
		for v in d["versions"]:
			for cle in PIECES:
				url = v.get(cle)
				if url:
					if not fichiers[url]["prive"]:
						raise ValueError("Le PDF et ses sources doivent rester privés.")
					parent = noms[v["name"]]
					if not any(dt == DOCUMENT and n == parent for dt, n, _, _ in liens[url]):
						liens[url].append((DOCUMENT, parent, cle, fichiers[url]["nom"]))
	return liens


def installer(chemin, fichiers, noms, destinations, liens, appliquer):
	bilan = {"copies": 0, "rattachements": 0, "adresses_modifiees": 0}
	for url, f in fichiers.items():
		cible = destinations[url]
		p = _chemin(cible)
		bilan["adresses_modifiees"] += cible != url
		bilan["copies"] += not p.exists()
		if appliquer:
			_poser(Path(chemin) / f["sha256"], p, f["sha256"])
		existants = Counter((r.attached_to_doctype, r.attached_to_name, r.attached_to_field or "", r.file_name)
			for r in frappe.get_all("File", filters={"file_url": cible}, fields=_CHAMPS))
		attendus = liens[url]
		if not attendus and not existants:
			attendus = [(DOSSIER, noms[f["dossier"]], "", f["nom"])]
		for dt, parent, champ, nom in (Counter(attendus) - existants).elements():
			# Comme le hook Attach Image, reconnaître le lien de la marque même si son libellé a changé.
			if dt == "Brand" and any(lien[:3] == (dt, parent, champ) for lien in existants):
				continue
			bilan["rattachements"] += 1
			if appliquer:
				piece = frappe.get_doc({"doctype": "File", "file_name": nom, "file_url": cible,
					"is_private": f["prive"], "attached_to_doctype": dt, "attached_to_name": parent,
					"attached_to_field": champ or None, "file_size": p.stat().st_size,
					"content_hash": get_content_hash(p.read_bytes())})
				piece.flags.copy_from_existing_file = True
				piece.insert()
				if piece.file_url != cible or piece.is_private != f["prive"] or piece.file_name != nom:
					raise ValueError("Frappe a modifié le nom, l’adresse ou la confidentialité d’une pièce.")
	return bilan
