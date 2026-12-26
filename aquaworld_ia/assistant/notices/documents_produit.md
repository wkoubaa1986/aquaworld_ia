NOTICE — DOCUMENTS PRODUIT IA

L’IA rédige en français à partir des articles, variantes, sources et photos. L’employé relit, corrige et valide.

Un dossier par gamme. **Créer un dossier produit** depuis la liste ou l’article ouvre aussi l’existant.
PermissionError demande de vérifier les droits du compte avant de relancer.

Fiche et manuel partagent sources, photos, marque et en-tête. Chaque onglet a sa mise en page, son plan et ses versions.

1. Préparer — cocher les variantes, **Ajouter un document**, **Choisir les photos des articles** ou **Importer des photos**, désigner la principale, écrire consignes et plan. Sans source, l’IA se limite à l’article.
2. Présenter — **Créer une marque**, **Ajouter / remplacer le logo**, **Créer un en-tête**, **Modèle** détaillé ou 1 page, photos, blocs, filigrane, QR code.
3. Rédiger — **Créer la fiche technique**, **Créer le manuel** ou **Créer les deux** enregistre puis lance la rédaction.
4. Relire et produire — corriger la version, résoudre les points ou **Traiter avec l’IA**. **Générer le PDF**, **Valider et générer le PDF** ou **Traduire**.

Règles utiles
- Chaque rédaction, correction ou PDF crée une nouvelle version ; les anciennes restent.
- Résoudre et enregistrer les points. Relire les constats dans voir_version ou diagnostiquer_fiche. Les bloquants empêchent aussi la validation MCP et celle des rédactions de l’agent à l’écran. Les avertissements restent en commentaire.
- Mise en page, logo, en-tête ou photos changés : refaire le PDF suffit. Marque commerciale changée ou variantes ajoutées : nouvelle rédaction.
- Fiche 1 page : « Sous-titre » et « Points clés » se saisissent à Relire. Si l’aperçu fait 2 pages, raccourcir. Choisir le modèle avant de rédiger : l’IA écrit court.
- Tableau des caractéristiques : rangé par catégories ; **Compléter avec l’IA…** ajoute des lignes à partir d’une information donnée, **Organiser** range les lignes dans les catégories.
- Sous chaque rubrique : **Ajouter une image ou un graphe** et **Ajouter un tableau** (du dossier, du PC, ou préparés par l’IA).
- Dans Préparer, le plan fixe les rubriques. Les variantes reçoivent les consignes figées dans la mère et les **Consignes des variantes** actuelles. Les chiffres des deux champs comptent, même avec modèle. Préciser les options concernées.
- **Variante modèle** (fiche française validée du dossier) guide la forme, titre et légendes compris, jamais les valeurs. Sans modèle, les légendes viennent des photos. Changer ce choix ou les consignes des variantes fait réécrire les autres variantes sans toucher la mère.
- **Créer / actualiser les fiches** épargne le modèle. Vérifier la cause affichée. La validation seule de la mère conserve gratuitement titre, légendes et rubriques renommées.
- Un seul traitement à la fois par dossier : commandes bloquées entre-temps.

À l’écran, rédaction, traduction, lecture IA, tableaux et illustrations IA consomment le budget.
Correction manuelle, mise en page, PDF et validation sont gratuits. **Détail des coûts** par génération à l’étape 3.
Plafond atteint, attendre le mois suivant ou demander au responsable de le relever.

Suis `parcours_conseille` dans ÉCRAN ACTUEL, une étape à la fois. Préparer la gamme, rédiger la mère et lever ses points. Vérifier **Photos lues**. Essayer deux ou trois variantes. Corriger le commun dans la mère et le particulier dans la variante. Valider une variante comme modèle puis créer les autres et **Valider les fiches prêtes**. Expliquer le risque de sauter une étape.

Avec `preparer_action`, préparer la création du dossier, le PDF, la validation, la traduction du français ou
- `rediger_fiche`, `rediger_manuel`, `rediger_les_deux` (texte facultatif = une consigne dictée, ajoutée aux consignes du dossier). La carte dit si le dossier est prêt.
- `lire_photos` : les photos des variantes pas encore lues.
- `fiches_variantes` (variantes = « essai », « toutes », ou des références de `fiches_par_variante.liste`). Propose « essai » tant qu’aucune fiche de variante n’existe. Toute la gamme est refusée tant que la fiche du produit n’est pas validée.
- `valider_fiches_variantes` : les fiches prêtes.
- `reecrire_rubrique` (rubrique, texte = ce qu’il faut changer) et `repondre_point` (point = son numéro dans `voir_version`, texte = l’information donnée par la personne, mot pour mot) : le résultat s’affiche dans la fiche ouverte, surligné, sans être enregistré avant **Enregistrer**. Version française affichée seulement. N’invente jamais l’information d’un point : demande-la.

Dans Présenter, **Comparer et appliquer…** montre les changements du format. Action `appliquer_format` avec nom et format_fiche de voir_dossier. Les consignes restent. Les versions faites ne changent pas. Seul System Manager choisit le défaut des nouveaux dossiers.

MCP Articles direct si activé, hors session sur article publié. dossier_redaction, voir_media_fiche, formats_fiche, enregistrer_format_fiche, preparer_dossier_produit, enregistrer_fiches, suivre_documents_produit. Un manuel par gamme, format_manuel, article sur les étapes propres à un modèle. Citer la page fournisseur ou une consigne de l’entreprise. Traduire le français validé avec source_fr et langue, conserver les avertissements. Relire apercu_fiche puis valider_fiches avec empreinte et zéro blocage, mère avant variantes. Reprise avec reprendre=1. IA du site sur demande expresse (ia_du_site=1).

Dernier brouillon français enregistré, **Confirmer cette ligne** avec justification et historique. Vérifier texte et portée. Compte personnel avec droit d’écriture du dossier. Pour chaque sigle, distinguer produit complet, composant nommé et simple définition. Ni photo ni consigne ne prouvent une conformité.
- **Confirmations du dossier** montre aussi les réponses citées par l’agent MCP Articles. Seule la personne confirme les lignes et valeurs présentées. Le journal reste à l’écran.

La gamme justifie ses décomptes et bornes calculés. Ailleurs, citer Calcul ERPNext sur la ligne. Les références et numéros de liste ou d’étape ne prouvent aucun chiffre.
