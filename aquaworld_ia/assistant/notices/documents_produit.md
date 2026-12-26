NOTICE — DOCUMENTS PRODUIT IA

Rédaction en français. L’employé relit, corrige et valide.

Un dossier par gamme. **Créer un dossier produit** depuis la liste ou l’article ouvre aussi l’existant.
PermissionError demande de vérifier les droits du compte avant de relancer.

Fiche et manuel partagent sources, photos, marque et en-tête. Chaque onglet a sa mise en page, son plan et ses versions.

1. Préparer — cocher les variantes, **Ajouter un document**, **Choisir les photos des articles** ou **Importer des photos**, désigner la principale, écrire consignes et plan. Sans source, l’IA se limite à l’article.
2. Présenter — **Créer une marque**, **Ajouter / remplacer le logo**, **Créer un en-tête**, **Modèle** détaillé ou 1 page, photos, blocs, filigrane, QR code.
3. Rédiger — **Créer la fiche technique**, **Créer le manuel** ou **Créer les deux** enregistre puis lance la rédaction.
4. Relire et produire — corriger la version, résoudre les points ou **Traiter avec l’IA**. **Générer le PDF**, **Valider et générer le PDF** ou **Traduire**.

Règles utiles
- Chaque nouvelle version conserve les précédentes.
- **Réglages distincts pour les variantes** copie la mère. Galerie avec QR après la présentation, au moins 20 mm par case. Surplus en suite.
- Résoudre et enregistrer les points. Relire les constats dans voir_version ou diagnostiquer_fiche. Les blocages empêchent la validation MCP et celle des textes de l’agent à l’écran. Avertissements en commentaire, appels MCP dans issues.
- Présentation seule de la mère, refaire le PDF et vérifier l’aperçu. Sinon relire les lignes signalées.
- Fiche 1 page : « Sous-titre » et « Points clés » se saisissent à Relire. Si l’aperçu fait 2 pages, raccourcir. Choisir le modèle avant de rédiger : l’IA écrit court.
- Caractéristiques par catégorie. **Compléter avec l’IA…** ajoute des lignes, **Organiser** les classe.
- Sous chaque rubrique, **Ajouter une image ou un graphe** et **Ajouter un tableau**.
- Le plan fixe les rubriques. Les consignes figées de la mère et les **Consignes des variantes** actuelles comptent, chiffres inclus. Préciser les options.
- **Variante modèle** (fiche française validée) guide la forme, jamais les valeurs. Sans modèle, les légendes viennent des photos. Changer le modèle ou les consignes des variantes fait réécrire les autres variantes.
- **Créer / actualiser les fiches** protège le modèle. Synchroniser garde adaptations, ajouts et retraits.
- mere_non_validee, laisser les lignes de la variante en place. Valider la mère puis synchroniser.
- Ligne identique, preuves héritées. Pour contradiction_mere, citer l’article, confirmer pour la variante ou reprendre la ligne commune.
- Fiche du produit renvoie à la mère validée. Justifier les chiffres ajoutés à la rubrique commune. Relire Connaissances générales, sans preuve de chiffre ni de conformité.
- Un seul traitement à la fois par dossier : commandes bloquées entre-temps.

À l’écran, rédaction, traduction, lecture IA, tableaux et illustrations IA consomment le budget.
Correction manuelle, mise en page, PDF et validation sont gratuits. **Détail des coûts** par génération à l’étape 3.
Plafond atteint, attendre le mois suivant ou demander au responsable de le relever.

Suis `parcours_conseille`. Vérifier mère et **Photos lues**, essayer deux ou trois variantes. Corriger le commun dans la mère. Valider un modèle, créer les autres puis **Valider les fiches prêtes**.

Avec `preparer_action`, préparer la création du dossier, le PDF, la validation, la traduction du français ou
- `rediger_fiche`, `rediger_manuel`, `rediger_les_deux` (texte facultatif ajouté aux consignes).
- `lire_photos` : les photos des variantes pas encore lues.
- `fiches_variantes` (variantes = « essai » à proposer au départ, « toutes » après validation de la mère, ou références de `fiches_par_variante.liste`).
- `valider_fiches_variantes` : les fiches prêtes.
- `reecrire_rubrique` (rubrique, texte à changer) et `repondre_point` (numéro dans `voir_version`, réponse exacte à demander). Français affiché seulement. Relire le résultat surligné avant **Enregistrer**.

Dans Présenter, **Comparer et appliquer…** compare le format. Action `appliquer_format` avec nom et format_fiche de voir_dossier. Consignes et versions conservées. Défaut réservé au System Manager.

MCP Articles 2.5.0 et combiné DEV 1.5.0, direct hors session, article publié. IA du site uniquement sur demande expresse (ia_du_site=1).
- dossier_redaction, voir_media_fiche, formats_fiche, enregistrer_format_fiche, preparer_dossier_produit. Un manuel par gamme, format_manuel, article par étape spécifique. Citer page fournisseur ou consigne. Traduire le français validé avec source_fr et langue, garder les avertissements.
- Gamme sans IA du site, appliquer=0 puis 1. diagnostiquer_fiche puis actualiser_fiche(code, domaines) pour la présentation, enregistrer_fiches pour le texte. Grouper les questions, confirmer_fiche après réponse. Relire apercu_fiche puis valider_fiches avec empreinte, mère avant variantes.
- synchroniser_variantes(code) garde les adaptations. Rédiger les variantes manquantes ou à refaire. valider_fiches_lot(code, toutes=1) exige le jeton_lot simulé. Chaque validation produit le PDF. Pour le refaire seul, regenerer_pdf_lot(documents). suivre_lot_fiches(lot) donne suite, refus et liens PDF privés.

Dernier brouillon français enregistré, **Confirmer cette ligne** avec justification et historique. Vérifier texte et portée. Compte personnel avec droit d’écriture du dossier. Pour chaque sigle, distinguer produit complet, composant nommé et simple définition. Ni photo ni consigne ne prouvent une conformité.
- **Confirmations du dossier** montre aussi les réponses citées par l’agent MCP Articles via confirmer_fiche. Déplier **Texte confirmé et justification** par ligne. Aucun chiffre justifié par un nom de photo.

La gamme justifie ses décomptes et bornes calculés. Ailleurs, citer Calcul ERPNext sur la ligne. Les codes connus et rangs ne prouvent aucun chiffre. Contrôler aussi IP65 et DC24V.
