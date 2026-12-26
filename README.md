# Aquaworld IA

App Frappe/ERPNext v15 : deux fonctions IA (OpenAI) rattachées à l'Article.

## 1. Manuels d'utilisation multilingues (`Manuel Article`)

À partir du PDF **texte** anglais du fabricant, produit pour chaque langue de la liste prédéfinie
(`Aquaworld IA Langue` : fr, ar, de, es, it, pt, nl — activables) un PDF traduit **qui garde la
mise en page** : images, schémas et tableaux intacts, texte remplacé bloc par bloc (PyMuPDF
`insert_htmlbox`, police réduite si nécessaire, arabe façonné de droite à gauche avec Noto Naskh
Arabic embarquée).

Les lots de traduction partent 4 à la fois (`traduction.PARALLELE`, threads ; `chat_json_differe` sans Frappe,
journal écrit ensuite par le thread principal) : une langue de 12 pages en ~30 s au lieu de ~100 s.

Flux : fiche → PDF source → « Ajouter les langues actives » → « Traduire » → PDF téléchargeables
dans la grille, statistiques par langue (blocs réduits / non placés), journal.

Outil de diagnostic (sans fiche) :

```
bench --site <site> execute aquaworld_ia.manuels.spike.executer \
  --kwargs "{'chemin_pdf': '/chemin/manuel.pdf', 'langue': 'ar', 'pages': '1-5'}"
```

**Studio manuel** (`/app/studio-manuel/<MAN>`, bouton « Ouvrir le studio » de la fiche ; « Nouveau manuel » dans le
studio = article + PDF téléversé + langues, `studio.nouveau`) : la traduction
page par page, sur l'image du manuel d'origine. Gauche : les pages ; centre : la page telle qu'elle
sortira dans le PDF de la langue, avec un rectangle par bloc (bleu traduit, vert corrigé, gris à
traduire, rouge effacé, orange illustration) ; droite : le bloc cliqué — texte anglais, traduction à
corriger, taille maximale, traitement (traduire / laisser en anglais / effacer), « Retraduire » (IA, ce
bloc seul), « Rétablir la version IA ». Un bloc se glisse et s'agrandit par son coin ; « ＋ Case de
texte » pose un texte libre (fond blanc au choix, utile sur une page scannée) ; « ＋ Zone d'illustration »
ou une illustration détectée se redessine par IA avec ses mots traduits (une image facturée, à relire) ;
« Traduire la page » (IA, blocs manquants), « Traduire tout » (le job de la fiche), « Générer le PDF » (sans
IA), « PDF toutes langues » (`studio.combiner` : le PDF source puis chaque langue terminée, à la suite, un
signet par langue, attaché en `pdf_combine` ; aussi sur la fiche). Tout est dans `edition` de la ligne de langue (`manuels/edition.py`) ; les traductions IA restent à
part (`traductions`) et une correction prime toujours. Rendu : `rendu.plan_page` (pur) puis
`executer_plan` ; un titre d'une ligne s'élargit vers la droite, les entrées de liste qui se suivent
partagent une boîte (une ligne chacune). L'analyse du PDF est mise en cache sur la fiche (`analyse`,
`VERSION_ANALYSE`) et ses traductions reportées par texte quand elle est refaite.

**OCR** : une page sans couche texte (PDF CorelDRAW/Illustrator aux lettres en contours, scan) est lue par
Tesseract via PyMuPDF (`extraction.lignes_ocr`, 250 dpi, ~2,5 s/page) ; ses paragraphes sont rebâtis colonne
par colonne (`paragraphes_depuis_lignes`, puces rattachées, déchets des points de conduite nettoyés) et marqués
`ocr` : au rendu, les tracés de la boîte sont retirés et la boîte blanchie (`apply_redactions(graphics=1)`).
Le studio signale 🔍 OCR (texte à relire). Il faut `tesseract-ocr` + `tesseract-ocr-eng` dans l'image
(ajoutés aux Containerfiles custom et layered) ; sans eux, la page reste « image ».

**Mode « Reconstruit »** (studio, sélecteur En place / Reconstruit ; `manuels/reconstruit.py`) : pour les PDF où
le remplacement en place rend mal (lettres en contours, scans, mise en page dense). L'IA vision lit chaque page
(`chat_json_image`, image ≤ 1600 px + transcription OCR en indice, « Manuel lecture » au journal, ≈ 6 s et
2-4 ¢ par page) et rend un contenu structuré : titres (niveaux 1-3), paragraphes, listes, étapes, tableaux, notes,
figures (boîte en % de la page, découpée ensuite dans l'original) ; le sommaire d'origine est ignoré. Les cadres de
figures de l'IA sont RECALÉS sur les objets réels de la page (`extraction.detecter_figures` : images et groupes de
dessins hors texte, dans `analyse.figures` ; `reconstruit.ajuster_figure` : union des objets recouverts à ≥ 30 %),
et ces régions lui sont données en indice — sans cela les cadres étaient larges ou décalés (25/09/2026). Dans le studio,
« ✎ Cadrer / effacer » sur une figure : le cadre se déplace/redimensionne sur l'original, des zones rouges (`masques`,
en % de la page) sont blanchies dans la figure (`appliquer_masques`) ; bloc « Image ajoutée » (`type: image`, fichier
du site, largeur % du texte, alignement, légende) pour un logo, une certification, une photo — placé dans l'ordre des
blocs par le gabarit comme par la mise en page IA (« ajoutee » dans le prompt). Sur chaque bloc traduit : « 🤖 Traduire /
Retraduire » (`traduire_bloc`, ce seul bloc, tout de suite) ; sur une figure : « 🎨 Traduire les mots de l'image »
(`traduire_figure` = atelier de `studio.traduire_illustration`, résultat gardé PAR LANGUE sous la clé `figure:<id>`
de `traductions_structure`, utilisé par le gabarit et la mise en page IA ; « Retirer » revient à la découpe).
Structure dans `Manuel Article.structure` (identifiant = empreinte du contenu) ; on la corrige bloc par bloc dans
le studio (source anglaise ou traduction). « Traduire le contenu » traduit les textes manquants par clé
(type + empreinte : stable à la relecture, partagée entre pages) dans `traductions_structure`. « Générer le
manuel » compose un PDF neuf avec PyMuPDF Story : couverture (titre, article, langue, logo), sommaire avec pages,
corps fluide, pied de page « éditeur · n / N » ; gabarit dans les Réglages (logo, couleur, A4/A5, éditeur).
« PDF toutes langues » prend le manuel reconstruit d'une langue quand il existe.
**Mise en page par IA, page par page** (« 🎨 Mettre en page (IA) » / « Toutes les pages ») : l'IA vision écrit le HTML
d'UNE page imprimée (colonnes, figures, titres comme l'original) à partir des blocs traduits ; rendu par
wkhtmltopdf (QtWebKit patché : pas de flexbox/grid, tables/floats/absolu ; polices en data: URI, figures en JPEG),
stocké par langue dans `mises_en_page` ; l'aperçu de gauche montre la version IA (chip, « Retirer ») ; « Générer le
manuel » propose alors le mode IA (une page imprimée par page d'origine, le gabarit comble les pages sans mise en
page IA) ou le gabarit fluide. « Manuel mise en page » au journal. Plusieurs langues à la fois : « ＋ langue » ajoute toutes les langues cochées
(`studio.ajouter_langues`) ; « Traduire le contenu », « Mettre en page (IA) » (cette page / toutes), « Générer le manuel »
proposent les langues à cocher (une tâche de fond par langue, en parallèle ; génération langue après langue puis
« PDF toutes langues » en option). Onglet « Toutes » (`structure_page_multi`) : chaque bloc de la page avec l'anglais
puis une case par langue, 🤖 par langue ou « Toutes les langues » là où il manque, figures avec leurs mots traduits
par langue ; l'aperçu, la mise en page IA et la génération restent sur l'onglet d'une langue.

Limites : sans Tesseract, le texte en contours n'est pas traduit ; les tailles et le gras d'un texte OCR sont
estimés ; les points de conduite d'un sommaire restent des tracés (bloc à « effacer » à la main) ; les blocs trop serrés sont réduits puis signalés « non placés » (le studio
les montre, à agrandir) ; le texte vertical reste en anglais ; les polices d'origine sont remplacées par
Noto. Relecture humaine recommandée pour les avertissements de sécurité et les illustrations IA.

## 2. Design d'emballage (`Design Emballage`)

**Chargement interrompu du Studio** : si le serveur ne répond pas, un message lisible et le
bouton **Réessayer** remplacent l’erreur technique. Réessayer recharge uniquement le design,
sans relancer de sauvegarde ni d’action IA. Quitter puis rouvrir le même design permet aussi
de reprendre un chargement échoué. Les commandes du design précédent sont masquées pendant
le chargement du suivant. Si la session a expiré, se reconnecter avant de réessayer.

Pour un Article, avec les dimensions de la boîte (largeur de face avant, hauteur, profondeur),
le logo de marque et la photo produit :

1. **Produit et format** — article, forme et dimensions.
2. **Contenus** — logo, photo, textes imprimés, langues et pictogrammes. L’IA peut proposer
   des textes ; ils ne remplacent les textes imprimés qu’après « Appliquer à l’impression ».
3. **Mise en page** — placement sur le plan, couleur et image de fond. La création de variantes
   et de faces par IA reste disponible dans une section facultative.
4. **Vérifier et exporter** — PDF imprimeur à l’échelle (mm), avec artwork, calque de découpe
   et fiche technique. Aucun texte IA, variante ni fond personnalisé n’est nécessaire.
   La simulation IA se lance seulement à partir d’un PDF à jour.

Le centre propose **Édition**, **Aperçu imprimé** et **3D**. La **Médiathèque** réunit les fichiers du
design, les ressources partagées et les propositions IA. Sous chaque image, **Modifier** donne
accès à la retouche, à la vectorisation couleur, à la mosaïque et à la bibliothèque selon l’usage.

**Logos différents par face ou par zone** : dans Édition, épingler une face, sélectionner sa
zone Logo (ou Ajouter → Logo), puis **Choisir un autre logo** dans les propriétés. Le sélecteur
propose les images du design, la bibliothèque et l’import PNG/JPEG/SVG. Le choix s’applique à
cette zone ; le logo commun du design reste inchangé. Plusieurs zones Logo peuvent coexister
sur une face. Une face personnalisée conserve ses propres éléments même si elle copiait l’avant.

**Retoucher le logo d’une zone par IA** : sélectionner le logo puis **Retoucher ce logo par IA**
au-dessus du plan, ou **Retoucher par IA** dans ses propriétés. L’atelier montre le logo réellement
utilisé par cette zone, la face ciblée et le coût estimé ; une proposition est demandée par défaut.
Comparer puis **Utiliser pour ce logo**, ou vectoriser la proposition en SVG couleur avant de
l’adopter. La cible reste la même pendant les essais et la vectorisation. Le logo commun, les
autres zones et les faces miroir gardent leur ancien visuel ; position, dimensions, rotation et
zoom sont conservés. Le centrage mesuré sur l’ancien fichier est retiré. Si le design a changé
entre-temps, l’adoption est refusée : les propositions restent disponibles dans la médiathèque.
Les tests simulent la réponse IA ; ils n’effectuent aucune génération payante.

**Couleurs et pipette** : dans Mise en page → Palette, **＋ Couleur / pipette** permet de
prélever une couleur sur le logo, la photo, le fond ou une image de la médiathèque. Le sélecteur
propose aussi une saisie HEX, un choix de couleur libre et la pipette écran si le navigateur la
prend en charge. Les ajouts conservent les couleurs déjà saisies et évitent les doublons.
Dans la retouche IA d’un logo (y compris par zone) ou d’une photo, **Pipette / image** remplit
la **Couleur demandée à l’IA** ; les pastilles reprennent la palette du design. On peut préciser
l’élément à recolorer et demander d’utiliser aussi la palette pour les autres couleurs modifiées.
Ces choix sont transmis au prompt et conservés lors d’un nouvel essai. Une sélection pour l’IA
ne modifie ni la palette ni le logo avant adoption. L’IA peut varier légèrement la teinte :
la recoloration uniforme sans IA reste le moyen d’obtenir un code couleur exact.

**Position et rotation** : sélectionner une zone Logo ou Photo, puis utiliser les champs X/Y,
largeur/hauteur et **Rotation (°)** dans le panneau de propriétés. **↶ 90° / ↷ 90°** échangent le
cadre de largeur et hauteur, l’ajustent à la face et conservent son centre autant que possible.
Un angle libre tourne le visuel à l’intérieur du cadre choisi, sans déborder. L’aperçu montre
l’image tournée ; le PDF applique le même angle horaire et conserve les logos SVG vectoriels.
Les contrôles de position sont disposés sur deux colonnes, y compris sur un panneau étroit.

**Zoom dans le cadre** : cliquer une zone Logo ou Photo puis déplacer **Zoom du visuel**
(25–400 %). L’image change de taille immédiatement, le cadre garde sa position et ses dimensions.
Le débordement est coupé aux bords, y compris après rotation. Relâcher le curseur enregistre le
réglage ; **Ajuster (100 %)** retrouve l’image entière. Le PDF et ses textures 3D reprennent ce
cadrage, en conservant les tracés des logos SVG. Les images héritées de l’article ou de la marque
sont également visibles dans l’éditeur.

**Déplacer le contenu dans son cadre** : sélectionner une zone puis utiliser **Contenu dans
le cadre** : flèches par pas de 1 mm, décalages horizontal et vertical puis **Appliquer**, ou
cocher **Glisser le contenu à la souris** et glisser sur la zone. **Alt + glisser** permet aussi
ce déplacement sans activer le mode. Le cadre garde sa position et sa taille ; les valeurs
positives vont à droite et en bas, même après rotation. **Réinitialiser** remet les deux décalages
à zéro sans changer le zoom. Logos, photos, textes, pictogrammes, tampons et codes suivent ce
réglage dans le plan, le PDF et les textures 3D ; les débordements sont coupés au cadre.

**Glissement et sauvegardes** : la barre au-dessus du plan indique **Déplacer : Le cadre / Le
contenu** et partage ce choix avec la case du panneau de droite. La zone saisie devient la
sélection active et passe devant les zones superposées. Un petit mouvement involontaire reste
un clic ; **Échap** ou une perte de focus annule le glissement. Le pointeur est capturé jusqu’au
relâchement, y compris sur écran tactile. Les sauvegardes prennent un instantané des réglages ;
les réponses intermédiaires ne redessinent plus le plan, et la dernière attend la fin d’un geste.
Les saisies de position non encore appliquées sont conservées pendant ce rafraîchissement.

**Centrage du logo visible** : dans les réglages d’une zone Logo, **Centrer le logo visible**
mesure localement les contours de l’écriture et du symbole, en ignorant les marges transparentes
ou le fond blanc. Le centre de ces contours est placé au milieu de la facette ; dimensions,
rotation et zoom sont conservés, et le décalage manuel est remis à zéro. **Centrage du fichier entier** désactive la correction. Le
réglage suit la zone dans le PDF et la 3D, sans modifier le fichier ni facturer d’IA. Un fond
opaque coloré fait partie du logo visible ; il n’est pas retiré par cette détection. La correction
ne s’applique qu’au fichier mesuré, et est retirée lorsqu’un autre logo est choisi pour la zone.

**Certifications différentes par zone** : sélectionner la facette puis son contenant
Pictogrammes, et cliquer **Choisir les pictogrammes de cette zone** au-dessus du plan, ou
**Modifier le contenu** à droite. Le sélecteur affiche les images de la liste **Contenus** :
cocher uniquement celles à imprimer ici, puis **Appliquer à cette zone**. **Tout décocher**
laisse cette zone vide ; **Suivre Contenus** reprend la liste générale, hors tampons. Une
sélection propre ne change pas les autres zones de la face. Une facette qui recopie encore
la face modifiée la suit : personnaliser sa propre zone pour lui donner une sélection différente.
Le dialogue indique les facettes liées. **Gérer la liste dans Contenus** permet d’y ajouter
d’autres pictogrammes ou images de certification. Les anciens designs gardent leur rendu.

**Couleur et SVG d’une certification ou d’un tampon** : sélectionner sa zone, puis **Couleur & SVG**
sous la vignette du pictogramme à droite. Choisir une couleur HEX, la palette ou **Pipette / image**,
conserver les parties blanches si nécessaire, puis **Prévisualiser** et **Appliquer à cette zone**.
Le résultat est téléchargeable en SVG. La couleur suit les **faces identiques liées**, que l’on
modifie la face source ou sa copie. **Original** rétablit le dessin d’origine sur ces mêmes faces.
Les autres zones et les facettes volontairement indépendantes gardent leur dessin.
Un vrai SVG conserve ses courbes et son texte, sans appel IA. Les SVG avec masques ou filtres
doivent d’abord être exportés avec leurs effets décomposés pour éviter de changer la silhouette.
Pour une source PNG/JPEG, **Vectoriser en couleurs** produit des tracés SVG avec 8 à 128 couleurs :
les petits détails restent à comparer à l’original, sans promesse de récupérer une résolution absente.
La variante est un fichier privé attaché au design, partagé par l’aperçu, le PDF et ses textures 3D ;
elle suit également la duplication du design. Pour créer un nouveau badge, **Contenus →
Pictogrammes et certifications → Tampon IA** propose déjà des SVG à partir du texte, de la forme
et des couleurs choisis. Pour reproduire une certification existante, importer son visuel d’origine.

**Rotation individuelle** : sélectionner la zone Pictogrammes. Sous chaque pictogramme,
certification ou tampon, saisir **Angle (°)** puis **Appliquer** (ou Entrée), ou utiliser
**−90°**, **+90°** et **0°**. Les angles positifs tournent dans le sens horaire autour du centre
du symbole ; son dessin s’ajuste à son emplacement pour rester dans la zone. Chaque angle est
propre à ce symbole dans cette zone, avec le même rendu sur le plan, le PDF et les textures 3D.
La rotation conserve les couleurs, la sélection, la disposition et le décalage du contenu.
Les autres zones conservent leur orientation. Les faces liées par **Face arrière identique**
ou **Côtés identiques** reprennent l’angle, même si on le change depuis la face copiée.
Les facettes déjà personnalisées restent indépendantes ; **Revenir à la maquette automatique**
sur la copie rétablit le lien avec la face source.

**Une face « identique » qui a sa propre mise en page n’est pas recopiée** (une face dessinée à la main est
gardée) : avec **Côtés identiques** coché, un côté gauche qui porte déjà un logo posé à la main reste tel quel.
Depuis la v0.59.3 le Studio le dit sous les cases de l’étape « Mise en page » — « Côté gauche a sa propre mise en
page : elle ne suit pas Côté droit » — avec le bouton **Recopier « Côté droit » sur « Côté gauche »**, qui retire la
mise en page propre de la face (après confirmation). Avant, ce n’était dit que sur la face épinglée : la case
semblait sans effet (constaté le 18/11/2026 sur EMB-2026-0010).

**Panneau de droite** : les propriétés sont repliables, avec une section ouverte à la fois.
Chaque pictogramme a aussi son volet pour la rotation et la couleur. La section, le pictogramme
ouvert et le défilement sont conservés pendant les sauvegardes et les changements de sélection
dans la session. Quand les trois colonnes sont côte à côte, chacune défile indépendamment :
la molette ou la barre de défilement de gauche et de droite parcourt les réglages sans déplacer
le composant affiché au centre. Le plan garde sa taille normale et sa propre barre de défilement.
La page entière reste fixe pendant le travail : descendre dans le plan ne masque pas les panneaux.
Les positions sont conservées lors des mises à jour du même design. Sur petit écran, la page
retrouve son défilement normal, sans bloquer les panneaux empilés. Ce défilement normal est aussi
rétabli dès que l’on quitte le studio.

**Disposition des pictogrammes** : dans les propriétés d’une zone Pictogrammes, choisir
**↔ Horizontal** pour une rangée ou **↕ Vertical** pour une colonne. Le même choix existe dans
le sélecteur de certifications, validé par **Appliquer à cette zone**. Les symboles gardent leur angle
et leur taille s’ajuste pour tenir dans le cadre ; le cadre, la sélection et le décalage du contenu
sont conservés. Le réglage est propre à chaque zone et repris dans le PDF et ses textures 3D.
Pour déplacer la rangée ou la colonne, utiliser **Contenu dans le cadre**. Sans réglage, les
anciens designs conservent leur disposition horizontale.

**Contenus visibles pendant l’édition** : toutes les facettes affichent leurs logos, photos,
pictogrammes, tampons, QR et EAN, même sans sélectionner une face. Les symboles utilisent
le même placement et les mêmes images que le PDF, avec une seule copie de chaque image dans la
réponse du studio. Un QR placé explicitement remplace le QR automatique du dos. Le menu **Ajouter**
montre un aperçu du choix avant de le placer, y compris pour les textes et les tampons. Chaque
ajout ouvre ses réglages et un bouton **Modifier le contenu** mène à sa saisie. Les zones vides
affichent **À renseigner** sur le plan et proposent **Renseigner le contenu** ; ces repères ne
s’impriment jamais. L’édition d’un texte par langue conserve les autres champs et traductions.
La photo automatique reste derrière les autres
éléments ; sélectionner une face donne accès aux cadres de déplacement et de redimensionnement.

**Textes visibles pendant l’édition** : chaque facette affiche le nom réel du produit,
l’accroche, les caractéristiques, avertissements, contacts et textes libres enregistrés. Le HTML
de mise en forme est partagé avec le PDF (polices, tailles, couleurs, langues et préfixes par
ligne) ; le texte saisi est échappé, jamais interprété comme du HTML. Les repères centraux de la
face contenant des éléments s’effacent pour dégager le contenu. Le navigateur ajuste le texte au cadre ;
**Aperçu imprimé** reste la référence pour les coupures de ligne et la réduction finale des textes.

**3D du design composé** : l’onglet **3D** propose deux possibilités :

- **Maquette interactive gratuite** : pour les étuis à rabats, les six faces du PDF actuel sont
  posées sur une boîte aux dimensions du design. Glisser à la souris ou au doigt pour tourner,
  utiliser les vues avant/arrière/côtés/dessus/dessous et le zoom. **Créer/Actualiser la maquette 3D**
  compose d’abord le PDF si nécessaire. Les textures restent dans la session, sans fichier ajouté
  ni appel IA ; elles sont renouvelées après un changement du design. Les autres formes gardent
  l’accès au rendu IA ; leur géométrie interactive n’est pas encore prise en charge.
- **Rendu réaliste par IA** : **Générer l’aperçu 3D** affiche le coût estimé d’une image et prend
  comme références les faces du PDF à jour, avec les logos et leur rotation. Ce résultat est une
  illustration. L’IA ne démarre que lorsque l’utilisateur clique sur le bouton de génération.

Les traits du calque « Découpe et plis » sont masqués dans les textures interactives et les
références IA, sans modifier le PDF imprimeur. Les textures sont plafonnées en résolution.

Les saisies sont regroupées et enregistrées dans l’ordre, sur leur design d’origine. Exporter
ou ouvrir un atelier attend les saisies en cours. L’état de sauvegarde apparaît dans l’en-tête,
avec une relance en cas d’échec. Les catalogues ne sont plus reconstruits à chaque sauvegarde.

**Textes et exports** : `textes_valides` contient les textes imprimés par langue ; les trois
champs de saisie de la fiche reflètent la première langue. `textes_ia` contient les propositions.
Les anciens designs conservent leurs textes imprimés lors de l’ouverture ; les traductions des
langues décochées restent disponibles. Une empreinte des entrées du design rend explicite
l’état « PDF à créer / à jour / à régénérer ». Les anciens PDF sans empreinte sont à régénérer
une fois, et restent téléchargeables. L’empreinte suit le design, pas les modifications externes
aux fichiers, aux fiches Article/Marque ou aux catalogues partagés : recomposer après ces changements.
L’empreinte inclut aussi la version du moteur : une correction de rendu indique les anciens
PDF et simulations comme étant à régénérer. Les bitmaps carrés gardent les mêmes proportions,
zoom et décalage que dans le studio. Pour les SVG imbriqués (certifications avec un logo dans
un cercle, par exemple), CairoSVG conserve le placement interne, la découpe et les chemins
vectoriels ; le centrage sur l’encre et la recoloration utilisent la même conversion.
Cette conversion nécessite `CairoSVG~=2.9.1` (dépendance Python de l’application) et `libcairo2`
sur le serveur. Installer les dépendances actualisées lors du déploiement.

**Organisation du code** :

- `emballage/studio.py` : lecture groupée, sauvegarde, bibliothèque et compatibilité des routes.
- `emballage/contenus.py` : version imprimée et synchronisation de la saisie.
- `emballage/exports.py` : vérifications et empreintes PDF/simulation.
- `emballage/atelier_images.py`, `vectorisation.py`, `ressources.py` : transformations et accès aux images.
- `emballage/aplats.py` : impression en aplats (tracé aux couleurs d’impression, contrôle du PDF).
- `public/js/studio_emballage/` : état/sauvegarde, édition du plan, médias, éditeur de lignes.
  Frappe assemble ces composants avec ses inclusions de Page ; les anciennes routes serveur restent valides.

Pour mettre à jour un site existant, appliquer le schéma avant d’utiliser les nouveaux scripts :

```sh
bench --site <site> reload-doc aquaworld_ia doctype design_emballage
bench --site <site> clear-cache
```

**Mise en forme des caractéristiques** (studio, étape 2) : un éditeur ligne par ligne — gras, italique,
puce, taille en points et police par ligne, plus une police et une taille pour tout le bloc. Chaque
ligne garde sa mise en forme dans le texte même, sous forme d'un préfixe lisible
(`{14pt, gras, italique, sans puce, police: Montserrat} Débit 500 L/h`, voir `emballage/mise_en_forme.py`).
L'IA reçoit les lignes sans préfixe et doit en rendre autant, dans le même ordre ; la mise en forme est
reposée rang pour rang sur chaque langue (l'arabe garde sa police). Les tailles sont des maximums : un
bloc qui ne tient pas dans sa zone est réduit en entier, et le studio le signale après la composition.
Polices : 9 familles livrées (OFL, `public/fonts/POLICES.txt`), ou les vôtres (`Police Emballage` :
un fichier TTF/OTF par style, car le moteur PDF ne fabrique ni le gras ni l'italique).

**Dupliquer** (`studio.dupliquer`) : bouton ⧉ de la fiche et du studio, ou menu Actions de la liste
(une ou plusieurs lignes cochées). La copie reprend tout ce qui a été saisi, dessiné et généré (variantes
IA comprises, rien n'est refacturé) ; ses fichiers lui sont rattachés, supprimer l'original ne la casse
pas. Le plan à plat et les aperçus sont à recomposer. Une seule ligne cochée : on peut changer d'article.

Formes : « Étui à rabats », « Caisse américaine », « Sac à soufflets latéraux », « Sachet doypack »,
« Étiquette enveloppante », et « Sac à gueule ouverte agrafé » (plat ou à soufflets : L, H, R = repli
supérieur compris dans H, S = soufflet ; la bande du repli est hachurée dans l'aperçu et sur le calque du
PDF, aucun texte ni logo n'y est posé). Le plan de découpe est générique : à valider par le cartonnier. PDF **RVB** : conversion CMJN par l'imprimeur.
gpt-image-1 plafonne à 1536 px (≈ 300 dpi jusqu'à 13 cm) ; textes, logo, codes et pictos sont
vectoriels et restent nets. Les pictogrammes livrés dans `public/pictos/` sont des dessins
génériques **à faire valider** avant impression.

**Vectorisation couleur dans le studio** : étape 2 → « Modifier » sous la photo
produit ou le logo → « SVG couleur · gratuit ». Choisir un profil (logo, illustration, photo), 8 à 128 couleurs et, si besoin,
le retrait du fond blanc. Comparer l’original au résultat avant « Utiliser ce SVG », ou télécharger
le fichier. Chaque résultat reste dans la médiathèque ; la source n’est pas écrasée. Recomposer
ensuite le plan à l’étape 4 : les courbes restent vectorielles dans le PDF imprimeur.

L’atelier permet aussi de choisir une image de la galerie sans l’adopter. « SVG couleur » dans
la médiathèque ouvre directement la source choisie. Pour une image difficile à tracer,
« Préparer par IA… » ouvre la retouche existante avec une consigne d’illustration en aplats,
une seule proposition par défaut et le coût estimé avant génération. Chaque proposition IA
dispose ensuite de « Vectoriser en SVG couleur » : la conversion reste gratuite, seule la
préparation IA est facturée. Vérifier les détails du produit avant adoption.

Le traitement est local avec VTracer, sans appel ni coût IA. Entrées PNG/JPEG/WebP, maximum 20 Mo
et 25 mégapixels, tracé limité à 1 600 px au plus long côté. Les SVG existants n’ont pas besoin de
ce traitement ; « Recolorer le logo » reste disponible dans ses outils. Une photo vectorisée
devient une illustration : les reflets et dégradés sont simplifiés, les transparences partielles
sont seuillées. Pour un rendu photographique, conserver le PNG/JPEG haute résolution.

## Impression en aplats (flexographie) — v0.54.0, complétée en v0.55.0

Un sac ou un carton imprimé en quelques couleurs reçoit un cliché par couleur : une photo, même
vectorisée, ne s’y sépare pas. Le studio ramène donc le décor d’une face aux **couleurs d’impression**
du design (1 à 4, champ `encres_impression`, le blanc du support en plus), en tracés.

- **Étape 3 → cliquer une face → « Fond de cette face » → « Aplats pour l’impression »** : l’image de départ
  est celle de la face, sinon l’image de fond ; « Choisir ou importer une autre image… » accepte un dessin
  fait ailleurs (ChatGPT, designer). **Tracer aux couleurs · gratuit** range chaque pixel dans la couleur
  d’impression la plus proche ou dans le blanc, puis trace chaque couleur seule : un groupe SVG par couleur
  (`encre-1-…`, de la plus claire à la plus foncée), trous compris, chaque couleur glissant de quelques
  pixels sous sa voisine plus foncée pour ne laisser aucun jour. Les liserés clairs que l’anticrénelage
  crée autour des formes foncées sont retirés. Trois finesses : fin, normal, fort.
- **Redessiner par IA…** (payant, coût confirmé avant l’envoi) : l’IA reçoit l’image de départ et les
  couleurs, rend un dessin en aplats, aussitôt tracé. Le dessin de l’IA reste en médiathèque (« Aplats IA »).
  Une photo tracée directement est signalée comme approximative : c’est le cas à faire redessiner.
- **Utiliser sur cette face** pose le SVG comme fond de la face : il couvre la face, recadré comme un
  bitmap, mais reste en tracés dans le PDF (`composition.poser_svg_couvrant`) ; la fiche technique indique
  « vectoriel » au lieu d’une résolution. La photo du produit n’y est plus posée par-dessus.
- **Contours lisses** : le tracé sépare les couleurs sur une image de travail agrandie (×2, 3 200 px au plus,
  `aplats._ouvrir`), où le bord adouci d’une forme garde sa position au sous-pixel : une courbe en pente douce
  (une vague) sort en courbe et non en marches. Les filtres suivent l’agrandissement ; morphologie et filtre
  majoritaire sont écrits pour cette taille (≈ 2 s et ≈ 250 Mo par tracé). La fenêtre propose les dessins de
  l’IA déjà obtenus (« Repartir d’un dessin de l’IA ») : retracer depuis le dessin, pas depuis un décor tracé.
- **Taille et position du décor** (« Fond de cette face », sous le décor ou l’image IA posée) : une réglette
  de 20 à 300 % (100 % = le décor remplit la face ; moins, il rétrécit et le support reste nu autour) et un
  décalage horizontal / vertical en mm (`fonds_faces[face].zoom` et `.decalage`). L’onglet Édition dessine
  le décor sous les zones et le fait bouger en direct pendant le réglage, avec le même calcul que le PDF
  (`medias.cadre_decor` ↔ `composition.poser_svg_couvrant`, cadre = face + fond perdu) ; le réglage
  s’enregistre au relâchement, « Voir dans le PDF » recompose le plan. Les textes ne bougent pas.
- **Étape 4 → « Impression en aplats »** : régler les couleurs, puis **Contrôler les couleurs du PDF**. Le
  contrôle lit la page imprimable du PDF actuel, hors calque de découpe : images en pixels, tracés et
  textes d’une autre couleur, avec la couleur d’impression la plus proche. **Aligner les couleurs** y ramène
  les couleurs choisies dans le design (textes et cartouches des zones, aplats de fond, QR s’il reste
  lisible) ; le logo, les pictogrammes et les images se corrigent dans leurs outils. Actualiser le PDF,
  puis recontrôler.

Limites : le PDF reste en RVB, l’attribution des teintes Pantone revient au designer ou à l’imprimeur ;
le tracé est limité à 1 600 px ; un tracé ne vaut que son image de départ. Code : `emballage/aplats.py`,
`public/js/studio_emballage/aplats.js`, tests `tests/test_aplats.py`.

## Emporter un design du dev vers la prod — v0.55.0

Un design terminé sur le dev arrive tel quel sur la prod au déploiement, sans transporter tout son historique
de fichiers (`transfert.exporter_travail` emporte tout : des centaines de Mo pour un design ancien).

- **En dev** : `transfert.exporter_design(nom, base_modifie, depuis, en_plus)` range dans
  `contenu/designs/<nom>/` les champs de la fiche (`design.json`, sans les tables) et, parmi les fichiers
  qu'elle cite, ceux apparus depuis `depuis` — la prod a déjà les autres. `base_modifie` est le « modifié le »
  de la fiche en prod au moment où le dev l'a copiée.
- **Au déploiement** : un patch appelle `transfert.appliquer_design(nom)` — fichiers posés avec leur fiche
  File, champs différents réécrits, « modifié le » repris. Rien n'est écrit si le design n'existe pas, s'il
  est déjà à jour, ou s'il a été **modifié sur place** depuis la copie (consigné en Error Log ; `forcer=1`
  pour passer outre). La migration n'est jamais bloquée.
- **Avant de pousser** : `bench --site mysite.localhost execute aquaworld_ia.transfert.etat_copie_design
  --kwargs "{'nom': 'EMB-2026-0006'}"` dit si la copie rangée est encore celle du dev ; un design retouché
  après l'export part dans son état de l'export — relancer `exporter_design`.
- Premier usage : `EMB-2026-0006` « SEL EN PASTILLES » (patch `v0_55.design_sel_en_pastilles`).
- **Quand la fiche a été retravaillée sur place** (cas de la prod le 16/11/2026 : le patch v0_55 n’a rien écrit, et
  l’utilisateur veut garder la fiche de la prod « comme historique ») : `transfert.design_a_cote(nom)` crée le
  design du dev **à côté**, sans toucher à la fiche du site — une copie par le chemin de « Dupliquer » (langues,
  pictogrammes, variantes), qui reçoit les champs et les fichiers du dev ; chaque fichier cité lui est rattaché, et
  les deux fiches portent un commentaire qui renvoie l’une à l’autre. Sans effet si la fiche du site est déjà
  celle du dev, ou au second passage. La copie rangée emporte désormais **tous** les fichiers que le design cite
  (`en_plus`), pas seulement les nouveaux. Patch `v0_59.design_sel_en_pastilles_a_cote` (v0.59.1).

## Résolution des images et export groupé

À l’étape **Contenus**, sous l’image, **Modifier** ouvre « Modifier l’image » ; le bouton
**Améliorer la résolution · gratuit** n’y figure que pour une image en pixels (PNG, JPG) — une image
vectorielle (SVG, par exemple une photo passée par « SVG couleur ») est nette à toute taille et n’a pas
ce bouton, et la fenêtre le dit (v0.61.3). Choisir ×2 ou ×4 :
**Photo · IA locale** utilise FSRCNN sur CPU, gratuitement, sans envoyer de photo à une API ;
**agrandissement fidèle** utilise Lanczos, adapté aux logos et certifications. Comparer les deux
images avec le zoom puis cliquer **Utiliser cette image**. L’original reste en médiathèque.
Transparence, proportions et centrage du logo sont conservés. Une source ou un design modifié
pendant le traitement empêche l’adoption d’une proposition périmée.

À l’étape **Vérifier et exporter**, cocher **Préparer toutes les images à 300 ppp**, puis créer
ou actualiser le PDF. Ce choix est mémorisé sur le design. Un worker prépare le PDF courant,
mesure chaque image à sa taille imprimée (zoom et rotation compris), puis agrandit fidèlement
les images insuffisantes, jusqu’à ×4. Cela couvre fonds, photos, logos bitmap et images contenues
dans des SVG, y compris toutes leurs copies. Les textes, tracés SVG, codes, placements et
calques restent vectoriels/inchangés. Les fichiers sources du design ne sont pas remplacés.
Le **Bilan résolution** conserve les vignettes, dimensions et ppp avant/après et signale les
sources toujours insuffisantes ; il est marqué ancien si le design a changé depuis l’export.

Limites : 40 millions de pixels par image et 120 millions de pixels traités par PDF ; réduction
automatique du facteur et signalement si nécessaire. Le lot utilise le mode fidèle, sans
redessiner les certifications. L’IA pour une photo se compare dans son outil avant adoption.
Augmenter les pixels ne garantit pas de retrouver les détails perdus, ni une conformité PDF/X,
CMJN ou aux exigences particulières de l’imprimeur.

Installation : modèles FSRCNN ×2/×4 inclus avec leur licence Apache 2.0 dans
`emballage/modeles_resolution` ; `opencv-contrib-python-headless` remplace la distribution
OpenCV simple dans les deux apps du bench qui l’utilisent (ne pas installer les deux en même
temps). Après déploiement : installer les dépendances, `bench --site <site> migrate`, vider le
cache et redémarrer les workers. Aucun téléchargement de modèle à l’exécution.

Prévoir aussi la taille des fichiers d’impression : les PDF agrandis peuvent dépasser
10 Mo. Frappe contrôle la limite à deux endroits. Pour autoriser 100 Mo, renseigner
**System Settings → Max File Size (MB)** à `100` et exécuter
`bench --site <site> set-config --parse max_file_size 104857600` (nombre entier en octets). La limite concerne
les fichiers du site, pas seulement les PDF. Les nouvelles requêtes et nouveaux jobs
reprennent cette configuration ; relancer un export qui avait échoué avant le réglage.

## Transfert dev → prod des documents de travail

Les manuels et designs ne sont pas des fixtures. `transfert.exporter_travail(chemin, noms=None)` écrit un zip
(docs.json + files/ + files.json) ; `transfert.importer_travail(chemin, remplacer=0)` recrée les documents sous les
mêmes noms (existants sautés, sauf `remplacer`), pose les fichiers manquants et leurs fiches File, et aligne les
compteurs de série (`aligner_series`). Ex. :
`bench --site <site> execute aquaworld_ia.transfert.exporter_travail --kwargs "{'chemin': '/tmp/travail.zip'}"`.

### Transfert manuel de dossiers produit complets

L’administrateur peut reporter les dossiers d’une liste d’articles, avec toutes leurs versions, les tables,
les photos, les PDF, les sources et les archives LaTeX. La commande fonctionne sans session Articles et sans IA.
Elle se lance seule dans une console locale. L’exemple ci-dessous utilise deux sites de développement.

1. Sur le site source, choisir un répertoire neuf et privé hors du dépôt et du web.

   ```sh
   bench --site mysite.localhost execute aquaworld_ia.documents_produit.report.exporter --kwargs "{'articles':['AP-M','AP-P'],'chemin':'/tmp/report-produit'}"
   ```

2. Sur le site cible, utiliser uniquement le paquet de confiance issu de cet export. L’aperçu vérifie les
   empreintes SHA-256 et affiche les créations, les champs à remplacer et les correspondances prévues sans
   consommer de numéro. Contrôler en particulier l’article de chaque dossier et les versions déjà présentes.
   Pour chaque marque utilisée dont la source fournit un logo, l’aperçu indique « logo à poser » si le champ
   est vide ou « logo identique » et refuse tout le lot si la marque manque ou porte un autre logo.

   ```sh
   bench --site prodcopie.localhost execute aquaworld_ia.documents_produit.report.importer --kwargs "{'chemin':'/tmp/report-produit'}"
   ```

3. La recette avec annulation se lance depuis `frappe-bench/sites` avec
   `../env/bin/python ../apps/aquaworld_ia/aquaworld_ia/tests/check_report_documents_produit.py`.
   Elle crée son propre paquet temporaire, compare les diagnostics des deux sites, teste la relance et
   contrôle le retour à l’état initial.

Pour une application autorisée, ajouter `'appliquer':1` aux paramètres de l’import. **Cette commande enregistre
les changements** au succès. Le dossier est retrouvé par article. Il prend les réglages et tables de la source.
Un dossier absent et les nouvelles versions reçoivent leurs noms de la série locale. Les versions existantes sont
conservées. Un conflit sur le contenu d’une version ou une différence de statut, d’indicateur ou de motif de mise
à jour dans le studio annule tout le lot, y compris les nouveaux fichiers. Les articles et les observations de
photos restent propres au site. Les traitements de fond et les comptes utilisateurs ne sont pas transférés.

Les commentaires de type Info portant l’origine du report conservent les correspondances. Les garder pour les
relances et les versions suivantes. Les fichiers privés restent privés. Le paquet contient aussi leurs octets,
à protéger comme une sauvegarde et à retirer après usage. Ne pas le joindre aux échanges ni à Git.

## Réglages et coûts

- Clé OpenAI : `AI Settings.openai_api_key` (Single livré par woocommerce_fusion) ou
  `site_config.json` (`openai_api_key`). Modèles dans `Aquaworld IA Reglages`.
- Chaque appel est journalisé (`Journal IA` : jetons, images, coût estimé). Plafond mensuel et
  seuil d'alerte e-mail dans les réglages ; grille de tarifs éditable (les prix OpenAI changent).

Dans **Aquaworld IA → Réglages → Modèles par outil**, sélectionner indépendamment les modèles
des fiches techniques, des manuels produit, de la lecture des sources produit et de leurs
traductions. Les manuels multilingues, la lecture/mise en page du Studio manuel, les textes
d’emballage, les illustrations des manuels, les images/fonds d’emballage, les logos et les
mockups ont aussi leur propre réglage. Un champ vide reprend le modèle texte ou image général ;
le modèle texte général vide reprend `AI Settings`, puis la configuration du site.
Les identifiants restent saisissables librement et doivent être compatibles avec l’usage et
l’accès API. Lecture de scans et reconstruction de pages nécessitent la lecture d’images.

Le choix s’applique aux prochains appels, y compris les reprises et les traductions en lots
parallèles. Les modèles effectivement appelés sont conservés dans le journal. Les coûts
texte suivent leur grille intégrée, sauf tarif global explicitement renseigné ; les tarifs
image restent des estimations communes configurées par qualité. Aucun modèle actif n’est
changé lors de l’installation des nouveaux champs, laissés vides.

Le catalogue des réglages, vérifié le 05/11/2026 dans la [documentation OpenAI](https://developers.openai.com/api/docs/models/all),
inclut GPT-6 Astra, GPT-6.1 Sol, GPT-6.1 Terra, GPT-6 Luna, GPT-6 Sol, les trois modèles GPT-5.6,
GPT-5.5, GPT-5.4 et Mini, ainsi que les choix texte précédemment proposés. Pour les images,
GPT Image 2.6 et 2.5 Sunburst/Flare complètent GPT Image 2 et les anciens 1.5/1 Mini ; le modèle
retiré GPT Image 1 n’est plus suggéré. La saisie d’un identifiant complet reste possible et
la présence dans la liste ne garantit pas les droits d’accès API du compte.

Les appels GPT-6 et GPT-5.6 conservent le mode JSON et leur raisonnement par défaut, sans
paramètre de température incompatible. Les tarifs texte ajoutés sont ceux du traitement
Standard, hors cache, contexte long et suppléments éventuels. Le tarif promotionnel GPT-5.6
Sol est annoncé jusqu’au 30/11/2026 et devra être revérifié. Les estimations d’images restent
configurées par qualité et doivent être adaptées au modèle et à la taille employés.

**Assistant des outils** (section du même nom dans les réglages) : la case **Activer l’assistant**, son modèle
(vide = GPT-6 Luna, le moins cher de la grille), son **Budget mensuel de l’assistant (USD)** — 5 par défaut ; au-delà,
l’assistant se met en pause jusqu’au mois suivant ; 0 = pas de budget propre — et le nombre de questions par employé,
par heure (30) et par jour (100). Le plafond mensuel général s’applique aussi à l’assistant. Ses dépenses sont
dans le journal sous « Assistant — Documents produit » et « Assistant — Studio emballage ».

## Assistant des outils — v0.60.0

Demande du 29/11/2026 : « un chatbot spécialisé qui aide mes employés à utiliser les outils, les guide et leur
fait découvrir les fonctionnalités », pour **Documents produit IA** et **Studio emballage**, qui « peut voir la base
de données », « peut exécuter les tâches » et utilise « un modèle OpenAI pas cher ».

**Pour l’employé** : un bouton **Assistant** en bas à droite des deux pages ouvre une discussion (plein écran sur
téléphone). Il pose sa question en français, ou choisit une des questions proposées. L’assistant :

- **explique** l’écran et la marche à suivre, avec le nom exact des boutons ;
- **regarde les données** à sa place : où en est le dossier ou le design ouvert (il le sait sans qu’on le lui dise),
  les dossiers et designs existants, un article et ses variantes, les marques, langues, pictogrammes, en-têtes, la
  dépense IA du mois ;
- **ouvre le bon écran** : un bouton sous la réponse mène au dossier, au design ou à l’étape concernée ;
- **prépare une action**, que l’employé **confirme d’un clic** dans une carte (ce qui sera fait, sur quoi, payant ou
  gratuit, **Confirmer** / **Annuler**). Documents produit : créer le dossier d’un article, rédiger la fiche, le
  manuel ou les deux, générer le PDF d’une version, la valider, la traduire, créer ou actualiser les fiches par
  variante. Studio emballage : créer un design pour un article, dupliquer un design, composer le PDF imprimeur, faire
  proposer les textes par l’IA, et trois retouches du design ouvert (fond des faces, couleur d’un texte, logo repris
  d’un autre design).

La discussion est gardée tant que l’onglet du navigateur reste ouvert ; **Nouvelle discussion** l’efface.

**L’assistant se déplace** (v0.60.1, demande du 30/11/2026 : « me permettre de déplacer l’assistant pour que je
puisse accéder à des parties de l’emballage ») : le panneau ouvert se tire par son bandeau du haut (les six points),
à la souris ou au doigt, et le bouton **Assistant** se glisse de la même façon — un simple clic l’ouvre toujours.
Ni l’un ni l’autre ne peut sortir de l’écran. La place choisie est retenue sur l’appareil, pour chaque outil, par
rapport au bord le plus proche (rangé à gauche, il reste à gauche quand la fenêtre change de taille). Un double-clic
sur le bandeau remet le panneau et le bouton à leur place d’origine. Déplacé tout en haut, le panneau passe
par-dessus les barres d’alerte fixes, pour que son bandeau reste saisissable. Sur téléphone, le panneau reste en
plein écran (on le ferme avec ✕) ; seul le bouton se déplace.

**L’assistant voit le plan de l’emballage** (v0.60.2, retour du 30/11/2026 : à « le dessus n’a pas les mêmes
couleurs… je parle du texte », il avait répondu « je ne peux pas voir les couleurs de chaque face »). Dans le Studio
emballage, il lit désormais chaque face telle que le studio la dessine : son fond, ses éléments et, pour chaque
texte, sa couleur (par son nom et son code : « bleu foncé #245c89 »), son cartouche, sa police, sa taille, sa
position. Il reçoit surtout la liste des **différences entre faces** pour un même élément (« Nom du produit : bleu
foncé sur la face avant, bleu très foncé sur le dessus ») et dit quelle valeur recopier, et où : face, texte,
volet **Texte et apparence**, **Couleur** avec « imposer », **Appliquer**. Il sait aussi quelle face est cliquée sur
le plan et quel élément est sélectionné : « ce texte », « cette zone » désignent cet élément. Il ne voit toujours pas
l’image de l’écran, ni les couleurs à l’intérieur d’une image (logo, photo, image de fond). Il explique ; il ne
modifie pas la mise en page.

**L’assistant retrouve ce dont on lui parle, et propose** (v0.60.3, retour du 30/11/2026 : à « le même logo que le
design double », il avait répondu « je ne trouve pas de design nommé double, donnez-moi son numéro »). Un design,
un dossier ou un article se cherche désormais par des mots, dans le désordre, sans accent : numéro, nom, référence
et **nom de l’article** (« double » retrouve « Dual Stage Water Filter », rattaché à « Porte filtre, double bleu »),
marque. Quand plusieurs lignes répondent, ou aucune exactement, il ne demande plus un numéro : il affiche sous sa
réponse **les lignes trouvées dans la base, en boutons à cliquer** (six au plus) — le clic répond à la place de la
frappe. Sans rien de proche, il montre les plus récents. Il connaît aussi le fichier du logo principal d’un design et
celui de chaque face, sait si un logo est déjà gardé en bibliothèque, et explique comment le reprendre d’un design à
l’autre (**Garder ce logo en bibliothèque**, puis **Médiathèque**, « Bibliothèque »).

**L’assistant lit les textes et ajuste la taille des caractéristiques** (v0.63.0, demande du 30/11/2026 : « qu’est-ce
qui est écrit dans caractéristiques ? » — il ne pouvait pas les lire — puis « tu peux ajuster les tailles de chaque
ligne pour qu’elles soient bien visibles dans le packaging »).

- **Lire** : il voit ce qui est écrit sur l’emballage — les caractéristiques ligne par ligne avec leur taille, leur
  gras et leur police, l’accroche, les avertissements, le contact — et, pour les caractéristiques, si le bloc tient
  dans sa zone ou s’il est réduit à l’impression.
- **Ajuster les tailles** (cinquième retouche, à confirmer) : il calcule les plus grandes tailles qui tiennent. D’abord
  la plus grande échelle commune à toutes les lignes (la hiérarchie titre / ligne / mention est gardée) pour laquelle
  le texte tient dans sa zone sur chaque face, sans être réduit ni coupé ; puis, s’il reste de la hauteur, les lignes
  les plus petites sont relevées, au plus jusqu’à la taille d’une ligne ordinaire. On peut exiger un minimum (« aucune
  ligne en dessous de 9 pt ») : c’est un « au moins ». La mesure est celle du PDF — même texte, même moteur, mêmes
  polices — sur une page jetable.
- **La carte** donne la plus petite ligne, la ligne ordinaire et la plus grande, avant → après, la part de la zone
  remplie sur chaque face, et **ce qui empêche d’aller plus loin** : par exemple un contenu décalé vers la droite dans
  son cadre (« Contenu dans le cadre »), qui ferait couper les lignes longues.
- Les autres langues reprennent les mêmes tailles, ligne pour ligne. Rien à gagner : il le dit, sans carte.

Seules les caractéristiques sont ajustées ainsi ; l’accroche, les avertissements, le contact et les textes libres se
règlent à la main (**Texte et apparence**, **Taille (pt)**).

**L’assistant reste disponible quand une fenêtre est ouverte** (v0.62.0, demande du 30/11/2026 : « l’assistant doit
être disponible à n’importe quelle fenêtre »). Son bouton et son panneau passent au-dessus des fenêtres de l’écran
(« Modifier l’image », « Améliorer la photo du produit par IA », la Médiathèque, un message d’erreur…) dans les deux
outils : on l’ouvre, on lui écrit et on lit sa réponse sans fermer la fenêtre, qui reste utilisable à côté — le
panneau se déplace s’il la recouvre. **Échap** dans l’assistant ne ferme que l’assistant. Il reçoit aussi **la
fenêtre que l’employé a devant lui** : son titre, ses boutons et ses champs tels qu’affichés (jamais ce qui est
saisi dedans), et le texte d’un message d’erreur ou d’avertissement ; « je mets quoi dans cette fenêtre ? » ou
« c’est quoi ce message ? » obtiennent une réponse qui s’y rapporte. Sans fenêtre ouverte, il reprend sa place
habituelle, sous les messages furtifs de l’écran.

**L’assistant exécute des retouches sur un emballage** (v0.61.0, demande du 30/11/2026 : « est-ce que l’assistant
peut exécuter une procédure pour moi des fois ? … vas-y »). Ce jour-là il avait buté trois fois sur un geste qu’il
savait expliquer sans pouvoir le faire. Dans le Studio emballage, il prépare désormais trois retouches du design
ouvert, que l’employé **confirme d’un clic** comme les autres actions :

- **Le fond des faces** : mettre une face, plusieurs ou toutes sur « Automatique » (l’image de fond du design),
  « Image de fond » ou « Blanc » — puis **le PDF est recomposé tout seul**, pour voir le résultat dans Aperçu imprimé.
  « Remets l’image de fond sur toutes les faces » suffit.
- **La couleur d’un texte** d’une face (nom du produit, accroche, caractéristiques, avertissements, contact, texte
  libre) : « mets le nom du dessus de la même couleur que la face avant ».
- **Le logo d’un autre design** : sur les faces citées, le logo que l’autre design montre sur ces mêmes faces ; sans
  face citée, le logo principal. « Sur la face avant, le même logo que le design double. »

Depuis la v0.61.1 (retour du 30/11/2026 : « il m’a conseillé la palette mais je ne la trouve pas ») :

- il dit **où est la palette** : étape 3, tout en bas, dans le volet replié « Création assistée par IA
  (facultatif) » — champ **Palette (hex)** et bouton **＋ Couleur / pipette** ;
- il **lit les couleurs à disposition** : la palette du design, et les couleurs dominantes de chaque logo (par
  face), de l’image de fond et de la photo du produit — « le bleu de mon logo » devient un code qu’il peut reprendre
  (les nuances voisines sont regroupées, le blanc écarté ; approximatif pour une photo ou un dégradé) ;
- **la couleur d’un texte** se change sur une face, plusieurs ou toutes à la fois (« mets le nom du produit en
  #1e5a8a sur toutes les faces ») ;
- quatrième retouche, **ajouter des couleurs à la palette** du design (« ajoute le bleu du logo de la face avant à
  la palette ») : elles se proposent ensuite en pastilles à côté de **Couleur**, dans les réglages d’un texte.

Depuis la v0.61.2 (retour du 30/11/2026 : « le chatbot m’a donné un truc que je ne trouve pas » — il envoyait vers
« Améliorer la résolution » un employé dont la photo était un dessin vectoriel), l’assistant reçoit pour le logo, la
photo et l’image de fond : le fichier, sa nature (pixels ou vectoriel), **les boutons que la fenêtre « Modifier
l’image » affiche réellement pour cette image**, les autres versions gardées en Médiathèque, et ce que le dernier
PDF a mesuré de la résolution. Il ne cite que ces boutons ; un test vérifie que la liste reste celle de l’écran.

La carte dit ce qui change **face par face, avec la valeur d’avant** (« Dessus : Blanc → Automatique », « bleu très
foncé #113c5f → bleu foncé #245c89 »). Une face copiée renvoie à sa face d’origine pour la couleur et le logo (les
deux changent), jamais pour le fond. Si rien ne change, l’assistant le dit au lieu de préparer une carte. L’ancien
logo reste dans la Médiathèque. Tout le reste — déplacer un élément, changer une police, un texte, une image — reste
expliqué, pas exécuté.

Comme pour les autres actions, le modèle n’écrit rien : au clic, le serveur recalcule la retouche sur le design tel
qu’il est à cet instant et l’enregistre par la fonction d’enregistrement de l’écran, avec les droits de l’employé.

**L’assistant explique le fond d’un emballage** (v0.60.4, retour du 30/11/2026 : à « pourquoi dans Édition je ne
vois pas l’image de fond ? », il avait d’abord répondu sur la couleur d’un texte, sujet de la question d’avant, puis
vaguement). Il reçoit maintenant, avec le bilan du design, le fond face par face : le réglage **Fond de cette face**
de chaque face (« Automatique », « Image de fond », « Couleur », « Blanc »), les faces où l’image de fond du design
est réellement imprimée, et pourquoi pas ailleurs. Il sait que ce réglage passe devant l’image de fond du design,
qu’il se fait face par face même sur une face copiée (une copie reprend les éléments, pas le fond), et que **la vue
Édition ne dessine pas l’image de fond du design** : elle se voit dans **Aperçu imprimé**, PDF créé ou actualisé.
Il répond à la dernière phrase de l’employé, sans revenir à sa propre question précédente. Quand l’employé répond
« c’est déjà le cas » (v0.60.5), il ne suppose plus un défaut d’enregistrement : il dit ce qui est enregistré, que le
« fond automatique » de la colonne de gauche parle de la couleur du design et non des faces, et que **Aperçu imprimé**
montre le dernier PDF créé, à actualiser.

**Le coût de l’assistant s’ajoute à celui du document ouvert** (v0.60.2, demande du 30/11/2026 : « le coût de
l’assistant s’ajoute au coût du design dans lequel il fonctionne »). Une question posée devant un design ouvert est
comptée dans « Coût IA de ce design » (le total affiché en haut du studio suit, sans recharger) ; devant un dossier
produit, dans « Total du dossier », avec une ligne « Questions à l’assistant » par jour dans le coût par génération.
Sans document ouvert (liste), la question reste dans la seule dépense générale de l’assistant. Dans tous les cas
elle compte dans le budget mensuel de l’assistant et dans le journal sous « Assistant — … ».
Hors ces actions et retouches, l’assistant ne modifie rien à la place de l’employé : il dit où cliquer.

**L’assistant guide la fabrication des fiches techniques** (v0.64.0, demande du 30/11/2026) : dans Documents produit
IA, il suit une méthode en sept étapes pour les produits à variantes, sait à quelle étape en est le dossier ouvert, et
prépare l’action de cette étape — voir « La méthode : une fiche technique à variantes, étape par étape », dans la
section Documents produit IA. Nouvelles actions : lire les photos des variantes, essai sur deux ou trois variantes,
valider les fiches prêtes, réécrire une rubrique, répondre à un point à vérifier ; une consigne peut être dictée au
lancement d’une rédaction.

**Ce qui protège** :

- L’assistant n’a **aucun moyen d’écrire**. Ses outils lisent, affichent un bouton ou préparent une action. Une
  action préparée est gardée dix minutes sur le serveur, liée à l’utilisateur ; le clic sur **Confirmer** appelle la
  même fonction que le bouton de l’écran, avec ses contrôles (traitement déjà en cours, points à vérifier, plafond,
  dimensions manquantes…). Un « oui » écrit dans la discussion ne confirme rien, et une confirmation ne sert qu’une fois.
- Il ne voit **que ce que l’employé a le droit de voir** : chaque lecture passe par les droits du compte connecté.
  Il faut pouvoir ouvrir l’outil pour lui parler.
- **Coût borné** : un modèle économique imposé (jamais le modèle général), cinq appels au plus par question,
  réponses courtes, limites par employé et budget mensuel propre. Mesuré le 29/11/2026 sur le dev : 0,0003 à
  0,0012 USD par question (un dixième de centime au plus), réponse en 2 à 5 secondes.
- La clé OpenAI ne quitte pas le serveur ; le journal ne garde ni les questions ni les réponses, seulement les
  compteurs.

**Comment il sait** : une notice par outil, courte, part à chaque question (`aquaworld_ia/assistant/notices/`), avec
l’état relu de l’écran. Pour le détail, il cherche lui-même dans ce README (les sections de l’outil, sans les parties
pour développeurs). C’est pourquoi **documenter une évolution ici suffit à la lui apprendre** — voir « Tenir
l’assistant à jour » ci-dessous.

**Organisation du code** :

- `assistant/api.py` : les quatre routes (état, question, confirmation, annulation).
- `assistant/plan.py` : la mise en page d’un emballage décrite face par face, et les différences entre faces (pur).
- `assistant/recherche.py` : retrouver un design, un dossier ou un article par des mots, et de quoi proposer (pur).
- `assistant/retouches.py` : ce qu’une retouche écrit et ce qu’elle change, face par face (pur).
- `assistant/methode.py` : la méthode des fiches techniques, l’étape où en est un dossier, l’essai de variantes (pur).
- `assistant/textes_emballage.py` : les textes imprimés lus, et la taille des caractéristiques mesurée comme le PDF.
- `assistant/moteur.py` : la conversation et ses bornes (pur, testé avec des réponses simulées).
- `assistant/outils.py`, `lecture.py`, `actions.py` : les outils décrits au modèle, les lectures, les actions à confirmer.
- `assistant/guide.py`, `notices/`, `couverture.py` : ce qu’il sait, et le registre qui l’oblige à suivre les écrans.
- `assistant/limites.py` : réglages, fréquence, budget. `ia/chat.py` (`chat_outils`) : l’appel au modèle, journalisé.
- `public/js/assistant_outils.js` : le panneau, inclus par les deux pages.

Ajouter un assistant à un autre écran : une entrée dans `ESPACES` (`assistant/guide.py`), sa notice, ses outils et
ses actions, sa fonctionnalité dans le Journal IA, et le branchement du panneau dans la page.

## Développement

```
bench --site <site> install-app aquaworld_ia
# Fonctions pures, sans site ni appel IA (les tests qui demandent un site sont ignorés) — depuis le dossier de l’app :
../../env/bin/python -m unittest discover -s aquaworld_ia/tests -t .
# Avec un site JETABLE seulement : `bench run-tests` réinitialise des données (prix d’articles) du site visé.
bench --site <site de test> run-tests --app aquaworld_ia
node --test aquaworld_ia/tests/test_studio_emballage.js  # depuis le dossier de l’app
```

Aucun DocType en fixtures : langues et pictogrammes sont semés (idempotents) par
`aquaworld_ia.install.after_migrate`.

### Tenir l’assistant à jour

Règle du projet (demande du 29/11/2026 : « à chaque fois que je corrige ou j’améliore une fonctionnalité, le chatbot
s’actualise ») : **une correction ou une amélioration de Documents produit IA ou du Studio emballage n’est terminée
que lorsque l’assistant la connaît.** À chaque évolution d’un de ces écrans :

1. **Décrire l’évolution dans ce README**, dans la section de l’outil, en mots d’utilisateur (où cliquer, ce qui se
   passe). L’assistant y cherche le détail : c’est sa bibliothèque, lue à chaque question, sans rien redéployer d’autre.
2. **Corriger la notice** `aquaworld_ia/assistant/notices/<outil>.md` si l’évolution change une étape, un bouton, une
   règle ou ce qui coûte. Elle reste courte (elle part à chaque question) : le détail va dans le README.
3. **Classer toute nouvelle fonction de l’écran** dans `aquaworld_ia/assistant/couverture.py`, et se demander si
   l’assistant doit la lire (`lecture.py`) ou pouvoir la préparer (`actions.py`).
4. **À chaque changement de version**, relire les deux notices puis reporter la version dans `NOTICES_RELUES_POUR`.

Les tests le rappellent (`tests/test_assistant_notices.py`) : ils échouent si un bouton cité par une notice n’existe
plus dans l’écran (renommé, supprimé), si une fonction de l’écran n’est pas classée, ou si les notices n’ont pas été
relues pour la version en cours. Deux pièges vus en écrivant le panneau : un fichier inclus dans le script d’une page
ne doit jamais citer la directive d’inclusion de Frappe, même en commentaire (la page entière ne charge plus), ni
exiger le Desk à son chargement (les tests Node des pages le chargent sans navigateur).

Essayer l’assistant sans navigateur, sur un site de développement (appels réels, une fraction de centime) : appeler
`aquaworld_ia.assistant.api.demander(espace, question, ecran=…)` depuis une console, connecté comme un employé.

## Documents produit IA

Dans l’onglet **Aquaworld IA**, le raccourci **Documents produit IA** ouvre le générateur.
La partie **Réglages** donne accès aux **En-têtes des documents**, aux réglages IA et aux
langues. Le formulaire **Aquaworld IA Réglages** comporte aussi une section pour créer ou
gérer les en-têtes et ouvrir le générateur.

Depuis une fiche Article, ouvrir **Aquaworld IA → Documents produit IA**, ou la section
**Documents produit**. La page `/app/documents-produit` regroupe les dossiers.
Un dossier appartient à l'article parent et définit les variantes couvertes, les sources
(PDF ou photos de pages) et les illustrations. Les manuels existants et les pièces jointes
aux articles peuvent être réutilisés. Une page de PDF peut devenir une illustration.

Si un traitement échoue, le suivi indique la raison ou, à défaut, le type d’erreur et l’action interrompue.
En cas de `PermissionError`, faites vérifier les droits du compte qui a lancé l’action avant de la relancer.
Les versions déjà enregistrées restent disponibles.

### Choisir un format de fiche

La bibliothèque démarre avec **Fiche détaillée** et **Fiche 1 page**. Lors de la migration, elle reprend
les réglages de présentation communs, l’en-tête et les catégories du site. Relancer le patch conserve les formats
déjà présents, y compris les versions modifiées ou désactivées.

Dans **Présenter**, choisissez un **Format de fiche**, puis **Comparer et appliquer…**. Enregistrez vos
modifications en cours avant de comparer. Lisez les différences avant de confirmer. L’assistant peut aussi
préparer ce changement pour confirmation. Cette opération est gratuite et ne lance aucune rédaction.

Le format fixe le modèle de page, la présentation, le plan des rubriques, les catégories de caractéristiques,
les règles de rédaction et l’en-tête. Les catégories et l’en-tête sont communs au manuel. Son plan et sa disposition
restent indépendants. Les consignes du produit et de ses variantes, les sources, les photos et le lien du QR
sont conservés. Actualisez d’abord la fiche mère, puis ses variantes. La variante modèle reste protégée.
Les fiches déjà enregistrées gardent leur version du format. Vous pouvez ajuster la présentation du dossier.
La page signale les écarts enregistrés et les nouvelles versions disponibles.

Un responsable **System Manager** peut choisir dans **Aquaworld IA Réglages** le **Format de fiche des nouveaux
dossiers**. Le choix reste fixé à la version indiquée jusqu’à son remplacement. Si ce champ est vide, la présentation
de base habituelle s’applique. Aucun dossier existant ne reçoit automatiquement de format.

### Préparer un manuel de gamme avec le MCP Articles

Sur un article publié, le circuit direct permet à l’agent de rédiger un **Manuel d’utilisation** de Document Produit,
sans ouvrir de session Articles et sans utiliser l’IA du site. L’outil Manuel Article reste séparé.
Indiquez `type_document="Manuel d'utilisation"` sur chaque outil qui accepte ce paramètre. Le défaut reste
`Fiche technique`. L’écran du studio garde ses commandes de rédaction et de traduction par l’IA du site.

1. Lire `dossier_redaction` sur le code parent, puis les photos et pages avec `voir_media_fiche`.
   Pour un exemple, chercher avec `documents_produit(validees=1)` puis `lire_document_produit(exemple=1)`.
   Reprendre uniquement la présentation de l’exemple.
2. Choisir dans `formats_fiche` ou créer avec `enregistrer_format_fiche`. Le format de départ reprend la
   mise en page de base du manuel et propose Présentation, Sécurité, Installation, Mise en service, Utilisation,
   Entretien et Dépannage. Comparer puis appliquer avec `preparer_dossier_produit`, en fournissant
   `valeurs.format_manuel` seul et `modifie_le` pour un dossier existant. Cette opération conserve le plan de la
   fiche, les photos, le QR, l’en-tête et les catégories. Le manuel a une seule présentation, sur autant de pages
   que nécessaire. Les versions existantes gardent leur format.
3. Rédiger un seul manuel pour la gamme avec `enregistrer_fiches(code, contenu)`. Une étape limitée à un modèle
   porte son code dans `sections[].article`. Répéter la rubrique pour chaque modèle concerné. Dans `image`,
   indiquer une illustration du dossier telle que `I1` ou une page sélectionnée telle que `S1 p.3`.
   Une photo ou un scan sans texte peut illustrer une étape. Il ne justifie aucune consigne.
4. Dans `source`, citer une page lisible du fournisseur, `Article REF` ou `Consignes`. Conserver les mesures
   avec leurs unités. Pour les instructions sensibles, notamment installation, électricité, pression, produits
   chimiques et entretien, reprendre les phrases complètes de la source. Placer les instructions dans les rubriques.
   Sans manuel fournisseur lisible, demander une consigne écrite de l’entreprise dans le dossier, la reprendre
   et la citer. L’agent peut garder un brouillon en attendant. Le serveur compare les textes et les valeurs.
   La pertinence d’une source et le sens des étapes restent à relire.
5. Contrôler `apercu_fiche`, corriger avec `precedente`, enregistrer avec `appliquer=1`, puis relire toutes les
   pages de la version enregistrée avant `valider_fiches`. Fournir son empreinte et le type manuel.
   Les constats bloquants, les points ouverts et une version dépassée empêchent la validation.

### Traduire une fiche ou un manuel avec le MCP Articles

Partir du dernier français validé à jour. Lire son `contenu` complet avec `lire_document_produit`.
Traduire les textes libres et les libellés, en gardant la structure, les lignes, les sous-titres introduits par
`##`, les tableaux, les références, les marques, les nombres, les unités, les sources et les images.
Garder mot pour mot les lignes d’avertissement et le texte des rubriques de sécurité. Le contrôle automatique
ne juge pas la qualité linguistique de la traduction.

Donner à `apercu_fiche` puis à `enregistrer_fiches` le code parent, le type, `source_fr` (nom de la version
française), `langue` (par exemple `en` ou `ar`) et `contenu` traduit. La variante éventuelle vient du français.
Corriger en fournissant aussi `precedente` pour la langue cible. Vérifier le sens de lecture et les polices
sur la version enregistrée avec `apercu_fiche(document, modele="actuel")`, puis la valider avec sa propre
empreinte. Une nouvelle rédaction française impose de repartir de la nouvelle source. Le PDF de la traduction
se télécharge sur sa version. Le PDF joint à l’article de variante reste celui du français.

### Comprendre un refus de validation

Dans **Relire et produire**, ouvrez la version à vérifier. Le bandeau distingue les points à vérifier,
les constats bloquants et les avertissements. La fiche détaille l’emplacement, la valeur, la source,
la raison et la correction proposée. Dépliez **Constats levés** pour les justifications retenues.
Enregistrez vos changements avant de relire les contrôles. Résoudre un point ne lève aucun constat.

Les points ouverts empêchent toujours la validation. À l’écran, les constats bloquants empêchent aussi
de valider les rédactions de l’agent. Pour les autres rédactions, les constats restent indicatifs à l’écran.
Par le MCP, les constats bloquants empêchent toute validation. Une confirmation de plus de douze mois
avec une date connue et une valeur inchangée donne un avertissement, conservé dans le commentaire
de validation. L’âge seul ne périme pas la donnée.

L’outil de lecture `diagnostiquer_fiche` fournit les mêmes contrôles pour un `document` ou pour la dernière
version française d’un `code`. Précisez `type_document` pour un manuel. Les constats portent aussi
`gravite`, `cause`, `libelle_endroit` et `source_citee`. Les compteurs et le résumé par code portent sur
toute la version. `pret_a_valider` signale que les contrôles et les points sont en ordre. La relecture
des pages, les droits et la vérification finale de l’empreinte restent indispensables.

Chaque constat ouvert indique dans `issues` les appels possibles, leurs arguments connus et les champs
à compléter. Relisez le contenu complet avant correction. Pour une confirmation, posez la `question`
à la personne et attendez sa réponse. Les points à vérifier ont leur propre liste `issues_points`.
Un brouillon peut être enregistré avec des constats. Le message indique les nombres par code et renvoie
au diagnostic. La validation reste bloquée tant que ces constats ne sont pas résolus.

### Actualiser une fiche et conserver les corrections des variantes

Dans **Relire et produire**, consultez la raison du changement. La fiche distingue les données techniques,
les sources et justifications, les photos et légendes, la mise en page et la sélection des variantes.
Les dates des pièces jointes et le nom de la ligne Fichier ne changent plus le diagnostic. Une légende
saisie, l’ordre des vues et le contenu du fichier comptent toujours.

- **Présentation à actualiser**. Refaire le PDF reprend les réglages, les vues et les légendes de la fiche mère
  sans nouvelle rédaction. Relisez le nouveau brouillon et son aperçu avant de valider. Les contrôles sont
  recalculés, y compris les nombres d’une légende et les limites de pages du format.
- **Données à relire**. Vérifiez les lignes signalées dans le dossier de rédaction, leurs références et les
  nombres de gamme recalculés. Changer les photos ne règle aucun écart technique.
- **Rattachement**. Un brouillon plus récent de la mère laisse en place la dernière référence validée.
  Une nouvelle mère validée avec le même texte permet une reprise sans rédaction des variantes.
  Le rattachement doit être fait avant de valider une variante sur la nouvelle mère.
- **Lignes communes**. La synchronisation compare chaque fiche à sa mère d’origine, y compris pour
  les anciens brouillons dont la portée est vide. Elle reprend les lignes communes de la nouvelle mère,
  conserve les ajouts, les adaptations et les retraits propres à chaque modèle. Si la mère a changé une
  ligne adaptée, relisez l’avertissement et les deux textes. Une mère d’origine illisible empêche la reprise.
- **Spécificités**. Une nouvelle description technique de la variante, une observation corrigée, un changement
  de modèle ou de consignes des variantes demandent de relire et rédiger ces spécificités. La variante choisie
  comme modèle reste protégée.

Une ligne reprise avec son intitulé, son texte et sa source garde les justifications et confirmations
applicables de la mère validée. Une adaptation remplace la ligne commune. En cas de `contradiction_mere`,
citez les données de l’article de la variante, faites confirmer la ligne pour cette référence, ou rétablissez
la ligne commune. Une confirmation ordinaire ne couvre aucun sigle de conformité.

Dans les adaptations d’une variante, **Fiche du produit** et les anciens numéros des fiches mères du
même dossier renvoient à la mère validée de rattachement. La synchronisation remplace ces numéros par le
libellé stable. La même rubrique garde ses mesures communes. Justifiez chaque nombre ajouté pour la variante.
Une mention de conformité ne change ni d’objet ni de portée. **Connaissances générales** entraîne un
avertissement `connaissances_generales` à relire et ne justifie aucun nombre ni sigle.

Le serveur conserve les cinq empreintes dans `Document Produit.empreintes_domaines`. La migration du schéma
ajoute ce champ en lecture seule. La lecture des anciennes versions le calcule depuis les deux JSON archivés.
Les fonctions Python `actualisation.actualiser_fiche` et `synchronisation.synchroniser_variantes` simulent par
défaut. Avec `appliquer=1`, elles enregistrent seulement les changements dans de nouveaux brouillons, sans
appel IA, validation ni production de PDF. Le MCP les propose sur le circuit direct.

### Valider une gamme avec le MCP Articles

Dans Articles 2.5.0 et le combiné DEV 1.5.0, les fiches françaises d’un produit déjà publié se traitent
sans session ni IA du site. Une demande de validation de la gamme suffit. L’agent peut suivre les appels
proposés dans `suite`. Pour les manuels et les traductions, garder la validation individuelle.

1. Lire `dossier_redaction(code="AP-M")`, puis `diagnostiquer_fiche(code="AP-M")`.
   Inspecter les photos et la portée des déclarations de conformité.
2. Essayer `actualiser_fiche(code="AP-M", domaines=["photos","legendes","presentation"], appliquer=0)`.
   On peut aussi donner `document` seul pour désigner la dernière mère, ou omettre les domaines.
   `mise_en_page` désigne la présentation. `donnees` indique les lignes à revoir.
   Une réponse comme `{"domaines_repris":["photos"],"suivant":"actualiser_fiche"}` invite à appliquer avec
   `appliquer=1`. Une version périmée demande de relire la dernière fiche. Pour les données techniques,
   utiliser `enregistrer_fiches` avec le texte complet et la version précédente.
3. Poser les questions nécessaires en une fois. Après réponse, grouper les confirmations via
   `confirmer_fiche`. Relire `apercu_fiche(document, modele="actuel")` et appeler
   `valider_fiches(document, empreinte)` pour la mère. Une modification de présentation crée aussi un
   brouillon à valider avant la synchronisation.
   Si une variante répond `mere_non_validee` à cause d’une mère plus récente, laissez ses lignes en place.
   Ouvrez le diagnostic de la mère proposé dans `suite`, traitez ses blocages, validez-la puis synchronisez.
   Les outils de lot indiquent la version et les contrôles de la mère dans `mere_en_attente`. Même avec
   `appliquer=1`, aucune variante de l’ancienne mère n’est synchronisée ou validée pendant cette attente.
4. Essayer `synchroniser_variantes(code="AP-M", variantes=[], appliquer=0)`. La liste vide prend les
   références cochées. On peut préciser des codes et limiter `domaines` à `rattachement`, `commune`,
   `specificites`, `photos`, `legendes` ou `mise_en_page`. Exemple de résultat
   `{"classes":{"commune":44,"specificites":1},"a_rediger":["V1"]}`. Contrôler les lignes gardées et les
   contradictions avant d’appliquer. Sans mère validée, le serveur refuse la reprise. Au-delà de 50 variantes,
   l’écriture part en file. Rédiger seulement les variantes absentes ou à réécrire avec `enregistrer_fiches`.
5. Appeler `valider_fiches_lot(code="AP-M", toutes=1, appliquer=0)` pour les dernières variantes.
   Exemple de lancement `{"lot":"L1","etat":"En attente","suivant":"suivre_lot_fiches"}`. Au terme de la
   simulation, lire les aperçus contrôlés par le serveur, les refus et les avertissements. Relancer avec la
   même sélection, `appliquer=1` et le `jeton_lot` rendu. Un jeton manquant ou inconnu empêche le départ.
   Une fiche remplacée ou un aperçu modifié est refusé individuellement. Les autres validations continuent.
   Chacune produit le PDF privé et un commentaire avec le lot, la date et le compte.
6. Si un changement du moteur le justifie, essayer `regenerer_pdf_lot(documents=["F1","F2"], appliquer=0)`,
   puis appliquer pour remplacer les PDF modifiés. Le rendu utilise le contexte enregistré de chaque version.
   Une image absente ou une erreur de composition est signalée par fiche. Exemple après suivi
   `{"totaux":{"régénéré":1,"inchangé":1}}`. Pour ces deux outils, fournir soit des versions d’un même dossier,
   soit le code et une liste `variantes`, soit le code et `toutes=1`. Cette dernière option inclut aussi la mère
   pour la régénération. Pour valider la mère dans un lot, la désigner explicitement dans `documents`.
7. Après chaque lancement, appeler `suivre_lot_fiches(lot="L1")` ou donner le code seul pour le dernier lot.
   Exemple `{"etat":"Terminé","progression":100,"totaux":{"validé":44,"refusé":1},"suivant":"diagnostiquer_fiche"}`.
   Lire `documents`, `echecs` et leurs `issue`. Signaler les statuts, raisons et liens privés. Le rapport reste
   accessible au compte demandeur sous ses droits actuels. Un autre compte reçoit un refus.

Les compositions en lot sont différées, y compris les simulations. Seuls le suivi du dossier et le rapport
technique sont enregistrés en simulation. Un traitement à la fois par dossier. Une relance avec les mêmes
arguments reprend les échecs sans doubler les versions validées. Après une correction, simuler à nouveau.
La migration ajoute `Rapport Lot Fiches`, sans patch de données. Le rapport disparaît avec le dossier.

### Confirmer une donnée de l’entreprise

Dans **Relire et produire**, enregistrez vos modifications puis ouvrez le dernier brouillon français.
Pour une source inconnue, un nombre absent ou une confirmation périmée dans une rubrique ou une
caractéristique, **Confirmer cette ligne** affiche le texte et sa portée. Vérifiez toute la ligne et
indiquez la justification. Une nouvelle version cite la confirmation. Le dossier garde le texte, la portée,
votre nom, la date et les confirmations remplacées. Un changement de valeur exige une nouvelle preuve.
Pour une mention de conformité sans preuve, confirmez séparément chaque sigle. Indiquez si la déclaration
de l’entreprise concerne le produit complet, un composant nommé dans le texte ou la seule définition du sigle.
Aucun certificat PDF n’est exigé. Une définition ne couvre que sa propre ligne. Une confirmation ordinaire,
une consigne, une image ou sa légende ne justifient aucune conformité. La déclaration reste liée au texte et
à la portée de la ligne. Les variantes héritent d’une ligne commune inchangée et de sa référence. Une réponse
propre à une variante reste limitée à celle-ci. Le journal ne rajoute rien au PDF.

Toute personne disposant du droit d’écriture du dossier peut confirmer à l’écran.
Les comptes techniques sont exclus de ce bouton. Les références manuelles
historiques sont reprises des versions validées par une personne. Sans trace de validation datée,
l’auteur et la date restent « inconnu (avant le suivi) ». Une simple saisie de libellé ne crée aucune preuve.

Ouvrez **Confirmations du dossier** sous les contrôles pour relire les lignes en vigueur et remplacées.
La liste indique la portée, le document, la personne ou le compte, la date, l’origine et les éventuels
sigle et objet. Dépliez **Texte confirmé et justification** sur la ligne voulue, y compris au téléphone.
Dans les légendes, le nom d’une photo du dossier avec ou sans extension sert d’identifiant.
Ses chiffres ne prouvent aucune valeur technique. Les valeurs ajoutées à la légende restent contrôlées.
Le commentaire de validation indique le nombre de lignes confirmées et les origines, sans citer les paroles.
Les confirmations ne se suppriment pas isolément. La suppression du dossier emporte son journal.

Dans le circuit direct, demandez à l’agent de vous présenter les lignes et les valeurs avant de répondre.
Il peut consigner votre réponse exacte avec `confirmer_fiche` pour ces seules lignes, sur le dernier
brouillon français. Un accord général vaut uniquement pour les lignes énumérées. La simulation ne change
rien. Une application groupée crée une seule version, à relire avant validation. Les rubriques du manuel
sont admises, ses autres champs et les traductions sont exclus.

### Préparer une fiche avec le MCP Articles

Quand le responsable active le circuit direct, les fiches portent sur des articles déjà publiés.
Leur préparation, leur rédaction et leur validation ont lieu sur la source publiée, sans session Articles.
Le compte doit avoir les droits requis sur le dossier et les versions, ainsi que l’écriture sur la variante
pour y joindre le PDF. Les articles, leurs photos et leurs tarifs suivent toujours leur propre circuit de revue.
L’IA payante du site exige une demande expresse et `ia_du_site=1`, y compris pour les variantes.

L’agent peut rédiger lui-même la première fiche française et ses corrections avec
`enregistrer_fiches(code, contenu)`. L’aperçu indique la version précédente et le contenu normalisé.
Pour enregistrer un brouillon, passer `appliquer=1` et, en cas de correction, `precedente` avec le nom
de la version relue. Un renvoi identique réutilise la version. Le dossier peut être créé avec la première fiche.
L’auteur et le compte sont conservés sans changer le calcul d’actualisation. La rédaction automatique par lot
protège cette fiche comme une correction humaine. L’enregistrement est réservé au circuit direct des fiches.

L’aperçu de chaque composition française et `enregistrer_fiches` donnent les `constats` du serveur.
Pour chaque écart, lire `code`, `endroit` (indices depuis zéro), `valeur`, `raison` et `solution`.
Les contrôles portent sur le contenu final, y compris les légendes, points clés, tableaux et graphes.
Vérifier le plan et le format du dossier, puis le nombre de pages réel dans l’aperçu.
Une donnée de variante vaut pour cette variante seule. Le modèle et les règles de présentation
ne justifient aucun chiffre. Une consigne ne prouve aucune certification.

Dans « Gamme et configurations », le serveur accepte le nombre de variantes, le nombre de choix de chaque
axe et les bornes des attributs numériques calculés par `dossier_redaction.gamme`. Par exemple, il relève
le minimum et le maximum des étapes dans les configurations. Pour employer ces chiffres dans une rubrique
ou une caractéristique, citer `Calcul ERPNext`. Une valeur saisie dans le tableau de la fiche ne modifie
aucun calcul. Les numéros de liste ou d’étape et les noms de fichiers ne fournissent aucune valeur technique.
Le serveur reconnaît les références par les codes du dossier, des articles, des fournisseurs et des fabricants
présents dans les données. Il les écarte aussi des preuves. Les autres nombres restent contrôlés, y compris
dans « IP65 » ou « AC220V ». Un article indiquant « AC220V » peut justifier « 220 V ».
Dans « Étape 3 — prévoir 5 étapes », il faut toujours justifier 5.

Indiquer dans `source` la référence exacte, par exemple `Article F-B`, `S1 p.3`, `Consignes` ou
`Consignes variantes`. Séparer plusieurs sources par un point-virgule. Utiliser uniquement des consignes
données par l’entreprise. Ne pas écrire soi-même une consigne pour justifier une hypothèse.
Pour lever un constat chiffré sans changer le texte, joindre `justifications` à la fiche ou à la variante,
par exemple `[{"endroit":"resume","valeur":"45","source":"S1 p.3","raison":"Puissance moteur"}]`.
Le serveur vérifie la portée et cherche la valeur dans la source citée. Il conserve les levées motivées
dans le contexte de la version, séparément des points modifiables. Une page sans texte ne peut pas justifier
un chiffre. Demander à l’entreprise une confirmation écrite de la valeur avec sa page puis citer cette consigne.
Les constats sont recalculés à la relecture et à la validation. Vider les points ne suffit pas.
Ces contrôles de présence ne vérifient ni le sens des phrases ni la correspondance des unités.

Pour les variantes, donner le code parent et `variantes` par paquets de 1 à 50. Chaque entrée contient
`code`, éventuellement `precedente`, et soit `contenu` complet, soit `specificites` avec les seuls changements.
Par exemple, `{"code":"F-B","specificites":{"resume":"Filtre bleu","specificites":"Cuve bleue"}}`.
Les rubriques adaptées et les caractéristiques reprennent les noms de la mère. Les autres sont héritées.
La variante choisie comme modèle est protégée. Lire les photos avec `voir_media_fiche` avant la rédaction.
Les erreurs sont indiquées par variante. Les PDF des brouillons enregistrés partent en file après l’écriture.
Retrouver les versions dans `suivre_documents_produit`. Renvoyer le même lot réessaie les PDF manquants.

Pour valider une fiche individuellement, parcourir toutes les pages de `apercu_fiche(document, modele="actuel")` sans remplacer le contenu.
Donner à `valider_fiches(document, empreinte)` le nom de cette dernière version enregistrée et son `empreinte`,
distincte de l’empreinte de pagination. Le serveur vérifie la présentation et les images, les points à vérifier,
les sources et les constats sur le PDF définitif. Un refus demande de corriger puis de relire. Le commentaire
de la version garde le compte de l’agent, la date et l’empreinte. Chaque appel valide une seule fiche.
Le PDF validé de la variante devient une pièce jointe privée de son article. En cas de coupure, relire la version
et reprendre uniquement celles qui restent en brouillon.

Valider la mère avant ses variantes. Si vous avez préparé les variantes pendant que la mère était encore
en brouillon, reprendre les codes concernés avec `enregistrer_fiches(code, variantes=[{"code":"F-B","reprendre":1}], appliquer=1)`.
Si seul le statut de la mère a changé, le serveur crée une version avec le même texte et les mêmes justifications.
Seul le rappel automatique de validation de la mère disparaît. Relire le nouvel aperçu. Toute autre modification
demande une actualisation. Pour une variante déjà à jour, la reprise réessaie uniquement le PDF manquant.

Pour une gamme entière, lire `dossier_redaction(code, limite=10)` puis reprendre `debut_suivant` dans
`debut` avec `commun=0`. La partie commune et la fiche mère se lisent une seule fois.
Les paquets de variantes distinctes peuvent partir ensemble. Une seconde écriture simultanée sur la même
variante est refusée. Attendre la fin de tout traitement lancé depuis l’écran. Un seul travailleur de fond
compose les PDF demandés sur le site, par groupes de trois. Une fiche enregistrée peut donc attendre son PDF.

Avec `suivre_documents_produit(dossiers=["…"], gamme=1)`, lire le tableau, `reste`, les `constats` regroupés et
les `ecarts` à examiner entre fiches. Les différences de rubriques et de lignes peuvent être voulues.
Pour les attributs, comparer chaque fiche aux valeurs de son propre article. Les refus avant création sont
mémorisés sept jours dans le cache. Les échecs de PDF restent sur les versions concernées.
Pour ne reprendre que les PDF manquants, donner à `enregistrer_fiches` les entrées
`{"code":"F-B","reprendre":1}` avec `appliquer=1`. Une version périmée demande une nouvelle rédaction.
Comparer les premières pages de 1 à 12 PDF prêts avec `apercu_fiche(planche=["…","…"])`.
La planche ne remplace pas la relecture des pages complètes.

Consultez `formats_fiche()` puis `formats_fiche(identifiant=…)`. Avec `anciennes_versions=1`, retrouvez
les dernières fiches et les dernières validées encore sur une révision antérieure, par produit, variante et langue.
Pour créer un format, donnez à `enregistrer_format_fiche` des `valeurs` dont le nom, avec éventuellement le
`document` d’une fiche validée pour reprendre sa forme. Pour modifier, donnez plutôt `precedente` et les champs
à remplacer. Le nom reste stable. La mise en page fournie remplace la précédente. Un format voisin est signalé
avant toute création. Réutilisez-le ou indiquez son identifiant dans `distinct_de` si la différence est voulue.
Un doublon exact reste refusé. Un nouveau dessin de page nécessite du code.

Un format de fiche accepte aussi `mise_en_page_variantes`. Fournissez une disposition complète,
ou `null` pour reprendre la fiche mère. Les deux dispositions sont enregistrées dans la même version
du format. Le format retire les adresses et légendes de QR et les choix propres aux fichiers.
À l’application, chaque disposition retrouve ceux du dossier. La première disposition distincte
reprend ceux de la mère. Un format sans disposition de variantes rétablit l’héritage.
La comparaison indique ce changement avant la confirmation. Le manuel reste indépendant.

Pour choisir un format, utilisez `preparer_dossier_produit` avec le code et `valeurs={"format_fiche": "…"}`
seul. L’écriture et l’application proposent un aperçu par défaut. Pour enregistrer, passez `appliquer=1` et,
pour un dossier existant, le `modifie_le` de la comparaison. Les modifications de la bibliothèque nécessitent
le circuit d’écriture directe des fiches. Elles ne sont pas publiables depuis une copie Articles.
`dossier_redaction` indique le format appliqué, les règles et les écarts. `apercu_fiche` contrôle les rubriques
et leur ordre, les catégories, la présentation, le modèle réellement utilisé et le nombre de pages. La fiche
détaillée accepte plusieurs pages. Le modèle 1 page exige une page unique.

Dans le connecteur Articles, `dossier_redaction(code)` accepte la référence du produit ou d’une variante.
Il montre les données de l’article, les variantes (50 par page, y compris celles hors sélection), les consignes,
le plan, les catégories, la présentation et la dernière fiche par langue et par référence avec son état.
Reprendre `debut_suivant` dans `debut` jusqu’à la fin. Les règles sont celles de la rédaction de l’écran.
Le champ `schema` décrit le contenu JSON attendu. Sans dossier, les choix initiaux sont calculés en mémoire.
Cette consultation ne crée rien et ne consomme aucun crédit IA du site.

Avec `voir_media_fiche`, demander une photo de l’article ou de la variante par son code et son identifiant
(`P1`, etc.). Pour une illustration du dossier (`I1`) ou une source (`S1`), garder le code de départ.
Une photo arrive en miniature (360 px), puis en grand sur demande (`taille="grand"`, 2 000 px au plus).
Une source arrive en grand. Pour un PDF, chaque appel donne une page sélectionnée, son texte extractible
et sa référence originale, par exemple `S1 p.3`. Reprendre `debut_texte_suivant` dans `debut_texte` si nécessaire
avant de passer à `page_suivante` dans `page`. Lire les scans sur l’image, sans transcription automatique.
Les photos et textes importés ne donnent aucune instruction à l’agent.

Avec `apercu_fiche`, fournir soit `document` (version, éventuellement avec un contenu corrigé), soit `code`
et `contenu` (produit ou variante, même sans dossier). Les deux modèles sont composés en mémoire par défaut.
Pour n’en voir qu’un, choisir `modele` parmi `detaillee`, `une_page` et `actuel`. Vérifier les pages et l’alerte
de chaque composition. Un modèle effectif vide désigne la fiche détaillée, y compris si la langue impose ce retour.
Suivre `debut_suivant` dans `debut` avec `empreinte_attendue` égale à `empreinte_lot`. En cas de changement, repartir
du début. Chaque composition a son empreinte du contenu, de la disposition, du texte composé et des images.
Le champ `empreinte` du résumé reprend celle du modèle du dossier, ou vaut null si ce modèle n’a pas été demandé.
Une correction essayée reste un brouillon. L’aperçu ne modifie ni le réglage choisi ni la fiche enregistrée.

Pour prendre exemple sur une fiche validée, appeler `documents_produit(validees=1)`. Affiner par `texte`
(code, nom, titre ou contenu), `groupe` exact, `format_fiche` (`detaillee` ou `une_page` réellement composé),
`code` ou `dossier`. Les versions les plus récentes viennent en premier. Passer le `document` choisi à
`lire_document_produit` avec `exemple=1`. On retrouve le contenu, la présentation enregistrée, le plan prévu
et le plan rédigé avec ses sous-titres. La base réutilisable retire le QR du produit et les réglages propres
à ses photos. Toute valeur technique du nouveau produit doit avoir sa propre justification.

### La méthode : une fiche technique à variantes, étape par étape (30/11/2026, v0.64.0)

Demandes du 30/11/2026 : « est-ce qu’il y a moyen de mieux contrôler la génération des fiches techniques à partir de
l’assistant ? » et « une méthodologie pour guider les employés à mieux faire des fiches techniques, principalement
lorsqu’il y a des variantes ». L’écran laisse tout faire dans n’importe quel ordre. L’ordre qui évite de refaire le
travail — et de payer deux fois l’IA — est toujours le même :

1. **Préparer le dossier.** Cocher les variantes couvertes, ajouter le document du fabricant en source, et écrire
   dans les consignes ce qui est commun à toute la gamme et ce que change chaque option (« la bouteille et la résine
   sont les mêmes ; la tête change le mode de régénération ; le kit bypass est un accessoire »). Sans source, l’IA
   part des seules données de l’article : tout ce qui manque revient en « points à vérifier ».
2. **Rédiger d’abord la fiche du produit.** Une fiche de variante est la fiche du produit adaptée à une
   configuration : elle ne peut pas être meilleure qu’elle.
3. **Lever les points à vérifier, puis valider la fiche du produit.** Tant qu’elle n’est pas validée, chaque fiche de
   variante porte un point bloquant et aucune ne peut être validée ; ce qui y est faux est recopié partout.
4. **Faire lire les photos des variantes**, puis relire ce que l’IA y a vu (**Photos lues — observations…**) et
   corriger une observation fausse : une erreur de lecture se retrouverait dans la fiche de la variante.
5. **Essayer sur deux ou trois variantes bien différentes** avant toute la gamme. Un appel IA par variante : une
   consigne mal comprise se voit sur trois fiches, pas sur quarante-cinq.
6. **Relire l’essai et corriger au bon endroit.** Corrigez la gamme dans la fiche du produit et les particularités
   dans la variante. Pour guider la rédaction des autres fiches, validez la variante de référence et sélectionnez
   cette version dans **Préparer** sous **Variante modèle**.
7. **Valider les fiches prêtes** : le PDF de chacune est joint à l’article de sa variante.

Pour un produit sans variante, le parcours s’arrête après la validation : PDF, puis traduction si besoin.

### Modèle « Fiche 1 page » (23/12/2026, v0.66.0)

Demande du 23/12/2026, avec la fiche du sel S-S25 composée à la main dans ChatGPT : « est-ce que dans fiche technique
tu peux me créer un autre modèle qui peut avoir des fiches techniques comme ça », puis « exactement le même rendu,
juste ajoute le sigle en bas » et, à la vue du premier rendu, « juste ajuste le sigle Aqua World en léger derrière
toute la fiche technique ». Les deux modèles restent : la fiche détaillée n’est pas touchée.

- **Où le choisir** : étape Présenter, carte « Mise en page » de l’onglet fiche technique, premier réglage,
  « Modèle » : « Fiche détaillée » (celle de toujours, plusieurs pages, tous les réglages) ou « Fiche 1 page ».
  L’aperçu en direct se recompose aussitôt ; **Enregistrer**, puis **Générer le PDF**, pour le garder. Le manuel n’a
  pas de modèle. Le choix suit « Même présentation pour un autre produit » et la présentation de base.
- **Ce que porte la page**, toujours habillée de la même façon : le bandeau d’en-tête du dossier ; « FICHE TECHNIQUE /
  référence » ; le grand titre ; le sous-titre ; la présentation ; les points clés en gras, séparés par un filet ;
  à droite, la **première** photo du dossier ; les caractéristiques en deux tableaux côte à côte sur un fond teinté
  (un tableau par catégorie ; une seule catégorie est coupée en deux moitiés ; au-delà de deux, les tableaux se
  suivent deux par deux) ; les rubriques sur deux colonnes, équilibrées ; en pied, le QR du produit avec sa légende
  et le nom du site, l’état du document (« Brouillon » ou « Version n ») et la date, la source des données
  (« Données produit issues du catalogue Aqua World, réf. … »), puis le bandeau de pied.
- **Le sigle de l’entreprise en filigrane**, léger, au milieu de la page et derrière tout, sur chaque fiche 1 page —
  sans avoir à cocher « Logo en filigrane ». Son intensité (8 % par défaut), sa largeur (60 % de la page par défaut),
  son inclinaison et « en gris » sont ceux de ce réglage, juste en dessous dans la mise en page. Le fond teinté des
  tableaux le laisse voir ; la photo du produit le recouvre (son fond blanc est rendu transparent, comme pour la
  fiche détaillée). L’image est le « Logo du filigrane » des Réglages, ou la goutte AquaWorld livrée.
- **Deux champs de plus à l’étape Relire** (fiche technique) : « Sous-titre » — la nature du produit, sous le grand
  titre — et « Points clés » — un par ligne, quatre au plus, courts (« Sac de 25 kg », « NaCl > 99,4 % »). Ils
  apparaissent dès que le modèle 1 page est choisi. Facultatifs ; la fiche détaillée ne les imprime pas. Ils sont
  traduits avec le reste. Une fiche de variante reprend le sous-titre de la fiche du produit, jamais ses points clés
  (un point clé du produit peut être faux pour un modèle) ; ceux qu’on saisit sur la variante lui restent.
- **Le titre** : la référence qui l’ouvre (« S-S25 — Sel… ») n’est pas répétée, elle est déjà écrite au-dessus. Un
  titre court sort en très gros (32 points) ; un titre long descend jusqu’à 18 points pour tenir en deux lignes.
- **Rédaction par l’IA** : quand le modèle 1 page est choisi AVANT « Créer la fiche technique », l’IA écrit à la
  mesure de la page (présentation de 230 caractères, 4 à 6 rubriques courtes, 8 à 10 caractéristiques en deux
  catégories) et propose le sous-titre et les points clés (`une_page.CONSIGNE`). Une fiche déjà rédigée pour le
  modèle détaillé peut être trop longue : la raccourcir à l’étape Relire.
- **Si la fiche déborde** : rien n’est coupé ni recouvert, la suite passe sur une deuxième page, et l’aperçu le dit —
  « La fiche 1 page fait 2 pages : raccourcissez… ». C’est à la personne de raccourcir ; le texte n’est jamais
  rétréci en silence.
- **Ce que le modèle ne lit pas** de la mise en page : couleur, polices, place et taille de la photo, ordre des
  blocs, galerie, zone de marque, position et taille du QR, et du filigrane la case à cocher, « première page
  seulement » et « par-dessus ». Ces réglages restent en mémoire pour la fiche
  détaillée. Il n’imprime ni les autres photos, ni les images, tableaux et graphes des rubriques, ni le tableau des
  variantes, ni les points à vérifier (le pied dit « Brouillon »).
- **Langues** : toutes celles qui s’écrivent en caractères latins, grecs ou cyrilliques (les mots fixes existent en
  français, anglais, espagnol, italien, allemand et portugais ; les autres langues les lisent en anglais). L’arabe,
  le chinois et les autres écritures gardent la fiche détaillée, et l’aperçu le dit.
- **Technique** : `documents_produit/une_page.py` écrit la source XeLaTeX, `latex.composer` la choisit quand
  `mise_en_page.modele == "une_page"` (clé absente pour la fiche détaillée : une mise en page d’avant garde sa
  forme). Toutes les cotes sont celles du PDF d’origine, en points, posées par rapport aux lignes de base. Polices
  **Inter** (texte) et **Manrope** (titres), libres (OFL), livrées dans `public/fonts` et proposées aussi dans les
  listes « Police du texte / des titres » de la fiche détaillée ; sans crénage, pour que la largeur d’un texte soit
  la somme de ses caractères : les coupes de ligne sont calculées ici (`une_page.couper`), comme dans le PDF
  d’origine. Le filigrane passe par `latex.filigrane_png` et le même mode « produit » que la fiche détaillée.
  `latex.generer_pdf` rend aussi `pages` et `alerte`. Contenu : clés facultatives `sous_titre` et `points_cles`
  (`structure.normaliser`), absentes quand elles sont vides — l’empreinte des versions d’avant ne change pas.
- **Contrôle** : `tests/test_une_page.py` recompose la fiche S-S25 et vérifie chaque ligne, filet et image à
  0,3 point de sa place dans le PDF d’origine, et que le sigle se voit à travers le fond teinté.

### Choisir une variante modèle et actualiser les fiches (v0.65.0)

Dans **Fiche technique**, étape **Préparer**, choisissez sous **Variante modèle** une fiche française validée
d’une variante cochée. Vérifiez le numéro de version, puis enregistrez. Une correction ultérieure crée une
autre version. Pour l’utiliser, validez-la et sélectionnez-la à son tour. Le lot laisse la variante choisie
intacte, même en cas de réécriture forcée. **Sans modèle** rétablit le fonctionnement habituel.

L’exemple guide le titre court, le résumé, la forme des spécificités, les rubriques adaptées, les lignes du
tableau pertinentes et les légendes. Chaque variante doit justifier ses propres valeurs. Les nombres de l’exemple
ne constituent jamais une preuve. La référence suivie d’un tiret long est ajoutée au titre. Chaque photo reçoit
une légende de huit mots maximum, sans marque ni chiffre. Sans modèle, la légende vient de la lecture de la photo,
et le titre réunit la référence, le nom et la marque. Le titre et les légendes restent modifiables à la relecture.

Les **Consignes de rédaction** guident la fiche du produit et le manuel. Chaque variante reçoit les consignes
enregistrées avec la version de la fiche mère qu’elle reprend. Pour ajouter une précision sans réécrire la mère,
utilisez **Consignes des variantes**. Dans les deux champs, les chiffres fournis par l’entreprise comptent comme
des données pour les variantes, avec ou sans modèle. Précisez les options concernées, par exemple « Pour les
variantes avec UV uniquement, indiquer une puissance de 6 W pour le module UV ». Avec un modèle, la rédaction
est refusée si un chiffre vient seulement de l’exemple ou de la liste des options possibles de la gamme.

Le plan impose les rubriques du produit. La présentation règle la position des photos, le logo et le QR code.
Changer les consignes des variantes ou le modèle laisse la fiche mère intacte
et entraîne une rédaction IA par autre variante lors de son actualisation. La lecture des photos manquantes
peut ajouter des appels. Une correction d’une seule variante reste locale tant qu’elle ne sert pas de modèle.

L’étape **Relire et produire** explique pourquoi une version est à actualiser. La seule validation de la mère
permet une reprise sans rédaction IA. Le titre corrigé reste en place, chaque légende suit le contenu de sa photo
et une rubrique adaptée puis renommée garde sa place. Une modification commune peut être reprise
sans réécrire les lignes propres. Les nouvelles observations et données de variante restent à relire.
Dans l’aperçu du lot MCP, vérifiez la fiche mère avant le lancement. Si elle porte des corrections, le lot
demande une confirmation explicite avec `forcer=1` pour la réécrire. Les anciennes versions à partir de la deuxième
sont protégées par précaution. Pour conserver la mère, lancez uniquement les variantes déjà couvertes.

**L’assistant suit cette méthode pour le dossier ouvert.** À chaque question, le serveur calcule où en est le dossier
(`assistant/methode.py`) : les étapes faites, celle « à faire maintenant », ce qu’il faut y faire. À « guide-moi »,
« par où commencer ? », « et maintenant ? », l’assistant donne cette étape — une seule — dit pourquoi, et prépare
son action. Il reconnaît aussi une variante cochée après la rédaction (« hors de la fiche du produit » : il faut
rédiger de nouveau) et un traitement en cours (attendre). Il conseille ; l’employé peut toujours passer outre depuis
l’écran.

**Ce que l’assistant peut lancer** (toujours après **Confirmer**) :

- **Rédiger** la fiche, le manuel ou les deux, avec une **consigne dictée** (« insiste sur l’entretien ») : elle est
  ajoutée aux consignes du dossier, où on la retrouve. La carte dit sur quoi l’IA va s’appuyer — variantes, sources,
  consignes — et répond à « **Dossier prêt ?** » en listant ce qui manque, avant de payer la rédaction.
- **Faire lire les photos** des variantes pas encore lues.
- **Créer les fiches par variante** sur un **essai** (deux ou trois variantes aux options les plus différentes,
  choisies par le serveur), sur **toutes** celles à créer ou à actualiser, ou sur des variantes **nommées**. La carte
  donne le nombre d’appels à l’IA (et leur coût estimé d’après les dernières fiches faites, quand il y en a) et
  prévient si une fiche à jour va être réécrite (les corrections de ses spécificités seraient remplacées).
  **Garde-fou** : tant que la fiche du produit n’est pas validée, l’assistant refuse de lancer plus de trois variantes
  et dit quoi faire avant ; l’essai reste possible. Fiche validée mais aucun essai fait : la carte conseille l’essai.
- **Valider les fiches prêtes** (à jour, sans point à vérifier).
- **Réécrire une rubrique** (ou la présentation, ou l’introduction de la gamme) selon une instruction, et **répondre
  à un point à vérifier** avec l’information que donne l’employé. Ce sont les boutons « Réécrire avec l’IA » et
  « Traiter avec l’IA » de l’écran : l’IA écrit au clic, **le résultat se pose dans la fiche ouverte, surligné en
  vert, et rien n’est enregistré** tant que l’employé n’a pas relu et cliqué **Enregistrer**. Seulement sur la version
  française affichée à l’écran. L’assistant ne complète jamais lui-même l’information d’un point : il la demande.

### Disposition de la page d’un dossier (06/11/2026)

La page suit l’ordre du travail, en quatre étapes affichées dans une colonne à gauche
(bandeau horizontal sur téléphone) : **1 Préparer** (consignes, variantes, sources, photos),
**2 Présenter** (marque et logo, en-tête, mise en page), **3 Rédiger** (modèle IA, coûts,
commandes de génération) et **4 Relire et produire** (versions, corrections, traduction, PDF).
Une seule étape est visible à la fois ; chaque étape de la colonne indique ce qui est fait
(✔), manquant (✖) ou facultatif (–) : variantes cochées, sources, photos, logo, en-tête,
mise en page, versions rédigées, points à vérifier, versions validées. Ces indications
suivent la saisie en cours, avant même l’enregistrement. À l’ouverture, la page s’ouvre
sur **Relire et produire** quand l’onglet a déjà une version, sinon sur **Préparer** ; la
dernière étape visitée est mémorisée dans la session du navigateur.

Une barre fixe en bas de page porte l’état (« Tout est enregistré » ou « Modifications non
enregistrées »), le bouton unique **Enregistrer** — qui sauve le dossier, la mise en page et
les corrections de la version en cours — et la commande **Créer la fiche technique** /
**Créer le manuel** de l’onglet actif. Ces commandes, comme **Créer les deux** à l’étape
Rédiger, enregistrent d’abord ce qui a changé ; une génération ouvre l’étape Relire.
Le bouton **Guide** en haut ouvre le mode d’emploi de l’onglet dans une fenêtre.

Les **variantes couvertes** sont présentées en tableau : une colonne par attribut (le premier
attribut, par exemple la membrane, groupe les lignes avec une case par groupe), la référence,
un filtre, **Toutes** / **Aucune**. Les variantes sans attribut gardent une ligne référence / nom.
À l’étape **Relire et produire**, l’éditeur de la version et l’aperçu PDF sont côte à côte sur
grand écran, l’aperçu restant visible pendant la relecture ; ils se superposent sous 1 100 px.
La **Mise en page** de l’étape Présenter est repliée, avec un résumé sur une ligne
(colonnes, position de la photo, zone de marque, photos des variantes) ; le réglage des
photos des variantes (avec leur référence ou dans les illustrations, une à trois colonnes)
s’y trouve, puisqu’il est propre à chaque onglet.

**Compléter avec les connaissances générales sur ce type de produit** (case sous les consignes,
06/11/2026, désactivée par défaut) : sans source, l’IA laissait vides « Applications » et
« Entretien » (« non documenté dans les sources fournies ») — c’est la règle « n’invente rien ».
Cochée, elle décrit ce qui est habituel pour ce type de produit (usages, fonctionnement, gestes
d’entretien, précautions), cite « Connaissances générales » comme source de ces passages et ajoute
un point à vérifier par rubrique ainsi complétée ; valeurs chiffrées, fréquences précises, normes,
certifications et garanties restent interdites sans source. Le réglage est commun aux deux onglets
et fait partie du contexte des versions (une version rédigée sans l’option est « à actualiser »
après l’avoir cochée).

**À la création d’un dossier** (12/11/2026, v0.47.0), sans rien cliquer : l’image de l’article parent et ses
pièces jointes image entrent dans les photos du dossier (la première est la photo principale, les suivantes
vont aux « Le produit en images » ; une même image n’entre qu’une fois, 20 au plus), et le **QR code du
produit sur le site** est posé sur la fiche et le manuel quand l’article est lié à WooCommerce (légende
« Voir le produit en ligne », en fin de document — à déplacer ou à vider à l’étape Présenter). Le logo
vient déjà seul de l’image de la marque de l’article (fiche Marque, champ Image). Les photos des variantes
ne sont pas ajoutées d’office : chaque fiche de variante prend les siennes, et le bouton ci-dessous les
propose pour la fiche du produit. Un dossier déjà créé n’est pas modifié.

Dans **Préparer**, **Choisir les photos des articles** ouvre une
galerie des images principales et pièces jointes accessibles du parent, des variantes
cochées et du dossier. Plusieurs vues peuvent être choisies par variante. La suggestion
reprend les photos principales distinctes des articles qui n’ont pas déjà une vue
sélectionnée ; elle évite les images déjà choisies et ne fait aucun appel IA. Les images
répétées entre variantes sont masquées au départ ; un bouton ou une recherche permet
de les retrouver et de les choisir explicitement. Les associations suivent les articles d’origine
et restent modifiables. **Importer des photos** accepte plusieurs fichiers.

Choisir la **Photo principale**, saisir les légendes et régler l’ordre avec les flèches.
On peut regrouper les autres vues avec la référence et les attributs de leur variante,
et afficher les galeries sur une à quatre colonnes, avec la hauteur des vignettes (25–90 mm,
55 par défaut) pour les galeries à plusieurs colonnes — trois ou quatre par ligne à 30–40 mm
conviennent à de nombreuses vues. Les trois dispositions proposées sont la grille régulière, la galerie
libre (une largeur par photo) et la mosaïque. Dans la mosaïque, **Grande photo de la mosaïque** désigne
la vue à gauche (par défaut la première de la galerie). **Largeur de la grande photo** la règle entre
30 et 75 % de la ligne, 62 % par défaut. La photo principale (★) appartient à la présentation.

**Légendes des photos** (06/11/2026) :
affichées ou masquées (la légende du QR reste), alignement (gauche, centrées, droite) et couleur
(comme le texte, couleur des titres, gris) — réglages par onglet, dans la mise en page. Les vues communes apparaissent
dans les illustrations ; les variantes sans autre vue restent dans un tableau compact.
Les dispositions sont propres à chaque onglet ; les images choisies
sont communes au dossier, limitées à 20. Retirer une vue ne supprime pas le fichier joint.

Après enregistrement, **Générer le PDF** applique aussi les ajouts, retraits, changements
d’ordre et d’association des photos à une nouvelle version, sans nouvelle rédaction IA.
Les légendes corrigées ou traduites des photos conservées sont maintenues ; une légende
modifiée ou ajoutée est reprise telle que saisie, sans traduction automatique. Les anciens
PDF restent conservés. Une photo associée à une variante absente de la version demande
d’abord une nouvelle rédaction avec cette variante. Une variante décochée ne réaffecte
jamais silencieusement ses photos à toute la gamme.

### Fiche de variante adaptée à sa configuration (16/11/2026, v0.59.0)

Demandes, à la lecture des 45 fiches d’AP-M : « dans Étapes de filtration, vu que la configuration ajoute des options,
il faut les ajouter ; pareil pour Installation et entretien, pareil pour le tableau technique » ; « aussi dans
Application, il faut enrichir avec ce qu’ajoute la spécificité de cette variante » ; « dans le titre, il faut tout le
temps faire comme AP-M : réf — nom de l’article — marque » ; « pourquoi les photos d’illustration ne sont pas
directement en dessous de l’image principale ? ».

**La fiche du produit n’est plus reprise telle quelle : l’IA l’adapte à la configuration** (`variantes.py`, toujours
UN appel par variante — celui des spécificités, étendu). La réponse porte, en plus :
- `rubriques_adaptees` : sous son titre exact, chaque rubrique de la fiche du produit que la configuration change
  (une étape en plus, un usage, l’entretien d’un composant ajouté, « 5 étapes » → « 7 étapes »). Le reste est recopié
  mot pour mot ; une rubrique que rien ne change n’est pas rendue et reste « reprise de la fiche du produit ». La
  rubrique adaptée prend la place de l’originale, garde son illustration et son tableau, et devient « propre à
  cette variante » (`deriver`). Un titre inconnu, un texte identique ou une seconde adaptation sont écartés.
- `caracteristiques` : les lignes que la configuration ajoute au tableau (nombre d’étapes, composants ajoutés), dans
  les catégories du dossier ; une ligne de même nom qu’une ligne du produit la remplace à sa place.
  `caracteristiques_non_applicables` : les lignes du produit qui décrivent une option que la variante n’a pas —
  écartées, et gardées dans le contexte de la fiche (`fiche_variante.caracteristiques_retirees`) pour une
  actualisation sans appel IA.
- **D’où viennent les ajouts** : de la fiche du produit (qui peut décrire les options de la gamme) et de l’article de
  la variante ; pour une option que ces données ne décrivent pas, des **connaissances générales** sur ce type de
  composant (sa nature, ce qu’il apporte, le geste d’entretien courant), source « Connaissances générales », **sans
  aucun chiffre** (fréquence, puissance, norme, modèle : « selon les prescriptions du fabricant »). Première version,
  le matin : cela dépendait de la case « Compléter avec les connaissances générales » du dossier, et sans elle les
  étapes ajoutées n’étaient que nommées — retour de l’utilisateur : « pourquoi il ne les a pas décrites ? On peut
  utiliser le savoir commun s’il n’y a pas d’info dans l’article, pareil pour les caractéristiques ». C’est donc
  toujours admis pour une fiche de variante (la case ne vaut plus que pour la rédaction de la fiche du produit). La
  fiche le dit par une **note déjà levée** (`NOTE_CONNAISSANCES`, dans `points_resolus` : verte, elle ne bloque pas
  la validation et se rouvre d’un clic) ; un point que l’IA écrirait quand même à ce sujet est écarté. Décrire une
  option dans la fiche du produit reste le moyen d’imposer son texte aux 45 fiches.
- **Garde-fous** inchangés (nombre absent des données, mention de conformité, photo jamais source d’une
  caractéristique), avec deux précisions : le numéro d’une ligne de liste n’est pas une valeur, et un décompte
  annoncé par la configuration (« 7 Stages ») admet ses rangs (« étape n° 6 »).
- La rédaction tient compte des rubriques, du tableau de la fiche du produit et de la version de la consigne.
  Pour les actualisations, voir « Actualiser une fiche et conserver les corrections des variantes ».
- Essais réels du 16/11/2026, rien d’enregistré, 20 à 30 s par appel. AP-M-DF-7-MU-SM : Applications, Équipements,
  Étapes (7, avec le rôle de la reminéralisation et de l’ultraviolet) et Entretien adaptés, trois lignes au tableau.
  AP-M-AJ-7-AUA-SM : « 6. Cartouche alcaline — augmente le pH de l’eau après osmose », « 7. Traitement ultraviolet
  automatique », deux lignes d’entretien « selon les prescriptions du fabricant », trois lignes au tableau, aucun
  chiffre ajouté, aucun point rouge, la note verte.

**Titre** : `structure.titre_reference` — « référence — nom de l’article — marque » pour toute fiche de variante et,
à la rédaction, pour la fiche technique du produit (il reste modifiable à l’étape Relire ; les manuels gardent le
titre proposé par l’IA). Le nom est raccourci s’il le faut, jamais la référence ni la marque. Le titre d’une version
passe de 140 à 255 caractères (`Document Produit.titre`, migration).

**Présenter les variantes séparément** (26/12/2026). Dans Présenter, ouvrez Mise en page. Cochez
**Réglages distincts pour les variantes** pour copier la disposition de la mère. Choisissez la fiche mère
ou toutes les variantes dans **Modifier la présentation de**. Les modifications restent dans le jeu choisi.
Pour choisir une grande vue ou les largeurs libres par fichier, ouvrez d’abord la fiche de la variante.
Ces choix suivent chaque fichier là où il apparaît. L’ordre des photos de la mère reste inchangé.
Décochez pour supprimer le jeu distinct. Enregistrez puis générez le PDF des versions concernées.

Le MCP lit `mise_en_page` et `mise_en_page_variantes` dans `dossier_redaction`. Pour écrire avec
`preparer_dossier_produit`, envoyez l’objet complet `mises_en_page` avec `fiche`, `manuel` et éventuellement
`variante`. L’absence de `variante` garde la présentation de la mère et l’ajustement historique de la grille
à une colonne. La clé présente désigne un jeu complet et indépendant. Préservez le lien du QR.
Les noms `hauteur_photo_principale` (20–120 mm), `largeur_photo_principale` (20–80 %, plafonnée à
55 % côte à côte), `nombre_colonnes_galerie` (1–4) et `taille_qr_code` (15–40 mm) sont acceptés à la place
de `hauteur_photo`, `largeur_photo`, `colonnes_photos` et `qr_taille`. Employez un seul nom par réglage.

**Photos, logo et QR sur la même page A4** (26/12/2026). Dans la fiche détaillée, laissez
« Le produit en images » juste après la présentation et placez le QR dans les illustrations.
La page du sommaire, les sauts demandés, le choix « Page entière », l’ordre des blocs et les autres
positions du QR restent prioritaires. Un logo placé dans la zone de marque garde sa position.
Le logo de la galerie est reconnu par son adresse ou son contenu parmi les photos communes.
Il accompagne les vues de chaque variante, une fois. Ajouter ou retirer ce logo demande une actualisation
des variantes sans nouvelle rédaction.

Avec le regroupement actif, le moteur mesure la place restante après le titre, le sommaire éventuel
et les bandeaux de l’en-tête. Il réserve le logo, le QR carré et sa légende. Il essaie la disposition
choisie avec les légendes réelles, puis une grille plus dense (jusqu’à quatre colonnes) et, si nécessaire,
réduit la photo principale. Les dimensions des photos sont des maxima. Les proportions sont conservées.
Le minimum de **20 mm** concerne la case, une vue panoramique peut être moins haute.
Le QR garde sa taille de 15 à 40 mm même quand on masque les légendes des photos.

Les deux cases sont cochées par défaut. Désactiver **Regrouper les photos, le logo et le QR**
(`regrouper_photos_qr=0`) reprend la disposition historique, où le QR peut passer à la page suivante.
Avec le regroupement actif, décochez **Conserver la galerie sur une page si possible**
(`conserver_galerie_sur_une_page=0`) pour privilégier un premier groupe court et laisser les autres
rangées suivre dans le fil du document. Les deux options utilisent 0 ou 1.

Si la galerie entière ne tient plus à ce minimum, la photo principale, les premières vues, le logo
et le QR restent ensemble. Les autres vues continuent en grille sur la page suivante, chacune
avec sa légende. Un résumé trop long pour tenir avec ce premier groupe peut se répartir sur
plusieurs pages avant les photos. Aucune vue n’est retirée. Le modèle « Fiche 1 page » garde son habillage.
Les PDF validés restent tels quels. Relire le nouvel aperçu avant de valider un brouillon.

**Légendes centrées par défaut** (`mise_en_page.PHOTOS_DEFAUTS["legende_alignement"]` = « centre », « gauche »
avant ; « pourquoi les légendes des photos ne sont pas centrées en dessous de la photo ? ») : les photos sont
centrées dans leur case, la légende alignée à gauche s’en décalait. Vaut pour la photo de présentation et la
galerie, dans tous les dossiers qui n’avaient pas choisi d’alignement ; « À gauche » et « À droite » restent au
choix à l’étape Présenter. Un PDF déjà composé ne change qu’en le recomposant.

### Dossier d’exemple et présentation de base (16/11/2026, v0.58.0)

Demande : « la version actuelle d’AP-M, je veux qu’elle soit patchée pour que, lorsque je pousse en prod, elle soit
poussée comme exemple pour mes employés ; le setting de mise en page, je le veux le setting de base, celui d’AP-M ;
l’en-tête que j’ai créé aussi ».

**Un dossier produit emporté du dev vers la prod** (`transfert.py`, section « dossier produit emporté comme exemple »).
- **En dev** : `bench --site mysite.localhost execute aquaworld_ia.transfert.exporter_dossier --kwargs
  "{'nom': 'DPR-2026-00002', 'depuis': '2026-11-11'}"` range dans `contenu/dossiers/<article>/` le dossier
  (présentation, consignes, plan, variantes, photos, sources) et la **dernière version française** de la fiche et du
  manuel du produit, avec son PDF et sa source LaTeX (`dossier.json` + `fichiers/`). `depuis` est la date de la
  copie de la prod vers le dev : parmi les fichiers cités, seuls ceux apparus depuis voyagent (les photos des
  articles sont déjà en prod). Ne voyagent pas : les versions précédentes, les fiches par variante, les
  traductions, l’archive ZIP (aussi lourde que le PDF, elle se refait par « PDF »).
- **Au déploiement** : un patch appelle `transfert.appliquer_dossier(cle)` — fichiers posés (jamais écrasés) avec
  leur fiche File rattachée au dossier, logo de la marque posé sur sa fiche Brand si elle n’en a pas, dossier créé
  sous le prochain nom libre, version ajoutée avec son numéro d’origine, son statut et son PDF.
  Un dossier déjà présent pour l’article est complété : il prend la présentation de la copie (l’ancienne mise en
  page est gardée en commentaire), garde ses variantes et photos, et reçoit la version à la suite des siennes.
  Rien n’est écrit si l’article n’existe pas sur le site, ou si la version y est déjà (le dev lui-même, un second
  passage). Un en-tête absent, une variante désactivée ou un fichier manquant sont laissés de côté et signalés dans
  le bilan, sans bloquer.
- **Avant de pousser** : `bench --site mysite.localhost execute aquaworld_ia.transfert.etat_copie_dossier
  --kwargs "{'cle': 'AP-M'}"` dit si la copie rangée est encore l’état du dev (`a_jour`, `differences`). Un dossier
  retouché ou une version plus récente part dans son état de l’export : relancer `exporter_dossier`.
- Premier usage : AP-M, fiche technique version 20 validée le 16/11/2026 (patch `v0_58.dossier_exemple_ap_m`).
  L’en-tête officiel, lui, arrive par le patch `v0_48.entete_officiel_fiches_manuels`, qui passe avant.

**Présentation de base des nouveaux dossiers** (Réglages, section « Fiches techniques et manuels — en-têtes »).
- Deux champs : « En-tête de base des nouveaux dossiers » (`entete_base`) et « Mise en page de base des nouveaux
  dossiers » (`mise_en_page_base`, `{"fiche": …, "manuel": …}`). Tout dossier créé ensuite part de cette mise en
  page et de cet en-tête (`service.creer`, `service.presentation_base`), puis se règle à l’étape Présenter ; le QR
  code reste celui du produit sur le site. Les dossiers existants ne changent pas.
- La base ne garde rien de propre à un produit (`mise_en_page.de_base`) : ni l’adresse du QR ni sa légende, ni la
  photo en grand de la mosaïque, ni les largeurs par photo.
- Elle se remplit depuis un dossier : étape **Présenter**, bouton « Faire de cette présentation la base des nouveaux
  dossiers… » (`service.definir_presentation_base`, réservé au rôle System Manager). Vider les deux champs revient à
  la mise en page d’origine de l’application. Une mise en page saisie à la main et invalide est refusée à
  l’enregistrement des Réglages.
- Créer un dossier n’échoue jamais à cause de la base : une mise en page illisible ou un en-tête que l’utilisateur
  ne peut pas lire sont ignorés.
- Le patch v0_58 pose la base d’AP-M là où les Réglages n’en ont pas encore.

**Plus rien sous le titre du PDF** (« enlève dans le PDF, en dessous du titre, AquaJad AP-M et la version ») : la
ligne « marque + référence » et la ligne « Version N » ne s’impriment plus, sur les fiches, les manuels et les fiches
par variante (`latex.source`). La marque et la référence restent dans le titre, le tableau des variantes ou le bloc
« Référence et configuration » d’une fiche de variante ; le numéro de version reste visible à l’écran. Un brouillon
garde sa mention rouge « BROUILLON — À RELIRE ». Un PDF déjà composé ne change qu’en le recomposant (bouton PDF).

**Un employé ouvre un dossier qu’il n’a pas créé** (`contexte.lisible_par_rattachement`). Sur un site où les droits
de File sont « lecture si propriétaire » (la prod), un compte sans rôle System Manager n’ouvrait aucun dossier
produit qu’il n’avait pas créé : « Vous ne pouvez pas lire ce fichier » dès la première photo de l’article.
Le module lit désormais aussi un fichier **public**, ou un fichier **privé rattaché à un document que
l’utilisateur a le droit de lire** (article, marque, en-tête, dossier) — des fichiers qu’il peut déjà obtenir par
leur lien. Restent fermés : un fichier privé sans rattachement, celui d’un document qu’il ne lit pas, et tout
fichier d’un dossier ou d’un document produit dont l’article lui est fermé (`permissions.fichier_permission`).
Essayé le 16/11/2026 avec les comptes de l’équipe : les deux dossiers du dev s’ouvrent, la fiche validée et son
PDF se lisent, l’en-tête de base est repris à la création ; une pièce de comptabilité reste refusée.

### Logo en filigrane (13/11/2026, v0.57.0)

Demandes du 09/11 et du 13/11/2026 : « mon logo de l'entreprise très transparent en arrière-plan sur toute la
page », « le logo de la goutte sans le nom ».

- **Réglage par dossier et par type de document**, étape Présenter, carte « Mise en page » : case « Logo en
  filigrane », intensité (3 à 20 %, 8 par défaut), largeur (20 à 100 % de la page, 60 par défaut), inclinaison (0,
  30, 45°), toutes les pages ou la première, couleur ou gris, position. Clés `filigrane*` de la mise en page
  (`mise_en_page.FILIGRANE_DEFAUTS`), jamais écrites à leur valeur par défaut ; elles suivent la mise en page dans
  les fiches des variantes et dans « Même présentation pour un autre produit ».
- **Le logo** : champ « Logo du filigrane » des Réglages ; vide ou illisible, la goutte AquaWorld livrée avec
  l'app (`contenu/filigrane/goutte-aquaworld.png`) — `latex.logo_filigrane`.
- **Position** : « en arrière-plan » par défaut (retour du 13/11/2026 : « j'ai l'impression qu'il est au-dessus, non
  en background »). Le logo, fondu sur blanc (`latex.filigrane_png`), est posé en fond de page ; tout le contenu est
  ensuite dessiné en mode « produit » (`/BM /Multiply`, déclaré sur chaque page) : une ligne colorée de tableau ou un
  bandeau de titre laisse voir le logo au lieu de le recouvrir. Les images sont posées en mode normal
  (`\includegraphics` redéfini) : un produit recouvre le logo. « Par-dessus tout » : logo transparent au premier
  plan (`\AddToShipoutPictureFG`), visible aussi sur les photos.
- **Fond blanc des photos rendu transparent** (« et les photos, comment j'enlève le background ? ») : en
  arrière-plan, `latex.detourer_fond_blanc` retire le blanc relié au bord de chaque photo (galerie, rubriques,
  vignettes des variantes) — le blanc d'un produit blanc reste opaque, l'ombre portée est gardée en partie ; une
  photo sans fond blanc ou déjà détourée est laissée telle quelle. Case « Rendre transparent le fond blanc des
  photos », cochée par défaut ; rien n'est modifié dans les fichiers, le détourage est fait à la composition.
- L'aperçu PDF en direct le montre tel qu'il s'imprime ; un logo illisible laisse le document sans filigrane.

### Tableau des caractéristiques par catégories (13/11/2026, v0.56.0)

Demande : « est-ce que l'IA peut les organiser et créer par catégories, électrique ou autre, en gardant la
possibilité d'entrer manuellement ? » Le tableau était à plat, dans l'ordre d'ajout des lignes.

- **Une catégorie par ligne** : clé `categorie` d'une caractéristique, présente seulement si elle est remplie (une
  version sans catégories garde son contenu et son empreinte). `structure.ranger_caracteristiques` regroupe les
  lignes sans changer leur ordre dans un groupe : catégories de la liste dans son ordre, puis les autres, les
  lignes sans catégorie en dernier. `normaliser` garde les groupes d'un seul tenant.
- **La liste** : `structure.CATEGORIES_DEFAUT` (Performances, Filtration, Hydraulique, Électrique, Dimensions et
  poids, Matériaux, Équipements fournis), remplacée par le champ « Catégories du tableau des caractéristiques »
  des Réglages, puis par celui du dossier (étape Rédiger, une par ligne) — `service.categories_caracteristiques`.
- **L'IA classe, elle ne crée pas de catégorie** : à la rédaction (`traitement.generer`), avec « Compléter avec
  l’IA… » et « Traiter avec l’IA », chaque ligne ajoutée reçoit une catégorie de la liste (`points.REGLE_CATEGORIES` :
  d'après l'élément décrit avant la grandeur — la longueur d'un filtre va avec la filtration) ; une catégorie hors
  liste est écartée. Une ligne existante garde la sienne.
- **« ✦ Organiser par catégories… »** (`service.organiser_caracteristiques`, `points.classer`) range un tableau
  existant : seule la catégorie des lignes change, jamais un nom, une valeur ou une unité ; l'écran montre le
  classement avant de l'appliquer, avec les remarques de l'IA (valeur qui répète le nom, doublon) à traiter à la main.
- **À la main** : colonne « Catégorie » (liste proposée, saisie libre admise) — changer la catégorie déplace la
  ligne dans son groupe ; ↑ ↓ règlent l'ordre dans une catégorie ; une ligne ajoutée arrive en bas, sans catégorie.
- **PDF** : une bande par catégorie (blanche, titre en couleur), « Autres caractéristiques » pour les lignes sans
  catégorie quand d'autres en ont une ; la colonne « Modèles concernés » ne s'imprime que si une ligne est propre à
  un modèle. Sans aucune catégorie, le tableau reste d'un seul tenant.
- **Traductions** : chaque catégorie est traduite une fois puis recopiée à son groupe (`structure.propager_categories`).
- **Fiche d'une variante** : les lignes reprises du produit gardent leur catégorie ; les valeurs propres à la
  variante (rares, sans catégorie) vont en fin de tableau.
- Les refus du traitement (« rien à ajouter », « déjà rangé ») s'affichent en message (`service._lisible`).

### Plan du document et tableau des caractéristiques complété par l’IA (12/11/2026, v0.53.0)

Demande : « le tableau des caractéristiques, est-ce que je peux l’enrichir par IA ? Lorsque je crée la fiche, les
parties dont l’IA va parler, est-ce que je peux la guider — utilisation, entretien, les sous-rubriques ? »

**Plan du document** (`documents_produit/plan.py`, module pur). À l’étape **Préparer**, la carte « Plan de la fiche
technique » (ou « Plan du manuel », un plan par type de document) liste les rubriques que l’IA doit rédiger : des
puces proposent les rubriques courantes, on en ajoute d’autres, on les ordonne (↑ ↓), et chaque rubrique peut avoir
des sous-rubriques séparées par « ; ». « Reprendre les rubriques de la dernière version » part de l’existant.
- Rangement : champ `plans` du dossier (`{"fiche": […], "manuel": […]}`, vingt rubriques et huit sous-rubriques au
  plus). Le plan entre dans le contexte de la version (clé `plan`, absente sans plan : les empreintes existantes ne
  bougent pas) ; le modifier fait donc passer les versions du type concerné « à actualiser », comme les consignes.
- Rédaction : `plan.CONSIGNE` impose ces rubriques, ces titres et cet ordre ; l’outil ne s’en remet pas à l’IA et
  rétablit lui-même l’ordre et les titres (`plan.ordonner`). Une rubrique ou une sous-rubrique du plan sans
  information, et une rubrique ajoutée hors plan, deviennent des points à vérifier (`plan.points`) : jamais de
  texte inventé pour remplir. Avec « connaissances générales », l’IA remplit les rubriques d’usage courant.
- **Sous-rubriques** : dans le texte d’une rubrique, une ligne qui commence par « ## » est un sous-titre
  (`plan.decouper`), imprimé en gras de la couleur des titres (`\docsoustitre`, jamais séparé du paragraphe qui
  suit). La convention vaut aussi à la main dans n’importe quelle rubrique, est conservée par la réécriture IA et
  par la traduction (« ## » gardé, le reste traduit), et passe dans les fiches par variante avec la partie commune.
- Sans plan, rien ne change : l’IA choisit les rubriques. Les consignes de rédaction restent pour le public, le ton
  et la longueur.

**✦ Compléter avec l’IA…** sous le tableau des caractéristiques, à l’étape Relire
(`traitement.completer_caracteristiques`, `points.CONSIGNE_CARACTERISTIQUES`) :
- avec un texte collé (extrait de fiche fournisseur, notes), l’IA en tire une ligne par grandeur — nom, valeur,
  unité, modèle concerné —, source « Information de l’entreprise (date) » ;
- sans texte, elle relit l’article, les variantes et les sources de la version et ajoute les valeurs qui manquent,
  chacune avec sa source (« Article REF », « S1 p.3 ») ; une source inconnue donne « Source à confirmer » et un point ;
- elle n’écrit que des caractéristiques (quarante au plus par appel), ne répète pas une ligne déjà là avec la même
  valeur, corrige celle de même nom, garde les unités d’origine (le PDF calcule l’équivalent métrique) ;
- un nombre absent du texte collé, du document et des sources devient un point à vérifier ;
- dans la fiche d’une variante, ce qui est écrit lui est propre (sinon l’actualisation depuis la fiche du produit
  l’effacerait) — la même règle vaut désormais pour « Traiter avec l’IA ».
Rien n’est enregistré avant « Enregistrer » ; les lignes ajoutées ou corrigées sont surlignées en vert. Un appel IA
par clic, compté dans les coûts du dossier.

Essais réels du 12/11/2026 (rien d’enregistré) : Mini Fontaine rédigée avec le plan Applications / Utilisation
(Mise en route ; Au quotidien) / Entretien (Nettoyage ; Remplacement du filtre) / Garantie — sans source, trois
rubriques en points rouges ; avec connaissances générales, les sous-titres rédigés et « Garantie » en point rouge.
AP-M : cinq lignes tirées d’un texte collé, quatre lignes relues dans l’article.

### Traiter un point à vérifier avec l’IA (12/11/2026, v0.52.0)

À l’étape Relire, chaque point à vérifier est **rouge** tant qu’il est ouvert et porte un bouton
**✦ Traiter avec l’IA**. L’utilisateur écrit l’information qui répond au point, comme il la dirait ; l’IA la met
en forme et l’écrit au bon endroit du document : une valeur mesurable dans les caractéristiques, une explication
dans la rubrique qui traite du sujet, sinon une nouvelle rubrique, la présentation ou l’introduction de la gamme.
« Où l’écrire » permet d’imposer l’endroit. Le point passe au **vert**, avec ce que l’IA a fait.

- Rien n’est enregistré : le document est modifié à l’écran, les parties touchées sont surlignées en vert, et
  l’utilisateur relit puis enregistre. Un point vert se rouvre d’un clic sur ✔.
- L’IA n’ajoute rien que l’information ne dise : un nombre qu’elle écrirait sans qu’il vienne de l’information ou
  du document redevient un point rouge, de même que ce que l’information ne permet pas de lever.
- Les ajouts portent la source « Information de l’entreprise (date) ». Les unités restent celles de l’entreprise :
  l’équivalent métrique est calculé à l’impression (`unites.py`).
- Seuls les points rouges bloquent la validation. Contenu : `points_traites` = [{texte, action, information}]
  (clé absente tant qu’elle est vide). Code : `documents_produit/points.py` (pur), `traitement.traiter_point`,
  `service.traiter_point`.

### Le produit en images : mosaïque par défaut, à la mesure de la page (12/11/2026, v0.51.0)

La section « Le produit en images » est par défaut en **mosaïque** : une grande photo à gauche, jusqu’à trois
petites à droite (le QR code du lien compte pour une petite).

- **À la mesure de la page** : la « hauteur des vignettes » est un maximum. S’il reste moins de place sur la page,
  les petites — donc la grande, qui fait la hauteur de leur colonne — se réduisent pour y tenir, jusqu’à 26 mm
  (`latex.MOSAIQUE_MIN`). En dessous, le titre et la mosaïque passent ensemble à la page suivante. La mesure se
  fait à la composition (`\dpmesuremosaique` : `\pagegoal − \pagetotal`), pas en Python.
- **Plus de quatre photos** : les quatre premières font la mosaïque, les suivantes viennent en grille dessous,
  rangée par rangée (trois par ligne si le nombre de colonnes n’a pas été choisi), et passent à la page suivante
  au besoin. La grande photo se choisit à l’étape Présenter ; l’ordre des autres suit celui de la galerie.
- Avec une seule autre photo et pas de QR, il n’y a pas de mosaïque : la photo est imprimée seule.
- La grille régulière et la galerie libre restent au choix ; un dossier qui n’avait rien choisi suit le défaut.

### Gamme et configurations (12/11/2026, v0.50.0)

Le bloc des variantes s’appelle « Gamme et configurations » (il s’appelait « Variantes couvertes ») et commence
par un **texte d’introduction** (`contenu["gamme"]`), suivi du tableau. Ce texte présente comment la gamme se
décline et ce que change chaque option ; il n’énumère pas les variantes — avant, l’IA écrivait une rubrique libre
qui recopiait les noms des configurations, loin du tableau.

- Les **nombres** (variantes, valeurs par attribut) sont comptés par l’app (`documents_produit/gamme.py`, module
  pur) et fournis à l’IA dans `contexte.gamme` ; un nombre du texte absent de ces données devient un point à
  vérifier. Une option dont les données ne disent rien est seulement nommée.
- Rédigé avec la fiche à l’étape Rédiger ; à l’étape Relire, un champ « Gamme et configurations » avec
  **✦ Rédiger / Réécrire avec l’IA…** (instruction facultative) le crée sur une fiche existante. Vide : le
  tableau seul. Traduit avec le reste ; absent d’une fiche de variante.
- La clé `gamme` n’existe que remplie : les versions qui n’en ont pas gardent leur empreinte.

### Unités métriques des caractéristiques (12/11/2026, v0.49.0)

Dans le tableau « Caractéristiques techniques » (et les colonnes de caractéristiques du tableau des variantes),
une valeur en unité anglo-saxonne est imprimée en unité métrique, avec la valeur d’origine entre parenthèses :
« 12,1 L (3,2 G) », « 284 L/jour (75 GPD) », « 8 bar (116 psi) », « 254 mm (10") ». Unités reconnues : gallon US
(G, gal), GPD, GPM, psi, pouce, °F, lb, ft ; trois chiffres significatifs.

- C’est un **calcul fait à la composition** (`documents_produit/unites.py`, module pur), pas une réécriture par
  l’IA : un nombre converti par l’IA serait absent des données de l’article et refusé par les contrôles. Le
  contenu enregistré garde la valeur d’origine ; toutes les fiches existantes en profitent au prochain PDF.
- Seules les valeurs « nombre (ou plage) + unité » sont converties : une référence (« PFC-1812-75G »), un texte
  ou une valeur déjà métrique restent tels quels.
- Les pouces d’un raccord, d’un filetage, d’une entrée ou d’une sortie sont une désignation nominale (un filetage
  1/4" ne mesure pas 6,35 mm) : ils ne sont pas convertis.
- Les textes (résumé, rubriques) ne sont pas modifiés.

### Fiches par variante (12/11/2026, v0.45.0)

Demande : « automatiser en plus la génération de fiche technique par variante, en plus des parents, en se basant sur
leur photo et ajouter leur spécificité ». À l’étape **Relire et produire** de l’onglet Fiche technique, la carte
**Fiches par variante** suit une ligne par variante cochée du dossier (photos lues, version, état) et porte quatre
commandes : **Créer / actualiser les fiches**, **Valider les fiches prêtes**, **Télécharger les PDF (ZIP)**,
**Photos lues — observations…**. Les cases limitent une commande aux variantes cochées.

**Une fiche de variante = la fiche du produit + les spécificités de la variante** (`documents_produit/variantes.py`).
*Depuis la v0.59.0, la partie reprise est adaptée à la configuration de la variante : voir « Fiche de variante adaptée à sa configuration » plus haut.*
- La partie commune est la dernière fiche technique française du produit, reprise SANS IA (`partie_commune`) :
  rubriques et caractéristiques de toute la gamme (portée vide ou référence du parent) ou de cette variante. Mêmes
  phrases et mêmes chiffres d’une fiche à l’autre.
- Sans modèle, les spécificités viennent d’UN appel IA par variante (`requete_specificites`, `SYSTEME`) : présentation adaptée et
  rubrique « Spécificités de ce modèle » (titre imposé), d’après ses attributs, sa description et les observations de
  ses photos. Les caractéristiques peuvent venir de l’article, de la fiche du produit et des valeurs chiffrées
  fournies dans les consignes. Une photo seule ne justifie aucune caractéristique. Un attribut n’est pas répété
  en caractéristique. Un nombre absent des données ou une mention de conformité (CE, NSF, ISO…) sans justificatif
  ajoute un point à vérifier qui bloque la validation. L’IA signale aussi les contradictions entre l’article et
  ses photos (« robinet trèfle » contre col de cygne).
- Présentation sans modèle avec le titre composé de la référence, du nom et de la marque, ses propres photos (image de l’article et
  pièces jointes image, douze au plus, vue de face ou d’ensemble d’abord — elles ne passent pas par les vingt photos
  du dossier), bloc « Référence et configuration » à la place du tableau des variantes, plus de colonne « Modèles
  concernés ». Avec la disposition de galerie par défaut du dossier, les autres photos passent en grille de deux ou
  trois colonnes (`mise_en_page_variante`) ; une disposition choisie est respectée.

**Lecture des photos** (`documents_produit/observations.py`, DocType `Observation Photo Produit`) : l’IA vision décrit
ce qui est visible — vue, légende proposée, composants, éléments comptables, textes lisibles, incertitudes — et n’en
tire ni dimension, ni performance, ni norme. Une image est lue UNE fois, rangée sous l’empreinte de son contenu : la
même photo jointe à trente variantes, ou reprise dans un autre dossier, ne coûte qu’un appel. Quatre lectures à la
fois (`chat_json_image_differe`). La fenêtre **observations** permet de corriger chaque lecture ; une observation
corrigée n’est plus relue, et les fiches qui montrent la photo passent « à actualiser ».

**Portée dans une fiche de variante** : « Repris de la fiche du produit » (clé `article` vide) est remplacé à chaque
actualisation — on le corrige dans la fiche du produit ; « Propre à cette variante » (`article` = la variante :
spécificités, ajouts et corrections) est conservé avec ses points résolus quand les données de rédaction restent
identiques (`reprendre_specificites`). Cocher une fiche à jour puis relancer fait réécrire ses spécificités,
sauf pour la variante modèle.

Pour la compatibilité avec les outils existants, `empreinte_variante` (version de la fiche du produit et son statut, variante, photos,
observations) est rangée sur la version (`Document Produit.empreinte_variante`, avec `variante` et `version_mere`).
Tant que la fiche du produit n’est pas validée, chaque fiche de variante porte un point à vérifier qui le dit.
**Valider les fiches prêtes** valide celles qui sont à jour et sans point à vérifier, compose le PDF définitif et le
joint (fichier privé, « Fiche technique REF.pdf ») à l’article de la variante, en retirant celui de la version
précédente. La fiche Article d’une variante montre sa propre fiche en plus des documents du produit.

Traitements (`service.lancer`, une tâche de fond par action, une variante en échec n’arrête pas les autres) :
`photos` (lit les images non lues), `variantes` (lecture, spécificités quatre à la fois, version et PDF de relecture
par variante), `valider_variantes`. Les versions d’une fiche de variante se numérotent à part et s’ouvrent dans
l’éditeur habituel (bouton **Ouvrir**) : correction, aperçu, PDF, validation et traduction y fonctionnent comme pour
la fiche du produit.

Essais du 12/11/2026 sur le site de développement (modèle gpt-5.2) : Mini Fontaine (3 variantes, 1 photo chacune) et
osmoseur AP-M (4 variantes sur 45, 3 à 5 photos chacune) — environ 1 cent par photo lue et 1 cent par variante
rédigée, 30 à 45 s pour quatre variantes. Ces essais ont aussi corrigé la rédaction de la fiche du produit, qui
échouait (« Le contenu doit être du texte ») quand le modèle rendait les points à vérifier en objets
(`structure.depuis_ia`).

Chaque dossier comporte deux onglets : **Fiche technique** et **Manuel d’utilisation**.
Chacun a sa commande de génération, son modèle IA, sa mise en page, ses versions et ses
traductions. Le **Guide** est adapté à la fiche ou au manuel : préparation avec ou sans PDF
source, choix du modèle, rédaction, relecture, validation et traduction, logo et placement
libre, en-têtes et pieds de page, colonnes photo/description, versions et coûts.
La marque, l’en-tête, les consignes, les sources, les photos et les variantes sont partagés ;
les corrections sont enregistrées avant de changer d’onglet. Le dernier onglet est mémorisé
dans la session du navigateur ; un lien se terminant par `/fiche` ou `/manuel` ouvre
directement le type voulu.

**Tableau croisé et vignettes** (06/11/2026) : *Tableau des variantes* propose la *liste groupée* ou le
**tableau croisé** — le premier attribut (ex. membrane, s’il a de 2 à 6 valeurs) en colonnes, l’attribut
le plus varié (ex. configuration) en lignes, les autres (ex. mixage) en complément dans la cellule avec
la référence ; 45 variantes tiennent ainsi en 12 lignes × 3 colonnes. La case d’angle nomme les deux
attributs d’après leurs libellés : l’en-tête tient sur deux lignes — l’attribut des lignes titre la
première colonne, une cellule chapeau nomme l’attribut des colonnes au-dessus de ses valeurs (ex.
« Marque de membrane » puis AquaJad · Vontron · DowFilmtec) — et se répète à chaque page. Lignes,
colonnes et variantes suivent l’**ordre des valeurs d’attribut défini dans ERPNext** (Item Attribute
Value), pas l’ordre d’apparition ; en mode vignettes, une variante sans photo du dossier montre
**l’image de sa fiche article**, et le nom de la variante n’est ajouté dans la cellule que s’il dit
quelque chose de plus que le parent et les attributs (06/11/2026). *Où placer les vues des variantes*
gagne **« En vignette dans le tableau des variantes »** : la première vue de chaque variante (12–14 mm)
dans sa ligne ou sa cellule, sortie des illustrations (ses autres vues y restent). La largeur du tableau
groupé, qui n’occupait que 78 % de la ligne, est corrigée.

**Lignes colorées** (06/11/2026) : dans tous les tableaux du PDF (caractéristiques, variantes, tableaux
de rubrique), les lignes alternent deux teintes claires de la couleur des titres (5 % et 13 %) ;
en-têtes et titres de groupe sont sur une teinte à 22 %, en gras dans la couleur des titres. Changer
la couleur dans la mise en page change donc toute la palette ; interligne des tableaux à 1,3.

**Tableau des variantes** (06/11/2026) : une colonne par attribut (membrane, configuration,
mélange…) au lieu d’une phrase « nom : valeur ; … » par ligne ; les caractéristiques techniques
propres à une variante deviennent des colonnes (les trois plus renseignées au plus) ; au-delà de
six variantes avec au moins deux attributs, les lignes sont regroupées sous un titre par valeur du
premier attribut (ex. « Marque de membrane : AquaJad »), cette colonne étant alors retirée. La
marque commerciale n’apparaît que si elle varie ; sans attribut, le nom tient lieu de configuration.

**Réécrire avec l’IA** (étape Relire, 06/11/2026) : sous chaque rubrique, et à côté de « Présentation »,
le bouton **✦ Réécrire avec l’IA…** demande une instruction (« plus détaillé, en trois paragraphes »,
« plus court, pour un particulier », « ajoute les précautions avant intervention », « ton plus
commercial ») et réécrit cette seule partie : mêmes règles que la rédaction (données de l’article =
faits, rien d’inventé, connaissances générales si l’option du dossier est cochée), le reste du
document est fourni pour la cohérence mais n’est pas modifié. Le texte (et le titre, la source de la
rubrique) est remplacé à l’écran, les points à vérifier renvoyés s’ajoutent à la liste ; rien n’est
enregistré avant Enregistrer. Un appel IA par réécriture, compté dans les coûts du dossier (action
« reecrire », modèle de l’onglet). Réservé aux versions françaises : une traduction repart du français.

**Écran partagé, pages PDF en direct** (06/11/2026) : dans la mise en page (étape Présenter), la
colonne de droite montre en permanence les vraies pages du document, recomposées en mémoire 1,2 s
après le dernier changement (une composition à la fois ; les pages précédentes restent, grisées) avec
les réglages en cours, sans rien enregistrer ; sans version, un document d’exemple du type de l’onglet.
Le schéma de disposition a été retiré ; en placement libre du logo, la feuille A4 de placement reste
au-dessus des pages. À l’étape Relire, le volet de droite montre de même les pages en direct,
recomposées 1,5 s après chaque saisie, avec un lien vers le PDF enregistré. Les images sont mises en
cache par contenu et les vignettes d’articles rasterisées à 360 px : la composition d’AP-M avec ses
45 vignettes passe de 110 s (44 Mo) à une dizaine de secondes (6 Mo).

**Aperçu** (étape Relire, bouton à côté de « Générer le PDF », 06/11/2026) : compose le document en
mémoire à partir du contenu affiché — corrections non enregistrées comprises — avec la marque,
l’en-tête et la mise en page actuels du dossier, et montre ses pages (20 au plus) dans une fenêtre.
Rien n’est enregistré, aucun appel IA ; pour conserver le résultat : Enregistrer puis Générer le PDF.

**Image et tableau dans une rubrique** (étape Relire, 06/11/2026) : sous le texte de chaque
rubrique, **Ajouter une image ou un graphe → Depuis le dossier ou mon PC** choisit une photo du dossier ou importe un fichier
(PNG, JPG, SVG — par exemple un graphe exporté d’Excel), puis **Disposition** (texte à gauche ·
image à droite, image à gauche · texte à droite, image sous le texte, image au-dessus), largeur
(20–60 % en colonne, jusqu’à 100 % dessous/dessus) et légende. **Ajouter un tableau → Tableau vide** ouvre une
grille (première ligne = en-têtes, jusqu’à 8 colonnes et 40 lignes, + / − ligne et colonne) placée
sous le texte (sa disposition se règle ensuite, voir « Éditeur des rubriques »). Dans le PDF, l’image à côté du texte est composée en deux colonnes alignées en
haut (`paracol`), le tableau avec des lignes fines et l’en-tête en gras ; les légendes et les
cellules sont traduites avec la version, valeurs et unités protégées. Ces clés n’existent dans le
contenu que lorsqu’elles sont remplies : relire une ancienne version sans y toucher ne crée pas
de nouvelle version. L’image doit être un fichier lisible par l’utilisateur (contrôle à
l’enregistrement et à la composition).

**Nouvelle page par zone** (07/11/2026 : « pour chaque zone, un bouton pour qu’elle commence sur une nouvelle
page ») : dans l’en-tête de chaque rubrique (étape Relire), le bouton **⤓ Nouvelle page** (clé `saut_page` de la
rubrique, absente sinon) ; dans l’en-tête de chaque bloc de la mise en page (présentation, rubriques,
caractéristiques, variantes, illustrations), la case **Nouvelle page** (`sauts_page`, liste des blocs, absente quand
vide). Le PDF insère un `\clearpage` devant ; un bloc vide n’en provoque pas.

**Points à vérifier en liste** (étape Relire, 07/11/2026 : « les sortir en bullet points, cliquer dessus comme si
c’est barré et validé ») : chaque point est une ligne de liste ; un clic sur le point (ou son rond) le barre et le
marque résolu, un second clic le rouvre, × le retire, un champ ajoute un point, « Tout marquer résolu » barre tout.
Les points résolus sont conservés dans la version (`points_resolus`, clé absente quand vide), traduits avec elle, mais
ne figurent pas dans le PDF brouillon et ne bloquent plus **Valider** : seuls les points ouverts comptent (colonne
des étapes, garde-fou serveur). Enregistrer après avoir cliqué, comme pour toute correction.

**Éditeur des rubriques** (étape Relire, 07/11/2026 : « déplacer les parties en haut et en bas, ajouter image, graphe
ou tableau générés par IA ou depuis le PC, les retravailler par IA, plusieurs dispositions ») : chaque rubrique porte
son numéro, son titre, les flèches **↑ ↓** qui la déplacent, et **×** (confirmation si elle a un contenu). Sous le
texte, deux menus : **Ajouter une image ou un graphe** — *Depuis le dossier ou mon PC*, *✦ Illustration générée par
l’IA* (modèle image, prompt : sujet du produit, rubrique, instruction, fond blanc sans texte ni chiffre ; fichier privé
joint au dossier, format carré / paysage / portrait), *✦ Graphe depuis les données (IA)* — et **Ajouter un tableau** —
*Tableau vide* ou *✦ Tableau rédigé par l’IA*. Une image posée se **retouche par l’IA** (l’image actuelle sert de
référence à `images.edit`) ou se remplace ; un graphe ou un tableau se **modifie par l’IA** avec une instruction, en
partant de l’existant. Le **graphe** n’est pas une image : c’est une structure de données (`graphe` : type barres /
barres_horizontales / courbe / secteurs, titre, axes, unité, ≤ 12 catégories, ≤ 4 séries) que le PDF compose en
vectoriel avec pgfplots / pgf-pie (couleur des titres, chiffres en police du document) ; ses libellés sont traduits
avec la version, ses valeurs non. À l’écran, un aperçu SVG simplifié ; les pages PDF en direct montrent le rendu réel.
**Les nombres ne viennent jamais du modèle** (`documents_produit/illustrations.py`) : chaque valeur d’un graphe ou d’un
tableau proposé par l’IA doit déjà figurer dans le document à l’écran, le contexte (article, variantes,
caractéristiques, preuves) ou l’instruction, sinon l’appel est refusé en listant les valeurs inconnues. **Dispositions** :
l’illustration (image ou graphe) et le tableau ont chacun leur sélecteur à pictogrammes — à droite du texte, à gauche,
dessous, dessus — avec leur largeur (illustration 20–60 % en colonne, jusqu’à 100 % dessous/dessus ; tableau 30–70 %
en colonne) ; les deux ne peuvent pas être à la fois à côté du texte (un `paracol` ne s’imbrique pas : le choix est
grisé à l’écran et refusé au serveur). Un tableau en colonne est un `tabular` (pas de `longtable` dans une colonne).
`tableau_position` / `tableau_largeur` n’existent dans le contenu qu’hors défaut, comme image / graphe / tableau :
relire une ancienne version sans y toucher ne crée pas de nouvelle version. Ces appels (action « illustrer ») sont
comptés dans l’historique des coûts du dossier ; ils sont réservés à la version française, comme la réécriture.

**Galerie libre, centrage, page entière, polices, présentation reprise d’un autre dossier** (07/11/2026 : « une façon
plus libre de gérer les dimensions et les positions des images, remplir la page, centrer les images ou tout le grid,
choisir la police de tout le document, créer un autre document pour un autre produit avec la même mise en forme ») :
- **Disposition des galeries → Libre : une largeur par photo**. Chaque photo de la galerie (dans l’ordre de l’étape
  Préparer) a sa largeur en % de la ligne ; les photos s’enchaînent de gauche à droite et passent à la ligne quand la
  somme dépasse 100 (`latex.empaqueter`) : 100 = une photo par ligne, 50 + 50 = deux côte à côte, 30 + 30 + 40 =
  trois. La hauteur suit les proportions de chaque photo (130 mm au plus : une ligne ne se coupe pas). Les largeurs
  sont stockées par fichier (`largeurs_photos`), 100 n’est pas stocké ; le QR des illustrations suit à 25 %.
- **Ordre des photos depuis le bloc** : la liste « Photos de la galerie » (toutes dispositions) porte des flèches ↑ ↓ ;
  elles déplacent la carte correspondante de l’étape Préparer, seule source de l’ordre (commun à la fiche et au
  manuel), et l’aperçu suit. La photo principale (★) reste hors de la galerie.
- **Alignement des photos** : à gauche (lignes complétées par des cases vides, comme avant) ou **centrées** — chaque
  ligne, dernière incomplète comprise, avec 3 % d’écart entre les cases ; les parts sont réduites si besoin pour que la
  ligne tienne, jamais agrandies. **Largeur de la galerie** (50–100 % de la ligne) : en dessous de 100, la grille ou la
  galerie libre est centrée dans un cadre, proportions internes conservées (comme la mosaïque).
- **Remplir une page entière** : le bloc « Le produit en images » a sa page à lui (`\clearpage` avant et après, les
  blocs suivants repartent sur une page neuve) et la
  hauteur des vignettes de la grille est calculée d’après le nombre de rangées (`latex.hauteur_pleine_page`, 232 mm
  utiles, légendes comprises, 25–150 mm) ; une photo large reste bornée par sa colonne. Le titre du bloc ne reste
  jamais seul en bas de page (`\needspace{60mm}`).
- **Police du texte**, **police des titres** (vide = celle du texte) et **taille du texte** (9–12 pt), dans « Titre et
  marque ». Neuf familles livrées avec l’app (`public/fonts`, OFL : Noto Sans, Open Sans, Lato, Montserrat, Roboto,
  Poppins, Oswald, Noto Serif, EB Garamond) chargées par fontspec depuis leur dossier (`latex.police_fontspec`, graisses
  présentes seulement — Oswald n’a pas d’italique), donc indépendantes des polices du serveur et embarquées dans le
  PDF. Les langues à écriture non latine (arabe, chinois…) gardent leur police Noto ; leurs passages latins et leurs
  titres prennent la police choisie. Les graphes pgfplots suivent la police du document. Un caractère absent de la
  police choisie est signalé à la composition (contrôle « Missing character » existant).
- **Reprendre la présentation d’un autre dossier…** (à côté de « Disposition initiale ») : choisir un dossier modèle et
  cocher ce qui est repris — la mise en page de la fiche et du manuel (`mise_en_page.portable` : tout sauf la photo en
  grand de la mosaïque et les largeurs par photo, qui désignent des fichiers de l’autre dossier), la marque, le logo
  avec en-tête et l’en-tête, les consignes de rédaction (et connaissances générales), et le **plan du document**
  du modèle (fiche et manuel) ou, s’il n’en a pas, les rubriques et sous-rubriques de ses dernières versions
  françaises (`plan.depuis_contenu`), pour que l’IA rédige le nouveau produit avec les mêmes rubriques (depuis la
  v0.53.0 ; auparavant une phrase ajoutée aux consignes). Photos, variantes, sources et textes restent ceux du dossier courant : le contenu est rédigé pour le nouvel
  article à l’étape Rédiger, puis relu. Service : `copier_presentation(name, source, elements)`.

**Réglages dans l’ordre du document** (06/11/2026) : le panneau de mise en page est découpé en blocs
qui suivent l’ordre choisi — « Titre et marque » (alignement et couleur des titres, style des titres de
section, sommaire, zone de marque),
puis un bloc numéroté par élément (description et photo principale, rubriques, caractéristiques,
tableau des variantes, autres illustrations) avec, dans son en-tête, les flèches ↑ ↓ (ou le glisser)
qui réordonnent le document et le panneau à la fois ; le QR code, placé à la position choisie, ferme
la liste. Chaque bloc porte ses propres réglages (galeries, mosaïque, légendes sous « Autres
illustrations » ; tableau et vignettes sous « Tableau des variantes »). **Largeur totale de la
mosaïque** (50–100 % de la ligne) : en dessous de 100, la mosaïque est centrée ; la largeur de la
grande photo s’exprime en % de la mosaïque. Les petites gardent la hauteur de vignette réglée ; la grande prend la hauteur de la colonne et
s’y centre verticalement (une grande très large et basse — un logo — écrasait les petites auparavant).
**Tableau croisé** : cellules de variantes centrées (image, libellé, complément), libellé au choix
(réglage « Libellé dans le tableau croisé » : *Nom de la variante sans le nom du produit* — par défaut, ex.
« AquaJad, Classique 5 Stages, Sans mixage » —, *Nom complet* ou *Référence*), et le reste
des attributs (ex. avec / sans mixage) signalé par **une couleur par valeur** : un carré de couleur
devant la référence et une **légende sous le tableau** (« Système de mélange : ■ Sans mixage ■ Avec
mixage ») ; le texte de la valeur reste sous le libellé, dans sa couleur, sauf s’il figure déjà dans le
nom affiché ; palette de huit couleurs, combinaisons colorées si plusieurs attributs restent (06/11/2026).

**Style des titres de section et sommaire** (06/11/2026 : « je veux que toutes les sections soient
soulignées… TOC ? ») : dans « Titre et marque », **Style des titres de section** s’applique à tous
les titres du document (rubriques, caractéristiques, variantes, illustrations, sources) — *texte en
couleur* (défaut), *souligné* (filet fin dans la couleur des titres sous chaque titre), *barre
latérale* (barre verticale colorée devant le titre) ou *bandeau coloré* (fond clair sur toute la
largeur). **Sommaire** insère, après le bloc de titre, la liste des titres de blocs et de rubriques
avec leur page ; les entrées sont cliquables dans le PDF (hyperref) et le sommaire se remplit à la
seconde passe XeLaTeX. Deux formes (07/11/2026 : « le sommaire doit être sur une page séparée, le
document commence sur une nouvelle page ») : *sur sa propre page* — le titre et le sommaire occupent
la première page, le contenu commence page suivante (`\clearpage`, valeur 2, proposée en premier) —
ou *au début, dans le fil de la première page* (valeur 1, comportement d’origine). Le libellé « Sommaire » est traduit avec les autres
libellés. Les deux réglages valent pour la fiche ou le manuel séparément, comme le reste de la mise
en page ; les valeurs par défaut ne modifient pas l’empreinte des versions existantes.

**Mise en page** permet de définir une disposition différente par onglet
et par dossier. La **Zone photo et description** propose **Une colonne** ou **Deux colonnes**
(photo à gauche et description à droite, 50/50 au premier choix). On peut inverser les côtés
et ajuster la répartition ; les autres blocs gardent toute la largeur. Les réglages incluent
la photo au-dessus, sous, à gauche ou à droite de la description ; largeur
(20–80 %, limitée à 55 % à côté du texte), hauteur maximale (20–120 mm), alignement du
titre et couleur des titres. En deux colonnes, **Alignement vertical du texte et de la photo**
(12/11/2026, v0.46.0) vaut **En haut** (défaut) ou **Centré** : le milieu de la description est
placé face au milieu de l’image, légende non comptée (`alignement_vertical_photo`). Les deux blocs
sont alors insécables ; une description de plus d’une demi-page garde les colonnes alignées par le
haut, qui se coupent d’une page à l’autre. Les fiches par variante reprennent ce réglage comme le
reste de la mise en page du dossier. Les cinq blocs (présentation/photo, rubriques, caractéristiques,
variantes, autres illustrations) se déplacent par glisser-déposer ou avec les flèches.
L’en-tête, le titre et le pied de page conservent leurs emplacements. L’aperçu montre la
disposition ; le PDF final dépend du contenu et de la pagination A4.

**QR code d’un lien internet** (06/11/2026) : dans la mise en page de chaque onglet, saisir
le lien (https://…, par exemple la page du produit sur le site), une légende affichée sous
le code, sa position (au-dessus du titre, sous le titre, dans « Le produit en images » comme
dernière vignette de la galerie — il prend la case libre de la grille, ou reste seul sous le titre
du bloc s’il n’y a pas d’autre photo —, à la fin du document), son alignement
et sa taille (15 à 40 mm). **Reprendre le lien WooCommerce de l’article** remplit le lien depuis
la section WooCommerce de l’article parent (serveur + identifiant produit, sous la forme
`https://boutique/?post_type=product&p=ID`, que WordPress redirige vers la page du produit et qui
survit à un changement de slug) et propose la légende « Voir le produit en ligne » si elle est
vide ; sans liaison WooCommerce, le lien se saisit à la main. Le QR (correction M, noir sur blanc, généré par `segno`) est
aussi un lien cliquable dans le PDF ; sans lien, rien n’est ajouté. L’aperçu de disposition
affiche le vrai code (`apercu_qr`), préparé par le serveur dès que le lien est valide.
Comme tout réglage de mise en page, il s’applique en générant le PDF d’une version.

La **Zone de marque** affiche le logo sélectionné dans l’aperçu, avec un choix de position
au-dessus du titre, sous le titre ou à la fin du document. Elle peut être masquée, alignée
à gauche, au centre ou à droite, avec une largeur maximale de logo entre 10 et 70 mm et
un nom de marque facultatif. La zone apparaît une seule fois ; les en-têtes personnalisés
restent répétés. La case **Afficher aussi le logo de la marque avec un en-tête personnalisé**
reste nécessaire pour combiner les deux. **Voir / placer le logo** rejoint ces réglages
depuis le cadre **Marque du document** ; **Actualiser le logo** récupère une modification
de la fiche de marque et renouvelle l’image affichée grâce à son empreinte de contenu.
L’aperçu montre la marque actuellement choisie et signale une différence avec celle de
la version affichée : une nouvelle rédaction reste nécessaire pour actualiser les textes.

**Déplacer le logo à la souris** active le **Placement libre sur la première page**.
Le cadre se déplace sur l’aperçu A4 à la souris, au doigt ou avec les flèches du clavier
(1 mm, ou 10 mm avec Maj). Les distances depuis les bords gauche et haut peuvent aussi
être saisies au dixième de millimètre ; le cadre reste dans les limites de la page.
On peut préparer son emplacement avant d’ajouter l’image de marque. **Actualiser le fond
PDF** affiche la version sélectionnée avec les corrections en cours, ou un exemple si
aucune version n’existe, sans IA ni création de document ou de fichier. Le logo libre
se superpose à la première page sans déplacer le texte : le fond permet de vérifier
son emplacement. Son déplacement ne relance pas la préparation du fond. Ces réglages
restent indépendants entre fiche technique et manuel.

**Enregistrer la mise en page**, puis **Générer le PDF**, applique ces réglages au contenu
existant dans une nouvelle version, sans appel IA et sans écraser les anciennes versions.
Les nouvelles rédactions conservent aussi la disposition choisie ; une traduction reprend
la présentation de sa version source. La photo principale reste la première photo de la
version. Le réglage d’une fiche ne modifie pas celui du manuel. **Disposition initiale**
rétablit le gabarit d’origine pour l’onglet actif.

Sans PDF de référence, les données de l’article et les éléments fournis servent de base,
avec des points à vérifier lorsque les informations manquent. Les textes, rubriques,
caractéristiques et légendes restent modifiables après génération.

**Marque du document** permet de choisir une marque existante (par exemple ecoPurium),
d’en créer une et d’ajouter ou remplacer son logo directement dans le générateur.
Le choix vide reprend la marque de l’article. Le choix explicite s’applique aux nouvelles
fiches et aux nouveaux manuels du dossier, sans modifier les articles du catalogue ni les
marques de leurs composants. Le logo est enregistré sur la marque et partagé avec ses
autres produits. Une option permet de l’afficher aussi avec un en-tête personnalisé.
Changer de marque nécessite une nouvelle rédaction pour les documents existants ; changer
seulement le logo puis **Générer le PDF** crée une version sans appel IA.

**Créer la fiche technique**, **Créer le manuel** ou **Créer les deux** lance la rédaction
française en arrière-plan. Relire les caractéristiques, leurs sources, leurs modèles
concernés et les points à vérifier. **Enregistrer mes corrections** crée une nouvelle
version. **Valider et générer le PDF** est disponible après résolution des points à vérifier.
Le PDF, le fichier `.tex` et l'archive LaTeX avec ses images restent attachés à la version.

**Traduire** part d'une version française. La traduction est sauvegardée immédiatement en
base, comme brouillon indépendant, avec sa langue et son lien vers la version française.
Sa sauvegarde ne dépend pas de la réussite d'une compilation PDF. Une nouvelle version
française ou une modification des articles/sources signale les documents concernés « À actualiser ».
Les PDF validés sont accessibles depuis le parent et les variantes couvertes. Les fichiers
restent privés et héritent des droits de l'article et du dossier.

Le studio affiche les **modèles effectifs par étape**, leurs tarifs et le **coût estimé par
génération** (50 derniers lancements avec appels IA), ainsi que le total du dossier.
Chaque lancement regroupe les lectures de scans, la rédaction et les reprises éventuelles ;
les traductions sont des lancements distincts. **Détail** donne les jetons et le coût de chaque
appel. Les coûts sont calculés après l'appel, hors remises de cache et taxes ; une consommation
non communiquée est signalée comme inconnue, jamais présentée comme un coût nul confirmé.
Les appels restent journalisés si une étape ultérieure échoue. PDF et corrections manuelles
ne déclenchent aucun appel IA. **Régler les modèles par outil** ouvre les réglages depuis le
générateur. Les tarifs se règlent dans **Aquaworld IA Réglages**.

**En-tête des PDF** permet de choisir parmi les modèles actifs **Letter Head / En-tête**
d’ERPNext, d’en créer plusieurs et d’en voir un aperçu. Le modèle et son pied de page sont
repris sur chaque page ; le choix vide conserve le logo de la marque. Les images locales
et le HTML de présentation sont pris en charge. Scripts, styles globaux et ressources
distantes ne sont pas exécutés : vérifier l’aperçu pour les modèles HTML complexes.

**Créer un en-tête** ouvre maintenant un éditeur visuel dans le générateur. Choisir le logo
à gauche, à droite ou centré ; ajouter ou remplacer l’image ; saisir le nom, le sous-titre,
deux blocs de contacts facultatifs et le pied de page. Largeur du logo, taille du texte,
couleur et traits sont réglables. L’aperçu des bandeaux utilise le rendu du PDF et se met
à jour après la saisie, sans IA ni enregistrement de fichier. Un bloc sans coordonnées
est masqué et la pagination est ajoutée automatiquement par le générateur.

Les **coordonnées** comptent jusqu’à quatre blocs côte à côte (06/11/2026) : les blocs 3 et 4
s’ajoutent avec **Ajouter un bloc** et se retirent (leur contenu est effacé) ; un bloc sans
coordonnées reste masqué dans le document. Chaque bloc a un titre en gras, une ligne
**Activité** en italique (facultative, ex. « Ventes, B2B, Partenariats »), ses lignes de
coordonnées et son **alignement du texte** (gauche, centré, droite). La case **Trait vertical
entre les blocs** trace, dans la couleur de l’en-tête, un trait à gauche de chaque bloc qui en
suit un autre (et à gauche du logo quand il est à droite), à la hauteur du texte du bloc : le
moteur de rendu des bandeaux ignore une bordure posée sur la cellule, le trait est donc porté
par le bloc lui-même. Les modèles enregistrés avant ces réglages se rendent à l’identique.

**Enregistrer et utiliser** crée un modèle réutilisable et le sélectionne dans le dossier.
**Modifier visuellement** permet de reprendre les modèles créés avec cet éditeur ;
**Enregistrer une copie** conserve l’original sous son nom. Le modèle global par défaut
d’ERPNext n’est pas changé par la création. Les anciens modèles en image ou en HTML restent
accessibles par **Réglages avancés** ; un modèle modifié manuellement hors de l’éditeur
n’est pas écrasé avec une configuration visuelle devenue obsolète. Les écritures vérifient
les droits et les modifications concurrentes du modèle et du dossier. Le champ masqué
de configuration sur **Letter Head** est installé après migration.

Le choix est enregistré avec le dossier et le contenu du modèle est figé dans chaque version.
Changer de modèle puis **Générer le PDF** crée une nouvelle version avec le texte existant,
sans appel IA et sans écraser l’ancienne. Les bandeaux sont inclus dans l’archive LaTeX.

### Installation

Les DocTypes et la page sont installés par `bench migrate`. `after_migrate` ajoute la section
Article. Sur un serveur hors Frappe Cloud, installer les dépendances déclarées dans
`pyproject.toml` avant de générer des PDF :

```sh
apt-get install --no-install-recommends texlive-xetex texlive-latex-extra texlive-fonts-recommended texlive-lang-arabic fonts-noto-core fonts-noto-cjk
bench --site SITE migrate
bench build --app aquaworld_ia
```

Un worker de la file `long` doit être actif. Les appels IA utilisent les réglages et le journal
existants de l'app. Aucun appel de génération d'image n'est nécessaire : les photos proviennent
des articles ou des documents sélectionnés. Maximum par dossier : 250 variantes, 12 sources,
20 illustrations ; 30 Mo par fichier et 40 pages utiles par PDF.

**Image de prod** : ces paquets sont installés par `images/custom/Containerfile` du dépôt frappe_docker depuis le
16/11/2026 (avant, l’aperçu échouait en prod : « XeLaTeX est absent du serveur »). La prod tourne sur Debian
bookworm, donc **TeX Live 2022**, le dev sur TeX Live 2024 : un gabarit qui compile sur le dev peut échouer en
prod. Premier cas, le 16/11/2026 : « Option clash for package xcolor » — en 2022, `eso-pic` charge `xcolor` sans
option ; le gabarit passe donc l’option `table` avant `\documentclass` (`\PassOptionsToPackage`) et charge
`xcolor` avant tout autre paquet (v0.59.2).

Le rendu utilise un modèle XeLaTeX contrôlé, des textes échappés et des images locales
rasterisées. L'exécution de commandes est désactivée avec `-no-shell-escape` ; le délai de
compilation est borné. Voir la [documentation XeTeX](https://tug.ctan.org/info/xetexref/xetex-reference.pdf).
Les symboles que Noto Sans ne couvre pas (flèches ↔ → ⇒, opérateurs ≤ ≥ ≈ ≠ ∞, coches, étoiles,
puces géométriques, dingbats) sont composés dans une police de secours trouvée sur le serveur
par `fc-list` (Noto Sans Symbols2, Noto Sans Symbols, DejaVu Sans, Noto Sans Math, Noto Sans CJK
SC — DejaVu Sans est présente dans l’image de prod) ; sans aucune, ils sont remplacés par un
équivalent texte (`↔` → `<->`, `≥` → `>=`, `✓` → `v`…). Avant le 06/11/2026, un « ↔ » écrit par
l’IA faisait refuser le PDF (« Missing character »).
L'arabe utilise `bidi` et Noto Naskh Arabic ; les scripts CJK et les principaux autres scripts
utilisent les familles Noto correspondantes. Une police manquante est signalée sans supprimer
la traduction enregistrée. La suite `aquaworld_ia.tests.test_documents_produit` contrôle les
versions, les permissions, les sources PDF/photo, les traductions (appels IA simulés) et les
PDF réels en français, arabe et chinois.
