"""Ce que l'assistant couvre de chaque écran — le registre qui l'oblige à suivre les évolutions.

Chaque fonction que l'écran peut appeler sur le serveur est classée ici. Ajouter une fonction à l'écran sans la
classer fait échouer `tests/test_assistant_notices.py` : c'est le rappel de mettre à jour la notice de l'assistant
(`assistant/notices/<espace>.md`) et, si la nouveauté s'y prête, de lui donner un outil de lecture ou une action.

Niveaux :
- action    : l'assistant peut la préparer (assistant/actions.py), l'employé confirme ;
- lue       : l'assistant lit les mêmes données (assistant/lecture.py) ;
- expliquee : l'employé la fait lui-même à l'écran ; la notice ou le mode d'emploi (README) dit comment ;
- interne   : aperçu, état ou liste technique de l'écran : rien à en dire à l'employé.
"""

#: La version de l'app (public/version.txt) pour laquelle les notices ont été relues. À chaque changement de version :
#: relire les notices, les corriger si un écran a changé, puis reporter la nouvelle version ici.
NOTICES_RELUES_POUR = "0.66.0"

NIVEAUX = ("action", "lue", "expliquee", "interne")

MODULES = {
	"documents_produit": (
		"aquaworld_ia.documents_produit.service",
	),
	"studio_emballage": (
		"aquaworld_ia.emballage.studio",
		"aquaworld_ia.emballage.job",
		"aquaworld_ia.emballage.textes",
		"aquaworld_ia.emballage.atelier_images",
		"aquaworld_ia.emballage.aplats",
		"aquaworld_ia.emballage.resolution",
		"aquaworld_ia.emballage.composition",
		"aquaworld_ia.emballage.mockup",
		"aquaworld_ia.emballage.centrage",
		"aquaworld_ia.emballage.pictos_images",
	),
}

FONCTIONS = {
	"documents_produit": {
		"service.lister": "lue",
		"service.creer": "action",
		"service.charger": "lue",  # diagnostic par domaine, sans écriture
		"service.photos_disponibles": "interne",
		"service.info_marque": "interne",
		"service.creer_marque": "expliquee",
		"service.enregistrer_logo_marque": "expliquee",
		"service.apercu_qr": "interne",
		"service.apercu_entete": "interne",
		"service.charger_editeur_entete": "interne",
		"service.apercu_editeur_entete": "interne",
		"service.enregistrer_editeur_entete": "expliquee",
		"service.detail_cout": "lue",
		"service.enregistrer": "expliquee",  # Présenter, dont la galerie et les réglages distincts de variantes
		"service.appliquer_format": "action",  # comparaison de la mère et des variantes avant confirmation
		"service.copier_presentation": "expliquee",
		"service.definir_presentation_base": "expliquee",
		"service.plan_depuis_version": "interne",
		"service.lire_document": "lue",
		"service.confirmations_dossier": "expliquee",  # journal nominatif réservé à l’écran
		"service.confirmer_ligne": "expliquee",
		"service.corriger": "expliquee",
		"service.reecrire_partie": "action",
		"service.traiter_point": "action",
		"service.completer_caracteristiques": "expliquee",
		"service.organiser_caracteristiques": "expliquee",
		"service.illustrer_rubrique": "expliquee",
		"service.apercu_document": "interne",
		"service.apercu_placement_logo": "interne",
		"service.illustrer_page": "expliquee",
		"service.lancer": "action",
		"service.fiches_variantes": "lue",  # rattachement, présentation et reprise des lignes communes
		"service.observations_photos": "interne",
		"service.enregistrer_observation": "expliquee",
		"service.telecharger_fiches_variantes": "interne",
		"service.etat": "lue",
	},
	"studio_emballage": {
		"studio.charger": "lue",
		"studio.utiliser_lignes_brutes": "expliquee",
		"studio.ajouter_police": "expliquee",
		"studio.ajouter_pictogramme": "expliquee",
		"studio.enregistrer": "expliquee",
		"studio.nouveau": "action",
		"studio.dupliquer": "action",
		"studio.zones_ajoutables": "interne",
		"studio.bibliotheque_enregistrer": "expliquee",
		"studio.bibliotheque_liste": "interne",
		"studio.bibliotheque_choisir": "expliquee",
		"studio.liste": "lue",
		"job.types_emballage": "interne",
		"job.apercu": "interne",
		"job.estimation_variantes": "interne",
		"job.lancer_variantes": "expliquee",
		"job.regenerer_variante": "expliquee",
		"job.choisir_variante": "expliquee",
		"job.lancer_faces": "expliquee",
		"job.apercu_prompt_fond": "interne",
		"job.lancer_fond": "expliquee",
		"job.lancer_mockup": "expliquee",
		"job.etat_design": "lue",
		"textes.preparer": "action",
		"textes.enregistrer_textes": "expliquee",
		"textes.rendu_textes": "interne",
		"atelier_images.retoucher_logo": "expliquee",
		"atelier_images.retoucher_image": "expliquee",
		"atelier_images.adopter_image": "expliquee",
		"atelier_images.vectoriser_image": "expliquee",
		"atelier_images.palette_logo": "interne",
		"atelier_images.logo_couleur": "expliquee",
		"atelier_images.proposer_fonds": "expliquee",
		"atelier_images.composer_face_ia": "expliquee",
		"atelier_images.adopter_face_ia": "expliquee",
		"atelier_images.blanchir": "expliquee",
		"atelier_images.adopter_fond": "expliquee",
		"atelier_images.creer_tampons": "expliquee",
		"atelier_images.adopter_tampon": "expliquee",
		"atelier_images.adopter_logo": "expliquee",
		"atelier_images.mosaique_apercu": "expliquee",
		"atelier_images.mosaique_creer": "expliquee",
		"atelier_images.photos_autres_articles": "interne",
		"atelier_images.orienter_variante": "expliquee",
		"atelier_images.corriger_orientation": "expliquee",
		"aplats.vectoriser_face": "expliquee",
		"aplats.redessiner_face": "expliquee",
		"aplats.controler": "expliquee",
		"aplats.aligner_couleurs": "expliquee",
		"resolution.ameliorer_image": "expliquee",
		"resolution.adopter_image": "expliquee",
		"resolution.lancer_pdf": "action",
		"composition.composer_et_attacher": "expliquee",
		"mockup.apercu_interactif": "interne",
		"centrage.analyser_logo": "expliquee",
		"pictos_images.preparer": "expliquee",
	},
}
