app_name = "aquaworld_ia"
app_title = "Aquaworld IA"
app_publisher = "Wassim Koubaa"
app_description = "Manuels multilingues et design d'emballage par IA (OpenAI)"
app_email = "koubaawassim@gmail.com"
app_license = "mit"

# L'app ne dépend d'aucune autre app custom : elle relit elle-même la clé OpenAI
# (Aquaworld IA Reglages → AI Settings → site_config). Voir aquaworld_ia/ia/client.py.
required_apps = ["erpnext"]

# Langues prédéfinies et pictogrammes sont SEMÉS (jamais des fixtures : un fixture de DocType
# fait delete+insert et exige developer_mode en prod). Idempotent : ajoute ce qui manque,
# n'écrase rien que l'utilisateur aurait modifié.
after_install = "aquaworld_ia.install.after_migrate"
after_migrate = "aquaworld_ia.install.after_migrate"

# Boutons « Manuel multilingue » / « Design d'emballage » sur la fiche Article. Deux autres
# apps posent déjà un doctype_js sur Item (customization_app, woocommerce_fusion) : Frappe
# concatène, ça ne gêne pas.
doctype_js = {"Item": "public/js/item.js"}

app_include_css = "/assets/aquaworld_ia/css/aquaworld_ia.css"

# Le « contenu de référence » de l'app voyage avec le code (demande utilisateur 25/09/2026 : la base
# de dev arrive en prod au déploiement) : rôle, langues, pictogrammes, polices, bibliothèque
# d'emballage. Les fichiers qu'ils référencent sont emballés dans contenu/fichiers/ (transfert.py)
# et restaurés après migration ; les Réglages (sans secret) dans contenu/reglages.json (jamais dans
# fixtures/ : Frappe y importe chaque .json comme un document).
# ⚠️ Le dev est la source : `bench export-fixtures` avant de pousser, sinon migrate ramène l'ancien état.
fixtures = [
	{"dt": "Role", "filters": [["name", "in", ["Aquaworld IA"]]]},
	{"dt": "Aquaworld IA Langue"},
	{"dt": "Aquaworld IA Pictogramme"},
	{"dt": "Police Emballage"},
	{"dt": "Ressource Emballage"},
]

# Documents produit : droits de l'article appliqués aussi aux liens directs et fichiers privés.
has_permission = {
    "Dossier Produit": "aquaworld_ia.documents_produit.permissions.dossier_permission",
    "Document Produit": "aquaworld_ia.documents_produit.permissions.document_permission",
    "File": "aquaworld_ia.documents_produit.permissions.fichier_permission",
}
permission_query_conditions = {
    "Dossier Produit": "aquaworld_ia.documents_produit.permissions.dossier_query",
    "Document Produit": "aquaworld_ia.documents_produit.permissions.document_query",
}

# Journal dépendant du dossier, supprimé par DossierProduit.after_delete une fois les autres liens vérifiés.
ignore_links_on_delete = ["Confirmation Fiche Produit"]
