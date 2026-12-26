{% include "aquaworld_ia/public/js/assistant_outils.js" %}

frappe.pages['documents-produit'].on_page_load = function(wrapper) {
  const page = frappe.ui.make_app_page({parent:wrapper,title:'Documents produit IA',single_column:true});
  // Static markup: CSS media-query braces must not pass through the Jinja-style compiler.
  $(frappe.templates.documents_produit).appendTo(page.main);
  wrapper.dp = new DocumentsProduit(page, $(page.main).find('.dp-root'));
  // L'assistant de l'outil (29/11/2026) : il lit ce que la page affiche et prépare des actions à confirmer.
  // Toute évolution de cette page se reporte dans sa notice — voir « Tenir l'assistant à jour » dans le README.
  wrapper.assistant = new aquaworld_ia.AssistantOutil({
    parent: wrapper, espace: 'documents_produit', bas: 84,
    ecran: () => {
      const dp=wrapper.dp;let modifie=false;
      try{modifie=!!(dp.name&&dp.data&&dp.root.find('.dp-bar').length&&dp.unsaved());}catch{modifie=false;}
      return {nom:dp.name||null,onglet:dp.activeTab,etape:dp.name?dp.activeStep:null,document:dp.current?.doc?.name||null,non_enregistre:modifie};
    },
    ouvrir: async b => {
      const dp=wrapper.dp;
      if(b.cible==='guide'){dp.openGuide();return true;}
      if(b.cible==='dossier'&&b.nom===dp.name&&frappe.get_route()[0]==='documents-produit'){if(b.etape)dp.showStep(b.etape);return true;}
      return false;
    },
    // Le coût d'une question s'ajoute à celui du dossier ouvert : le « Total du dossier » suit sans recharger.
    apres_reponse: r => {
      const dp=wrapper.dp;
      if(r.cout.document!==dp.name||!dp.data?.couts_ia)return;
      dp.data.couts_ia.total=r.cout.total;
      if(dp.root.find('.dp-costs').length)dp.renderCosts();
    },
    // Comme les boutons de la page : ce qui a changé est enregistré avant de lancer une action.
    avant_action: async () => {const dp=wrapper.dp;if(dp.name&&dp.data&&dp.root.find('.dp-bar').length&&dp.unsaved())await dp.enregistrerTout();},
    apres_action: async r => {
      const dp=wrapper.dp;
      // Réécrire une rubrique, répondre à un point (30/11/2026) : le texte de l'IA se pose dans la fiche ouverte,
      // surligné, sans être enregistré — comme « Réécrire avec l'IA » et « Traiter avec l'IA ». Ne pas recharger.
      if(r.appliquer)return dp.appliquerAssistant(r.appliquer);
      if(r.ouvrir?.cible!=='dossier'||r.ouvrir.nom!==dp.name)return false;
      try{sessionStorage.setItem('dp-step:'+dp.name,r.ouvrir.etape||'relire');}catch{/* l'étape par défaut s'ouvrira */}
      await dp.ouvrir();return true;
    },
  });
};
frappe.pages['documents-produit'].on_page_show = function(wrapper) { if (wrapper.dp) wrapper.dp.ouvrir(); };
const DP_API = 'aquaworld_ia.documents_produit.service.';
const dpEsc = v => frappe.utils.escape_html(String(v ?? ''));
const dpCall = async (method,args={}) => (await frappe.call({method:DP_API+method,args})).message;
const dpUrl = url => typeof url==='string' && /^\/(private\/)?files\//.test(url) ? dpEsc(url) : '';
const dpMoney = value => Number(value || 0).toLocaleString('fr-FR',{minimumFractionDigits:4,maximumFractionDigits:4})+' $';
const dpAction = action => ({fiche:'Fiche technique',manuel:'Manuel d’utilisation',les_deux:'Fiche + manuel',traduire:'Traduction',reecrire:'Réécriture d’une partie',illustrer:'Illustration d’une rubrique (graphe, tableau, image)',photos:'Lecture des photos des variantes',variantes:'Fiches par variante',assistant:'Questions à l’assistant'})[action] || action;
const DP_TYPES = {fiche:'Fiche technique',manuel:"Manuel d'utilisation"};
// Logo en filigrane (13/11/2026) : mêmes valeurs par défaut que mise_en_page.FILIGRANE_DEFAUTS.
const DP_FILIGRANE = {filigrane:0,filigrane_opacite:8,filigrane_largeur:60,filigrane_rotation:0,filigrane_pages:'toutes',filigrane_gris:0,filigrane_plan:'fond',filigrane_detourer:1};
// Tableau des caractéristiques par catégories (13/11/2026) — même rangement que structure.ranger_caracteristiques :
// les catégories de la liste dans son ordre, puis les autres dans leur ordre d'apparition, les lignes sans
// catégorie en dernier ; l'ordre à l'intérieur d'un groupe ne change pas. Sans aucune catégorie, rien ne bouge.
const dpRangerCaracs = (lignes,liste=[]) => {
  if(!lignes.some(l=>(l.categorie||'').trim()))return lignes.slice();
  const rangs=new Map(liste.map((c,i)=>[c.toLowerCase(),i])),suivants=new Map();
  const rang=l=>{const k=(l.categorie||'').trim().toLowerCase();if(!k)return liste.length+lignes.length+1;if(rangs.has(k))return rangs.get(k);if(!suivants.has(k))suivants.set(k,suivants.size);return liste.length+suivants.get(k);};
  return lignes.map((l,i)=>[rang(l),i,l]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]).map(x=>x[2]);
};
const dpLireCategories = brut => {const vues=new Set();return String(brut||'').split('\n').map(x=>x.trim().replace(/\s+/g,' ').slice(0,80)).filter(x=>x&&!vues.has(x.toLowerCase())&&vues.add(x.toLowerCase())).slice(0,20);};
const DP_BLOCKS = {presentation:'Description et photo principale',rubriques:'Rubriques du document',caracteristiques:'Caractéristiques techniques',variantes:'Gamme et configurations',illustrations:'Le produit en images'};
// Les quatre étapes du travail, dans l'ordre où on les fait : l'écran suit cet ordre (refonte du 06/11/2026).
const DP_POLICES={'':'Noto Sans (par défaut)',noto_sans:'Noto Sans',open_sans:'Open Sans',lato:'Lato',montserrat:'Montserrat',roboto:'Roboto',poppins:'Poppins',oswald:'Oswald',noto_serif:'Noto Serif',eb_garamond:'EB Garamond',inter:'Inter',manrope:'Manrope'};
const DP_AIDE_MOSAIQUE='Une grande vue à gauche et jusqu’à trois rangs à droite. Le logo et le QR peuvent partager un rang. La photo principale reste dans la présentation.';
const DP_AIDE_LIBRE='Galerie libre : chaque photo a sa largeur (% de la ligne). Les photos s’enchaînent de gauche à droite et passent à la ligne quand la ligne est pleine : 100 = une photo par ligne, 50 + 50 = deux côte à côte, 30 + 30 + 40 = trois. La hauteur suit les proportions de chaque photo.';
const DP_STEPS = {preparer:'Préparer',presenter:'Présenter',rediger:'Rédiger',relire:'Relire et produire'};
// Modèles de consignes de rédaction : un point de départ à modifier, jamais une preuve technique (cf. traitement.generer).
const DP_CONSIGNES = [
  {nom:'Particuliers', texte:'Public : particuliers, sans connaissance technique. Vocabulaire simple, phrases courtes, pas d’abréviations sans explication. Mettre en avant le confort d’usage, la qualité de l’eau obtenue et la simplicité d’entretien. Donner les gestes d’entretien courants (changement des filtres, nettoyage) avec leur fréquence quand elle est documentée.'},
  {nom:'Installateurs / plombiers', texte:'Public : plombiers et installateurs professionnels. Ton technique et direct. Détailler le raccordement, les dimensions, la pression et le débit de service, les contraintes d’installation (espace, évacuation, alimentation électrique). Signaler les erreurs d’installation fréquentes et les points de contrôle à la mise en service.'},
  {nom:'Revendeurs / B2B', texte:'Public : revendeurs et clients professionnels. Présenter la gamme et ses variantes de façon comparative : ce qui distingue chaque modèle (étages, membrane, options). Ton commercial mais factuel, sans superlatif non justifié. Mettre en avant les arguments de vente documentés et les applications types.'},
  {nom:'Fiche courte (1 page)', texte:'Fiche technique sur une page maximum. Présentation en trois phrases, puis uniquement les caractéristiques essentielles et les applications. Pas de rubrique longue : privilégier les listes et le tableau des variantes.'},
  {nom:'Manuel d’entretien détaillé', texte:'Manuel orienté entretien et dépannage. Détailler chaque opération d’entretien pas à pas (remplacement des cartouches, désinfection, contrôle des fuites), avec la fréquence et les signes qui indiquent qu’elle est nécessaire. Prévoir une rubrique de dépannage sous forme « symptôme → cause probable → action ». Rappeler les consignes de sécurité documentées avant toute intervention.'},
  {nom:'Export / traduction', texte:'Document destiné à être traduit en plusieurs langues. Phrases courtes et sans tournures idiomatiques, vocabulaire technique standard, unités internationales (bar, L/h, mm). Éviter les références propres au marché local (normes ou services locaux) sauf si elles sont dans les sources.'},
];
const dpLayoutDefault = () => ({position_photo:'apres',largeur_photo:65,hauteur_photo:65,alignement_titre:'gauche',couleur:'#087E8B',ordre:['presentation','illustrations','rubriques','caracteristiques','variantes'],position_marque:'avant_titre',alignement_marque:'gauche',largeur_logo:32,afficher_nom_marque:0,logo_x:150,logo_y:8,photos_variantes:0,regrouper_photos_qr:1,conserver_galerie_sur_une_page:1,colonnes_photos:1,hauteur_vignettes:55,style_galerie:'mosaique',photo_grande:'',tableau_variantes:'croise',sauts_page:[],alignement_galerie:'gauche',largeur_galerie:100,galerie_pleine_page:0,largeurs_photos:{},police:'',police_titres:'',taille_police:10,largeur_grande:62,legendes_galerie:1,legende_alignement:'centre',legende_couleur:'texte',largeur_mosaique:100,libelle_croise:'nom_sans_parent',style_titres:'simple',sommaire:0,alignement_vertical_photo:'haut',qr_url:'',qr_legende:'',qr_position:'illustrations',qr_alignement:'droite',qr_taille:22});
const dpLogoUrl = b => dpUrl(b?.logo)+(b?.logo_hash?'?v='+encodeURIComponent(b.logo_hash):'');
// Dispositions d'une illustration ou d'un tableau dans sa rubrique (07/11/2026) : un pictogramme par choix.
const DP_POSITIONS={droite:'Texte à gauche · à droite',gauche:'À gauche · texte à droite',dessous:'Sous le texte',dessus:'Au-dessus du texte'};
const dpPict=(kind,pos)=>{
  const c='var(--primary,#087E8B)';
  const bloc=(x,y,w,h)=>kind==='tableau'?`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="1" fill="none" stroke="${c}" stroke-width="1.2"/><line x1="${x}" y1="${y+h/2}" x2="${x+w}" y2="${y+h/2}" stroke="${c}"/><line x1="${x+w/2}" y1="${y}" x2="${x+w/2}" y2="${y+h}" stroke="${c}"/>`:`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="1.5" fill="${c}" opacity=".7"/>`;
  const lignes=(x,y,w,n)=>Array.from({length:n},(_,i)=>`<rect x="${x}" y="${y+i*4}" width="${w}" height="1.6" rx=".8" fill="#9aa3ad"/>`).join('');
  const g={droite:lignes(3,4,18,6)+bloc(24,4,13,20),gauche:bloc(3,4,13,20)+lignes(19,4,18,6),dessous:lignes(3,3,34,3)+bloc(8,16,24,9),dessus:bloc(8,3,24,9)+lignes(3,16,34,3)}[pos];
  return `<svg viewBox="0 0 40 28" width="40" height="28" aria-hidden="true">${g}</svg>`;};
const dpLayoutPicker=(cls,valeur,kind,sansCotes=false)=>`<div class="dp-layout-pick" role="radiogroup"><input type="hidden" class="${cls}" value="${dpEsc(valeur)}">${Object.entries(DP_POSITIONS).map(([v,l])=>{const off=sansCotes&&(v==='droite'||v==='gauche');return `<button type="button" class="dp-layout-opt ${v===valeur?'active':''}" data-value="${v}" role="radio" aria-checked="${v===valeur}" title="${l}${off?' — indisponible : l’autre élément est déjà à côté du texte':''}" ${off?'disabled':''}>${dpPict(kind,v)}</button>`;}).join('')}</div>`;
const dpMenu=(label,items)=>`<div class="btn-group dp-menu"><button type="button" class="btn btn-default btn-xs dropdown-toggle" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false">${label} ▾</button><div class="dropdown-menu">${items.map(([cls,txt,off])=>`<button type="button" class="dropdown-item ${cls}" ${off?'disabled title="Illustrez la version française puis traduisez"':''}>${txt}</button>`).join('')}</div></div>`;
const DP_GRAPHES={barres:'barres',barres_horizontales:'barres horizontales',courbe:'courbe',secteurs:'secteurs'};
const dpGrapheLibelle=g=>`${DP_GRAPHES[g.type]||g.type} · ${(g.categories||[]).length} catégorie(s) · ${(g.series||[]).length} série(s)${g.titre?' · '+g.titre:''}`;
// Aperçu simplifié d'un graphe de données à l'écran ; le PDF le compose en vectoriel (pgfplots).
const dpGraphSvg=g=>{const W=140,H=90,p=8,cats=g.categories||[],series=g.series||[],cols=['#087E8B','#6fb7bf','#8a8f98','#bfe0e3'];const vals=series.flatMap(s=>s.valeurs||[]),max=Math.max(1,...vals.map(v=>Math.abs(Number(v)||0)));let body='';
  if(g.type==='secteurs'){const tot=vals.reduce((a,b)=>a+Math.max(0,b),0)||1;let a=-Math.PI/2;const cx=W/2,cy=H/2,r=38;body=vals.map((v,i)=>{const b=a+2*Math.PI*Math.max(0,v)/tot,x1=cx+r*Math.cos(a),y1=cy+r*Math.sin(a),x2=cx+r*Math.cos(b),y2=cy+r*Math.sin(b),big=b-a>Math.PI?1:0,d=`M${cx},${cy}L${x1},${y1}A${r},${r},0,${big},1,${x2},${y2}Z`;a=b;return `<path d="${d}" fill="${cols[i%cols.length]}" stroke="white"/>`;}).join('');}
  else if(g.type==='courbe'){body=series.map((s,k)=>`<polyline fill="none" stroke="${cols[k%cols.length]}" stroke-width="2" points="${(s.valeurs||[]).map((v,i)=>`${p+i*(W-2*p)/Math.max(1,cats.length-1)},${H-p-(H-2*p)*Math.max(0,v)/max}`).join(' ')}"/>`).join('');}
  else{const horiz=g.type==='barres_horizontales',n=cats.length||1,m=series.length||1,slot=(horiz?H-2*p:W-2*p)/n,bw=slot*0.7/m;body=series.map((s,k)=>(s.valeurs||[]).map((v,i)=>{const len=(horiz?W-2*p:H-2*p)*Math.max(0,v)/max,off=p+i*slot+slot*0.15+k*bw;return horiz?`<rect x="${p}" y="${off}" width="${len}" height="${bw}" fill="${cols[k%cols.length]}"/>`:`<rect x="${off}" y="${H-p-len}" width="${bw}" height="${len}" fill="${cols[k%cols.length]}"/>`;}).join('')).join('');}
  return `<svg viewBox="0 0 ${W} ${H}" aria-label="Aperçu du graphe">${body}</svg>`;};

// Plan du document (12/11/2026) : rubriques proposées par type ; l'utilisateur coche, ordonne, ajoute les siennes.
const DP_PLAN_SUGGESTIONS={fiche:['Applications','Points forts','Fonctionnement','Composition','Installation','Utilisation','Entretien','Options et accessoires'],
  manuel:['Consignes de sécurité','Contenu de l’emballage','Installation','Mise en service','Utilisation','Entretien','Dépannage','Garantie et service']};
// Même règle que plan.cle côté serveur : casse, accents et ponctuation ne distinguent pas deux rubriques.
const dpPlanCle=t=>String(t||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
const dpPlanResume=plan=>plan.map(r=>r.titre+(r.sous.length?' ('+r.sous.join(' ; ')+')':'')).join(' → ');

class DocumentsProduit {
  constructor(page, root) { this.page=page; this.root=root; this.name=null; this.current=null; this.dirty=false; this.activeTab='fiche'; this.activeStep='preparer'; this.selectedVersions={}; }
  async ouvrir() {
    clearTimeout(this.timer); this.name=frappe.get_route()[1] || null;
    this.loadSequence=(this.loadSequence||0)+1;this.jobTarget=null;this.selectedVersions={};this.varianteActive=null;
    this.root.html('<div class="dp-card">Chargement…</div>');
    if (!this.name) return this.liste();
    this.data=await dpCall('charger',{name:this.name}); this.current=null; this.dirty=false;
    let tab=frappe.get_route()[2];
    if(!Object.hasOwn(DP_TYPES,tab)){try{tab=sessionStorage.getItem('dp-tab:'+this.name);}catch{tab=null;}}
    this.activeTab=Object.hasOwn(DP_TYPES,tab)?tab:this.data.documents.some(v=>v.type_document===DP_TYPES.fiche)?'fiche':this.data.documents.some(v=>v.type_document===DP_TYPES.manuel)?'manuel':'fiche';
    let step=null;try{step=sessionStorage.getItem('dp-step:'+this.name);this.liveLayout=sessionStorage.getItem('dp-live:'+this.name)==='1';this.liveReview=sessionStorage.getItem('dp-live-review:'+this.name)==='1';}catch{step=null;}
    this.activeStep=Object.hasOwn(DP_STEPS,step)?step:this.documentsActifs().length?'relire':'preparer';
    this.rendre(); this.poll();
  }
  async liste() {
    const rows=await dpCall('lister');
    this.root.html(`<div class="dp-top"><div><h2>Documents produit</h2><div class="dp-sub">Fiches techniques et manuels en français · traductions à la demande</div></div><button class="btn btn-primary dp-new">Créer un dossier produit</button></div>
    <div class="dp-documents">${rows.map(d=>`<a class="dp-doc-link" href="/app/documents-produit/${encodeURIComponent(d.name)}"><b>${dpEsc(d.titre)}</b><div class="dp-sub">${dpEsc(d.article)} · ${d.documents.length} version(s) enregistrée(s)</div></a>`).join('') || '<div class="dp-card">Choisissez un article pour préparer sa fiche technique et son manuel.</div>'}</div>`);
    this.root.find('.dp-new').on('click',()=>frappe.prompt([{fieldtype:'Link',fieldname:'article',label:'Article parent ou variante',options:'Item',reqd:1}], async v=>{
      const r=await dpCall('creer',v); frappe.set_route('documents-produit',r.name);
    },'Créer un dossier produit','Ouvrir le dossier'));
  }
  scopeOptions(value='',courante=false) {
    const selection=courante?this.root.find('.dp-variants input:checked').map((_,el)=>el.value).get():this.data.dossier.variantes.map(r=>r.article);
    if(value===this.data.dossier.article)value='';
    return `<option value="">Toute la gamme</option>${selection.map(article=>`<option value="${dpEsc(article)}" ${article===value?'selected':''}>${dpEsc(article)}</option>`).join('')}${value&&!selection.includes(value)?`<option value="${dpEsc(value)}" selected>${dpEsc(value)} — variante non sélectionnée</option>`:''}`;
  }
  typeActif() { return DP_TYPES[this.activeTab]; }
  // Fiches par variante (12/11/2026) : l'éditeur de l'étape Relire montre la fiche du produit, ou celle de la variante
  // ouverte depuis le tableau « Fiches par variante » — ses versions remplacent alors celles du produit dans la liste.
  varianteOuverte() { return this.activeTab==='fiche'?(this.varianteActive||''):''; }
  cleVersions() { return this.activeTab+(this.varianteOuverte()?':'+this.varianteOuverte():''); }
  documentsActifs() { const variante=this.varianteOuverte(); return this.data.documents.filter(v=>v.type_document===this.typeActif()&&(v.variante||'')===variante); }
  busy() { return ['En attente','En cours'].includes(this.data.dossier.etat_traitement); }
  async switchTab(tab) {
    if(!Object.hasOwn(DP_TYPES,tab)||tab===this.activeTab||this.switchingTab||this.busy())return;
    this.switchingTab=true;this.showState(this.data.dossier);
    try {
      if(this.dirty)await this.saveDocument();
      await this.saveConfig();
      if(this.current)this.selectedVersions[this.cleVersions()]=this.current.doc.name;
      this.loadSequence=(this.loadSequence||0)+1;
      this.data=await dpCall('charger',{name:this.name});
      this.activeTab=tab;this.current=null;this.dirty=false;this.varianteActive=null;
      try{sessionStorage.setItem('dp-tab:'+this.name,tab);}catch{/* Le choix reste utilisable sans stockage navigateur. */}
      this.rendre();
    }finally{this.switchingTab=false;this.showState(this.data.dossier);}
  }
  // ---------------------------------------------------------------- étapes
  showStep(step) {
    if(!Object.hasOwn(DP_STEPS,step))return;
    this.activeStep=step;
    try{sessionStorage.setItem('dp-step:'+this.name,step);}catch{/* sans stockage, l'étape repart de la valeur par défaut */}
    this.root.find('.dp-step').each((_,el)=>{el.hidden=el.dataset.step!==step;});
    this.root.find('.dp-step-btn').each((_,el)=>{const actif=el.dataset.step===step;el.classList.toggle('active',actif);el.setAttribute('aria-current',actif?'step':'false');});
    if(step==='relire'&&this.current&&!this.root.find('.dp-review-live img').length)this.planifierPages('review',200);
    if(step==='presenter'&&!this.root.find('.dp-live-pages img').length)this.planifierPages('layout',200);
    this.updateBar();
  }
  stepStatus() {
    // Ce que chaque étape a de fait ou de manquant : lu dans l'écran, pas dans la base, pour suivre la saisie en cours.
    const v=this.configValues(),d=this.data,versions=this.documentsActifs(),m=this.layoutValues();
    const marque=this.brandInfo,logo=marque&&dpUrl(marque.logo);
    const defaut=JSON.stringify({...dpLayoutDefault(),...m})===JSON.stringify(dpLayoutDefault());
    const points=this.current&&this.current.doc.type_document===this.typeActif()?this.root.find('.dp-check[data-resolu="0"]').length:null;
    const fr=versions.filter(x=>x.langue==='fr').length,valides=versions.filter(x=>x.statut==='Validé').length;
    return {
      preparer:[
        {ok:v.variantes.length>0||!d.variantes.length,txt:d.variantes.length?`${v.variantes.length} / ${d.variantes.length} variantes`:'produit sans variante'},
        {ok:v.sources.length>0,opt:true,txt:v.sources.length?`${v.sources.length} source${v.sources.length>1?'s':''}`:'aucune source'},
        {ok:v.images.length>0,opt:true,txt:v.images.length?`${v.images.length} photo${v.images.length>1?'s':''}`:'aucune photo'}],
      presenter:[
        {ok:!!logo,opt:true,txt:this.brandLoading?'logo…':logo?`logo ${marque.name}`:'pas de logo'},
        {ok:!!v.entete,opt:true,txt:v.entete?`en-tête : ${v.entete}`:'en-tête : logo seul'},
        {ok:!defaut,opt:true,txt:defaut?'mise en page par défaut':'mise en page personnalisée'}],
      rediger:[
        {ok:fr>0,txt:fr?`${fr} version${fr>1?'s':''} en français`:'rien de rédigé'},
        ...(d.dossier.etat_traitement?[{ok:!['Échec'].includes(d.dossier.etat_traitement),txt:d.dossier.etat_traitement}]:[])],
      relire:[
        {ok:versions.length>0,txt:versions.length?`${versions.length} version${versions.length>1?'s':''}`:'aucune version'},
        ...(points!==null?this.etatControles(points):[]),
        {ok:valides>0,opt:true,txt:valides?`${valides} validée${valides>1?'s':''}`:'aucune validée'}],
    };
  }
  etatControles(points) {
    const d=this.current.diagnostic;
    const lignes=[{ok:!points,txt:`${points} point${points>1?'s':''} à vérifier`}];
    if(d){
      lignes.push({ok:!d.bloquants,txt:`${d.bloquants} constat${d.bloquants>1?'s':''} bloquant${d.bloquants>1?'s':''}`});
      if(d.avertissements)lignes.push({opt:true,txt:`${d.avertissements} avertissement${d.avertissements>1?'s':''}`});
    }else lignes.push({opt:true,txt:'Contrôles à charger'});
    if(this.unsaved())lignes.push({opt:true,txt:'Enregistrer pour recalculer'});
    return lignes;
  }
  renderSteps() {
    const etat=this.stepStatus();
    this.root.find('.dp-steps').html(Object.entries(DP_STEPS).map(([k,label],i)=>`<button type="button" class="dp-step-btn ${k===this.activeStep?'active':''}" data-step="${k}" aria-current="${k===this.activeStep?'step':'false'}"><span class="dp-step-num">${i+1}</span><span class="dp-step-body"><b>${label}</b>${etat[k].map(s=>`<small class="${s.ok?'dp-ok':s.opt?'dp-opt':'dp-ko'}">${s.ok?'✔':s.opt?'–':'✖'} ${dpEsc(s.txt)}</small>`).join('')}</span></button>`).join(''));
    this.root.find('.dp-step-btn').on('click',e=>this.showStep(e.currentTarget.dataset.step));
  }
  unsaved() { return this.dirty||JSON.stringify(this.configValues())!==this.lastConfig; }
  updateBar() {
    const bar=this.root.find('.dp-bar');if(!bar.length)return;
    const modif=this.unsaved(),manuel=this.activeTab==='manuel';
    bar.find('.dp-bar-state').text(this.saving?'Enregistrement…':this.busy()?'Traitement en cours…':modif?'Modifications non enregistrées':'Tout est enregistré').toggleClass('dp-bar-dirty',modif&&!this.busy()&&!this.saving);
    bar.find('.dp-save-all').prop('disabled',!modif||this.busy()||!this.data.peut_ecrire||!!this.switchingTab||!!this.saving).text(this.saving?'Enregistrement…':'Enregistrer');
    this.root.find('.dp-confirmer').prop('disabled',modif||this.busy()||!!this.saving);
    const v=this.configValues();
    bar.find('.dp-bar-hint').text(v.sources.length||v.images.length?'':'Sans source ni photo, l’IA part des seules données de l’article.');
    bar.find('[data-generate]').text(manuel?'Créer le manuel':'Créer la fiche technique');
    this.renderSteps();
  }
  async enregistrerTout() {
    // Un seul enregistrement à la fois : un second clic pendant l'attente créait une seconde version identique
    // (versions par paires à la même seconde, 06/11/2026). Le bouton est verrouillé et l'état affiché.
    if(this.saving)return;
    this.saving=true;this.updateBar();
    try{if(this.dirty)await this.saveDocument();else await this.saveConfig(true);}
    catch(e){if(e?.message!=='Variante non sélectionnée')throw e;}
    finally{this.saving=false;this.updateBar();}
  }
  // ---------------------------------------------------------------- aide
  usageGuideBody() {
    const manuel=this.activeTab==='manuel',creer=manuel?'Créer le manuel':'Créer la fiche technique';
    return `<div class="dp-help-body">
        <p>${manuel?'Cet onglet prépare un manuel pour accompagner l’installation, l’utilisation, l’entretien et le dépannage du produit, à partir des informations disponibles.':'Cet onglet prépare une fiche pour présenter le produit, ses applications, ses caractéristiques techniques et les variantes sélectionnées.'}</p>
        <ol class="dp-help-steps">
          <li><strong>Préparer.</strong> Cochez les variantes couvertes, ajoutez vos sources avec <b>Ajouter un document</b> et choisissez les photos avec <b>Choisir les photos des articles</b> (plusieurs vues par variante, ou <b>Suggérer les photos principales</b>). <b>Importer des photos</b> accepte plusieurs fichiers. Chaque photo garde sa variante, sa légende et son ordre ; la première est la <b>Photo principale</b>.
            <p>${manuel?'Ajoutez les notices du fabricant, les schémas et les photos utiles aux étapes d’installation ou d’entretien. Dans Plan du manuel, choisissez les rubriques à rédiger ; dans Consignes de rédaction, indiquez le public visé et le style.':'Vérifiez les données de l’article en cliquant sur sa référence en haut de la page. Renseignez les dimensions, matériaux, performances et applications dans l’article ou les documents sources. Dans Plan de la fiche technique, choisissez les rubriques à rédiger ; utilisez Consignes de rédaction pour le public visé et le style.'}</p>
            <p><b>Sans PDF de référence :</b> l’IA part des données de l’article et des variantes. Pour ${manuel?'le manuel':'la fiche du produit'}, vos consignes guident la rédaction et ne remplacent pas une source technique. Les informations manquantes restent à vérifier${manuel?', notamment les procédures d’installation, d’utilisation et de sécurité':''}.</p>
          </li>
          <li><strong>Présenter.</strong> Réglez <b>Marque et logo</b>, <b>En-tête des PDF</b> et <b>Mise en page</b>. La marque, l’en-tête, les sources et les photos sont communs à la fiche et au manuel ; la mise en page est propre à chaque onglet.</li>
          <li><strong>Rédiger.</strong> <b>Régler les modèles par outil</b> ouvre les réglages IA. Cliquez sur <b>${creer}</b> : l’IA rédige le contenu et enregistre une version française ; le coût estimé apparaît dans l’historique du dossier.
            <p>${manuel?'Les rubriques couvrent les étapes d’installation, de mise en service, d’utilisation, d’entretien et de dépannage selon les sources. Relisez en particulier les procédures, les réglages et les consignes de sécurité.':'L’IA prépare le titre, la présentation, les rubriques et les caractéristiques. La structure est prévue par l’outil ; les informations disponibles déterminent les rubriques remplies.'}</p>
          </li>
          <li><strong>Relire et produire.</strong> Choisissez une version, corrigez le titre, la présentation, les rubriques, les caractéristiques et les légendes, puis <b>Enregistrer</b>. Traitez chaque <b>point à vérifier</b> et cliquez-le pour le marquer résolu (barré) ; vérifiez les constats de la version enregistrée. Ceux qui sont bloquants empêchent aussi de valider une rédaction de l’agent. <b>Générer le PDF</b> compose le document sans appel IA ; <b>Valider et générer le PDF</b> fige la version. <b>Traduire</b> crée une version dans une autre langue, à relire avant son PDF.
            <p>Chaque rubrique se déplace avec <b>↑ ↓</b>. Sous son texte : <b>Ajouter une image ou un graphe</b> (fichier du dossier ou du PC, illustration générée par l’IA, ou graphe préparé par l’IA depuis les données du document) et <b>Ajouter un tableau</b> (vide, ou rédigé par l’IA). Chaque élément a sa <b>disposition</b> (à droite ou à gauche du texte, dessous, dessus), sa largeur et sa légende ; une image se retouche par l’IA, un graphe ou un tableau se modifie par l’IA avec une instruction.</p></li>
        </ol>
        <div class="dp-help-grid">
          <section><h4>Logo de la marque : ajouter et placer</h4>
            <p>Dans <b>Marque et logo</b>, choisissez une marque ou utilisez <b>Créer une marque</b>. Cliquez sur <b>Ajouter / remplacer le logo</b> pour importer son image. Le logo est partagé avec les autres produits de cette marque.</p>
            <p>Dans <b>Mise en page → Zone de marque</b>, choisissez une position ou cliquez sur <b>Déplacer le logo à la souris</b>. Faites glisser son cadre sur la première page A4, ou saisissez les distances depuis les bords. <b>Actualiser le fond PDF</b> affiche le contenu pour vérifier l’emplacement.</p>
          </section>
          <section><h4>En-tête et pied de page</h4>
            <p>Dans <b>En-tête des PDF</b>, cliquez sur <b>Créer un en-tête</b> : nom du modèle, disposition, logo, coordonnées, pied de page, avec aperçu. <b>Enregistrer et utiliser</b> le sélectionne dans le dossier. L’en-tête et le pied de page se répètent sur chaque page ; le numéro de page est ajouté automatiquement.</p>
            <p><b>Réglages avancés</b> ouvre la fiche native pour les modèles en image ou en HTML. Pour garder aussi le logo dans le corps du document, cochez <b>Afficher aussi le logo de la marque avec un en-tête personnalisé</b>.</p>
          </section>
          <section><h4>Photo, description et ordre des blocs</h4>
            <p>Dans <b>Mise en page</b>, choisissez <b>Une colonne</b> ou <b>Deux colonnes</b>, le côté, la largeur et la hauteur de la photo, l’alignement vertical du texte face à la photo (en haut ou centré, en deux colonnes), l’alignement du titre, la couleur des titres et l’ordre des blocs (flèches ou glisser-déposer). Les photos des variantes peuvent être regroupées avec leur référence, sur une à trois colonnes.</p>
            <p>Un changement de mise en page, de logo, de photos ou d’en-tête s’applique en générant le PDF, sans nouvelle rédaction IA. Un changement de marque commerciale ou l’ajout de variantes demande une nouvelle rédaction.</p>
          </section>
          <section><h4>Rubriques : image, graphe, tableau</h4>
            <p>Un <b>graphe depuis les données</b> n’est pas une image : l’IA choisit les catégories et les séries (barres, barres horizontales, courbe, secteurs) dans l’article, les caractéristiques et les sources, le PDF le compose en vectoriel et ses libellés sont traduits avec la version. Une valeur absente des données fait refuser le graphe ou le tableau : ajoutez-la dans l’article, le texte de la rubrique ou l’instruction.</p>
            <p>Une <b>illustration générée</b> (schéma, pictogramme) est sans texte ni chiffre : les libellés vont dans la légende. Image, graphe et tableau n’apparaissent qu’après <b>Enregistrer</b> ; les pages PDF en direct les montrent à leur place.</p>
          </section>
          ${manuel?'':`<section><h4>Fiches par variante</h4>
            <p>À l’étape <b>Relire et produire</b>, <b>Fiches par variante</b> crée une fiche technique pour chaque variante cochée du dossier. Chaque fiche reprend la fiche du produit, que l’IA <b>adapte à la configuration</b> de la variante (étapes, usages, entretien, tableau technique), et y ajoute ses <b>spécificités</b>, rédigées d’après ses attributs, sa description et ses photos (l’image de l’article et ses pièces jointes).</p>
            <p><b>Créer / actualiser les fiches</b> lit d’abord les photos pas encore lues (une image partagée n’est lue qu’une fois), puis traite toutes les variantes en une seule tâche. Relisez ce que l’IA a vu avec <b>Photos lues — observations…</b> : une observation corrigée n’est plus relue. <b>Ouvrir</b> affiche la fiche d’une variante dans l’éditeur ; ce qui est « Propre à cette variante » est conservé aux actualisations, ce qui est « Repris de la fiche du produit » se corrige dans la fiche du produit.</p>
            <p>Une fiche passe <b>À actualiser</b> quand la fiche du produit, la variante, ses photos ou leurs observations changent. <b>Valider les fiches prêtes</b> valide celles qui sont à jour et sans point à vérifier, et joint leur PDF à l’article de la variante ; la fiche du produit doit être validée d’abord.</p>
          </section>`}
          <section><h4>Versions et coût</h4>
            <p>Chaque rédaction, correction ou PDF crée une nouvelle version ; les anciennes sont conservées. <b>Créer les deux</b> lance la fiche et le manuel.</p>
            <p>Rédaction, réécriture d’une partie, graphe, tableau et image par l’IA, lecture des scans et traduction consomment des jetons ; corrections, placement du logo et composition PDF n’ajoutent aucun coût. <b>Détail des coûts</b> affiche les modèles, les tarifs et chaque génération.</p>
          </section>
        </div></div>`;
  }
  openGuide() {
    frappe.msgprint({title:`Guide · ${this.activeTab==='manuel'?'Manuel d’utilisation':'Fiche technique'}`,wide:true,message:this.usageGuideBody()});
  }
  // ---------------------------------------------------------------- mise en page (étape 2)
  layoutSummary() {
    const m=this.layoutValues(),cote=['gauche','droite'].includes(m.position_photo);
    const marque={libre:'logo placé librement',avant_titre:'logo au-dessus du titre',apres_titre:'logo sous le titre',fin_document:'logo en fin de document',masquee:'zone de marque masquée'}[m.position_marque];
    const mosaique=(m.style_galerie==='mosaique'?' · galerie en mosaïque':m.style_galerie==='libre'?' · galerie libre':'')+(m.police?' · '+(DP_POLICES[m.police]||m.police):'')+(m.tableau_variantes==='croise'?' · tableau croisé':'');
    const qr=m.qr_url?` · QR code ${{avant_titre:'au-dessus du titre',apres_titre:'sous le titre',illustrations:'dans les illustrations',fin_document:'en fin de document'}[m.qr_position]}`:'';
    const filigrane=m.filigrane?' · logo en filigrane':'';
    // Fiche 1 page (23/12/2026) : habillage fixe, seul le QR de cette mise en page y sert.
    if(this.activeTab==='fiche'&&m.modele==='une_page')return `Fiche 1 page · habillage fixe${m.qr_url?' · QR du produit en pied':' · sans QR'} · sigle en filigrane`;
    return `${cote?`2 colonnes · photo à ${m.position_photo}`:`1 colonne · photo ${m.position_photo==='avant'?'au-dessus':'en dessous'}`} · ${marque} · photos des variantes ${m.photos_variantes===2?'en vignette dans le tableau':m.photos_variantes?'avec leur référence':'dans les illustrations'}${mosaique}${qr}${filigrane}`;
  }
  renderStructure() {
    const z=this.root.find('.dp-layout'),m=this.layoutValues();
    const options=(items,value)=>Object.entries(items).map(([v,label])=>`<option value="${v}" ${v===value?'selected':''}>${label}</option>`).join('');
    z.html(`<summary><span>Mise en page · ${this.cleDisposition()==='variante'?'variantes':this.activeTab==='fiche'?'fiche technique':'manuel'}</span><small class="dp-layout-summary">${dpEsc(this.layoutSummary())}</small></summary>
      <div class="dp-designer-grid"><div>
      ${this.activeTab==='fiche'?`<div class="dp-bloc dp-bloc-fixe"><div class="dp-bloc-head"><h3>Modèle de la fiche</h3></div>
      ${this.choixDisposition()}
      <label class="dp-label">Modèle<select class="form-control dp-modele-fiche">${options({'':'Fiche détaillée — plusieurs pages, réglages ci-dessous','une_page':'Fiche 1 page — habillage fixe'},m.modele||'')}</select></label>
      <p class="dp-muted dp-modele-fiche-aide" ${m.modele==='une_page'?'':'hidden'}>Une seule page, toujours habillée de la même façon : en-tête, « FICHE TECHNIQUE / référence », grand titre, sous-titre, présentation, points clés, première photo du produit, caractéristiques en deux tableaux, rubriques sur deux colonnes ; en pied, le QR du produit et l’état du document ; derrière toute la page, le sigle de l’entreprise en filigrane léger. De cette mise en page servent seulement le lien et la légende du QR, et l’intensité, la largeur et l’inclinaison du « Logo en filigrane » (inutile de le cocher) : les autres réglages restent en mémoire pour la fiche détaillée. Le sous-titre et les points clés se saisissent à l’étape Relire. Si l’aperçu annonce 2 pages, raccourcissez les textes.</p></div>`:''}
      <p class="dp-muted">Les réglages suivent l’ordre du document : déplacez un bloc avec ses flèches (ou en le glissant) et ses réglages suivent.</p>
      <div class="dp-bloc dp-bloc-fixe"><div class="dp-bloc-head"><h3>Titre et marque</h3><span class="dp-muted">toujours en tête</span></div>
      <div class="dp-grid"><label class="dp-label">Alignement du titre<select class="form-control dp-layout-title-align">${options({gauche:'À gauche',centre:'Centré',droite:'À droite'},m.alignement_titre)}</select></label>
      <label class="dp-label">Couleur des titres<input class="form-control dp-layout-color" type="color" value="${m.couleur}" style="width:90px;height:36px"></label>
      <label class="dp-label">Style des titres de section<select class="form-control dp-style-titres">${options({simple:'Texte en couleur',souligne:'Souligné (filet en couleur)',barre:'Barre latérale',fond:'Bandeau coloré'},m.style_titres)}</select></label>
      <label class="dp-label">Sommaire (titres des blocs et des rubriques, cliquables)<select class="form-control dp-sommaire">${options({0:'Aucun',2:'Sur sa propre page, le document commence page suivante',1:'Au début, dans le fil de la première page'},String(m.sommaire))}</select></label>
      <label class="dp-label">Police du texte<select class="form-control dp-police">${options(DP_POLICES,m.police)}</select></label>
      <label class="dp-label">Police des titres<select class="form-control dp-police-titres">${options({'':'Comme le texte',...Object.fromEntries(Object.entries(DP_POLICES).filter(([k])=>k))},m.police_titres)}</select></label>
      <label class="dp-label">Taille du texte (points)<select class="form-control dp-taille-police">${options({9:'9 — compact',10:'10 — standard',11:'11 — confortable',12:'12 — grand'},String(m.taille_police))}</select></label>
      <p class="dp-muted dp-full">Polices livrées avec l’outil (licence libre) : le PDF les embarque, quel que soit le serveur. Les langues en écriture non latine gardent leur police dédiée.</p>
      <label class="dp-label dp-full" style="margin-top:6px"><input type="checkbox" class="dp-filigrane" ${m.filigrane?'checked':''}> Logo en filigrane — le logo de l’entreprise, très pâle, en fond de page</label>
      <div class="dp-full dp-filigrane-reglages" style="display:${m.filigrane?'grid':'none'};grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 14px">
        <label class="dp-label">Intensité <span class="dp-filigrane-opacite-valeur">${m.filigrane_opacite} %</span><input type="range" class="dp-filigrane-opacite" min="3" max="20" step="1" value="${m.filigrane_opacite}"></label>
        <label class="dp-label">Largeur <span class="dp-filigrane-largeur-valeur">${m.filigrane_largeur} % de la page</span><input type="range" class="dp-filigrane-largeur" min="20" max="100" step="5" value="${m.filigrane_largeur}"></label>
        <label class="dp-label">Inclinaison<select class="form-control dp-filigrane-rotation">${options({0:'Droit',30:'Incliné à 30°',45:'Incliné à 45°'},String(m.filigrane_rotation))}</select></label>
        <label class="dp-label">Pages<select class="form-control dp-filigrane-pages">${options({toutes:'Toutes les pages',premiere:'La première page seulement'},m.filigrane_pages)}</select></label>
        <label class="dp-label">Position<select class="form-control dp-filigrane-plan">${options({fond:'En arrière-plan — les photos passent devant',dessus:'Par-dessus tout — visible aussi sur les photos'},m.filigrane_plan)}</select></label>
        <label class="dp-label" style="align-self:end"><input type="checkbox" class="dp-filigrane-gris" ${m.filigrane_gris?'checked':''}> En gris plutôt qu’en couleur</label>
        <label class="dp-label dp-full"><input type="checkbox" class="dp-filigrane-detourer" ${m.filigrane_detourer?'checked':''}> Rendre transparent le fond blanc des photos — le logo se voit autour du produit, jamais dessus (en arrière-plan seulement)</label>
        <p class="dp-muted dp-full">Le logo est celui des Réglages Aquaworld IA (« Logo du filigrane ») ; sans logo réglé, la goutte AquaWorld. En arrière-plan, il se voit derrière le texte et à travers les lignes colorées des tableaux ; le produit d’une photo le recouvre, pas son fond blanc. L’aperçu PDF le montre tel qu’il s’imprime.</p></div></div>
      <div class="dp-brand-zone-settings" style="border:0;margin:0;padding:0"><h4 style="font-size:13px;margin:12px 0 6px">Zone de marque</h4>
      <p class="dp-muted dp-zone-brand-status" role="status"></p>
      <div class="dp-actions"><button class="btn btn-default btn-sm dp-enable-free-logo">Déplacer le logo à la souris</button></div>
      <div class="dp-grid"><label class="dp-label">Position de la zone de marque<select class="form-control dp-layout-brand-position">${options({libre:'Placement libre sur la première page',avant_titre:'Au-dessus du titre',apres_titre:'Sous le titre',fin_document:'À la fin du document',masquee:'Masquer cette zone'},m.position_marque)}</select></label>
      <label class="dp-label">Alignement du logo<select class="form-control dp-layout-brand-align">${options({gauche:'À gauche',centre:'Centré',droite:'À droite'},m.alignement_marque)}</select></label>
      <label class="dp-label">Largeur maximale du logo (mm)<input class="form-control dp-layout-logo-width" type="number" min="10" max="70" step="1" value="${m.largeur_logo}"></label>
      <label class="dp-label"><input type="checkbox" class="dp-layout-brand-name" ${m.afficher_nom_marque?'checked':''}> Afficher aussi le nom dans cette zone</label></div>
      <div class="dp-free-controls"><div class="dp-grid"><label class="dp-label">Distance depuis le bord gauche (mm)<input class="form-control dp-logo-x" type="number" step="0.1" min="0" value="${m.logo_x}"></label><label class="dp-label">Distance depuis le bord haut (mm)<input class="form-control dp-logo-y" type="number" step="0.1" min="0" value="${m.logo_y}"></label></div><p class="dp-muted">Faites glisser le cadre dans la page A4, ou saisissez les coordonnées. Flèches = 1 mm, Maj + flèches = 10 mm. Le logo se superpose au contenu de la première page.</p></div></div></div>
      ${m.ordre.map((cle,i)=>`<div class="dp-bloc" data-block="${cle}" draggable="${!!this.data.peut_ecrire}"><div class="dp-bloc-head"><h3><span aria-hidden="true">⠿</span> ${i+1}. ${DP_BLOCKS[cle]}</h3><div class="dp-actions"><label class="dp-bloc-break" title="Ce bloc commence sur une nouvelle page"><input type="checkbox" class="dp-saut-page" data-block="${cle}" ${(m.sauts_page||[]).includes(cle)?'checked':''}> Nouvelle page</label>${i?`<button type="button" class="btn btn-xs btn-default" data-move="${m.ordre[i-1]}" aria-label="Monter ${DP_BLOCKS[cle]}">↑</button>`:''}${i<m.ordre.length-1?`<button type="button" class="btn btn-xs btn-default" data-move="${m.ordre[i+1]}" aria-label="Descendre ${DP_BLOCKS[cle]}">↓</button>`:''}</div></div>${this.blocSettingsHtml(cle,m,options)}</div>`).join('')}
      <div class="dp-bloc dp-bloc-fixe"><div class="dp-bloc-head"><h3>QR code d’un lien internet</h3><span class="dp-muted">position au choix</span></div>
      <p class="dp-muted">Facultatif. Le QR code mène au lien saisi (ex. la page du produit sur votre site) ; la légende s’affiche dessous. Dans le PDF, le code est aussi cliquable.</p>
      <div class="dp-grid"><label class="dp-label">Lien (https://…)<input class="form-control dp-qr-url" type="url" maxlength="500" value="${dpEsc(m.qr_url)}" placeholder="https://www.votresite.com/produit/..."></label>
      <label class="dp-label">Légende sous le QR code<input class="form-control dp-qr-legende" maxlength="120" value="${dpEsc(m.qr_legende)}" placeholder="Ex. Fiche produit en ligne"></label>
      <label class="dp-label">Position<select class="form-control dp-qr-position">${options({avant_titre:'Au-dessus du titre',apres_titre:'Sous le titre',illustrations:'Dans « Le produit en images »',fin_document:'À la fin du document'},m.qr_position)}</select></label>
      <label class="dp-label">Alignement<select class="form-control dp-qr-align">${options({gauche:'À gauche',centre:'Centré',droite:'À droite'},m.qr_alignement)}</select></label>
      <label class="dp-label">Taille (mm)<input class="form-control dp-qr-taille" type="number" min="15" max="40" step="1" value="${m.qr_taille}"></label></div>
      <div class="dp-actions" style="margin-top:8px">${this.data.lien_woocommerce?.url?`<button type="button" class="btn btn-default btn-sm dp-qr-woo">Reprendre le lien WooCommerce de l’article</button><span class="dp-muted">${dpEsc(this.data.lien_woocommerce.serveur)} · produit n° ${dpEsc(this.data.lien_woocommerce.id)}</span>`:'<span class="dp-muted">L’article parent n’est pas lié à WooCommerce : saisissez le lien à la main.</span>'}</div>
      <label class="dp-label"><input type="checkbox" class="dp-regrouper-qr" ${m.regrouper_photos_qr?'checked':''}> Regrouper les photos, le logo et le QR</label>
      <label class="dp-label"><input type="checkbox" class="dp-label-galerie" ${m.conserver_galerie_sur_une_page?'checked':''}> Conserver la galerie sur une page si possible</label>
      <p class="dp-muted">Pour la fiche détaillée, placez le QR dans les illustrations juste après la présentation, sans saut de page. Le regroupement garde le QR à sa taille. Une grille plus compacte peut remplacer la disposition choisie. Sous 20 mm par case, les autres vues continuent sur la page suivante.</p>
      <p class="dp-muted dp-qr-status" role="status"></p></div>
      <div class="dp-actions" style="margin-top:14px"><button class="btn btn-default btn-sm dp-copy-layout">Reprendre la présentation d’un autre dossier…</button>${frappe.user.has_role('System Manager')?'<button class="btn btn-default btn-sm dp-set-base" title="Tout nouveau dossier produit partira de la mise en page (fiche et manuel) et de l’en-tête de ce dossier">Faire de cette présentation la base des nouveaux dossiers…</button>':''}<button class="btn btn-default btn-sm dp-reset-layout">Disposition initiale</button></div>
      <p class="dp-muted dp-layout-status" role="status" style="margin-top:10px">La mise en page s’applique en générant le PDF d’une version, sans nouvelle rédaction IA.</p>
      </div><div class="dp-preview-column"><div class="dp-actions dp-preview-switch"><b>Pages PDF en direct</b><span class="dp-muted dp-live-status"></span></div>
      <div class="dp-layout-preview"></div>
      <div class="dp-live-pages"></div></div></div>`);
    this.liveLayout=true;
    z.find('.dp-separer-variantes').on('change',e=>{
      this.separerVariantes(e.target.checked);
      this.renderStructure();this.layoutChanged();
    });
    z.find('.dp-cible-disposition').on('change',e=>{
      this.editionVariantes=e.target.value==='variante';
      this.renderStructure();
    });
    z.find('.dp-regrouper-qr,.dp-label-galerie').on('change',()=>{
      this.layouts[this.cleDisposition()]={...this.layoutValues(),
        regrouper_photos_qr:Number(z.find('.dp-regrouper-qr').prop('checked')),
        conserver_galerie_sur_une_page:Number(z.find('.dp-label-galerie').prop('checked'))};
      this.layoutChanged();
    });
    // « dp-modele » est la liste « Variante modèle » de l'étape Préparer, lue par configValues : ne pas réemployer ce nom.
    z.find('.dp-modele-fiche').on('change',e=>{
      const m2={...this.layoutValues()};
      if(e.target.value==='une_page')m2.modele='une_page';else delete m2.modele;
      this.layouts[this.cleDisposition()]=m2;
      z.find('.dp-modele-fiche-aide').prop('hidden',m2.modele!=='une_page');
      // Les champs propres à la fiche 1 page de l'étape Relire suivent le choix, sans recharger la version ouverte.
      const champs=this.root.find('.dp-une-page-champs');
      if(champs.length&&this.cleDisposition()===this.cleDisposition(this.varianteOuverte()))champs.prop('hidden',m2.modele!=='une_page'&&!champs.find('.dp-sous-titre').val().trim()&&!champs.find('.dp-points-cles').val().trim());
      this.renderLayoutPreview();this.layoutChanged();
    });
    z.find('.dp-filigrane,.dp-filigrane-opacite,.dp-filigrane-largeur,.dp-filigrane-rotation,.dp-filigrane-pages,.dp-filigrane-gris,.dp-filigrane-plan,.dp-filigrane-detourer').on('input change',()=>{
      const actif=z.find('.dp-filigrane').prop('checked'),nombre=(selecteur,min,max,def)=>Math.max(min,Math.min(max,Math.round(Number(z.find(selecteur).val())||def)));
      const f={filigrane:actif?1:0,filigrane_opacite:nombre('.dp-filigrane-opacite',3,20,8),filigrane_largeur:nombre('.dp-filigrane-largeur',20,100,60),filigrane_rotation:[0,30,45].includes(Number(z.find('.dp-filigrane-rotation').val()))?Number(z.find('.dp-filigrane-rotation').val()):0,filigrane_pages:z.find('.dp-filigrane-pages').val()==='premiere'?'premiere':'toutes',filigrane_gris:z.find('.dp-filigrane-gris').prop('checked')?1:0,filigrane_plan:z.find('.dp-filigrane-plan').val()==='dessus'?'dessus':'fond',filigrane_detourer:z.find('.dp-filigrane-detourer').prop('checked')?1:0};
      z.find('.dp-filigrane-reglages').css('display',actif?'grid':'none');z.find('.dp-filigrane-opacite-valeur').text(f.filigrane_opacite+' %');z.find('.dp-filigrane-largeur-valeur').text(f.filigrane_largeur+' % de la page');
      this.layouts[this.cleDisposition()]={...this.layoutValues(),...f};
      this.renderLayoutPreview();this.layoutChanged();
    });
    z.find('.dp-layout-position,.dp-layout-valign,.dp-layout-title-align,.dp-layout-width,.dp-layout-height,.dp-layout-color,.dp-style-titres,.dp-sommaire,.dp-police,.dp-police-titres,.dp-taille-police,.dp-layout-brand-position,.dp-layout-brand-align,.dp-layout-logo-width,.dp-layout-brand-name,.dp-logo-x,.dp-logo-y,.dp-qr-url,.dp-qr-legende,.dp-qr-position,.dp-qr-align,.dp-qr-taille').on('input change',e=>{
      const position=z.find('.dp-layout-position').val(),maximum=['gauche','droite'].includes(position)?55:80;
      const borne=(selector,min,max,def)=>Math.max(min,Math.min(max,Math.round(Number(z.find(selector).val())||def)));
      const largeur=borne('.dp-layout-width',20,maximum,65);
      if(Number(z.find('.dp-layout-width').val())>maximum)z.find('.dp-layout-width').val(largeur);
      z.find('.dp-layout-width').attr('max',maximum);
      this.layouts[this.cleDisposition()]={...this.layoutValues(),position_photo:position,largeur_photo:largeur,hauteur_photo:borne('.dp-layout-height',20,120,65),alignement_vertical_photo:z.find('.dp-layout-valign').val()||'haut',alignement_titre:z.find('.dp-layout-title-align').val(),couleur:z.find('.dp-layout-color').val(),position_marque:z.find('.dp-layout-brand-position').val(),alignement_marque:z.find('.dp-layout-brand-align').val(),largeur_logo:borne('.dp-layout-logo-width',10,70,32),afficher_nom_marque:z.find('.dp-layout-brand-name').prop('checked')?1:0,logo_x:Number(z.find('.dp-logo-x').val())||0,logo_y:Number(z.find('.dp-logo-y').val())||0,
        style_titres:z.find('.dp-style-titres').val()||'simple',sommaire:Number(z.find('.dp-sommaire').val())||0,police:z.find('.dp-police').val()||'',police_titres:z.find('.dp-police-titres').val()||'',taille_police:Number(z.find('.dp-taille-police').val())||10,
        qr_url:(z.find('.dp-qr-url').val()||'').trim(),qr_legende:(z.find('.dp-qr-legende').val()||'').trim().slice(0,120),qr_position:z.find('.dp-qr-position').val(),qr_alignement:z.find('.dp-qr-align').val(),qr_taille:borne('.dp-qr-taille',15,40,22)};
      this.clampLogoPosition();
      if($(e.target).hasClass('dp-qr-url'))this.loadQrPreview();
      this.renderColumnChoices();this.renderLayoutPreview();this.layoutChanged();
    });
    z.find('.dp-qr-woo').on('click',()=>{
      // Le lien WooCommerce de l'article parent (section WooCommerce de la fiche Article) ; la légende est proposée si vide.
      z.find('.dp-qr-url').val(this.data.lien_woocommerce.url);
      if(!z.find('.dp-qr-legende').val().trim())z.find('.dp-qr-legende').val('Voir le produit en ligne');
      z.find('.dp-qr-url').trigger('input');
    });
    this.loadQrPreview();
    z.find('.dp-enable-free-logo').on('click',()=>{z.find('.dp-layout-brand-position').val('libre').trigger('change');this.root.find('.dp-free-sheet')[0]?.scrollIntoView({behavior:'smooth',block:'center'});this.loadFreeBackground();});
    z.find('[data-columns]').on('click',e=>{
      const deux=$(e.currentTarget).attr('data-columns')==='2',cote=['gauche','droite'].includes(this.layoutValues().position_photo);
      if(deux===cote)return;
      if(deux)z.find('.dp-layout-width').val(50);
      z.find('.dp-layout-position').val(deux?'gauche':'apres').trigger('change');
    });
    z.find('.dp-saut-page').on('change',()=>{this.layouts[this.cleDisposition()]={...this.layoutValues(),sauts_page:z.find('.dp-saut-page:checked').map((_,el)=>el.dataset.block).get()};this.renderLayoutPreview();this.layoutChanged();});
    z.find('.dp-copy-layout').on('click',()=>this.copierPresentation());
    z.find('.dp-set-base').on('click',()=>this.definirPresentationBase());
    // Ordre des photos depuis le bloc « Le produit en images » (demande 07/11/2026) : on déplace la carte de l'étape
    // Préparer (seule source de l'ordre), puis le panneau se re-rend ; l'aperçu suit.
    z.find('.dp-photo-up,.dp-photo-down').on('click',e=>{
      const b=$(e.currentTarget),url=b.closest('.dp-photo-largeur-item').attr('data-image'),d=this.data.dossier;
      const card=this.root.find('.dp-image').filter((_,el)=>d.images[+$(el).attr('data-index')]?.image===url).first();
      if(!card.length)return;
      card.find(b.hasClass('dp-photo-up')?'.dp-image-prev':'.dp-image-next').trigger('click');
      this.renderStructure();this.layoutChanged();
      this.root.find(`.dp-photo-largeur-item[data-image="${CSS.escape(url)}"] .dp-photo-${b.hasClass('dp-photo-up')?'up':'down'}`).trigger('focus');
    });
    z.find('.dp-reset-layout').on('click',()=>{this.layouts[this.cleDisposition()]=dpLayoutDefault();this.renderStructure();this.layoutChanged();this.showState(this.data.dossier);});
    z.find('.dp-photo-group').val(String(m.photos_variantes));z.find('.dp-photo-columns').val(String(m.colonnes_photos));
    z.find('.dp-photo-group,.dp-photo-columns,.dp-photo-hauteur,.dp-photo-style,.dp-photo-grande,.dp-photo-grande-largeur,.dp-photo-mosaique-largeur,.dp-variant-table,.dp-libelle-croise,.dp-legendes,.dp-legende-align,.dp-legende-couleur,.dp-galerie-align,.dp-galerie-largeur,.dp-galerie-pleine-page,.dp-photo-largeur').on('input change',()=>{const h=Math.max(25,Math.min(90,Math.round(Number(z.find('.dp-photo-hauteur').val())||55))),lg=Math.max(30,Math.min(75,Math.round(Number(z.find('.dp-photo-grande-largeur').val())||62))),lm=Math.max(50,Math.min(100,Math.round(Number(z.find('.dp-photo-mosaique-largeur').val())||100)));this.layouts[this.cleDisposition()]={...this.layoutValues(),largeur_mosaique:lm,photos_variantes:Number(z.find('.dp-photo-group').val()),colonnes_photos:Number(z.find('.dp-photo-columns').val()),hauteur_vignettes:h,style_galerie:z.find('.dp-photo-style').val()||'grille',photo_grande:z.find('.dp-photo-grande').val()||'',largeur_grande:lg,tableau_variantes:z.find('.dp-variant-table').val()||'liste',libelle_croise:z.find('.dp-libelle-croise').val()||'nom_sans_parent',legendes_galerie:Number(z.find('.dp-legendes').val()),legende_alignement:z.find('.dp-legende-align').val()||'gauche',legende_couleur:z.find('.dp-legende-couleur').val()||'texte',alignement_galerie:z.find('.dp-galerie-align').val()||'gauche',largeur_galerie:Math.max(50,Math.min(100,Math.round(Number(z.find('.dp-galerie-largeur').val())||100))),galerie_pleine_page:z.find('.dp-galerie-pleine-page').prop('checked')?1:0,largeurs_photos:this.largeursDisposition(z)};const mos=this.layoutValues().style_galerie==='mosaique',libre=this.layoutValues().style_galerie==='libre';z.find('.dp-photo-grande-zone').prop('hidden',!mos);if(libre!==(m.style_galerie==='libre')){this.renderStructure();this.layoutChanged();return;}z.find('.dp-photo-style-aide').text(libre?DP_AIDE_LIBRE:mos?DP_AIDE_MOSAIQUE:'');this.renderLayoutPreview();this.layoutChanged();});
    this.renderColumnChoices();this.renderLayoutOrder();this.renderLayoutPreview();
    z.closest('.dp-card').addClass('dp-live-on');
    this.planifierPages('layout',300);
  }
  formatFicheHtml() {
    const formats=this.data.formats||[],f=this.data.format_applique;
    if(!formats.length&&!f)return '';
    const labels={mise_en_page:'mise en page',mise_en_page_variantes:'présentation des variantes',plan:'plan',categories:'catégories',entete:'en-tête'};
    const ecarts=Object.keys(f?.ecarts||{}).map(k=>labels[k]).join(', ');
    return `<div class="dp-card"><h3>Format de fiche</h3>
      <p>${f?dpEsc(f.id):'Aucun format appliqué'}${f&&!f.actif?' · inactif':f?.ancienne_version?' · version disponible '+dpEsc(f.derniere):''}
      ${ecarts?'<br>Réglages enregistrés différents du format · '+dpEsc(ecarts):''}</p>
      ${formats.length&&this.data.peut_ecrire?`<div class="dp-actions">
        <select class="form-control dp-format-fiche" aria-label="Format de fiche" style="max-width:380px">
        ${formats.map(x=>`<option value="${dpEsc(x.id)}" ${f?.derniere===x.id?'selected':''}>${dpEsc(x.id)}${x.description?' — '+dpEsc(x.description):''}</option>`).join('')}</select>
        <button type="button" class="btn btn-default btn-sm dp-appliquer-format">Comparer et appliquer…</button>
      </div>`:''}</div>`;
  }
  async comparerFormat() {
    if(this.unsaved())return frappe.msgprint('Enregistrez vos modifications avant de comparer les formats.');
    const args={name:this.name,identifiant:this.root.find('.dp-format-fiche').val(),modifie_le:this.data.dossier.modified};
    const r=await dpCall('appliquer_format',args);
    const labels={format_fiche:'Format',mise_en_page:'Mise en page',mise_en_page_variantes:'Présentation des variantes',plan:'Plan',categories:'Catégories',entete:'En-tête'};
    const texte=(k,v)=>k==='plan'?dpPlanResume(v):k==='categories'?v.join(', '):v||'—';
    const lignes=Object.entries(r.changements).map(([k,{actuel,attendu}])=>{
      if(k==='mise_en_page_variantes'&&(!actuel||!attendu)){
        return '<li>Présentation des variantes · '+(attendu?'activer des réglages distincts':'reprendre la mise en page de la mère')+'</li>';
      }
      if(k==='mise_en_page'||k==='mise_en_page_variantes'){
        const cles=[...new Set([...Object.keys(actuel),...Object.keys(attendu)])];
        const diff=cles.filter(x=>JSON.stringify(actuel[x])!==JSON.stringify(attendu[x]));
        const valeur=(m,x)=>x==='modele'?(m[x]==='une_page'?'Fiche 1 page':'Fiche détaillée'):JSON.stringify(m[x])??'par défaut';
        return '<li>'+labels[k]+'<ul>'+diff.map(x=>`<li>${dpEsc(x==='modele'?'Modèle':x)} · ${dpEsc(valeur(actuel,x))} → ${dpEsc(valeur(attendu,x))}</li>`).join('')+'</ul></li>';
      }
      return `<li>${labels[k]} · ${dpEsc(texte(k,actuel))} → ${dpEsc(texte(k,attendu))}</li>`;
    });
    if(!lignes.length)return frappe.msgprint('Ce format est déjà appliqué.');
    frappe.confirm(`<b>Appliquer ${dpEsc(r.format.id)} ?</b><ul>${lignes.join('')}</ul>
        ${r.regles?'<p>'+dpEsc(r.regles)+'</p>':''}<p>${dpEsc(r.note)}</p>`,async()=>{
      if(this.name!==args.name||this.unsaved())return frappe.msgprint('Le dossier a changé. Reprenez la comparaison.');
      await dpCall('appliquer_format',{...args,appliquer:1});
      this.data=await dpCall('charger',{name:this.name});this.rendre();
      frappe.show_alert({message:'Format appliqué au dossier',indicator:'green'});
    });
  }
  definirPresentationBase() {
    // La mise en page et l'en-tête de ce dossier deviennent ceux dont part tout nouveau dossier (demande 16/11/2026) ;
    // rangés dans les Réglages, ils s'y retirent en vidant les deux champs. Les dossiers existants ne changent pas.
    frappe.confirm('Cette présentation servira de base aux nouveaux dossiers. Si un format est choisi dans les Réglages, il garde la priorité pour la fiche et l’en-tête. Le QR code et les photos restent propres à chaque produit. Les dossiers existants ne changent pas.<br><br>Continuer ?',async()=>{
      if(this.dirty)await this.saveDocument();await this.saveConfig();
      const r=await dpCall('definir_presentation_base',{name:this.name});
      frappe.show_alert({message:`Présentation de base : celle de « ${dpEsc(r.source)} »${r.entete?', en-tête « '+dpEsc(r.entete)+' »':', sans en-tête'}.`,indicator:'green'});
    });
  }
  async copierPresentation() {
    // Même présentation pour un autre produit (demande 07/11/2026) : mise en page, marque et en-tête, consignes et plan des
    // rubriques repris d'un dossier modèle ; photos, variantes, sources et textes restent ceux de ce dossier.
    const rows=(await dpCall('lister')).filter(r=>r.name!==this.name);
    if(!rows.length)return frappe.msgprint('Aucun autre dossier produit à reprendre.');
    const d=new frappe.ui.Dialog({title:'Reprendre la présentation d’un autre dossier',fields:[
      {fieldtype:'Select',fieldname:'source',label:'Dossier modèle',reqd:1,options:rows.map(r=>({label:`${r.titre} · ${r.article}`,value:r.name})),default:rows[0].name},
      {fieldtype:'Check',fieldname:'mise_en_page',label:'Mise en page de la fiche technique et du manuel (polices, titres, galeries, ordre des blocs, QR)',default:1},
      {fieldtype:'Check',fieldname:'marque',label:'Marque, logo et en-tête des PDF',default:1},
      {fieldtype:'Check',fieldname:'consignes',label:'Consignes de rédaction (et connaissances générales)',default:1},
      {fieldtype:'Check',fieldname:'plan',label:'Plan du document (fiche et manuel) : ses rubriques et sous-rubriques, que l’IA suivra aussi pour ce produit',default:1},
      {fieldtype:'HTML',fieldname:'info',options:'<p class="text-muted small">Les photos, variantes et sources restent celles de ce dossier ; la photo en grand de la mosaïque et les largeurs par photo ne sont pas reprises. Aucun texte n’est copié : le contenu sera rédigé pour cet article à l’étape Rédiger, puis relu.</p>'}],
      primary_action_label:'Reprendre',primary_action:async v=>{
        d.hide();if(this.dirty)await this.saveDocument();await this.saveConfig();
        const r=await dpCall('copier_presentation',{name:this.name,source:v.source,elements:['mise_en_page','marque','consignes','plan'].filter(k=>v[k])});
        this.data=await dpCall('charger',{name:this.name});this.rendre();
        frappe.show_alert({message:r.repris.length?`Repris de « ${r.source} » : ${r.repris.join(', ')}.`:'Rien à reprendre.',indicator:'green'});
      }});
    d.show();
  }
  blocSettingsHtml(cle,m,options) {
    if(cle==='presentation')return `<div class="dp-column-choices" role="group" aria-label="Diviser la zone photo et description">
      <button type="button" class="dp-column-choice" data-columns="1"><span class="dp-column-icon dp-column-icon-one" aria-hidden="true"><span>Photo</span><span>Description</span></span><b>Une colonne</b><small>Éléments l’un sous l’autre</small></button>
      <button type="button" class="dp-column-choice" data-columns="2"><span class="dp-column-icon dp-column-icon-two" aria-hidden="true"><span>Photo</span><span>Description</span></span><b>Deux colonnes</b><small>Photo et description côte à côte</small></button></div>
      <p class="dp-muted dp-column-proportions" aria-live="polite" style="margin-top:10px"></p><div class="dp-grid">
      <label class="dp-label">Position de la photo<select class="form-control dp-layout-position">${options({avant:'1 colonne · Photo au-dessus',apres:'1 colonne · Photo en dessous',gauche:'2 colonnes · Photo à gauche',droite:'2 colonnes · Photo à droite'},m.position_photo)}</select></label>
      <label class="dp-label"><span class="dp-layout-width-label">Largeur de la photo (%)</span><input class="form-control dp-layout-width" type="number" min="20" max="${['gauche','droite'].includes(m.position_photo)?55:80}" step="1" value="${m.largeur_photo}"></label>
      <label class="dp-label">Hauteur maximale de la photo (mm)<input class="form-control dp-layout-height" type="number" min="20" max="120" step="1" value="${m.hauteur_photo}"></label>
      <label class="dp-label dp-layout-valign-zone">Alignement vertical du texte et de la photo<select class="form-control dp-layout-valign">${options({haut:'En haut',centre:'Centré sur la photo'},m.alignement_vertical_photo)}</select></label></div>
      <p class="dp-muted">La photo principale (★, étape Préparer) avec le texte de présentation (résumé).</p>`;
    if(cle==='rubriques')return `<p class="dp-muted">Les rubriques (textes, images et tableaux de rubrique) se règlent à l’étape Relire, rubrique par rubrique. Elles reprennent la couleur des titres.</p>`;
    if(cle==='caracteristiques')return `<p class="dp-muted">Tableau Caractéristique · Valeur · Modèles concernés, lignes colorées dans la couleur des titres. Son contenu se corrige à l’étape Relire.</p>`;
    if(cle==='variantes')return `<p class="dp-muted">Le titre, le texte d’introduction de la gamme (rédigé à l’étape Rédiger, corrigé à l’étape Relire), puis le tableau des variantes.</p><div class="dp-grid"><label class="dp-label">Tableau des variantes<select class="form-control dp-variant-table"><option value="croise" ${m.tableau_variantes==='croise'?'selected':''}>Tableau croisé : configurations en lignes × membranes en colonnes (par défaut)</option><option value="liste" ${m.tableau_variantes==='liste'?'selected':''}>Liste groupée (par le premier attribut)</option></select></label>
      <label class="dp-label">Où placer les vues des variantes<select class="form-control dp-photo-group"><option value="2">En vignette dans le tableau des variantes</option><option value="1">Avec la référence et les caractéristiques de chaque variante</option><option value="0">Dans les illustrations à la fin</option></select></label>
      <label class="dp-label">Libellé dans le tableau croisé<select class="form-control dp-libelle-croise">${options({nom_sans_parent:'Nom de la variante sans le nom du produit',nom:'Nom complet de la variante',reference:'Référence (ex. AP-M-AJ-5-SM)'},m.libelle_croise)}</select></label></div>
      <p class="dp-muted">Le tableau croisé demande au moins deux attributs (et six colonnes au plus) : sinon la liste groupée est imprimée.</p><p class="dp-muted">Une vignette n’apparaît que pour une variante qui a sa propre photo (champ Produit / variante de la photo, étape Préparer).</p>`;
    if(cle!=='illustrations')return '';
    const variante=this.cleDisposition()==='variante';
    const galerie=this.photosDisposition();
    const autreVue=m.photo_grande&&!galerie.some(im=>im.image===m.photo_grande);
    const vide=variante?'Ouvrez une fiche de variante pour régler ses vues complémentaires.':'Aucune autre photo que la principale (★, étape Préparer).';
    return `<div class="dp-grid"><label class="dp-label">Galeries de photos<select class="form-control dp-photo-columns"><option value="1">Une photo par ligne</option><option value="2">Deux photos par ligne</option><option value="3">Trois photos par ligne</option><option value="4">Quatre photos par ligne</option></select></label>
      <label class="dp-label">Hauteur des vignettes (mm) · galeries à plusieurs colonnes<input class="form-control dp-photo-hauteur" type="number" min="25" max="90" step="1" value="${m.hauteur_vignettes}"></label>
      <label class="dp-label">Disposition des galeries<select class="form-control dp-photo-style"><option value="mosaique" ${m.style_galerie==='mosaique'?'selected':''}>Une grande photo + trois petites à côté (par défaut)</option><option value="grille" ${m.style_galerie==='grille'?'selected':''}>Grille régulière</option><option value="libre" ${m.style_galerie==='libre'?'selected':''}>Libre : une largeur par photo</option></select></label>
      <label class="dp-label">Alignement des photos<select class="form-control dp-galerie-align">${options({gauche:'À gauche',centre:'Centrées (chaque ligne, dernière comprise)'},m.alignement_galerie)}</select></label>
      <label class="dp-label">Largeur de la galerie (% de la ligne) · centrée en dessous de 100<input class="form-control dp-galerie-largeur" type="number" min="50" max="100" step="1" value="${m.largeur_galerie}"></label>
      <label class="dp-label"><input type="checkbox" class="dp-galerie-pleine-page" ${m.galerie_pleine_page?'checked':''}> Page entière : le bloc a sa page à lui (les blocs suivants repartent sur une page neuve) et la hauteur des vignettes de la grille est calculée pour la remplir ; une photo large reste bornée par sa colonne, moins de colonnes = photos plus grandes</label></div>
      <div class="dp-photo-libre-zone">
        <div class="dp-label">${variante?'Vues de la variante ouverte':'Photos de la galerie · ordre (↑ ↓, le même qu’à l’étape Préparer)'}${m.style_galerie==='libre'?' · largeur de chaque photo (% de la ligne)':''}</div>
        <div class="dp-photo-largeurs">${galerie.map((im,i)=>`
          <div class="dp-photo-largeur-item ${m.style_galerie==='libre'?'':'sans-largeur'}" data-image="${dpEsc(im.image)}">
            <img src="${dpUrl(im.image)}" alt="">
            <span>${dpEsc(im.legende||im.image.split('/').pop())}${im.article?' · '+dpEsc(im.article):''}</span>
            <span class="dp-photo-ordre">${variante?'':`
              <button type="button" class="btn btn-xs btn-default dp-photo-up" title="Monter" ${i?'':'disabled'}>↑</button>
              <button type="button" class="btn btn-xs btn-default dp-photo-down" title="Descendre" ${i<galerie.length-1?'':'disabled'}>↓</button>`}</span>
            ${m.style_galerie==='libre'?`<input class="form-control input-sm dp-photo-largeur" type="number" min="10" max="100" step="5" data-image="${dpEsc(im.image)}" value="${m.largeurs_photos?.[im.image]||100}">`:''}
          </div>`).join('')||`<span class="dp-muted">${vide}</span>`}</div>
      </div>
      <div class="dp-grid dp-photo-grande-zone" ${m.style_galerie==='mosaique'?'':'hidden'}><label class="dp-label">Largeur de la grande photo (% de la mosaïque)<input class="form-control dp-photo-grande-largeur" type="number" min="30" max="75" step="1" value="${m.largeur_grande}"></label><label class="dp-label">Largeur totale de la mosaïque (% de la ligne) · centrée en dessous de 100<input class="form-control dp-photo-mosaique-largeur" type="number" min="50" max="100" step="1" value="${m.largeur_mosaique}"></label><label class="dp-label">Grande photo de la mosaïque<select class="form-control dp-photo-grande"><option value="">La première de la galerie</option>${variante&&autreVue?`<option selected value="${dpEsc(m.photo_grande)}">Vue d’une autre variante</option>`:''}${galerie.map(im=>`<option value="${dpEsc(im.image)}" ${m.photo_grande===im.image?'selected':''}>${dpEsc(im.legende||im.image.split('/').pop())}${im.article?' · '+dpEsc(im.article):''}</option>`).join('')}</select></label></div>
      <p class="dp-muted dp-photo-style-aide">${m.style_galerie==='libre'?DP_AIDE_LIBRE:m.style_galerie==='mosaique'?DP_AIDE_MOSAIQUE:'Pour tenir sur une page : trois ou quatre photos par ligne et des vignettes de 30 à 40 mm.'}</p>
      <h4 style="font-size:13px;margin:12px 0 6px">Légendes des photos</h4>
      <div class="dp-grid"><label class="dp-label">Légendes sous les photos<select class="form-control dp-legendes"><option value="1" ${m.legendes_galerie?'selected':''}>Affichées</option><option value="0" ${m.legendes_galerie?'':'selected'}>Masquées (sauf celle du QR code)</option></select></label>
      <label class="dp-label">Alignement des légendes<select class="form-control dp-legende-align">${options({gauche:'À gauche',centre:'Centrées',droite:'À droite'},m.legende_alignement)}</select></label>
      <label class="dp-label">Couleur des légendes<select class="form-control dp-legende-couleur">${options({texte:'Comme le texte',titres:'Couleur des titres',gris:'Gris'},m.legende_couleur)}</select></label></div>`;
  }
  photosDisposition() {
    if(this.cleDisposition()==='variante')return this.current?.doc.variante?(this.current.contexte?.images||[]).slice(1):[];
    return (this.root.find('.dp-image').length?this.configValues().images:(this.data.dossier.images||[])).slice(1);
  }
  largeursDisposition(z) {
    const largeurs=this.cleDisposition()==='variante'?{...this.layoutValues().largeurs_photos}:{};
    z.find('.dp-photo-largeur').each((_,el)=>{
      const valeur=Math.max(10,Math.min(100,Math.round(Number(el.value)||100)));
      if(valeur===100)delete largeurs[el.dataset.image];else largeurs[el.dataset.image]=valeur;
    });
    return largeurs;
  }
  renderColumnChoices() {
    const m=this.layoutValues(),cote=['gauche','droite'].includes(m.position_photo);
    this.root.find('[data-columns]').each((_,el)=>{const actif=el.dataset.columns===(cote?'2':'1');$(el).toggleClass('active',actif).attr('aria-pressed',String(actif));});
    this.root.find('.dp-layout-width-label').text(cote?'Largeur de la colonne photo (%)':'Largeur de la photo (%)');
    this.root.find('.dp-layout-valign-zone').toggle(cote);
    this.root.find('.dp-column-proportions').text(cote?`Deux colonnes : photo ${m.largeur_photo} % · description ${100-m.largeur_photo} %${m.alignement_vertical_photo==='centre'?' · centrées en hauteur':''}.`:'Une colonne : la photo et la description se suivent sur la page.');
  }
  cleDisposition(variante=this.editionVariantes) {
    return this.activeTab==='fiche'&&variante&&this.layouts?.variante?'variante':this.activeTab;
  }
  layoutValues(cle=this.cleDisposition()) {
    return {...dpLayoutDefault(),...DP_FILIGRANE,...(this.layouts?.[cle]||{})};
  }
  separerVariantes(separer) {
    if(separer&&!this.layouts.variante)this.layouts.variante=JSON.parse(JSON.stringify(this.layouts.fiche||{}));
    if(!separer)delete this.layouts.variante;
    this.editionVariantes=separer;
  }
  choixDisposition() {
    if(this.activeTab!=='fiche')return '';
    return `<label class="dp-label"><input type="checkbox" class="dp-separer-variantes" ${this.layouts.variante?'checked':''}> Réglages distincts pour les variantes</label>
      ${this.layouts.variante?`<label class="dp-label">Modifier la présentation de<select class="form-control dp-cible-disposition">
        <option value="fiche">La fiche mère</option><option value="variante" ${this.editionVariantes?'selected':''}>Toutes les fiches de variantes</option>
      </select></label><p class="dp-muted">Décochez pour supprimer les réglages distincts et suivre de nouveau la fiche mère.</p>`:
      '<p class="dp-muted">Les variantes suivent la fiche mère. Cochez pour partir d’une copie de ses réglages.</p>'}`;
  }
  // Le QR de l'aperçu vient du serveur (même générateur que le PDF), avec un délai pour ne pas l'appeler à chaque frappe.
  loadQrPreview() {
    clearTimeout(this.qrTimer);
    const url=this.layoutValues().qr_url,statut=this.root.find('.dp-qr-status');
    if(!url){this.qrPreview=null;statut.text('Sans lien, aucun QR code n’est ajouté au document.');this.renderLayoutPreview();return;}
    if(!/^https?:\/\/\S+$/.test(url)){this.qrPreview=null;statut.text('Le lien doit commencer par http:// ou https:// et ne pas contenir d’espace.');this.renderLayoutPreview();return;}
    if(this.qrPreview?.url===url)return;
    statut.text('Préparation du QR code…');
    this.qrTimer=setTimeout(async()=>{
      try{const r=await dpCall('apercu_qr',{name:this.name,url});if(this.layoutValues().qr_url!==url)return;this.qrPreview={url,image:r.image};statut.text('QR code prêt : il mène à '+url);}
      catch{this.qrPreview=null;statut.text('Ce lien n’est pas accepté. Vérifiez son adresse.');}
      this.renderLayoutPreview();
    },500);
  }
  canMoveLogo() { return this.data.peut_ecrire&&!this.switchingTab&&!this.busy(); }
  clampLogoPosition() {
    const m=this.layoutValues(),height=m.largeur_logo*18/32+(m.afficher_nom_marque?8:0);
    if(m.position_marque==='libre'){
      this.layouts[this.cleDisposition()]={...m,logo_x:Math.max(0,Math.min(210-m.largeur_logo,Math.round(m.logo_x*10)/10)),logo_y:Math.max(0,Math.min(Math.floor((297-height)*10)/10,Math.round(m.logo_y*10)/10))};
    }
    const actuel=this.layoutValues();
    this.root.find('.dp-logo-x').attr('max',210-m.largeur_logo).val(actuel.logo_x);
    this.root.find('.dp-logo-y').attr('max',Math.floor((297-height)*10)/10).val(actuel.logo_y);
  }
  moveFreeLogo(x,y) {
    if(!this.canMoveLogo())return;
    this.layouts[this.cleDisposition()]={...this.layoutValues(),logo_x:x,logo_y:y};this.clampLogoPosition();
    const m=this.layoutValues();this.root.find('.dp-free-brand').css({left:m.logo_x/210*100+'%',top:m.logo_y/297*100+'%'});
    this.root.find('.dp-free-coordinates').text(`X : ${m.logo_x.toFixed(1)} mm · Y : ${m.logo_y.toFixed(1)} mm`);this.layoutChanged();
  }
  freeBackgroundKey() {
    const configuration={...this.configValues()};delete configuration.mises_en_page;
    const mise_en_page=this.layoutValues();delete mise_en_page.logo_x;delete mise_en_page.logo_y;
    return JSON.stringify({name:this.name,type:this.cleDisposition(),configuration,mise_en_page,...this.sourceApercu('layout')});
  }
  async loadFreeBackground() {
    if(this.freePreviewLoading)return;
    this.freePreviewLoading=true;this.freePreviewError='';this.renderLayoutPreview();
    try{
      if(this.data.peut_ecrire)await this.saveConfig();
      const key=this.freeBackgroundKey();
      const resultat=await dpCall('apercu_placement_logo',{name:this.name,type_document:this.typeActif(),mise_en_page:this.layoutValues(),...this.sourceApercu('layout')});
      if(key===this.freeBackgroundKey()&&resultat?.image?.startsWith('data:image/png;base64,'))this.freeBackground={key,...resultat};
    }catch{this.freePreviewError='Le fond PDF n’a pas pu être préparé. Vous pouvez placer le logo sur la page blanche et réessayer.';}
    finally{this.freePreviewLoading=false;this.renderLayoutPreview();this.showState(this.data.dossier);}
  }
  bindFreeLogo() {
    const el=this.root.find('.dp-free-brand')[0],sheet=this.root.find('.dp-free-sheet')[0];if(!el)return;
    let drag=null;
    el.addEventListener('pointerdown',e=>{if(!this.canMoveLogo()||e.button!==0)return;e.preventDefault();const m=this.layoutValues();drag={x:e.clientX,y:e.clientY,logo_x:m.logo_x,logo_y:m.logo_y};el.setPointerCapture(e.pointerId);this.logoDragging=true;el.classList.add('dragging');el.focus({preventScroll:true});});
    el.addEventListener('pointermove',e=>{if(!drag)return;const r=sheet.getBoundingClientRect();this.moveFreeLogo(drag.logo_x+(e.clientX-drag.x)/r.width*210,drag.logo_y+(e.clientY-drag.y)/r.height*297);});
    const stop=()=>{drag=null;this.logoDragging=false;el.classList.remove('dragging');if(this.previewNeedsRender){this.previewNeedsRender=false;this.renderLayoutPreview();}};
    el.addEventListener('pointerup',stop);el.addEventListener('pointercancel',stop);el.addEventListener('lostpointercapture',stop);
    el.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)||!this.canMoveLogo())return;e.preventDefault();const m=this.layoutValues(),pas=e.shiftKey?10:1;this.moveFreeLogo(m.logo_x+(e.key==='ArrowLeft'?-pas:e.key==='ArrowRight'?pas:0),m.logo_y+(e.key==='ArrowUp'?-pas:e.key==='ArrowDown'?pas:0));});
    this.root.find('.dp-load-free-background').on('click',()=>this.loadFreeBackground());
  }
  layoutChanged() { this.root.find('.dp-layout-status').text('Disposition modifiée : enregistrez, puis générez le PDF pour l’appliquer.');this.root.find('.dp-layout-summary').text(this.layoutSummary());this.updateBar();if(this.liveLayout)this.planifierPages('layout'); }
  // ---- pages PDF en direct (écran partagé, demande 06/11/2026) : recomposition en mémoire après chaque changement,
  // sans rien enregistrer ; une composition à la fois, la suivante attend la fin de la précédente.
  setLiveLayout(on) {
    this.liveLayout=!!on;try{sessionStorage.setItem('dp-live:'+this.name,on?'1':'0');}catch{/* sans stockage */}
    const z=this.root.find('.dp-layout');z.find('.dp-layout-preview,.dp-schema-note').prop('hidden',this.liveLayout);z.find('.dp-live-pages').prop('hidden',!this.liveLayout);
    z.find('.dp-preview-mode').each((_,b)=>{const actif=(b.dataset.mode==='pages')===this.liveLayout;$(b).toggleClass('btn-primary',actif).toggleClass('btn-default',!actif);});
    z.closest('.dp-card').toggleClass('dp-live-on',this.liveLayout);
    if(this.liveLayout)this.planifierPages('layout',0);else this.root.find('.dp-live-status').text('');
  }
  setLiveReview(on) {
    this.liveReview=!!on;try{sessionStorage.setItem('dp-live-review:'+this.name,on?'1':'0');}catch{/* sans stockage */}
    const z=this.root.find('.dp-document');z.find('.dp-review-saved').prop('hidden',this.liveReview);z.find('.dp-review-live').prop('hidden',!this.liveReview);
    z.find('.dp-review-mode').each((_,b)=>{const actif=(b.dataset.mode==='live')===this.liveReview;$(b).toggleClass('btn-primary',actif).toggleClass('btn-default',!actif);});
    z.find('.dp-review').addClass('dp-review-split');
    if(this.liveReview)this.planifierPages('review',0);
  }
  planifierPages(cible,delai=1200) {
    clearTimeout(this.pagesTimer);this.pagesCible=cible;
    const statut=cible==='layout'?this.root.find('.dp-live-status'):this.root.find('.dp-review-live-status');
    statut.text('Recomposition prévue…');
    this.pagesTimer=setTimeout(()=>this.composerPages(cible),delai);
  }
  versionApercu(cible) {
    const ouverte=this.current?.doc.type_document===this.typeActif()?this.current.doc:null;
    const cle=cible==='review'?this.cleDisposition(ouverte?.variante||false):this.cleDisposition();
    const correspond=v=>this.cleDisposition(v.variante||false)===cle;
    const doc=ouverte&&correspond(ouverte)?ouverte:null;
    const derniere=doc?null:(this.data.documents||[]).find(v=>v.type_document===this.typeActif()&&v.langue==='fr'&&!!v.variante===(cle==='variante'));
    return {doc,derniere,cle};
  }
  sourceApercu(cible) {
    const {doc,derniere}=this.versionApercu(cible);
    return {document_name:doc?.name||derniere?.name||null,contenu:doc&&this.root.find('.dp-editor').length?this.captureDocument():undefined};
  }
  async composerPages(cible) {
    if(this.activeStep!==(cible==='layout'?'presenter':'relire'))return;   // l'étape n'est plus affichée : inutile
    if(this.pagesEnCours){this.pagesRelance=cible;return;}
    const zone=cible==='layout'?this.root.find('.dp-live-pages'):this.root.find('.dp-review-live'),statut=cible==='layout'?this.root.find('.dp-live-status'):this.root.find('.dp-review-live-status');
    if(!zone.length)return;
    this.pagesEnCours=true;statut.text('Composition du PDF…');zone.addClass('dp-pages-pending');
    try{
      const {doc,derniere,cle}=this.versionApercu(cible);
      const r=await dpCall('apercu_document',{name:this.name,...this.sourceApercu(cible),type_document:this.typeActif(),mise_en_page:this.layoutValues(cle),echelle:cible==='layout'?1.2:1.4});
      zone.html(`<div class="dp-apercu-pages dp-apercu-pages-live">${r.pages.map((p,i)=>`<figure><img src="${p}" alt="Page ${i+1}"><figcaption>Page ${i+1}</figcaption></figure>`).join('')}</div>`);
      statut.text(`${r.total} page${r.total>1?'s':''}${doc?'':derniere?` · version ${derniere.numero} (${derniere.variante||'produit'} · ${derniere.statut})`:' · exemple (aucune version rédigée)'} · à jour${r.alerte?' · ⚠ '+r.alerte:''}`);
    }catch(e){statut.text('Composition impossible : '+(e?.message||'vérifiez les réglages.'));}
    finally{zone.removeClass('dp-pages-pending');this.pagesEnCours=false;if(this.pagesRelance){const c=this.pagesRelance;this.pagesRelance=null;this.composerPages(c);}}
  }
  moveLayoutBlock(from,to) {
    if(!this.data.peut_ecrire||this.switchingTab||this.busy())return;
    const m=this.layoutValues(),ordre=[...m.ordre],i=ordre.indexOf(from),j=ordre.indexOf(to);
    if(i<0||j<0||i===j)return;
    ordre.splice(i,1);ordre.splice(j,0,from);this.layouts[this.cleDisposition()]={...m,ordre};
    // Les réglages suivent l'ordre du document (demande 06/11/2026) : le panneau entier se réordonne.
    const haut=window.scrollY;this.renderStructure();this.layoutChanged();this.showState(this.data.dossier);window.scrollTo({top:haut});
    this.root.find(`.dp-bloc[data-block="${from}"] .dp-bloc-head button`).first().trigger('focus');
  }
  renderLayoutOrder() {
    const z=this.root.find('.dp-layout');
    z.find('.dp-bloc-head [data-move]').on('click',e=>{const cle=$(e.currentTarget).closest('[data-block]').attr('data-block');this.moveLayoutBlock(cle,$(e.currentTarget).attr('data-move'));});
    z.find('.dp-bloc[data-block]').on('dragstart',e=>{e.originalEvent.dataTransfer.setData('text/plain',$(e.currentTarget).attr('data-block'));e.originalEvent.dataTransfer.effectAllowed='move';}).on('dragover',e=>e.preventDefault()).on('drop',e=>{e.preventDefault();const de=e.originalEvent.dataTransfer.getData('text/plain'),vers=$(e.currentTarget).attr('data-block');if(de&&vers&&de!==vers)this.moveLayoutBlock(de,vers);});
  }
  renderLayoutPreview() {
    if(this.logoDragging){this.previewNeedsRender=true;return;}
    const m=this.layoutValues(),c=this.current?.contenu,ctx=this.current?.contexte||this.data.contexte,images=this.configValues().images,im=images[0];
    this.root.find('.dp-free-controls').toggle(m.position_marque==='libre');
    this.root.find('.dp-layout-brand-align').closest('label').toggle(m.position_marque!=='libre');
    const marque=this.brandInfo||{name:this.root.find('.dp-brand').val()||this.data.contexte.article.brand||'',logo:''};
    const entete=this.root.find('.dp-letterhead').val(),logoAvecEntete=this.root.find('.dp-brand-with-header').prop('checked');
    const logoAutorise=!entete||logoAvecEntete,logo=logoAutorise&&dpUrl(marque.logo)?dpLogoUrl(marque):'';
    const alignMarque={gauche:'left',centre:'center',droite:'right'}[m.alignement_marque];
    let statut=this.brandLoading?'Chargement du logo…':!marque.name?'Choisissez une marque dans « Marque et logo ».':!marque.logo?`${marque.name} : aucun logo. Ajoutez son image dans « Marque et logo ».`:`${marque.name} : logo visible dans l’aperçu.`;
    if(marque.logo&&!logoAutorise)statut='Pour afficher le logo avec l’en-tête choisi, cochez « Afficher aussi le logo de la marque avec un en-tête personnalisé » dans Marque et logo.';
    if(m.position_marque==='masquee')statut='La zone de marque est masquée. Les mentions de la marque dans les textes sont conservées.';
    if(this.current&&marque.name!==(ctx.marque_document||ctx.article.brand||''))statut+=' La marque choisie diffère de cette version : créez une nouvelle fiche ou un nouveau manuel pour actualiser les textes.';
    this.root.find('.dp-zone-brand-status').text(statut);
    let feuilleLibre='';
    if(m.position_marque==='libre'){
      const hLogo=m.largeur_logo*18/32,h=hLogo+(m.afficher_nom_marque?8:0),fond=this.freeBackground?.key===this.freeBackgroundKey()?this.freeBackground:null;
      const image=logo?`<img class="dp-design-brand-logo dp-free-brand-logo" src="${logo}" alt="Logo ${dpEsc(marque.name)}" draggable="false" style="height:${hLogo/h*100}%">`:`<div class="dp-free-placeholder" style="height:${hLogo/h*100}%">${logoAutorise?'Logo à ajouter':'Logo masqué par l’en-tête'}</div>`;
      feuilleLibre=`<p class="dp-muted">Première page · A4 · 210 × 297 mm</p><div class="dp-free-sheet" aria-label="Page A4 pour placer librement le logo">${fond?`<img class="dp-free-background" src="${fond.image}" alt="Première page du document sans la zone de marque" draggable="false">`:'<div class="dp-free-margins"><span>Zone de contenu<br>Actualisez le fond pour voir le document.</span></div>'}<div class="dp-free-brand" role="group" aria-label="Logo déplaçable : utilisez la souris ou les flèches du clavier" tabindex="${this.canMoveLogo()?0:-1}" aria-disabled="${!this.canMoveLogo()}" style="left:${m.logo_x/210*100}%;top:${m.logo_y/297*100}%;width:${m.largeur_logo/210*100}%;height:${h/297*100}%">${image}${m.afficher_nom_marque?`<strong class="dp-free-brand-name" style="height:${8/h*100}%;font-size:calc(${Math.min(3,m.largeur_logo/(Math.max(marque.name.length,1)*.6))} * 100cqw / 210)">${dpEsc(marque.name)}</strong>`:''}</div></div><p class="dp-muted dp-free-coordinates" aria-live="polite">X : ${m.logo_x.toFixed(1)} mm · Y : ${m.logo_y.toFixed(1)} mm</p><button class="btn btn-default btn-sm dp-load-free-background" ${this.freePreviewLoading?'disabled':''}>${this.freePreviewLoading?'Préparation du fond…':'Actualiser le fond PDF'}</button><p class="dp-muted dp-free-background-status" style="margin-top:8px">${this.freePreviewError|| (fond?(fond.exemple?'Fond d’exemple : aucun contenu IA n’a été rédigé.':'Fond issu de la version sélectionnée, avec vos corrections en cours.'): 'Le fond doit être actualisé après un changement du contenu ou de la disposition.')}</p><p class="dp-muted" style="margin-top:18px"><b>Disposition des blocs</b> — schéma ; le logo, placé librement ci-dessus, n’y figure pas.</p>`;
    }
    // Le schéma de disposition a été retiré (06/11/2026) : les vraies pages PDF, à côté, font office d'aperçu.
    this.root.find('.dp-layout-preview').html(feuilleLibre);
    if(feuilleLibre)this.bindFreeLogo();
  }
  // ---------------------------------------------------------------- variantes (étape 1)
  variantTable(selected) {
    const vs=this.data.variantes;
    if(!vs.length)return '<span class="dp-muted">Cet article n’a pas de variantes actives.</span>';
    const noms=[];vs.forEach(v=>(v.attributs||[]).forEach(a=>{if(!noms.includes(a.nom))noms.push(a.nom);}));
    const valeur=(v,nom)=>(v.attributs||[]).find(a=>a.nom===nom)?.valeur||'';
    const row=v=>`<tr class="dp-variant" data-search="${dpEsc((v.name+' '+v.item_name).toLowerCase())}" title="${dpEsc(v.item_name)}"><td><input type="checkbox" value="${dpEsc(v.name)}" ${selected.has(v.name)?'checked':''} aria-label="${dpEsc(v.name)}"></td><td class="dp-variant-ref"><b>${dpEsc(v.name)}</b></td>${noms.length?noms.slice(1).map(n=>`<td>${dpEsc(valeur(v,n))}</td>`).join(''):`<td>${dpEsc(v.item_name)}</td>`}</tr>`;
    if(!noms.length)return `<table class="dp-vtable"><thead><tr><th></th><th>Référence</th><th>Nom</th></tr></thead><tbody>${vs.map(row).join('')}</tbody></table>`;
    // Groupées par le premier attribut (ex. membrane) : une case par groupe, les autres attributs en colonnes.
    const groupes=new Map();vs.forEach(v=>{const g=valeur(v,noms[0]);if(!groupes.has(g))groupes.set(g,[]);groupes.get(g).push(v);});
    const cols=noms.length+1;
    return `<table class="dp-vtable"><thead><tr><th></th><th>Référence</th>${noms.slice(1).map(n=>`<th>${dpEsc(n)}</th>`).join('')}</tr></thead>${Array.from(groupes).map(([g,items])=>`<tbody class="dp-vgroup" data-group="${dpEsc(g)}"><tr class="dp-vgroup-head"><th colspan="${cols}"><label><input type="checkbox" class="dp-vgroup-all" aria-label="Toutes les variantes ${dpEsc(g)}"> ${dpEsc(noms[0])} : <b>${dpEsc(g||'—')}</b> <span class="dp-muted">(${items.length})</span></label></th></tr>${items.map(row).join('')}</tbody>`).join('')}</table>`;
  }
  syncVariantGroups() {
    this.root.find('.dp-vgroup').each((_,g)=>{const cbs=$(g).find('.dp-variant input'),n=cbs.filter(':checked').length,all=$(g).find('.dp-vgroup-all')[0];if(!all)return;all.checked=n===cbs.length&&n>0;all.indeterminate=n>0&&n<cbs.length;});
    const v=this.configValues();this.root.find('.dp-variant-count').text(`${v.variantes.length} / ${this.data.variantes.length} cochées`);
  }
  // ---------------------------------------------------------------- rendu de la page
  rendre() {
    this.loadSequence=(this.loadSequence||0)+1;
    this.brandInfo=null;this.brandLoading=true;
    this.editionVariantes=!!this.varianteOuverte();
    this.layouts=typeof this.data.dossier.mises_en_page==='string'?JSON.parse(this.data.dossier.mises_en_page||'{}'):(this.data.dossier.mises_en_page||{});
    this.plans=typeof this.data.dossier.plans==='string'?JSON.parse(this.data.dossier.plans||'{}'):(this.data.dossier.plans||{});
    const d=this.data.dossier, selected=new Set(d.variantes.map(v=>v.article)),versions=this.documentsActifs(),manuel=this.activeTab==='manuel';
    const modeles=this.data.documents.filter(v=>v.variante&&v.langue==='fr'&&v.type_document===DP_TYPES.fiche&&v.statut==='Validé');
    const c=this.data.couts_ia,total=c?dpMoney(c.total):'';
    this.root.html(`<div class="dp-top"><div><a href="/app/documents-produit" class="dp-muted">← Tous les dossiers</a><h2>${dpEsc(d.titre)}</h2><div class="dp-sub"><a href="/app/item/${encodeURIComponent(d.article)}">${dpEsc(d.article)}</a> · ${dpEsc(this.data.contexte.marque_document||this.data.contexte.article.brand)} · français de référence${c?` · coût IA du dossier : ${total}`:''}</div></div>
      <div class="dp-actions"><button class="btn btn-default btn-sm dp-guide">Guide</button></div></div>
      <div class="dp-tabs" role="tablist" aria-label="Type de document">${Object.keys(DP_TYPES).map(tab=>`<button class="dp-tab ${tab===this.activeTab?'active':''}" id="dp-tab-${tab}" type="button" role="tab" data-tab="${tab}" aria-selected="${tab===this.activeTab}" aria-controls="dp-type-panel" tabindex="${tab===this.activeTab?'0':'-1'}">${tab==='fiche'?'Fiche technique':'Manuel d’utilisation'} <span class="dp-tab-count">${this.data.documents.filter(v=>v.type_document===DP_TYPES[tab]&&!v.variante).length}</span></button>`).join('')}</div>
      <div id="dp-type-panel" role="tabpanel" aria-labelledby="dp-tab-${this.activeTab}" class="dp-shell">
      <nav class="dp-steps" aria-label="Étapes"></nav>
      <div class="dp-main">
      <div class="dp-progress"></div>

      <section class="dp-step" data-step="preparer" hidden>
      <div class="dp-card"><div class="dp-actions dp-card-head"><h3>Consignes de rédaction <span class="dp-muted dp-shared">commun à la fiche et au manuel</span></h3><select class="form-control input-sm dp-consignes-modele" aria-label="Modèle de consignes" style="max-width:260px"><option value="">Partir d’un modèle…</option>${DP_CONSIGNES.map(m=>`<option value="${dpEsc(m.nom)}">${dpEsc(m.nom)}</option>`).join('')}</select></div><textarea class="form-control dp-consignes" rows="3" placeholder="Facultatif. Public visé, ton, longueur, rubriques à privilégier…">${dpEsc(d.consignes)}</textarea>
      <label class="dp-label" style="margin-top:12px"><input type="checkbox" class="dp-connaissances" ${d.connaissances_generales?'checked':''}> Compléter avec les connaissances générales sur ce type de produit</label>
      <p class="dp-muted" style="margin:4px 0 0">Sans source, l’IA décrit alors les usages, le fonctionnement et l’entretien habituels de ce type de produit, en le signalant dans les points à vérifier. Les chiffres, normes et garanties restent interdits sans source. Décoché : les rubriques sans source restent vides.</p>
      <label class="dp-label" style="margin-top:12px">Catégories du tableau des caractéristiques</label>
      <textarea class="form-control dp-categories" rows="4" placeholder="${dpEsc((this.data.categories_par_defaut||[]).join(', '))}">${dpEsc(d.categories_caracteristiques||'')}</textarea>
      <p class="dp-muted" style="margin:4px 0 0">Une catégorie par ligne, dans l’ordre voulu dans le tableau. L’IA range chaque valeur dans l’une d’elles, sans en inventer ; à l’étape Relire, vous changez la catégorie d’une ligne à la main. Vide : la liste des Réglages (${dpEsc((this.data.categories_par_defaut||[]).join(', '))}).</p></div>
      <div class="dp-card dp-plan-card"></div>
      <div class="dp-card"><div class="dp-actions dp-card-head"><h3>Variantes couvertes <span class="dp-muted dp-variant-count"></span></h3><input class="form-control input-sm dp-search" placeholder="Filtrer…" style="max-width:220px"><button class="btn btn-xs btn-default" data-select-all="1">Toutes</button><button class="btn btn-xs btn-default" data-select-all="0">Aucune</button></div>
      <div class="dp-variants">${this.variantTable(selected)}</div></div>
      ${!manuel&&this.data.variantes.length&&Object.hasOwn(d,'variante_modele')?`
      <div class="dp-card"><h3>Rédaction des fiches de variantes</h3>
        <label class="dp-label" for="dp-modele">Variante modèle</label>
        <select id="dp-modele" class="form-control dp-modele">
          <option value="">Sans modèle</option>
          ${modeles.map(v=>`<option value="${dpEsc(v.name)}" ${v.name===d.variante_modele?'selected':''}>${dpEsc(v.variante)} · v${v.numero} · ${dpEsc(v.name)}</option>`).join('')}
        </select>
        <p class="dp-muted">Validez une fiche de variante pour la choisir ici. Sa version reste protégée. Seule sa forme guide les autres fiches, titre et légendes compris. Chaque variante garde ses propres données.</p>
        <label class="dp-label" for="dp-consignes-variantes">Consignes des variantes</label>
        <textarea id="dp-consignes-variantes" class="form-control dp-consignes-variantes" rows="3" placeholder="Par exemple, rédiger les spécificités en un paragraphe.">${dpEsc(d.consignes_variantes||'')}</textarea>
        <p class="dp-muted">Ces consignes complètent celles enregistrées avec la fiche du produit. Les variantes peuvent reprendre les chiffres des deux champs, même avec un modèle. Précisez à quelles options ils s’appliquent.</p>
        <p class="dp-muted">Modifier ces réglages entraîne une nouvelle rédaction IA des autres variantes lors de leur actualisation. La fiche du produit reste intacte.</p>
      </div>`:''}
      <div class="dp-card"><div class="dp-actions dp-card-head"><h3>Sources <span class="dp-muted">manuels PDF, photos de pages</span></h3><button class="btn btn-default btn-sm dp-upload-source">Ajouter un document</button><button class="btn btn-default btn-sm dp-existing">Documents déjà liés aux articles</button></div>
      <div class="dp-sources">${d.sources.map((s,i)=>`<div class="dp-sources-row" data-index="${i}"><div>S${i+1} · <a href="${dpUrl(s.fichier)}" target="_blank" rel="noopener">${dpEsc(s.fichier.split('/').pop())}</a>${/\.pdf$/i.test(s.fichier)?` <button class="btn btn-xs btn-default dp-page" data-index="${i}">Illustrer avec une page</button>`:''}</div><input class="form-control input-sm dp-pages" value="${dpEsc(s.pages)}" placeholder="Pages (ex. 1-4,7)" title="Pages utiles, 40 au maximum par PDF"><select class="form-control input-sm dp-source-scope" title="Variante concernée">${this.scopeOptions(s.article)}</select><button class="btn btn-xs btn-default dp-remove-source" data-index="${i}" title="Retirer">×</button></div>`).join('')||'<p class="dp-muted">Aucune source. Sans PDF de référence, l’IA part des données de l’article.</p>'}</div></div>
      <div class="dp-card dp-photo-section"><div class="dp-actions dp-card-head"><h3>Photos du produit et des variantes <span class="dp-photo-count dp-muted" role="status"></span></h3><button class="btn btn-primary btn-sm dp-choose-images">Choisir les photos des articles</button><button class="btn btn-default btn-sm dp-upload-image">Importer des photos</button></div>
      <p class="dp-muted">La première photo est la photo principale. Retirer une photo ici conserve le fichier d’origine.</p>
      <div class="dp-images">${d.images.map((im,i)=>`<div class="dp-image" data-index="${i}"><a href="${dpUrl(im.image)}" target="_blank" rel="noopener" aria-label="Voir la photo en grand"><img src="${dpUrl(im.image)}" alt="${dpEsc(im.legende)}" loading="lazy"></a><button class="btn btn-xs btn-default dp-main-image" aria-pressed="${i===0}">${i===0?'★ Photo principale':'Définir comme principale'}</button><label class="dp-label">Légende<input class="form-control input-sm dp-caption" value="${dpEsc(im.legende)}" maxlength="140" placeholder="Ex. Vue de face"></label><label class="dp-label">Produit / variante<select class="form-control input-sm dp-image-scope">${this.scopeOptions(im.article)}</select></label><div class="dp-actions"><button class="btn btn-xs btn-default dp-image-prev" aria-label="Avancer cette photo">←</button><button class="btn btn-xs btn-default dp-image-next" aria-label="Reculer cette photo">→</button><button class="btn btn-xs btn-default dp-remove-image" data-index="${i}">Retirer</button></div></div>`).join('')}</div></div>
      <div class="dp-actions dp-step-next"><button class="btn btn-default" data-goto="presenter">Étape suivante : Présenter →</button></div>
      </section>

      <section class="dp-step" data-step="presenter" hidden>
      ${manuel?'':this.formatFicheHtml()}
      <div class="dp-card dp-brand-card"><h3>Marque et logo <span class="dp-muted dp-shared">commun à la fiche et au manuel</span></h3><div class="dp-actions">
      <select class="form-control dp-brand" aria-label="Marque du document" style="width:320px"><option value="">Marque de l’article${this.data.contexte.article.brand?' : '+dpEsc(this.data.contexte.article.brand):' (non renseignée)'}</option>${(this.data.marques||[]).map(b=>`<option value="${dpEsc(b.name)}" ${b.name===d.marque_document?'selected':''}>${dpEsc(b.name)}</option>`).join('')}${d.marque_document&&!(this.data.marques||[]).some(b=>b.name===d.marque_document)?`<option value="${dpEsc(d.marque_document)}" selected>${dpEsc(d.marque_document)}</option>`:''}</select>
      ${this.data.peut_creer_marque?'<button class="btn btn-default btn-sm dp-new-brand">Créer une marque</button>':''}</div>
      <div class="dp-brand-preview" style="margin-top:12px"></div><label class="dp-label"><input type="checkbox" class="dp-brand-with-header" ${d.logo_marque_avec_entete?'checked':''}> Afficher aussi le logo de la marque avec un en-tête personnalisé</label>
      <p class="dp-muted" style="margin:8px 0 0">Le logo est partagé par tous les produits de cette marque. Son emplacement dans le document se règle dans la mise en page ci-dessous.</p></div>
      <div class="dp-card dp-letterhead-card"><h3>En-tête des PDF <span class="dp-muted dp-shared">commun à la fiche et au manuel</span></h3><div class="dp-actions">
      <select class="form-control dp-letterhead" aria-label="En-tête des PDF" style="width:320px"><option value="">Logo de la marque</option>${(this.data.entetes||[]).map(h=>`<option value="${dpEsc(h.name)}" ${h.name===d.entete?'selected':''}>${dpEsc(h.name)}${h.a_completer?' (image à compléter)':''}</option>`).join('')}${d.entete&&!(this.data.entetes||[]).some(h=>h.name===d.entete)?`<option value="${dpEsc(d.entete)}" selected>${dpEsc(d.entete)} (désactivé)</option>`:''}</select>
      ${this.data.peut_creer_entete?'<button class="btn btn-default btn-sm dp-new-letterhead">Créer un en-tête</button>':''}<button class="btn btn-default btn-sm dp-edit-letterhead" style="display:none">Modifier visuellement</button>
      <button class="btn btn-default btn-sm dp-preview-letterhead">Aperçu</button><button class="btn btn-default btn-sm dp-refresh-letterheads" title="Recharger la liste des en-têtes">↻</button>
      <a class="dp-letterhead-link" href="/app/letter-head" target="_blank" rel="noopener">Réglages avancés</a></div>
      <p class="dp-muted" style="margin:10px 0 0">L’en-tête et le pied de page se répètent sur chaque page.</p>${this.data.erreur_entete?`<div class="dp-warning" style="margin-top:10px">${dpEsc(this.data.erreur_entete)}</div>`:''}</div>
      <details class="dp-card dp-layout"></details>
      <div class="dp-actions dp-step-next"><button class="btn btn-default" data-goto="rediger">Étape suivante : Rédiger →</button></div>
      </section>

      <section class="dp-step" data-step="rediger" hidden>
      <div class="dp-card"><h3>${manuel?'Rédiger le manuel d’utilisation':'Rédiger la fiche technique'}</h3>
      <p class="dp-sub">${manuel?'L’IA rédige les instructions d’installation, d’utilisation et d’entretien à partir des sources et des données des articles, puis enregistre une version française à relire.':'L’IA rédige la présentation, les rubriques et les caractéristiques à partir des sources et des données des articles, puis enregistre une version française à relire.'}</p>
      <p class="dp-sub dp-plan-resume" style="margin-top:8px"></p>
      <div class="dp-actions" style="margin-top:14px"><button class="btn btn-primary" data-generate="${this.activeTab}">${manuel?'Créer le manuel':'Créer la fiche technique'}</button><button class="btn btn-default" data-generate="les_deux">Créer les deux</button><span class="dp-muted dp-bar-hint"></span></div></div>
      <div class="dp-card dp-costs"></div>
      </section>

      <section class="dp-step" data-step="relire" hidden>
      ${!manuel&&d.variantes.length?`<details class="dp-card dp-fv" ${this.fvOuvert||this.varianteOuverte()?'open':''}><summary>Fiches par variante <span class="dp-muted dp-fv-resume"></span></summary><div class="dp-fv-body"><p class="dp-muted">Chargement…</p></div></details>`:''}
      <div class="dp-card dp-versions-card"><div class="dp-actions dp-card-head"><h3 style="margin:0">${manuel?'Manuels et traductions':this.varianteOuverte()?'Fiche de la variante '+dpEsc(this.varianteOuverte()):'Fiches techniques et traductions'}</h3>${this.varianteOuverte()?'<button type="button" class="btn btn-default btn-sm dp-fv-retour">← Fiche du produit</button>':''}<select class="form-control dp-versions" aria-label="Versions ${manuel?'du manuel':'de la fiche technique'}" style="max-width:520px"><option value="">Choisir une version…</option>${versions.map(v=>`<option value="${dpEsc(v.name)}">${dpEsc(v.libelle_langue)} · v${v.numero} · ${dpEsc(v.statut)}${v.a_actualiser?' · À actualiser':''}</option>`).join('')}</select></div><div class="dp-document">${versions.length?'Choisissez une version pour la relire, la traduire ou télécharger son PDF.':manuel?'Aucun manuel enregistré. Passez par l’étape Rédiger pour préparer la première version.':this.varianteOuverte()?'Aucune fiche pour cette variante. Utilisez « Créer / actualiser les fiches » ci-dessus.':'Aucune fiche technique enregistrée. Passez par l’étape Rédiger pour préparer la première version.'}</div></div>
      </section>
      </div></div>
      <div class="dp-bar"><span class="dp-bar-state"></span><div class="dp-actions"><button class="btn btn-default dp-save-all">Enregistrer</button><button class="btn btn-primary" data-generate="${this.activeTab}">${manuel?'Créer le manuel':'Créer la fiche technique'}</button></div></div>`);
    this.bindConfig();
    this.renderCosts();
    this.renderStructure();
    this.renderBrand();
    this.root.find('.dp-appliquer-format').on('click',()=>this.comparerFormat());
    this.root.find('.dp-guide').on('click',()=>this.openGuide());
    this.root.find('[data-goto]').on('click',e=>{this.showStep(e.currentTarget.dataset.goto);window.scrollTo({top:0,behavior:'smooth'});});
    this.root.find('.dp-save-all').on('click',()=>this.enregistrerTout());
    this.root.find('.dp-main').on('input change',()=>this.updateBar());
    this.root.find('.dp-tab').on('click',e=>this.switchTab($(e.currentTarget).attr('data-tab'))).on('keydown',async e=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
      e.preventDefault();const tab=e.key==='Home'?'fiche':e.key==='End'?'manuel':this.activeTab==='fiche'?'manuel':'fiche';
      await this.switchTab(tab);this.root.find(`[data-tab="${this.activeTab}"]`).trigger('focus');
    });
    this.root.find('[data-generate]').on('click',e=>this.lancer($(e.currentTarget).attr('data-generate')));
    this.root.find('.dp-versions').on('change',async e=>{const name=e.target.value; if(this.current&&this.dirty) await this.saveDocument(); if(name)await this.loadDocument(name);});
    if (!this.data.peut_ecrire) this.root.find('button,input,textarea').prop('disabled',true);
    const current=this.current?.doc.type_document===this.typeActif()&&(this.current.doc.variante||'')===this.varianteOuverte()?this.current.doc.name:this.selectedVersions[this.cleVersions()];
    if(current && versions.some(v=>v.name===current)) this.loadDocument(current);
    else if(versions.length) this.loadDocument(versions[0].name);
    else {this.current=null;this.dirty=false;}
    this.root.find('.dp-fv-retour').on('click',()=>this.ouvrirVariante(null));
    this.root.find('.dp-fv').on('toggle',e=>{this.fvOuvert=e.currentTarget.open;});
    this.renderFichesVariantes();
    this.showStep(this.activeStep);
    this.showState(d);
  }
  renderCosts() {
    const c=this.data.couts_ia,z=this.root.find('.dp-costs');
    if(!c){z.hide();return;}
    const latest=(c.historique||[]).find(g=>g.action!=='assistant'); // les questions à l’assistant comptent dans le total, pas comme une génération
    const latestCost=!latest?'—':Number(latest.inconnus)===Number(latest.appels)?'Non communiqué':dpMoney(latest.cout);
    const modeles=c.modeles?.filter(m=>[this.activeTab,'lecture','traduire'].includes(m.action))||[{libelle:'Rédaction, lecture et traduction',modele:c.modele,prix_entree:c.prix_entree,prix_sortie:c.prix_sortie}];
    const modeleRedaction=modeles.find(m=>m.action===this.activeTab)||modeles[0];
    const modeleCommun=new Set(modeles.map(m=>m.modele)).size===1;
    z.html(`<h3>Modèle IA et coûts</h3><div class="dp-cost-summary"><div><b>Modèle ${this.activeTab==='fiche'?'fiche technique':'manuel'} : ${dpEsc(modeleRedaction.modele)}</b><div class="dp-sub">${modeleCommun?'Même modèle pour la lecture des scans et la traduction':modeles.filter(m=>m!==modeleRedaction).map(m=>dpEsc(m.libelle+' : '+m.modele)).join('<br>')}</div><a class="dp-model-settings" href="/app/aquaworld-ia-reglages" target="_blank" rel="noopener">Régler les modèles par outil</a></div>
      <div><b>Dernière génération : ${latestCost}</b><div class="dp-sub">${latest?dpEsc(dpAction(latest.action)+' · '+latest.langue):'Le montant apparaîtra après la première génération.'}</div>${latest?.inconnus?'<div class="dp-sub">Montant partiel : consommation manquante pour certains appels.</div>':''}</div>
      <div><b>Total du dossier : ${dpMoney(c.total)}</b>${c.inconnus?'<div class="dp-warning">Total partiel : certains appels n’ont pas communiqué leur consommation.</div>':''}<div class="dp-sub">Hors remises de cache et taxes. PDF et corrections : aucun coût.</div></div></div>
      <details class="dp-model-rates" style="margin-top:12px"><summary>Modèles et tarifs par étape</summary><div class="dp-table-wrap"><table class="dp-table"><thead><tr><th>Étape</th><th>Modèle</th><th>Entrée ($ / million de jetons)</th><th>Sortie ($ / million de jetons)</th></tr></thead><tbody>${modeles.map(m=>`<tr><td>${dpEsc(m.libelle)}</td><td>${dpEsc(m.modele)}</td><td>${dpMoney(m.prix_entree)}</td><td>${dpMoney(m.prix_sortie)}</td></tr>`).join('')}</tbody></table></div></details>
      <details><summary>Coût par génération du dossier · 50 dernières générations</summary>
      ${(c.historique||[]).length?`<div class="dp-table-wrap"><table class="dp-table"><thead><tr><th>Date</th><th>Génération</th><th>Langue</th><th>Modèle</th><th>Appels</th><th>Coût estimé</th><th></th></tr></thead><tbody>${c.historique.map(g=>`<tr><td>${dpEsc(frappe.datetime.str_to_user(g.debut))}</td><td>${dpEsc(dpAction(g.action))}${g.erreurs?'<div class="dp-warning">Appel en erreur</div>':''}</td><td>${dpEsc(g.langue)}</td><td>${dpEsc(g.modeles)}</td><td>${Number(g.appels)}</td><td>${g.inconnus?'≥ ':''}${dpMoney(g.cout)}${g.inconnus?'<div class="dp-muted">Consommation partielle</div>':''}</td><td><button class="btn btn-xs btn-default dp-cost-detail" data-generation="${dpEsc(g.generation)}">Détail</button></td></tr>`).join('')}</tbody></table></div>`:'<p class="dp-muted" style="margin-top:10px">Aucun appel IA enregistré pour ce dossier.</p>'}</details>`);
    z.find('.dp-cost-detail').on('click',async e=>{
      const rows=await dpCall('detail_cout',{name:this.name,generation:$(e.currentTarget).attr('data-generation')});
      frappe.msgprint({title:'Détail du coût de génération',wide:true,message:`<div class="dp-table-wrap" style="overflow-x:auto"><table class="table"><thead><tr><th>Étape</th><th>Modèle</th><th>Jetons entrée</th><th>Jetons sortie</th><th>Coût estimé</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${dpEsc(r.fonctionnalite)}${r.statut==='Erreur'?'<div>Appel en erreur</div>':''}</td><td>${dpEsc(r.modele)}</td><td>${Number(r.jetons_entree)}</td><td>${Number(r.jetons_sortie)}</td><td>${r.usage_inconnu?'Non communiqué':dpMoney(r.cout_estime)}</td></tr>`).join('')}</tbody></table></div><p class="text-muted">Les lectures de scans et les reprises sont incluses. Une génération interrompue peut déjà avoir consommé des jetons.</p>`});
    });
  }
  configValues() {
    const d=this.data.dossier;
    return {mises_en_page:this.layouts||{},plans:this.plansPropres(),marque_document:this.root.find('.dp-brand').val()||'',logo_marque_avec_entete:this.root.find('.dp-brand-with-header').prop('checked')?1:0,entete:this.root.find('.dp-letterhead').val()||'',consignes:this.root.find('.dp-consignes').val()||'',connaissances_generales:this.root.find('.dp-connaissances').prop('checked')?1:0,...(this.root.find('.dp-categories').length?{categories_caracteristiques:dpLireCategories(this.root.find('.dp-categories').val()).join('\n')}:{}),variantes:this.root.find('.dp-variants .dp-variant input:checked').map((_,el)=>({article:el.value})).get(),
      ...(this.root.find('select#dp-modele').length?{variante_modele:this.root.find('select#dp-modele').val()||'',consignes_variantes:this.root.find('.dp-consignes-variantes').val()||''}:{}),
      sources:this.root.find('.dp-sources-row').map((_,el)=>{const z=$(el),s=d.sources[+z.attr('data-index')];return {fichier:s.fichier,pages:z.find('.dp-pages').val(),article:z.find('.dp-source-scope').val()};}).get(),
      images:this.root.find('.dp-image').map((_,el)=>{const z=$(el),im=d.images[+z.attr('data-index')];return {image:im.image,legende:z.find('.dp-caption').val(),article:z.find('.dp-image-scope').val()};}).get()};
  }
  async saveConfig(redraw=false) {
    if(this.configPromise)return this.configPromise;
    this.configPromise=this._saveConfig(redraw).finally(()=>{this.configPromise=null;});
    return this.configPromise;
  }
  async _saveConfig(redraw=false) {
    const values=this.configValues();
    if(JSON.stringify(values)===this.lastConfig)return;
    const selection=new Set([this.data.dossier.article,...values.variantes.map(v=>v.article)]);
    if([...values.images,...values.sources].some(x=>x.article&&!selection.has(x.article))){frappe.msgprint('Une photo ou une source concerne une variante décochée. Rétablissez cette variante, retirez sa photo/source de la sélection ou corrigez son association.');throw new Error('Variante non sélectionnée');}
    const r=await dpCall('enregistrer',{name:this.name,data:values,modified:this.data.dossier.modified});
    Object.assign(this.data.dossier,values,{modified:r.modified});this.lastConfig=JSON.stringify(values);
    if(redraw){this.data=await dpCall('charger',{name:this.name});this.rendre();frappe.show_alert({message:'Dossier enregistré',indicator:'green'});}
  }
  // ---- plan du document : les rubriques (et sous-rubriques) que l'IA doit rédiger, par type de document.
  // Les catégories qui s'appliquent au dossier : sa liste (telle qu'à l'écran), sinon celle des Réglages.
  categoriesDossier() {
    const champ=this.root.find('.dp-categories'),propres=dpLireCategories(champ.length?champ.val():this.data.dossier.categories_caracteristiques);
    return propres.length?propres:(this.data.categories_par_defaut||[]);
  }
  planActif() { return this.plans?.[this.activeTab]||[]; }
  plansPropres() {
    // Ce qui est enregistré : sans les lignes laissées vides, sans les plans vides.
    const propres={};
    for(const [cle,plan] of Object.entries(this.plans||{})){const p=(plan||[]).filter(r=>(r.titre||'').trim()).map(r=>({titre:r.titre.trim(),sous:(r.sous||[]).map(x=>x.trim()).filter(Boolean)}));if(p.length)propres[cle]=p;}
    return propres;
  }
  renderPlan(focus=null) {
    const z=this.root.find('.dp-plan-card');if(!z.length)return;
    const manuel=this.activeTab==='manuel',plan=this.planActif(),ecrire=!!this.data.peut_ecrire;
    const pris=new Set(plan.map(r=>dpPlanCle(r.titre)));
    const existe=this.data.documents.some(v=>v.type_document===DP_TYPES[this.activeTab]&&v.langue==='fr'&&!v.variante);
    z.html(`<div class="dp-actions dp-card-head"><h3>Plan ${manuel?'du manuel':'de la fiche technique'} <span class="dp-muted dp-shared">propre ${manuel?'au manuel':'à la fiche'}</span></h3></div>
      <p class="dp-muted" style="margin:0 0 8px">Choisissez les rubriques que l’IA doit rédiger, dans l’ordre voulu. Elle suit ce plan à la prochaine rédaction : une rubrique sans information devient un point à vérifier, pas un texte inventé. Sans plan, elle choisit elle-même les rubriques.</p>
      <div class="dp-plan-suggestions">${DP_PLAN_SUGGESTIONS[this.activeTab].map(t=>{const on=pris.has(dpPlanCle(t));return `<button type="button" class="btn btn-xs dp-plan-chip ${on?'btn-primary':'btn-default'}" data-titre="${dpEsc(t)}" aria-pressed="${on}">${on?'✓':'+'} ${dpEsc(t)}</button>`;}).join('')}</div>
      ${plan.length?`<ol class="dp-plan-list">${plan.map((r,i)=>`<li class="dp-plan-row" data-index="${i}"><span class="dp-section-num">${i+1}</span><input class="form-control input-sm dp-plan-titre" value="${dpEsc(r.titre)}" maxlength="120" placeholder="Titre de la rubrique" aria-label="Titre de la rubrique ${i+1}"><input class="form-control input-sm dp-plan-sous" value="${dpEsc((r.sous||[]).join(' ; '))}" placeholder="Sous-rubriques, séparées par ; (facultatif)" aria-label="Sous-rubriques de la rubrique ${i+1}"><span class="dp-section-tools"><button type="button" class="btn btn-xs btn-default dp-plan-up" title="Monter" ${i?'':'disabled'}>↑</button><button type="button" class="btn btn-xs btn-default dp-plan-down" title="Descendre" ${i<plan.length-1?'':'disabled'}>↓</button><button type="button" class="btn btn-xs btn-default dp-plan-remove" title="Retirer du plan">×</button></span></li>`).join('')}</ol>`:'<p class="dp-muted dp-plan-vide">Aucune rubrique imposée : l’IA choisit.</p>'}
      <div class="dp-actions"><button type="button" class="btn btn-default btn-xs dp-plan-add">Ajouter une rubrique</button>${existe?'<button type="button" class="btn btn-default btn-xs dp-plan-version">Reprendre les rubriques de la dernière version</button>':''}${plan.length?'<button type="button" class="btn btn-default btn-xs dp-plan-clear">Vider le plan</button>':''}</div>`);
    const poser=(p,f=null)=>{this.plans={...(this.plans||{}),[this.activeTab]:p};this.renderPlan(f);this.planChange();};
    const lire=()=>z.find('.dp-plan-row').map((_,el)=>({titre:$(el).find('.dp-plan-titre').val(),sous:String($(el).find('.dp-plan-sous').val()||'').split(/[;\n]/).map(x=>x.trim()).filter(Boolean)})).get();
    // La saisie met le plan à jour sans redessiner la liste (le curseur reste en place) ; les puces suivent.
    z.find('.dp-plan-titre,.dp-plan-sous').on('input',()=>{this.plans={...(this.plans||{}),[this.activeTab]:lire()};const p=new Set(this.planActif().map(r=>dpPlanCle(r.titre)));z.find('.dp-plan-chip').each((_,el)=>{const on=p.has(dpPlanCle(el.dataset.titre));$(el).toggleClass('btn-primary',on).toggleClass('btn-default',!on).attr('aria-pressed',String(on)).text((on?'✓ ':'+ ')+el.dataset.titre);});this.planChange();});
    z.find('.dp-plan-chip').on('click',e=>{const t=e.currentTarget.dataset.titre,p=lire();const i=p.findIndex(r=>dpPlanCle(r.titre)===dpPlanCle(t));if(i>=0)p.splice(i,1);else p.push({titre:t,sous:[]});poser(p);});
    z.find('.dp-plan-up,.dp-plan-down').on('click',e=>{const p=lire(),i=+$(e.currentTarget).closest('.dp-plan-row').attr('data-index'),j=i+($(e.currentTarget).hasClass('dp-plan-up')?-1:1);if(j<0||j>=p.length)return;[p[i],p[j]]=[p[j],p[i]];poser(p);});
    z.find('.dp-plan-remove').on('click',e=>{const p=lire();p.splice(+$(e.currentTarget).closest('.dp-plan-row').attr('data-index'),1);poser(p);});
    z.find('.dp-plan-add').on('click',()=>{const p=lire();if(p.length>=20)return frappe.msgprint('Vingt rubriques au plus dans un plan.');p.push({titre:'',sous:[]});poser(p,p.length-1);});
    z.find('.dp-plan-clear').on('click',()=>frappe.confirm('Vider le plan ? L’IA choisira elle-même les rubriques à la prochaine rédaction.',()=>poser([])));
    z.find('.dp-plan-version').on('click',async()=>{
      const p=await dpCall('plan_depuis_version',{name:this.name,type_document:DP_TYPES[this.activeTab]});
      if(!p.length)return frappe.msgprint('La dernière version n’a aucune rubrique.');
      if(lire().length)frappe.confirm(`Remplacer le plan actuel par les ${p.length} rubrique${p.length>1?'s':''} de la dernière version ?`,()=>poser(p));else poser(p);
    });
    if(!ecrire)z.find('button,input').prop('disabled',true);
    if(focus!==null)z.find('.dp-plan-row').eq(focus).find('.dp-plan-titre').trigger('focus');
    this.planResume();
  }
  planResume() {
    const plan=(this.plansPropres()[this.activeTab]||[]),manuel=this.activeTab==='manuel';
    this.root.find('.dp-plan-resume').text(plan.length?`Plan imposé (${plan.length} rubrique${plan.length>1?'s':''}) : ${dpPlanResume(plan)}`:`Sans plan : l’IA choisit les rubriques. Pour les imposer, étape Préparer, « Plan ${manuel?'du manuel':'de la fiche technique'} ».`);
  }
  planChange() { this.planResume();this.updateBar(); }
  bindConfig() {
    this.renderPlan();
    this.lastConfig=JSON.stringify(this.configValues());
    this.root.find('.dp-consignes-modele').on('change',e=>{
      const modele=DP_CONSIGNES.find(m=>m.nom===e.target.value),ta=this.root.find('.dp-consignes');e.target.value='';
      if(!modele)return;
      const appliquer=()=>{ta.val(modele.texte).trigger('input').trigger('focus');};
      if(ta.val().trim())frappe.confirm(`Remplacer les consignes actuelles par le modèle « ${dpEsc(modele.nom)} » ?`,appliquer);else appliquer();
    });
    this.root.find('.dp-choose-images').on('click',async()=>{await frappe.require('/assets/aquaworld_ia/js/documents_produit_photos.js');await new aquaworld_ia.PhotosProduit(this).ouvrir();});
    this.root.find('.dp-brand').on('change',()=>this.renderBrand());
    this.root.find('.dp-brand-with-header').on('change',()=>this.renderLayoutPreview());
    this.root.find('.dp-new-brand').on('click',()=>frappe.prompt([{fieldtype:'Data',fieldname:'marque',label:'Nom de la marque',reqd:1}],async v=>{
      if(this.dirty)await this.saveDocument();await this.saveConfig();
      const b=await dpCall('creer_marque',{name:this.name,marque:v.marque});
      if(!this.root.find('.dp-brand option').toArray().some(o=>o.value===b.name))$('<option>').val(b.name).text(b.name).appendTo(this.root.find('.dp-brand'));
      this.root.find('.dp-brand').val(b.name);await this.saveConfig(true);
    },'Créer une marque','Créer et utiliser'));
    const ouvrirEditeur=async(modele=null)=>{await frappe.require('/assets/aquaworld_ia/js/documents_produit_entete.js');await new aquaworld_ia.EditeurEntete(this,modele).ouvrir();};
    this.root.find('.dp-new-letterhead').on('click',()=>ouvrirEditeur());
    this.root.find('.dp-edit-letterhead').on('click',()=>ouvrirEditeur(this.root.find('.dp-letterhead').val()));
    const lienEntete=()=>{const name=this.root.find('.dp-letterhead').val();this.root.find('.dp-letterhead-link').attr('href',name?'/app/letter-head/'+encodeURIComponent(name):'/app/letter-head');this.root.find('.dp-edit-letterhead').toggle(!!this.data.entetes?.find(h=>h.name===name&&h.visuel));};
    this.root.find('.dp-letterhead').on('change',()=>{lienEntete();this.renderLayoutPreview();});lienEntete();
    this.root.find('.dp-refresh-letterheads').on('click',async()=>{if(this.dirty)await this.saveDocument();await this.saveConfig();this.data=await dpCall('charger',{name:this.name});this.rendre();});
    this.root.find('.dp-preview-letterhead').on('click',async()=>{
      const entete=this.root.find('.dp-letterhead').val();
      if(!entete)return frappe.msgprint('Le logo de la marque choisie sera repris dans le document.');
      const images=await dpCall('apercu_entete',{name:this.name,entete});
      frappe.msgprint({title:'Aperçu — '+dpEsc(entete),wide:true,message:[['haut','En-tête'],['bas','Pied de page']].filter(([k])=>images[k]?.startsWith('data:image/png;base64,')).map(([k,label])=>`<p><b>${label}</b></p><img src="${dpEsc(images[k])}" alt="${label}" style="width:100%;max-width:100%;border:1px solid var(--border-color);margin-bottom:18px">`).join('')});
    });
    this.root.find('.dp-search').on('input',e=>{const q=e.target.value.toLowerCase();this.root.find('.dp-variant').each((_,el)=>$(el).toggle($(el).attr('data-search').includes(q)));this.root.find('.dp-vgroup').each((_,g)=>$(g).toggle($(g).find('.dp-variant').toArray().some(r=>r.style.display!=='none')));});
    const scopes=()=>this.root.find('.dp-image-scope,.dp-source-scope').each((_,el)=>{const v=el.value;$(el).html(this.scopeOptions(v,true));});
    this.root.find('.dp-variant input').on('change',()=>{scopes();this.syncVariantGroups();});
    this.root.find('.dp-vgroup-all').on('change',e=>{const g=$(e.currentTarget).closest('.dp-vgroup');g.find('.dp-variant:visible input').prop('checked',e.currentTarget.checked);scopes();this.syncVariantGroups();this.updateBar();});
    this.root.find('[data-select-all]').on('click',e=>{this.root.find('.dp-variant:visible input').prop('checked',$(e.currentTarget).attr('data-select-all')==='1');scopes();this.syncVariantGroups();this.updateBar();});
    this.syncVariantGroups();
    this.root.find('.dp-remove-source,.dp-remove-image').on('click',e=>{$(e.currentTarget).closest('.dp-sources-row,.dp-image').remove();this.photoOrder();this.updateBar();});
    this.root.find('.dp-main-image,.dp-image-prev,.dp-image-next').on('click',e=>{const b=$(e.currentTarget),card=b.closest('.dp-image');if(b.hasClass('dp-main-image'))card.prependTo(this.root.find('.dp-images'));else if(b.hasClass('dp-image-prev'))card.prev('.dp-image').before(card);else card.next('.dp-image').after(card);this.photoOrder();this.updateBar();});
    this.root.find('.dp-caption,.dp-image-scope').on('input change',()=>this.renderLayoutPreview());
    this.photoOrder();
    const ajouter=async(table,row)=>{if(this.dirty)await this.saveDocument();await this.saveConfig();const values=this.configValues();values[table].push(row);await dpCall('enregistrer',{name:this.name,data:values,modified:this.data.dossier.modified});this.data=await dpCall('charger',{name:this.name});this.rendre();};
    this.root.find('.dp-upload-source').on('click',()=>new frappe.ui.FileUploader({doctype:'Dossier Produit',docname:this.name,allow_multiple:true,is_private:1,restrictions:{allowed_file_types:['.pdf','.png','.jpg','.jpeg','.webp']},on_success:f=>{this.uploads=(this.uploads||Promise.resolve()).then(()=>ajouter('sources',{fichier:f.file_url,pages:'',article:''}));}}));
    this.root.find('.dp-upload-image').on('click',()=>{const name=this.name;new frappe.ui.FileUploader({doctype:'Dossier Produit',docname:name,allow_multiple:true,is_private:1,restrictions:{allowed_file_types:['.png','.jpg','.jpeg','.webp','.svg']},on_success:f=>{this.uploads=(this.uploads||Promise.resolve()).catch(()=>{}).then(async()=>{if(this.name!==name)return;if(this.configValues().images.length>=20)return frappe.msgprint('20 photos sont déjà sélectionnées. Le fichier reste joint au dossier et peut être choisi plus tard.');await ajouter('images',{image:f.file_url,legende:'',article:''});});}});});
    this.root.find('.dp-existing').on('click',()=>{
      const choices=this.data.sources_disponibles.filter(s=>!this.configValues().sources.some(x=>x.fichier===s.fichier));
      if(!choices.length)return frappe.msgprint('Aucun autre document joint aux articles ou aux manuels existants.');
      const d=new frappe.ui.Dialog({title:'Documents disponibles',fields:[{fieldtype:'Select',fieldname:'choix',label:'Document',options:choices.map((s,i)=>({label:s.nom,value:String(i)})),reqd:1}],primary_action_label:'Ajouter',primary_action:async v=>{d.hide();const s=choices[+v.choix];await ajouter('sources',{fichier:s.fichier,pages:'',article:s.article});}});d.show();
    });
    this.root.find('.dp-page').on('click',e=>{const i=+$(e.currentTarget).attr('data-index'),fichier=this.data.dossier.sources[i].fichier;frappe.prompt([{fieldtype:'Int',fieldname:'page',label:'Page à utiliser comme illustration',default:1,reqd:1}],async v=>{await this.saveConfig();await dpCall('illustrer_page',{name:this.name,fichier,page:v.page});this.data=await dpCall('charger',{name:this.name});this.rendre();},'Illustration du manuel','Ajouter l’illustration');});
  }
  photoOrder() {
    const cards=this.root.find('.dp-image');this.root.find('.dp-photo-count').text(`${cards.length} / 20`);
    cards.each((i,el)=>$(el).find('.dp-main-image').attr('aria-pressed',i===0).text(i===0?'★ Photo principale':'Définir comme principale'));
    this.renderLayoutPreview();
  }
  async ajouterPhotos(images,presentation) {
    if(this.dirty)await this.saveDocument();
    const values=this.configValues(),cle=im=>JSON.stringify([im.image,im.article||'']);
    const connus=new Set(values.images.map(cle));
    for(const im of images)if(!connus.has(cle(im))){values.images.push(im);connus.add(cle(im));}
    if(values.images.length>20)throw new Error('Sélectionnez au maximum 20 photos au total.');
    values.mises_en_page[this.activeTab]={...this.layoutValues(this.activeTab),...presentation};
    await dpCall('enregistrer',{name:this.name,data:values,modified:this.data.dossier.modified});
    this.data=await dpCall('charger',{name:this.name});this.rendre();
    frappe.show_alert({message:'Photos sélectionnées. Générez le PDF pour les appliquer.',indicator:'green'});
  }
  async renderBrand() {
    const sequence=this.brandSequence=(this.brandSequence||0)+1,name=this.name,z=this.root.find('.dp-brand-preview');
    this.brandInfo=null;this.brandLoading=true;this.renderLayoutPreview();
    z.text('Chargement du logo…');
    try {
      const b=await dpCall('info_marque',{name,marque:this.root.find('.dp-brand').val()||''});
      if(sequence!==this.brandSequence||name!==this.name)return;
      this.brandInfo=b;this.brandLoading=false;this.renderLayoutPreview();
      z.html(`<div class="dp-actions">${dpUrl(b.logo)?`<img class="dp-brand-logo" src="${dpLogoUrl(b)}" alt="Logo ${dpEsc(b.name)}" style="width:110px;height:65px;object-fit:contain">`:'<span class="dp-muted">Aucun logo.</span>'}${b.name?`<span><b>${dpEsc(b.name)}</b></span>${b.peut_modifier&&this.data.peut_ecrire?'<button class="btn btn-default btn-sm dp-upload-brand-logo">Ajouter / remplacer le logo</button>':''}<a href="/app/brand/${encodeURIComponent(b.name)}" target="_blank" rel="noopener">Fiche de marque</a>`:'<span class="dp-muted">Choisissez ou créez une marque.</span>'}</div>`);
      z.find('.dp-upload-brand-logo').on('click',async()=>{
        if(this.dirty)await this.saveDocument();await this.saveConfig();
        new frappe.ui.FileUploader({doctype:'Brand',docname:b.name,is_private:1,allow_multiple:false,restrictions:{allowed_file_types:['.png','.jpg','.jpeg','.webp','.svg']},on_success:async f=>{
          await dpCall('enregistrer_logo_marque',{name:this.name,marque:b.name,fichier:f.file_url});
          this.data=await dpCall('charger',{name:this.name});this.rendre();frappe.show_alert({message:'Logo de la marque enregistré',indicator:'green'});
        }});
      });
      this.showState(this.data.dossier);
    }catch(e){if(sequence===this.brandSequence){this.brandLoading=false;this.renderLayoutPreview();z.text('La marque ou son logo est inaccessible. Choisissez une marque autorisée.');this.root.find('.dp-zone-brand-status').text('La marque ou son logo est inaccessible. Choisissez une marque autorisée.');}}
    this.renderSteps();
  }
  async loadDocument(name) {
    const sequence=this.loadSequence=(this.loadSequence||0)+1,dossier=this.name,type=this.typeActif();
    const current=await dpCall('lire_document',{name,avec_controles:1});
    if(sequence!==this.loadSequence||dossier!==this.name||type!==this.typeActif()||current.doc.type_document!==type||(current.doc.variante||'')!==this.varianteOuverte())return;
    this.current=current;this.selectedVersions[this.cleVersions()]=name;this.dirty=false;this.root.find('.dp-versions').val(name);
    if(this.cleDisposition()==='variante'){
      this.renderStructure();
      this.showState(this.data.dossier);
    }
    this.renderDocument();this.renderLayoutPreview();this.updateBar();
  }
  diagnosticHtml() {
    const {diagnostic:d,confirmables=[]}=this.current;
    if(!d)return '<div class="dp-warning">Contrôles indisponibles. Rechargez la version.</div>';
    const ligne=(p,leve)=>{
      const i=leve?-1:confirmables.findIndex(c=>c.endroit===p.endroit&&c.code===p.code&&c.valeur===p.valeur);
      const libelle=leve?'Levé':p.gravite==='avertissement'?'Avertissement':'Bloquant';
      return `<li style="margin:8px 0;overflow-wrap:anywhere">
        <b>${libelle} · ${dpEsc(p.libelle_endroit)}</b>${p.valeur?' · '+dpEsc(p.valeur):''}
        ${p.source?'<br>Source · '+dpEsc(p.source):''}
        <br>${dpEsc(leve?p.justification:p.raison+' '+p.solution)}
        ${i>=0&&this.data.peut_ecrire?`<button type="button" class="btn btn-default btn-xs dp-confirmer" data-index="${i}">Confirmer cette ligne</button>`:''}</li>`;
    };
    return `<div class="dp-diagnostic ${d.bloquants?'dp-warning':''}" style="margin:14px 0">
      <b>Contrôles de la version enregistrée</b>
      <div>Bloquants · ${d.bloquants} &nbsp; Avertissements · ${d.avertissements} &nbsp; Levés · ${d.nombre_leves}</div>
      ${d.bloquants?`<p>${d.controle_ecran?'Résolvez les constats bloquants avant validation.':'Ces constats bloquent la validation par l’agent. À l’écran, ils sont indicatifs.'}</p>`:''}
      ${d.constats.length?`<ol>${d.constats.map(p=>ligne(p,false)).join('')}</ol>`:''}
      ${d.leves.length?`<details><summary>Constats levés</summary><ul>${d.leves.map(p=>ligne(p,true)).join('')}</ul></details>`:''}</div>`;
  }
  confirmationsHtml(lignes) {
    if(!lignes.length)return '<p>Aucune confirmation enregistrée.</p>';
    return lignes.map(p=>{
      const origine=['écran','agent MCP'].includes(p.origine)?p.origine:'reprise';
      return `<article>
        <b>${dpEsc(p.intitule)} · ${dpEsc(p.article||'Toute la gamme')} · ${dpEsc(p.etat)}</b>
        <div>${dpEsc(p.document_produit)} · ${dpEsc(p.endroit)} · ${origine} · ${dpEsc(p.confirme_par)} · ${dpEsc(p.confirme_le)}</div>
        ${p.genre==='conformité'?`<div>${dpEsc(p.sigle)} · ${dpEsc(p.objet)} ${dpEsc(p.composant||'')}</div>`:''}
        <details><summary>Texte confirmé et justification</summary>
          <div>${dpEsc(p.texte)}</div>
          <div><b>Justification</b> · ${dpEsc(p.justification)}</div>
        </details></article>`;
    }).join('');
  }
  confirmerLigne(i) {
    const version=this.current.doc.name,p=this.current.confirmables[i];
    const pret=()=>this.current?.doc.name===version&&!this.unsaved()&&!this.busy()&&!this.saving;
    if(!pret())return frappe.msgprint('Enregistrez puis relisez la version avant de confirmer.');
    const conformite=p.code==='conformite_absente';
    const dialogue=new frappe.ui.Dialog({title:'Confirmer cette ligne',fields:[
      {fieldtype:'HTML',fieldname:'ligne',options:`<b>${dpEsc(p.titre)} · ${dpEsc(p.article||'Toute la gamme')}</b><p style="white-space:pre-wrap">${dpEsc(p.texte)}</p><p>Votre nom et la date seront enregistrés. ${conformite?'Précisez la portée de '+dpEsc(p.valeur)+'.':'Cette information ne prouve aucune certification.'}</p>`},
      ...(conformite?[
        {fieldtype:'Select',fieldname:'objet',label:'Objet de la déclaration',options:['','Produit complet','Composant','Définition du sigle'],reqd:1},
        {fieldtype:'Data',fieldname:'composant',label:'Composant nommé dans le texte',depends_on:"eval:doc.objet=='Composant'",mandatory_depends_on:"eval:doc.objet=='Composant'"}]:[]),
      {fieldtype:'Small Text',fieldname:'justification',label:'Justification',reqd:1}],
      primary_action_label:'Confirmer cette ligne',primary_action:async({justification,objet,composant})=>{
        if(!pret())return frappe.msgprint('Relisez la version enregistrée avant de confirmer.');
        this.saving=true;this.updateBar();
        try{
          const r=await dpCall('confirmer_ligne',{name:version,endroit:p.endroit,code:p.code,valeur:p.valeur,justification,
            ...(conformite?{objet,composant:objet==='Composant'?composant:''}:{})});
          dialogue.hide();
          if(this.current?.doc.name!==version||this.unsaved())return frappe.msgprint('Confirmation enregistrée. Rechargez la version avant de poursuivre.');
          this.selectedVersions[this.cleVersions()]=r.name;
          this.data=await dpCall('charger',{name:this.name});
          this.current=null;this.rendre();
        }finally{this.saving=false;this.updateBar();}
      }});
    dialogue.show();
  }
  renderDocument() {
    const {doc,contenu:c,contexte:ctx}=this.current,z=this.root.find('.dp-document');
    // Lignes regroupées par catégorie ; l'ordre de la liste du dossier ne vaut que pour le français (une traduction a ses propres noms).
    const categories=doc.langue==='fr'?this.categoriesDossier():[];
    c.caracteristiques=dpRangerCaracs(c.caracteristiques,categories);
    const choixCategories=[...new Set([...categories,...c.caracteristiques.map(s=>s.categorie||'').filter(Boolean)])];
    const info=this.data.documents.find(v=>v.name===doc.name),scope=(value)=>doc.variante?`<option value="">Repris de la fiche du produit</option><option value="${dpEsc(doc.variante)}" ${value===doc.variante?'selected':''}>Propre à cette variante</option>`:`<option value="">Toute la gamme</option>${ctx.variantes.map(v=>`<option value="${dpEsc(v.name)}" ${value===v.name?'selected':''}>${dpEsc(v.name)}</option>`).join('')}`;
    z.html(`<div class="dp-actions"><span class="dp-badge">${dpEsc(doc.libelle_langue)} · version ${doc.numero} · ${dpEsc(doc.statut)}</span>${doc.langue==='fr'?'<button class="btn btn-default btn-sm dp-translate">Traduire</button>':''}<button class="btn btn-default btn-sm dp-apercu" title="Compose le document avec vos modifications en cours, sans rien enregistrer ni appel IA">Aperçu</button><button class="btn btn-default btn-sm dp-pdf">Générer le PDF</button><button class="btn btn-primary btn-sm dp-validate">Valider et générer le PDF</button>${[['pdf','Télécharger le PDF'],['source_latex','Source LaTeX'],['archive_latex','LaTeX et images (ZIP)']].filter(([k])=>doc[k]).map(([k,label])=>`<a class="btn btn-default btn-sm" href="${dpUrl(doc[k])}" target="_blank" rel="noopener">${label}</a>`).join('')}</div>
      ${info?.a_actualiser?`<div class="dp-warning" style="margin:12px 0">À actualiser · ${dpEsc(info.raison_actualisation)}. ${dpEsc(info.actualisation)}.</div>`:''}
      ${doc.variante?'<div class="dp-sub" style="margin-top:8px">Fiche d’une variante : ce qui est « Repris de la fiche du produit » est remplacé à chaque actualisation — corrigez-le dans la fiche du produit. Ce qui est « Propre à cette variante » est conservé tant que la variante, ses photos et leurs observations ne changent pas.</div>':''}
      <div class="dp-sub" style="margin-top:8px">${doc.source_fr?`Traduction de la version française <a href="#" class="dp-source-fr">${dpEsc(doc.source_fr)}</a> · `:''}En-tête : ${dpEsc(ctx.entete?.nom||'Logo de la marque')} · Marque : ${dpEsc(ctx.marque_document||ctx.article.brand||'Non renseignée')}</div>
      ${(ctx.marque_document||ctx.article.brand||'')!==(this.data.contexte.marque_document||this.data.contexte.article.brand||'')?'<div class="dp-warning" style="margin-top:10px">Pour utiliser la marque sélectionnée, rédigez une nouvelle version (étape Rédiger).</div>':''}
      <div class="dp-review dp-review-split"><div class="dp-editor" ${doc.rtl?'dir="rtl"':''}><label class="dp-label">Titre</label><input class="form-control dp-title" value="${dpEsc(c.titre)}">${doc.type_document==='Fiche technique'?`<div class="dp-une-page-champs" ${this.layoutValues(this.cleDisposition(doc.variante||false)).modele==='une_page'||c.sous_titre||(c.points_cles||[]).length?'':'hidden'}><label class="dp-label">Sous-titre <span class="dp-muted">— fiche 1 page : la nature du produit, sous le grand titre</span></label><input class="form-control dp-sous-titre" maxlength="120" value="${dpEsc(c.sous_titre||'')}"><label class="dp-label">Points clés <span class="dp-muted">— fiche 1 page : un par ligne, 4 au plus, courts (« Sac de 25 kg »)</span></label><textarea class="form-control dp-points-cles" rows="3">${dpEsc((c.points_cles||[]).join('\n'))}</textarea></div>`:''}<label class="dp-label">Présentation <button type="button" class="btn btn-default btn-xs dp-ia-resume" style="margin-left:8px" ${doc.langue==='fr'?'':'disabled'}>✦ Réécrire avec l’IA…</button></label><textarea class="form-control dp-summary">${dpEsc(c.resume)}</textarea>
      ${c.sections.length?'<p class="dp-muted" style="margin:10px 0 0">Dans le texte d’une rubrique, une ligne qui commence par ## devient un sous-titre dans le PDF — par exemple « ## Remplacement des cartouches ».</p>':''}
      <div class="dp-sections">${c.sections.map((s,i)=>this.sectionHtml(s,i,c.sections.length,scope,doc)).join('')}</div>
      <button class="btn btn-default btn-xs dp-add-section" style="margin-top:10px">Ajouter une rubrique</button>
      <label class="dp-label">Caractéristiques techniques</label><p class="dp-muted">Saisissez la valeur comme dans vos données (3,2 G, 75 GPD, 116 psi, 10") : le PDF l’imprime en unités métriques, calculées, avec la valeur d’origine entre parenthèses — « 12,1 L (3,2 G) ». Une référence, un texte, une valeur déjà métrique ou les pouces d’un raccord restent tels quels. La colonne Catégorie regroupe les lignes : le PDF affiche une bande par catégorie, dans l’ordre de la liste du dossier (étape Rédiger) ; une ligne sans catégorie va en fin de tableau.</p><div class="dp-table-wrap"><table class="dp-table dp-caracs"><thead><tr><th>Catégorie</th><th>Caractéristique</th><th>Valeur</th><th>Unité</th><th>Modèles concernés</th><th>Source</th><th></th></tr></thead><tbody>${c.caracteristiques.map((s,i)=>`<tr data-index="${i}" class="${i&&(s.categorie||'')!==(c.caracteristiques[i-1].categorie||'')?'dp-carac-groupe':''}"><td><input class="form-control input-sm dp-carac-categorie" data-key="categorie" list="dp-categories-liste" placeholder="—" title="Catégorie de cette ligne : choisissez dans la liste ou saisissez-en une. Vide : en fin de tableau." value="${dpEsc(s.categorie||'')}"></td><td><input class="form-control input-sm dp-carac-nom" data-key="nom" title="${dpEsc(s.nom)}" value="${dpEsc(s.nom)}"></td><td><input class="form-control input-sm" data-key="valeur" value="${dpEsc(s.valeur)}"></td><td><input class="form-control input-sm" data-key="unite" value="${dpEsc(s.unite)}"></td><td><select class="form-control input-sm" data-key="article">${scope(s.article)}</select></td><td><input class="form-control input-sm" data-key="source" value="${dpEsc(s.source)}"></td><td class="dp-carac-actions"><button type="button" class="btn btn-xs btn-default dp-carac-monter" title="Monter dans sa catégorie">↑</button><button type="button" class="btn btn-xs btn-default dp-carac-descendre" title="Descendre dans sa catégorie">↓</button><button class="btn btn-xs btn-default dp-remove-carac" title="Retirer cette ligne">×</button></td></tr>`).join('')}</tbody></table></div><datalist id="dp-categories-liste">${choixCategories.map(x=>`<option value="${dpEsc(x)}"></option>`).join('')}</datalist><button class="btn btn-default btn-xs dp-add-carac">Ajouter une caractéristique</button><button type="button" class="btn btn-default btn-xs dp-ia-organiser" style="margin-left:6px" ${doc.langue==='fr'?'':'disabled'} title="L’IA range les lignes dans les catégories du dossier. Elle ne change ni les noms, ni les valeurs ; vous voyez son classement avant de l’appliquer.">✦ Organiser par catégories…</button><button type="button" class="btn btn-default btn-xs dp-ia-caracs" style="margin-left:6px" ${doc.langue==='fr'?'':'disabled'} title="L’IA tire les valeurs d’un texte que vous collez, ou relit les sources du dossier">✦ Compléter avec l’IA…</button>
      ${!doc.variante&&(c.variantes||[]).length>1?`<label class="dp-label">Gamme et configurations — texte d’introduction du tableau des variantes <button type="button" class="btn btn-default btn-xs dp-ia-gamme" style="margin-left:8px" ${doc.langue==='fr'?'':'disabled'}>✦ ${c.gamme?'Réécrire':'Rédiger'} avec l’IA…</button></label><p class="dp-muted">Ce texte présente comment la gamme se décline et ce que change chaque option ; il s’imprime sous le titre « Gamme et configurations », juste avant le tableau des variantes. Les nombres (variantes, valeurs par attribut) sont comptés par l’outil. Vide : le tableau seul.</p><textarea class="form-control dp-gamme" rows="5">${dpEsc(c.gamme||'')}</textarea>`:''}
      <label class="dp-label">Légendes des photos</label>${c.legendes.map((s,i)=>`<input class="form-control dp-doc-caption" data-index="${i}" style="margin-bottom:6px" value="${dpEsc(s)}">`).join('') || '<div class="dp-muted">Aucune illustration sélectionnée.</div>'}
      ${this.diagnosticHtml()}
      <details class="dp-journal"><summary>Confirmations du dossier</summary><div></div></details>
      <label class="dp-label">Points à vérifier avant validation</label>
      <p class="dp-muted"><span class="dp-check-legende ouvert">Rouge</span> à traiter : donnez l’information à « ✦ Traiter avec l’IA », elle l’écrit au bon endroit du document — ou cliquez le point pour le marquer résolu à la main (barré). <span class="dp-check-legende traite">Vert</span> traité par l’IA : relisez ce qu’elle a écrit ; un clic sur ✔ le rouvre. × retire un point. Les points rouges bloquent la validation. Les contrôles de la version enregistrée sont distincts.</p>
      <ul class="dp-checks">${[...c.points_a_verifier.map(p=>[p,0,null]),...(c.points_traites||[]).map(t=>[t.texte,2,t]),...(c.points_resolus||[]).map(p=>[p,1,null])].map(([p,etat,t])=>`<li class="dp-check ${etat===1?'resolu':etat===2?'traite':''}" data-resolu="${etat}"${t?` data-action="${dpEsc(t.action||'')}" data-information="${dpEsc(t.information||'')}"`:''}><button type="button" class="dp-check-toggle" aria-pressed="${etat>0}" title="${etat?'Rouvrir ce point':'Marquer résolu'}">${etat?'✔':''}</button><span class="dp-check-corps"><span class="dp-check-text">${dpEsc(p)}</span>${t?`<span class="dp-check-action">✦ Traité par l’IA${t.action?' — '+dpEsc(t.action):''}</span>`:''}</span><button type="button" class="btn btn-xs btn-default dp-check-ia" ${doc.langue==='fr'?'':'disabled'} title="Donner l’information : l’IA l’écrit dans le document">✦ Traiter avec l’IA</button><button type="button" class="btn btn-xs btn-default dp-check-remove" title="Retirer ce point">×</button></li>`).join('')||'<li class="dp-muted dp-check-none">Aucun point saisi</li>'}</ul>
      <div class="dp-actions"><input class="form-control input-sm dp-check-new" placeholder="Ajouter un point à vérifier…" maxlength="1000"><button type="button" class="btn btn-default btn-xs dp-check-add">Ajouter</button>${c.points_a_verifier.length>1?'<button type="button" class="btn btn-default btn-xs dp-check-all">Tout marquer résolu</button>':''}</div>
      <details style="margin-top:14px"><summary>Variantes et sources de cette version</summary><div class="dp-table-wrap"><table class="dp-table">${c.variantes.map(v=>`<tr><td>${dpEsc(v.article)}</td><td>${dpEsc(v.marque)}</td><td>${v.attributs.map(a=>dpEsc(a.nom+' : '+a.valeur)).join('<br>')}</td></tr>`).join('')}</table></div>${(ctx.preuves||[]).map(p=>`<details><summary>${dpEsc(p.source+' · '+p.fichier)}</summary><div style="white-space:pre-wrap;padding:10px">${dpEsc(p.texte)}</div></details>`).join('')}</details></div>
      <div class="dp-review-pdf"><div class="dp-actions dp-preview-switch"><b>Pages PDF en direct</b><span class="dp-muted dp-review-live-status"></span>${doc.pdf?`<a class="btn btn-xs btn-default" href="${dpUrl(doc.pdf)}" target="_blank" rel="noopener">Ouvrir le PDF enregistré</a>`:''}</div>
      <div class="dp-review-live"></div></div></div>`);
    z.find('.dp-editor').on('input change',()=>{this.dirty=true;this.renderLayoutPreview();this.updateBar();this.planifierPages('review',1500);});
    z.find('.dp-journal').on('toggle',async e=>{
      const journal=e.currentTarget;
      if(!journal.open)return;
      const zone=$(journal).children('div').text('Chargement…');
      try{zone.html(this.confirmationsHtml(await dpCall('confirmations_dossier',{name:this.name})));}
      catch{zone.text('Journal indisponible. Vérifiez vos droits puis rouvrez la liste.');}
    });
    z.find('.dp-confirmer').on('click',e=>this.confirmerLigne(Number(e.currentTarget.dataset.index)));
    this.liveReview=true;
    if(this.activeStep==='relire')this.planifierPages('review',300);
    z.find('.dp-remove-carac').on('click',e=>{$(e.currentTarget).closest('tr').remove();this.dirty=true;this.updateBar();});
    const add=(key,row)=>{this.current.contenu=this.captureDocument();this.current.contenu[key].push(row);this.renderDocument();this.dirty=true;this.updateBar();};
    z.find('.dp-add-section').on('click',()=>add('sections',{titre:'Nouvelle rubrique',texte:'',article:'',source:'Saisie manuelle'}));
    this.bindSectionExtras(z);
    // Points à vérifier en liste (demande 07/11/2026) : un clic barre le point (résolu), un autre le rouvre ; × le retire.
    const pointsChanges=()=>{this.dirty=true;this.updateBar();this.renderLayoutPreview();this.planifierPages('review',1500);};
    z.find('.dp-check-toggle,.dp-check-text').on('click',e=>{const li=$(e.currentTarget).closest('.dp-check'),ok=li.attr('data-resolu')==='0';li.attr('data-resolu',ok?'1':'0').toggleClass('resolu',ok).removeClass('traite').removeAttr('data-action data-information');li.find('.dp-check-action').remove();li.find('.dp-check-toggle').text(ok?'✔':'').attr({'aria-pressed':String(ok),title:ok?'Rouvrir ce point':'Marquer résolu'});pointsChanges();});
    z.find('.dp-check-ia').on('click',e=>this.traiterPointAvecIA($(e.currentTarget).closest('.dp-check').find('.dp-check-text').text().trim()));
    z.find('.dp-check-remove').on('click',e=>{$(e.currentTarget).closest('.dp-check').remove();if(!z.find('.dp-check').length)z.find('.dp-checks').html('<li class="dp-muted dp-check-none">Aucun point saisi</li>');pointsChanges();});
    z.find('.dp-check-all').on('click',()=>{z.find('.dp-check[data-resolu="0"] .dp-check-toggle').trigger('click');});
    const ajouterPoint=()=>{const t=(z.find('.dp-check-new').val()||'').trim();if(!t)return;this.current.contenu=this.captureDocument();this.current.contenu.points_a_verifier.push(t);this.renderDocument();this.dirty=true;this.updateBar();};
    z.find('.dp-check-add').on('click',ajouterPoint);z.find('.dp-check-new').on('keydown',e=>{if(e.key==='Enter'){e.preventDefault();ajouterPoint();}});
    z.find('.dp-add-carac').on('click',()=>add('caracteristiques',{nom:'',valeur:'',unite:'',article:'',source:'Saisie manuelle'}));
    z.find('.dp-translate').on('click',()=>this.translation());
    z.find('.dp-pdf').on('click',()=>this.lancer('pdf'));
    z.find('.dp-apercu').on('click',()=>this.apercuDocument());
    z.find('.dp-ia-resume').on('click',()=>this.reecrireAvecIA({type:'resume'}));
    z.find('.dp-ia-gamme').on('click',()=>this.reecrireAvecIA({type:'gamme'}));
    z.find('.dp-ia-caracs').on('click',()=>this.completerCaracsAvecIA());
    z.find('.dp-ia-organiser').on('click',()=>this.organiserCaracsAvecIA());
    // Changer la catégorie d'une ligne la déplace dans son groupe ; la ligne garde le curseur.
    z.find('.dp-carac-categorie').on('change',e=>{
      const tr=$(e.currentTarget).closest('tr');
      if(!(tr.find('[data-key="nom"]').val()||'').trim()&&!(tr.find('[data-key="valeur"]').val()||'').trim())return;   // ligne encore vide : elle se rangera une fois remplie
      tr.attr('data-suivi','1');
      const contenu=this.captureDocument();
      contenu.caracteristiques=dpRangerCaracs(contenu.caracteristiques,this.current.doc.langue==='fr'?this.categoriesDossier():[]);
      const cible=contenu.caracteristiques.findIndex(r=>r._suivi);contenu.caracteristiques.forEach(r=>delete r._suivi);
      this.current.contenu=contenu;this.renderDocument();this.dirty=true;this.updateBar();this.planifierPages('review',1500);
      const ligne=this.root.find('.dp-editor .dp-caracs tbody tr').eq(cible);ligne.addClass('dp-modifie');ligne.find('[data-key="nom"]').trigger('focus');ligne[0]?.scrollIntoView({block:'nearest'});
    });
    // ↑ ↓ : l'ordre des lignes à l'intérieur d'une catégorie (l'ordre des catégories est celui de la liste du dossier).
    const memeCategorie=(a,b)=>a.length&&b.length&&(a.find('[data-key="categorie"]').val()||'').trim().toLowerCase()===(b.find('[data-key="categorie"]').val()||'').trim().toLowerCase();
    z.find('.dp-carac-monter,.dp-carac-descendre').on('click',e=>{
      const tr=$(e.currentTarget).closest('tr'),monter=$(e.currentTarget).hasClass('dp-carac-monter'),voisine=monter?tr.prev('tr'):tr.next('tr');
      if(!memeCategorie(tr,voisine))return;
      if(monter)voisine.before(tr);else voisine.after(tr);
      const lignes=z.find('.dp-caracs tbody tr');lignes.each((i,el)=>$(el).toggleClass('dp-carac-groupe',i>0&&!memeCategorie($(el),lignes.eq(i-1))));
      z.find('.dp-editor').trigger('change');
    });
    z.find('.dp-ia-rubrique').on('click',e=>this.reecrireAvecIA({type:'section',index:+$(e.currentTarget).closest('.dp-section').attr('data-index')}));
    z.find('.dp-validate').on('click',()=>this.lancer('valider'));
    z.find('.dp-source-fr').on('click',async e=>{e.preventDefault();if(this.dirty)await this.saveDocument();await this.loadDocument(doc.source_fr);});
    if(!this.data.peut_ecrire)z.find('button,input,textarea,select').prop('disabled',true);
    this.showState(this.data.dossier);
  }
  // ---- rubrique : en-tête (numéro, titre, ↑ ↓, ×), portée, texte, puis illustration (image ou graphe de données) et
  // tableau, chacun avec sa disposition (demandes 06–07/11/2026 : « déplacer les parties en haut et en bas », « image,
  // graphe ou tableau générés par IA ou depuis le PC, retravaillés par IA », « plusieurs dispositions »).
  sectionHtml(s,i,n,scope,doc) {
    const fr=doc.langue==='fr',ia=fr?'':'disabled title="Réécrivez la version française puis traduisez"';
    const illustration=!!(s.image||s.graphe),tableau=!!(s.tableau||[]).length;
    return `<div class="dp-section" data-index="${i}">
      <div class="dp-section-head"><span class="dp-section-num" title="Rubrique ${i+1} sur ${n}">${i+1}</span><input class="form-control dp-section-name" value="${dpEsc(s.titre)}" placeholder="Titre de la rubrique"><span class="dp-section-tools"><button type="button" class="btn btn-xs btn-default dp-section-break ${s.saut_page?'active':''}" aria-pressed="${!!s.saut_page}" title="Cette rubrique commence sur une nouvelle page">⤓ Nouvelle page</button><button type="button" class="btn btn-xs btn-default dp-move-up" title="Monter la rubrique" ${i?'':'disabled'}>↑</button><button type="button" class="btn btn-xs btn-default dp-move-down" title="Descendre la rubrique" ${i<n-1?'':'disabled'}>↓</button><button type="button" class="btn btn-xs btn-default dp-remove-section" title="Retirer la rubrique">×</button></span></div>
      <div class="dp-scope"><select class="form-control input-sm dp-section-scope">${scope(s.article)}</select><input class="form-control input-sm dp-section-source" value="${dpEsc(s.source)}" placeholder="Source : S1 p.3, Article…"></div>
      <textarea class="form-control dp-section-text">${dpEsc(s.texte)}</textarea>
      <div class="dp-section-extras"><div class="dp-section-toolbar"><button type="button" class="btn btn-default btn-xs dp-ia-rubrique" ${ia}>✦ Réécrire avec l’IA…</button>
        ${illustration?'':dpMenu('Ajouter une image ou un graphe',[['dp-si-add','Depuis le dossier ou mon PC (PNG, JPG, SVG)…'],['dp-si-ia','✦ Illustration générée par l’IA…',!fr],['dp-sg-ia','✦ Graphe depuis les données (IA)…',!fr]])}
        ${tableau?'':dpMenu('Ajouter un tableau',[['dp-st-add','Tableau vide à remplir'],['dp-st-ia','✦ Tableau rédigé par l’IA…',!fr]])}</div>
        ${this.sectionIllustrationHtml(s,fr)}${this.sectionTableHtml(s,fr)}</div></div>`;
  }
  sectionIllustrationHtml(s,fr) {
    if(!s.image&&!s.graphe)return '';
    const pos=s.image_position||'droite',cote=['droite','gauche'].includes(pos),tableauCote=!!(s.tableau||[]).length&&['droite','gauche'].includes(s.tableau_position||'dessous');
    const apercu=s.graphe?`<div class="dp-graph-thumb" title="Aperçu simplifié : le PDF compose le graphe en vectoriel">${dpGraphSvg(s.graphe)}</div>`:`<a href="${dpUrl(s.image)}" target="_blank" rel="noopener"><img src="${dpUrl(s.image)}" alt="Image de la rubrique"></a>`;
    const outils=s.graphe?`<button type="button" class="btn btn-default btn-xs dp-sg-ia" ${fr?'':'disabled'}>✦ Modifier le graphe par l’IA…</button>`:`<button type="button" class="btn btn-default btn-xs dp-si-retouche" ${fr?'':'disabled'}>✦ Retoucher par l’IA…</button><button type="button" class="btn btn-default btn-xs dp-si-add">Remplacer…</button>`;
    return `<div class="dp-section-image" data-image="${dpEsc(s.image||'')}" data-graphe="${dpEsc(s.graphe?JSON.stringify(s.graphe):'')}">${apercu}<div class="dp-illu-settings">
      <div class="dp-label">${s.graphe?'Graphe · '+dpEsc(dpGrapheLibelle(s.graphe)):'Image'} · disposition</div>${dpLayoutPicker('dp-si-position',pos,'image',tableauCote)}
      <div class="dp-grid"><label class="dp-label">Largeur (%)<input class="form-control input-sm dp-si-largeur" type="number" min="20" max="${cote?60:100}" step="1" value="${s.image_largeur||40}"></label><label class="dp-label">Légende<input class="form-control input-sm dp-si-legende" maxlength="300" value="${dpEsc(s.image_legende||'')}"></label></div>
      <div class="dp-actions">${outils}<button type="button" class="btn btn-default btn-xs dp-si-remove">Retirer</button></div></div></div>`;
  }
  sectionTableHtml(s,fr) {
    const rows=s.tableau||[];if(!rows.length)return '';
    const pos=s.tableau_position||'dessous',cote=['droite','gauche'].includes(pos),illuCote=!!(s.image||s.graphe)&&['droite','gauche'].includes(s.image_position||'droite');
    return `<div class="dp-section-table"><div class="dp-table-wrap"><table class="dp-table dp-st"><tbody>${rows.map((row,r)=>`<tr>${row.map(cell=>`<td><input class="form-control input-sm" value="${dpEsc(cell)}" placeholder="${r?'':'En-tête'}" ${r?'':'style="font-weight:600"'}></td>`).join('')}</tr>`).join('')}</tbody></table></div>
      <div class="dp-actions"><button type="button" class="btn btn-default btn-xs dp-st-row">+ Ligne</button><button type="button" class="btn btn-default btn-xs dp-st-row-del" ${rows.length>1?'':'disabled'}>− Ligne</button><button type="button" class="btn btn-default btn-xs dp-st-col" ${rows[0].length<8?'':'disabled'}>+ Colonne</button><button type="button" class="btn btn-default btn-xs dp-st-col-del" ${rows[0].length>1?'':'disabled'}>− Colonne</button><button type="button" class="btn btn-default btn-xs dp-st-ia" ${fr?'':'disabled'}>✦ Modifier par l’IA…</button><button type="button" class="btn btn-default btn-xs dp-st-remove">Retirer le tableau</button></div>
      <div class="dp-label">Tableau · disposition</div>${dpLayoutPicker('dp-st-position',pos,'tableau',illuCote)}${cote?`<label class="dp-label">Largeur du tableau (%)<input class="form-control input-sm dp-st-largeur" type="number" min="30" max="70" step="1" value="${s.tableau_largeur||50}"></label>`:''}</div>`;
  }
  bindSectionExtras(z) {
    const index=el=>+$(el).closest('.dp-section').attr('data-index');
    const modifier=(el,fn)=>{this.current.contenu=this.captureDocument();fn(this.current.contenu.sections[index(el)]);this.renderDocument();this.dirty=true;this.updateBar();};
    const retirerIllustration=s=>{delete s.image;delete s.graphe;delete s.image_position;delete s.image_largeur;delete s.image_legende;};
    // Une illustration ajoutée se place à côté du texte, sauf si le tableau y est déjà : dessous alors.
    const positionLibre=s=>(s.tableau||[]).length&&['droite','gauche'].includes(s.tableau_position||'dessous')?'dessous':'droite';
    z.find('.dp-section-break').on('click',e=>{const b=$(e.currentTarget),on=!b.hasClass('active');b.toggleClass('active',on).attr('aria-pressed',String(on));this.dirty=true;this.updateBar();this.renderLayoutPreview();this.planifierPages('review',1200);});
    z.find('.dp-move-up,.dp-move-down').on('click',e=>{const i=index(e.currentTarget),j=$(e.currentTarget).hasClass('dp-move-up')?i-1:i+1;this.current.contenu=this.captureDocument();const sec=this.current.contenu.sections;if(j<0||j>=sec.length)return;[sec[i],sec[j]]=[sec[j],sec[i]];this.renderDocument();this.dirty=true;this.updateBar();const cible=this.root.find('.dp-editor .dp-section').eq(j);cible[0]?.scrollIntoView({block:'nearest',behavior:'smooth'});cible.find('.dp-section-name').trigger('focus');});
    z.find('.dp-remove-section').on('click',e=>{const i=index(e.currentTarget),s=this.captureDocument().sections[i],plein=(s.texte||'').trim()||s.image||s.graphe||(s.tableau||[]).length;const retirer=()=>{this.current.contenu=this.captureDocument();this.current.contenu.sections.splice(i,1);this.renderDocument();this.dirty=true;this.updateBar();};plein?frappe.confirm(`Retirer la rubrique « ${dpEsc(s.titre||'sans titre')} » et son contenu ?`,retirer):retirer();});
    z.find('.dp-layout-opt').on('click',e=>{const b=$(e.currentTarget),v=b.attr('data-value'),cote=['droite','gauche'].includes(v);
      modifier(b,b.closest('.dp-layout-pick').find('input').hasClass('dp-st-position')
        ?s=>{s.tableau_position=v;if(cote)s.tableau_largeur=Math.max(30,Math.min(70,s.tableau_largeur||50));else delete s.tableau_largeur;}
        :s=>{s.image_position=v;s.image_largeur=Math.max(20,Math.min(cote?60:100,s.image_largeur||40));});});
    z.find('.dp-si-add').on('click',e=>this.choisirImageRubrique(url=>modifier(e.currentTarget,s=>{const legende=s.image_legende||'';retirerIllustration(s);s.image=url;s.image_position=positionLibre(s);s.image_largeur=40;s.image_legende=legende;})));
    z.find('.dp-si-remove').on('click',e=>modifier(e.currentTarget,retirerIllustration));
    z.find('.dp-si-ia').on('click',e=>this.illustrerAvecIA(index(e.currentTarget),'image'));
    z.find('.dp-si-retouche').on('click',e=>this.illustrerAvecIA(index(e.currentTarget),'retouche'));
    z.find('.dp-sg-ia').on('click',e=>this.illustrerAvecIA(index(e.currentTarget),'graphe'));
    z.find('.dp-st-ia').on('click',e=>this.illustrerAvecIA(index(e.currentTarget),'tableau'));
    z.find('.dp-st-add').on('click',e=>modifier(e.currentTarget,s=>{s.tableau=[['Colonne 1','Colonne 2'],['','']];}));
    z.find('.dp-st-remove').on('click',e=>modifier(e.currentTarget,s=>{delete s.tableau;delete s.tableau_position;delete s.tableau_largeur;}));
    z.find('.dp-st-row').on('click',e=>modifier(e.currentTarget,s=>{s.tableau.push(s.tableau[0].map(()=>''));}));
    z.find('.dp-st-row-del').on('click',e=>modifier(e.currentTarget,s=>{if(s.tableau.length>1)s.tableau.pop();}));
    z.find('.dp-st-col').on('click',e=>modifier(e.currentTarget,s=>{if(s.tableau[0].length<8)s.tableau.forEach(r=>r.push(''));}));
    z.find('.dp-st-col-del').on('click',e=>modifier(e.currentTarget,s=>{if(s.tableau[0].length>1)s.tableau.forEach(r=>r.pop());}));
  }
  choisirImageRubrique(appliquer) {
    const images=this.data.dossier.images||[];
    const options=images.map(im=>({label:(im.legende||im.image.split('/').pop())+(im.article?' · '+im.article:''),value:im.image}));
    options.push({label:'Importer un nouveau fichier (PNG, JPG, SVG)…',value:'__import'});
    const d=new frappe.ui.Dialog({title:'Image de la rubrique',fields:[{fieldtype:'Select',fieldname:'choix',label:'Image',options,default:options[0].value,reqd:1},{fieldtype:'HTML',fieldname:'info',options:'<p class="text-muted small">Un graphe exporté (Excel, etc.), un schéma ou une photo, depuis le dossier ou votre PC. L’image est posée à côté du texte de la rubrique ; vous réglez ensuite sa disposition, sa largeur et sa légende, et pouvez la retoucher par l’IA.</p>'}],
      primary_action_label:'Utiliser cette image',primary_action:v=>{d.hide();
        if(v.choix!=='__import')return appliquer(v.choix);
        new frappe.ui.FileUploader({doctype:'Dossier Produit',docname:this.name,is_private:1,allow_multiple:false,restrictions:{allowed_file_types:['.png','.jpg','.jpeg','.webp','.svg']},on_success:f=>appliquer(f.file_url)});
      }});
    d.show();
  }
  illustrerAvecIA(index,mode) {
    // Graphe depuis les données, tableau rédigé, image générée ou retouchée pour UNE rubrique, selon une instruction ;
    // l'écran reprend le résultat, rien n'est enregistré avant « Enregistrer » (demande 07/11/2026). Les nombres d'un
    // graphe ou d'un tableau sont vérifiés côté serveur contre les données : une valeur inconnue fait refuser l'appel.
    if(!this.current)return;
    const s0=this.captureDocument().sections[index];if(!s0)return;
    const cote=['droite','gauche'].includes(s0.image_position||'droite'),aTableau=!!(s0.tableau||[]).length;
    const M={graphe:{titre:'Graphe depuis les données',label:s0.graphe?'Que doit changer dans le graphe ?':'Que doit montrer le graphe ?',desc:'Ex. « Débit par variante, en barres » · « Pression et débit des trois modèles, en courbe » · « Secteurs : répartition des étages ». L’IA choisit les catégories et les séries dans l’article, les caractéristiques et les sources ; chaque valeur doit déjà y figurer (ou dans cette instruction), sinon le graphe est refusé. Le PDF le compose en vectoriel ; ses libellés sont traduits avec la version.',bouton:s0.graphe?'Modifier le graphe':'Préparer le graphe'},
      tableau:{titre:'Tableau rédigé par l’IA',label:aTableau?'Que doit changer dans le tableau ?':'Que doit présenter le tableau ?',desc:'Ex. « Une ligne par variante : membrane, débit, pression » · « Les étapes d’entretien avec leur fréquence » · « Ajoute une colonne Observations ». Première ligne = en-têtes. Aucun nombre inventé : une valeur absente des données fait refuser le tableau.',bouton:aTableau?'Modifier le tableau':'Rédiger le tableau'},
      image:{titre:'Illustration générée par l’IA',label:'Décrivez l’illustration',desc:'Ex. « Schéma d’un osmoseur 5 étages en vue éclatée » · « Pictogramme d’un robinet avec filtre, trait fin ». Fond blanc, sans texte ni chiffre : les libellés vont dans la légende. L’image est enregistrée dans le dossier ; coût d’une image, visible dans l’historique.',format:1,bouton:'Générer l’image'},
      retouche:{titre:'Retoucher l’image par l’IA',label:'Que doit changer ?',desc:'Ex. « Retirer le fond » · « Mettre les tuyaux en bleu » · « Vue de face plutôt que de côté ». L’image actuelle sert de référence ; la nouvelle la remplace à l’écran, l’ancienne reste dans le dossier.',format:1,bouton:'Retoucher'}}[mode];
    if(!M)return;
    const fields=[{fieldtype:'Small Text',fieldname:'instruction',label:M.label,reqd:1,description:M.desc}];
    if(M.format)fields.push({fieldtype:'Select',fieldname:'format',label:'Format',options:[{label:'Carré',value:'carre'},{label:'Paysage',value:'paysage'},{label:'Portrait',value:'portrait'}],default:cote?'carre':'paysage'});
    fields.push({fieldtype:'HTML',fieldname:'etat',options:'<p class="dp-muted">Un appel IA (coût visible dans l’historique du dossier). Le résultat est posé à l’écran ; relisez, puis Enregistrer.</p>'});
    const d=new frappe.ui.Dialog({title:M.titre+' · '+dpEsc(s0.titre||'Rubrique'),fields,primary_action_label:M.bouton,primary_action:async v=>{
      d.get_primary_btn().prop('disabled',true);d.fields_dict.etat.$wrapper.html(`<p class="dp-muted">${M.format?'Génération de l’image… (20 à 90 s)':'Préparation… (10 à 40 s)'}</p>`);
      try{
        const r=await dpCall('illustrer_rubrique',{name:this.name,document_name:this.current.doc.name,index,mode,instruction:v.instruction,format:v.format,contenu:this.captureDocument()});
        this.current.contenu=this.captureDocument();const c=this.current.contenu,s=c.sections[index];
        const libre=()=>(s.tableau||[]).length&&['droite','gauche'].includes(s.tableau_position||'dessous')?'dessous':'droite';
        if(mode==='graphe'){delete s.image;s.graphe=r.graphe;if(!s.image_position)s.image_position=libre();s.image_largeur=Math.min(s.image_largeur||(['droite','gauche'].includes(s.image_position)?50:70),['droite','gauche'].includes(s.image_position)?60:100);if(!s.image_legende&&r.legende)s.image_legende=r.legende;}
        else if(mode==='tableau'){s.tableau=r.tableau;}
        else{delete s.graphe;s.image=r.image;if(!s.image_position)s.image_position=libre();s.image_largeur=s.image_largeur||40;if(!s.image_legende&&mode==='image')s.image_legende=r.legende||'';}
        if(r.points_a_verifier?.length)c.points_a_verifier=[...(c.points_a_verifier||[]),...r.points_a_verifier];
        this.renderDocument();this.dirty=true;this.updateBar();d.hide();
        frappe.show_alert({message:'Rubrique illustrée : relisez, puis Enregistrer.',indicator:'green'});
      }catch(e){d.get_primary_btn().prop('disabled',false);d.fields_dict.etat.$wrapper.html(`<div class="dp-warning">${dpEsc(e?.message||'L’opération a échoué. Reformulez l’instruction et réessayez.')}</div>`);}
    }});
    d.show();
  }
  traiterPointAvecIA(point) {
    // Un point à vérifier levé avec l'IA (demande 12/11/2026) : l'utilisateur donne l'information, l'IA l'écrit au bon
    // endroit du document ; le point passe du rouge au vert. Rien n'est enregistré avant « Enregistrer ».
    if(!this.current||!point)return;
    const c=this.captureDocument();
    const endroits=[{label:'Laisser l’IA choisir l’endroit',value:'auto'},{label:'Caractéristiques techniques (une valeur)',value:'caracteristique'},
      ...c.sections.map((s,i)=>({label:'Rubrique : '+(s.titre||'sans titre'),value:'section:'+i})),{label:'Nouvelle rubrique',value:'nouvelle_section'},{label:'Présentation',value:'resume'},
      ...(!this.current.doc.variante&&(c.variantes||[]).length>1?[{label:'Gamme et configurations',value:'gamme'}]:[])];
    const d=new frappe.ui.Dialog({title:'Traiter ce point avec l’IA',fields:[
      {fieldtype:'HTML',fieldname:'point',options:`<div class="dp-check" data-resolu="0" style="margin-bottom:12px"><span class="dp-check-text" style="cursor:default">${dpEsc(point)}</span></div>`},
      {fieldtype:'Small Text',fieldname:'information',label:'Votre information',reqd:1,description:'Écrivez ce que vous savez, comme vous le diriez : « Le réservoir fait 3,2 gallons US. Pression d’entrée de 1 à 4 bar. Raccords 1/4". » L’IA met en forme et place l’information ; elle n’ajoute rien que vous n’ayez écrit.'},
      {fieldtype:'Select',fieldname:'destination',label:'Où l’écrire',options:endroits,default:'auto'},
      {fieldtype:'HTML',fieldname:'etat',options:'<p class="dp-muted">Un appel IA (coût visible dans l’historique du dossier). Le document est modifié à l’écran ; relisez les parties surlignées en vert, puis Enregistrer.</p>'}],
      primary_action_label:'Traiter',primary_action:async v=>{
        d.get_primary_btn().prop('disabled',true);d.fields_dict.etat.$wrapper.html('<p class="dp-muted">L’IA intègre votre information… (10 à 40 s)</p>');
        try{
          const [type,index]=String(v.destination||'auto').split(':'),destination=type==='auto'?null:{type,...(index!==undefined?{index:+index}:{})};
          await this.saveConfig();   // consignes et « connaissances générales » à l'écran : celles que l'IA reçoit
          const r=await dpCall('traiter_point',{name:this.name,document_name:this.current.doc.name,point,information:v.information,destination,contenu:this.captureDocument()});
          this.current.contenu=r.contenu;this.renderDocument();this.dirty=true;this.updateBar();d.hide();
          const z=this.root.find('.dp-editor'),cibles=r.changements.map(m=>m.type==='resume'?z.find('.dp-summary'):m.type==='gamme'?z.find('.dp-gamme'):m.type==='section'?z.find('.dp-section').eq(m.index):z.find('.dp-caracs tbody tr').eq(m.index));
          cibles.forEach(q=>q.addClass('dp-modifie'));cibles[0]?.[0]?.scrollIntoView({behavior:'smooth',block:'center'});
          frappe.msgprint({title:'Point traité par l’IA',indicator:'green',message:`<p>${dpEsc(r.action||'')}</p><ul>${r.changements.map(m=>`<li>${dpEsc(m.libelle)}</li>`).join('')}</ul><p class="dp-muted">Les parties modifiées sont surlignées en vert dans le document. Relisez, puis Enregistrer.</p>`});
        }catch(e){d.get_primary_btn().prop('disabled',false);d.fields_dict.etat.$wrapper.html(`<div class="dp-warning">${dpEsc(e?.message||'Le traitement a échoué. Précisez l’information et réessayez.')}</div>`);}
      }});
    d.show();
  }
  organiserCaracsAvecIA() {
    // Ranger le tableau par catégories avec l'IA (demande 13/11/2026). Deux temps : l'IA propose, l'utilisateur
    // applique. Seule la catégorie des lignes change ; rien n'est enregistré avant « Enregistrer ».
    if(!this.current)return;
    const categories=this.categoriesDossier();let proposition=null;
    const d=new frappe.ui.Dialog({title:'Organiser les caractéristiques par catégories',fields:[
      {fieldtype:'HTML',fieldname:'etat',options:`<p>L’IA range chaque ligne du tableau dans l’une des catégories du dossier :</p><p><b>${categories.map(dpEsc).join(' · ')}</b></p><p class="dp-muted">Elle ne change ni les noms, ni les valeurs, ni les unités. Vous voyez son classement avant de l’appliquer, et vous pourrez corriger chaque ligne à la main. La liste se règle à l’étape Rédiger. Un appel IA (coût visible dans l’historique du dossier).</p>`}],
      primary_action_label:'Proposer un classement',primary_action:async()=>{
        if(proposition){
          this.current.contenu=proposition.contenu;this.renderDocument();this.dirty=true;this.updateBar();this.planifierPages('review',300);d.hide();
          const lignes=this.root.find('.dp-editor .dp-caracs tbody tr'),cibles=proposition.changements.map(m=>lignes.eq(m.index));
          cibles.forEach(q=>q.addClass('dp-modifie'));cibles[0]?.[0]?.scrollIntoView({behavior:'smooth',block:'center'});
          frappe.show_alert({message:'Tableau organisé : relisez les lignes surlignées en vert, puis Enregistrer.',indicator:'green'});
          return;
        }
        d.get_primary_btn().prop('disabled',true);d.fields_dict.etat.$wrapper.html('<p class="dp-muted">L’IA range le tableau… (10 à 30 s)</p>');
        try{
          await this.saveConfig();   // la liste de catégories à l'écran est celle que l'IA reçoit
          const r=await dpCall('organiser_caracteristiques',{name:this.name,document_name:this.current.doc.name,contenu:this.captureDocument()});
          proposition=r;
          const groupes=new Map();r.contenu.caracteristiques.forEach(l=>{const k=l.categorie||'Sans catégorie (fin de tableau)';groupes.set(k,[...(groupes.get(k)||[]),l.nom]);});
          const changees=new Set(r.changements.map(m=>m.index));let rang=0;
          d.fields_dict.etat.$wrapper.html(`<p><b>${r.changements.length?r.changements.length+' ligne(s) changent de catégorie':'Aucune ligne ne change de catégorie'}</b>${r.changements.length?' — en vert ci-dessous.':'.'}</p>
            ${[...groupes].map(([nom,lignes])=>`<p style="margin:8px 0 2px"><b>${dpEsc(nom)}</b></p><ul style="margin:0;padding-left:18px">${lignes.map(l=>`<li${changees.has(rang++)?' style="color:#15803d"':''}>${dpEsc(l)}</li>`).join('')}</ul>`).join('')}
            ${r.suggestions.length?`<p style="margin:12px 0 2px"><b>Remarques de l’IA</b> <span class="dp-muted">(rien n’est modifié : à corriger vous-même si vous êtes d’accord)</span></p><ul style="margin:0;padding-left:18px">${r.suggestions.map(x=>`<li>${dpEsc(x)}</li>`).join('')}</ul>`:''}`);
          if(r.changements.length)d.get_primary_btn().html('Appliquer ce classement');else d.get_primary_btn().hide();
          d.get_primary_btn().prop('disabled',false);
        }catch(e){d.get_primary_btn().prop('disabled',false);d.fields_dict.etat.$wrapper.html(`<div class="dp-warning">${dpEsc(e?.message||'Le tableau n’a pas pu être organisé. Réessayez.')}</div>`);}
      }});
    d.show();
  }
  completerCaracsAvecIA() {
    // Compléter le tableau des caractéristiques avec l'IA (demande 12/11/2026) : depuis un texte collé (fiche
    // fournisseur, notes) ou, sans texte, depuis l'article et les sources de la version. Rien n'est enregistré.
    if(!this.current)return;
    const d=new frappe.ui.Dialog({title:'Compléter les caractéristiques avec l’IA',fields:[
      {fieldtype:'Text',fieldname:'information',label:'Texte à exploiter (facultatif)',description:'Collez un extrait de fiche fournisseur ou vos notes : « Pression de service 1 à 4 bar. Débit 75 GPD. Raccords 1/4". Dimensions 38 × 14 × 42 cm. » L’IA en fait des lignes du tableau (nom, valeur, unité, modèle concerné) et n’ajoute rien que le texte ne dise pas. Laissez vide pour qu’elle relise l’article et les sources du dossier, et ajoute les valeurs qui manquent au tableau.'},
      {fieldtype:'HTML',fieldname:'etat',options:'<p class="dp-muted">Un appel IA (coût visible dans l’historique du dossier). Le tableau est complété à l’écran ; relisez les lignes surlignées en vert, puis Enregistrer.</p>'}],
      primary_action_label:'Compléter',primary_action:async v=>{
        d.get_primary_btn().prop('disabled',true);d.fields_dict.etat.$wrapper.html('<p class="dp-muted">L’IA complète le tableau… (10 à 40 s)</p>');
        try{
          await this.saveConfig();   // consignes et « connaissances générales » à l'écran : celles que l'IA reçoit
          const r=await dpCall('completer_caracteristiques',{name:this.name,document_name:this.current.doc.name,information:v.information||'',contenu:this.captureDocument()});
          this.current.contenu=r.contenu;this.renderDocument();this.dirty=true;this.updateBar();d.hide();
          const lignes=this.root.find('.dp-editor .dp-caracs tbody tr'),cibles=r.changements.map(m=>lignes.eq(m.index));
          cibles.forEach(q=>q.addClass('dp-modifie'));cibles[0]?.[0]?.scrollIntoView({behavior:'smooth',block:'center'});
          frappe.msgprint({title:'Caractéristiques complétées par l’IA',indicator:'green',message:`<p>${dpEsc(r.action||'')}</p><ul>${r.changements.map(m=>`<li>${dpEsc(m.libelle)}</li>`).join('')}</ul><p class="dp-muted">Les lignes ajoutées ou corrigées sont surlignées en vert. Relisez, puis Enregistrer.</p>`});
        }catch(e){d.get_primary_btn().prop('disabled',false);d.fields_dict.etat.$wrapper.html(`<div class="dp-warning">${dpEsc(e?.message||'Le tableau n’a pas pu être complété. Réessayez.')}</div>`);}
      }});
    d.show();
  }
  async appliquerAssistant(a) {
    // Le résultat d'une action de l'assistant « sur la fiche » : même geste que les boutons de l'écran, le contenu
    // est repris dans l'éditeur, les parties modifiées surlignées, « Modifications non enregistrées » s'affiche.
    const z=()=>this.root.find('.dp-editor');
    try{
      // Rien n'est à perdre ici : la page a tout enregistré avant le clic sur Confirmer.
      if(!z().length){try{sessionStorage.setItem('dp-step:'+this.name,'relire');}catch{/* étape par défaut */}await this.ouvrir();}
      if(this.current?.doc?.name!==a.document)await this.loadDocument(a.document);
    }catch{/* le message ci-dessous dira quoi faire */}
    if(this.current?.doc?.name!==a.document||!z().length){
      // La fiche n'est plus à l'écran (autre onglet, autre étape) : le texte payé n'est pas perdu, il est montré.
      frappe.msgprint({title:'Résultat de l’assistant',indicator:'orange',message:`<p>La version ${dpEsc(a.document)} n’est plus affichée : le résultat n’a pas pu y être posé.</p>${a.genre==='reecrire'?`<p class="dp-muted">Texte proposé pour « ${dpEsc(a.titre||'')} » — à copier dans la rubrique :</p><pre style="white-space:pre-wrap">${dpEsc(a.resultat?.texte||'')}</pre>`:'<p class="dp-muted">Rouvrez cette version à l’étape Relire et produire, puis redemandez à l’assistant.</p>'}`});
      return true;
    }
    let cibles=[];
    if(a.genre==='reecrire'){
      const c=this.captureDocument(),r=a.resultat||{},cible=a.cible||{};
      if(cible.type==='gamme')c.gamme=r.texte;
      else if(cible.type==='resume')c.resume=r.texte;
      else{const s=c.sections[cible.index];if(!s)return true;s.texte=r.texte;if(r.titre)s.titre=r.titre;if(r.source)s.source=r.source;}
      if(r.points_a_verifier?.length)c.points_a_verifier=[...c.points_a_verifier,...r.points_a_verifier];
      this.current.contenu=c;this.renderDocument();
      cibles=[cible.type==='gamme'?z().find('.dp-gamme'):cible.type==='resume'?z().find('.dp-summary'):z().find('.dp-section').eq(cible.index)];
    }else{
      this.current.contenu=a.contenu;this.renderDocument();
      cibles=(a.changements||[]).map(m=>m.type==='resume'?z().find('.dp-summary'):m.type==='gamme'?z().find('.dp-gamme'):m.type==='section'?z().find('.dp-section').eq(m.index):z().find('.dp-caracs tbody tr').eq(m.index));
    }
    this.dirty=true;this.updateBar();
    cibles.forEach(q=>q.addClass('dp-modifie'));cibles[0]?.[0]?.scrollIntoView({behavior:'smooth',block:'center'});
    frappe.show_alert({message:'L’assistant a modifié la fiche à l’écran : relisez les parties en vert, puis Enregistrer.',indicator:'green'},9);
    return true;
  }
  reecrireAvecIA(cible) {
    // Une partie (résumé ou rubrique) réécrite par l'IA selon une instruction ; l'écran reprend le texte, rien
    // n'est enregistré avant « Enregistrer » (demande 06/11/2026).
    if(!this.current)return;
    const z=this.root.find('.dp-editor'),rubrique=cible.type==='section'?z.find('.dp-section').eq(cible.index):null;
    const gamme=cible.type==='gamme',titre=gamme?'Gamme et configurations':rubrique?rubrique.find('.dp-section-name').val():'Présentation';
    const d=new frappe.ui.Dialog({title:'Réécrire avec l’IA · '+dpEsc(titre),fields:[
      {fieldtype:'Small Text',fieldname:'instruction',label:'Que doit changer l’IA ?',reqd:gamme?0:1,description:(gamme?'Facultatif pour cette partie : sans instruction, l’IA rédige (ou améliore) l’introduction de la gamme. ':'')+'Ex. « Plus détaillé, en trois paragraphes : prétraitement, membrane, post-traitement » · « Plus court, pour un particulier » · « Ajoute les précautions avant intervention » · « Ton plus commercial ». L’instruction change la forme ou l’angle ; elle ne crée pas de fait : ce qui manque reste à vérifier.'},
      {fieldtype:'HTML',fieldname:'etat',options:'<p class="dp-muted">Un appel IA (coût visible dans l’historique du dossier). Le texte actuel est remplacé à l’écran ; relisez, puis Enregistrer.</p>'}],
      primary_action_label:'Réécrire',primary_action:async v=>{
        d.get_primary_btn().prop('disabled',true);d.fields_dict.etat.$wrapper.html('<p class="dp-muted">Réécriture en cours… (10 à 40 s)</p>');
        try{
          await this.saveConfig();   // consignes et « connaissances générales » à l'écran : celles que l'IA reçoit
          const r=await dpCall('reecrire_partie',{name:this.name,document_name:this.current.doc.name,cible,instruction:v.instruction||'',contenu:this.captureDocument()});
          const c=this.captureDocument();
          if(gamme)c.gamme=r.texte;
          else if(cible.type==='resume')c.resume=r.texte;
          else{const s=c.sections[cible.index];s.texte=r.texte;if(r.titre)s.titre=r.titre;if(r.source)s.source=r.source;}
          if(r.points_a_verifier?.length)c.points_a_verifier=[...c.points_a_verifier,...r.points_a_verifier];
          this.current.contenu=c;this.renderDocument();this.dirty=true;this.updateBar();d.hide();
          frappe.show_alert({message:'Partie réécrite : relisez, puis Enregistrer.',indicator:'green'});
        }catch(e){d.get_primary_btn().prop('disabled',false);d.fields_dict.etat.$wrapper.html(`<div class="dp-warning">${dpEsc(e?.message||'La réécriture a échoué. Reformulez l’instruction et réessayez.')}</div>`);}
      }});
    d.show();
  }
  async apercuDocument() {
    // Le PDF tel qu'il sortirait maintenant : contenu de l'écran + réglages actuels du dossier, sans enregistrer.
    if(!this.current)return;
    const d=new frappe.ui.Dialog({title:'Aperçu du document · '+dpEsc(this.current.doc.libelle_langue)+' · version '+this.current.doc.numero,size:'extra-large',fields:[{fieldtype:'HTML',fieldname:'pages'}]});
    const zone=d.fields_dict.pages.$wrapper;zone.html('<p class="dp-muted">Composition du document…</p>');d.show();
    try{
      if(this.data.peut_ecrire)await this.saveConfig();
      const r=await dpCall('apercu_document',{name:this.name,document_name:this.current.doc.name,contenu:this.captureDocument(),mise_en_page:this.layoutValues(this.cleDisposition(this.current.doc.variante||false))});
      zone.html(`<p class="dp-muted">${r.total} page${r.total>1?'s':''}${r.total>r.pages.length?' (les '+r.pages.length+' premières affichées)':''} · aperçu non enregistré : utilisez « Enregistrer » puis « Générer le PDF » pour le conserver.</p>${r.alerte?`<div class="dp-warning">${dpEsc(r.alerte)}</div>`:''}<div class="dp-apercu-pages">${r.pages.map((p,i)=>`<figure><img src="${p}" alt="Page ${i+1}"><figcaption>Page ${i+1}</figcaption></figure>`).join('')}</div>`);
    }catch(e){zone.html(`<div class="dp-warning">${dpEsc(e?.message||'La composition a échoué. Vérifiez le message affiché et les images des rubriques.')}</div>`);}
  }
  captureDocument() {
    const c=JSON.parse(JSON.stringify(this.current.contenu)),z=this.root.find('.dp-editor');
    c.titre=z.find('.dp-title').val();c.resume=z.find('.dp-summary').val();
    const st=z.find('.dp-sous-titre');if(st.length){const v=st.val().trim();if(v)c.sous_titre=v;else delete c.sous_titre;}
    const pc=z.find('.dp-points-cles');if(pc.length){const l=pc.val().split('\n').map(x=>x.trim()).filter(Boolean);if(l.length)c.points_cles=l;else delete c.points_cles;}
    const g=z.find('.dp-gamme');if(g.length){const texteGamme=g.val().trim();if(texteGamme)c.gamme=texteGamme;else delete c.gamme;}
    c.sections=z.find('.dp-section').map((i,el)=>{const q=$(el),s={titre:q.find('.dp-section-name').val(),texte:q.find('.dp-section-text').val(),article:q.find('.dp-section-scope').val(),source:q.find('.dp-section-source').val()};if(q.find('.dp-section-break').hasClass('active'))s.saut_page=1;
      if(c.sections[i]?.origine)s.origine=c.sections[i].origine;
      const im=q.find('.dp-section-image');if(im.length){const g=im.attr('data-graphe');if(g)s.graphe=JSON.parse(g);else s.image=im.attr('data-image');const pos=im.find('.dp-si-position').val()||'droite';s.image_position=pos;s.image_largeur=Math.max(20,Math.min(['droite','gauche'].includes(pos)?60:100,Math.round(Number(im.find('.dp-si-largeur').val())||40)));s.image_legende=im.find('.dp-si-legende').val();}
      const rows=q.find('.dp-st tr');if(rows.length){s.tableau=rows.map((_,tr)=>[$(tr).find('input').map((_,inp)=>inp.value).get()]).get();const pos=q.find('.dp-st-position').val()||'dessous';if(pos!=='dessous')s.tableau_position=pos;const tl=q.find('.dp-st-largeur');if(tl.length&&['droite','gauche'].includes(pos))s.tableau_largeur=Math.max(30,Math.min(70,Math.round(Number(tl.val())||50)));}
      return s;}).get();
    // Seulement le tableau des caractéristiques (pas ceux des rubriques ni des variantes), sans les lignes vides :
    // elles étaient capturées comme caractéristiques et faisaient dépasser la limite (06/11/2026, AP-M).
    c.caracteristiques=z.find('.dp-caracs tbody tr').map((_,el)=>{const r={};$(el).find('[data-key]').each((_,f)=>r[$(f).attr('data-key')]=$(f).val());r.categorie=(r.categorie||'').trim().replace(/\s+/g,' ');if(!r.categorie)delete r.categorie;if(el.dataset.suivi)r._suivi=1;return r;}).get().filter(r=>(r.nom||'').trim()||(r.valeur||'').trim());
    const lirePoints=etat=>z.find('.dp-check').filter((_,el)=>el.dataset.resolu===etat).map((_,el)=>$(el).find('.dp-check-text').text().trim()).get().filter(Boolean);
    c.points_a_verifier=lirePoints('0');const resolus=lirePoints('1');if(resolus.length)c.points_resolus=resolus;else delete c.points_resolus;
    const traites=z.find('.dp-check[data-resolu="2"]').map((_,el)=>({texte:$(el).find('.dp-check-text').text().trim(),action:el.dataset.action||'',information:el.dataset.information||''})).get().filter(t=>t.texte);
    if(traites.length)c.points_traites=traites;else delete c.points_traites;
    c.legendes=z.find('.dp-doc-caption').map((_,el)=>el.value).get();return c;
  }
  async saveDocument() {
    if(!this.current||!this.dirty)return;
    if(this.savePromise)return this.savePromise;   // appels concurrents (clic, changement d'onglet, action) : une seule sauvegarde
    this.savePromise=(async()=>{
      await this.saveConfig();
      const r=await dpCall('corriger',{name:this.current.doc.name,contenu:this.captureDocument()});
      this.current=await dpCall('lire_document',{name:r.name,avec_controles:1});this.dirty=false;
      this.data=await dpCall('charger',{name:this.name});this.rendre();
      frappe.show_alert({message:'Version enregistrée',indicator:'green'});
    })().finally(()=>{this.savePromise=null;});
    return this.savePromise;
  }
  async translation() {
    if(this.dirty)await this.saveDocument();
    const opts=this.data.langues.filter(l=>l.code!=='fr').map(l=>({label:l.libelle,value:l.code}));opts.push({label:'Autre langue…',value:'autre'});
    const d=new frappe.ui.Dialog({title:'Traduire et enregistrer',fields:[{fieldtype:'Select',fieldname:'choix',label:'Langue',options:opts,default:opts.some(x=>x.value==='en')?'en':opts[0]?.value},
      {fieldtype:'Data',fieldname:'code',label:'Code de langue (ex. ja, zh, tr)',depends_on:"eval:doc.choix === 'autre'"},{fieldtype:'Data',fieldname:'libelle',label:'Nom de la langue',depends_on:"eval:doc.choix === 'autre'"},
      {fieldtype:'Check',fieldname:'rtl',label:'Écriture de droite à gauche',depends_on:"eval:doc.choix === 'autre'"},
      {fieldtype:'HTML',fieldname:'info',options:'<p class="text-muted small">La traduction sera enregistrée automatiquement comme nouvelle version. Vous pourrez ensuite la corriger et générer son PDF.</p>'}],
      primary_action_label:'Traduire et enregistrer',primary_action:async v=>{const langue=v.choix==='autre'?v.code:v.choix,libelle=v.choix==='autre'?v.libelle:this.data.langues.find(x=>x.code===v.choix)?.libelle;
        if(!langue||!libelle)return frappe.msgprint('Indiquez le code et le nom de la langue.');await this.lancer('traduire',{langue,libelle,rtl:v.rtl||0});d.hide();}});d.show();
  }
  async lancer(action,extra={}) {
    if(this.dirty)await this.saveDocument();await this.saveConfig();
    const doc=this.current?.doc;
    this.jobTarget=['photos','variantes','valider_variantes'].includes(action)?null:{type:DP_TYPES[action]||(action==='les_deux'?this.typeActif():doc?.type_document),langue:extra.langue||(action==='pdf'||action==='valider'?doc?.langue:'fr')};
    if(DP_TYPES[action]||action==='les_deux')this.varianteActive=null;   // une nouvelle rédaction du produit se relit dans la fiche du produit
    await dpCall('lancer',{name:this.name,action,document_name:doc?.name,...extra});
    this.data.dossier.etat_traitement='En attente';this.showState(this.data.dossier);
    if(['fiche','manuel','les_deux','traduire'].includes(action))this.showStep('relire');
    this.poll();
  }
  // ---------------------------------------------------------------- fiches par variante (12/11/2026)
  async ouvrirVariante(article) {
    // La fiche d'une variante s'ouvre dans l'éditeur de l'étape Relire, à la place de celle du produit (null : retour).
    if(this.dirty)await this.saveDocument();await this.saveConfig();
    this.varianteActive=article||null;this.current=null;this.fvOuvert=true;this.rendre();
    if(article)this.root.find('.dp-versions-card')[0]?.scrollIntoView({behavior:'smooth',block:'start'});
  }
  etatFiche(l) {
    if(l.protegee)return {cle:'validee',txt:'Variante modèle protégée'};
    if(!l.couverte)return {cle:'hors',txt:'Hors de la fiche du produit',aide:'Cette variante n’était pas cochée quand la fiche du produit a été rédigée : créez une nouvelle fiche du produit.'};
    if(!l.fiche)return {cle:'creer',txt:'À créer'};
    if(l.fiche.a_actualiser)return {cle:'actualiser',txt:'À actualiser'};
    if(l.fiche.statut==='Validé')return {cle:'validee',txt:'Validée'};
    if(l.fiche.points)return {cle:'points',txt:`${l.fiche.points} point${l.fiche.points>1?'s':''} à vérifier`};
    return {cle:'prete',txt:'Prête à valider'};
  }
  async renderFichesVariantes() {
    const z=this.root.find('.dp-fv-body');if(!z.length)return;
    const sequence=this.fvSequence=(this.fvSequence||0)+1,dossier=this.name;
    let r;
    try{r=await dpCall('fiches_variantes',{name:this.name});}
    catch(e){if(sequence===this.fvSequence)z.html('<div class="dp-warning">Le suivi des fiches par variante n’a pas pu être chargé.</div>');return;}
    if(sequence!==this.fvSequence||dossier!==this.name)return;
    this.fichesVariantes=r;
    const etats=r.lignes.map(l=>this.etatFiche(l)),compte=cle=>etats.filter(e=>e.cle===cle).length;
    const avecFiche=r.lignes.filter(l=>l.fiche).length,dues=compte('creer')+compte('actualiser'),nonLues=r.photos.total-r.photos.lues;
    this.root.find('.dp-fv-resume').text(`· ${avecFiche} / ${r.lignes.length} fiche${r.lignes.length>1?'s':''}${dues?` · ${dues} à créer ou actualiser`:''}${compte('prete')?` · ${compte('prete')} prête${compte('prete')>1?'s':''} à valider`:''}${compte('validee')?` · ${compte('validee')} validée${compte('validee')>1?'s':''}`:''}`);
    const ouverte=this.varianteOuverte();
    z.html(`<p class="dp-muted" style="margin:10px 0">Chaque fiche reprend la fiche du produit, adaptée à la configuration de la variante — étapes, usages, entretien et tableau technique — et y ajoute ce qu’elle a de propre, d’après ses attributs, sa description et ses photos. Une option que la fiche du produit ne décrit pas est décrite d’après les connaissances générales sur ce type de composant, sans aucun chiffre ; la fiche le signale par une note déjà levée, que vous pouvez rouvrir. ${r.mere?`Fiche du produit reprise : version ${r.mere.numero} · ${dpEsc(r.mere.statut)}${r.mere.statut==='Validé'?'':' — validez-la pour pouvoir valider les fiches des variantes'}.`:''}</p>
      ${r.mere?'':'<div class="dp-warning">Créez d’abord la fiche technique du produit (étape Rédiger) : les fiches par variante la reprennent.</div>'}
      <div class="dp-actions" style="margin:10px 0"><button type="button" class="btn btn-primary btn-sm dp-fv-creer">Créer / actualiser les fiches</button><button type="button" class="btn btn-default btn-sm dp-fv-valider">Valider les fiches prêtes</button><button type="button" class="btn btn-default btn-sm dp-fv-zip">Télécharger les PDF (ZIP)</button><button type="button" class="btn btn-default btn-sm dp-fv-photos">Photos lues : ${r.photos.lues} / ${r.photos.total} — observations…</button><input type="search" class="form-control input-sm dp-fv-filtre" placeholder="Filtrer les variantes" aria-label="Filtrer les variantes" style="max-width:220px"></div>
      <div class="dp-variants"><table class="dp-vtable dp-fv-table"><thead><tr><th><input type="checkbox" class="dp-fv-tout" aria-label="Tout cocher"></th><th></th><th>Variante</th><th>Photos lues</th><th>Fiche</th><th>État</th><th></th></tr></thead><tbody>${r.lignes.map((l,i)=>{const e=etats[i];return `<tr data-article="${dpEsc(l.article)}" class="${l.article===ouverte?'dp-fv-ouverte':''}"><td><input type="checkbox" class="dp-fv-case" aria-label="${dpEsc(l.article)}"></td><td>${dpUrl(l.vignette)?`<img class="dp-fv-vignette" src="${dpUrl(l.vignette)}" alt="" loading="lazy">`:''}</td><td><b>${dpEsc(l.article)}</b><div class="dp-muted">${dpEsc(l.attributs.map(a=>a.valeur).filter(Boolean).join(' · ')||l.nom)}</div></td><td>${l.photos?`${l.photos_lues} / ${l.photos}`:'<span class="dp-muted">aucune photo</span>'}</td><td>${l.fiche?`v${l.fiche.numero} · ${dpEsc(l.fiche.statut)}`:'—'}</td><td><span class="dp-badge dp-fv-etat dp-fv-${e.cle}" ${e.aide?`title="${dpEsc(e.aide)}"`:''}>${dpEsc(e.txt)}</span></td><td class="dp-fv-actions">${l.fiche?`<button type="button" class="btn btn-default btn-xs dp-fv-ouvrir">${l.article===ouverte?'Ouverte':'Ouvrir'}</button>`:''}${l.fiche&&dpUrl(l.fiche.pdf)?` <a class="btn btn-default btn-xs" href="${dpUrl(l.fiche.pdf)}" target="_blank" rel="noopener">PDF</a>`:''}</td></tr>`;}).join('')}</tbody></table></div>`);
    const cochees=()=>z.find('.dp-fv-case:checked').map((_,el)=>$(el).closest('tr').attr('data-article')).get();
    z.find('.dp-fv-tout').on('change',e=>z.find('tbody tr:visible .dp-fv-case').prop('checked',e.target.checked));
    z.find('.dp-fv-filtre').on('input',e=>{const q=e.target.value.trim().toLowerCase();z.find('tbody tr').each((_,tr)=>{tr.hidden=!!q&&!tr.textContent.toLowerCase().includes(q);});});
    z.find('.dp-fv-ouvrir').on('click',e=>this.ouvrirVariante($(e.currentTarget).closest('tr').attr('data-article')));
    z.find('.dp-fv-zip').on('click',()=>{
      if(!r.lignes.some(l=>l.fiche&&l.fiche.pdf))return frappe.msgprint('Aucune fiche de variante n’a encore de PDF.');
      window.open('/api/method/'+DP_API+'telecharger_fiches_variantes?name='+encodeURIComponent(this.name));
    });
    z.find('.dp-fv-photos').on('click',()=>this.ouvrirObservations());
    z.find('.dp-fv-creer').on('click',async()=>{
      if(JSON.stringify(this.configValues())!==this.lastConfig){
        if(this.dirty)await this.saveDocument();
        await this.saveConfig(true);
        return frappe.msgprint('La préparation a changé. Vérifiez les fiches à actualiser avant de relancer.');
      }
      if(!r.mere)return frappe.msgprint('Créez d’abord la fiche technique du produit (étape Rédiger).');
      const choisies=cochees().filter(a=>!r.lignes.find(l=>l.article===a)?.protegee),aFaire=r.lignes.filter((l,i)=>['creer','actualiser'].includes(etats[i].cle)).map(l=>l.article);
      if(!choisies.length&&cochees().length)return frappe.msgprint('La variante modèle est protégée. Choisissez une autre variante.');
      const lectures=nonLues?` ${nonLues} photo${nonLues>1?'s':''} pas encore lue${nonLues>1?'s':''} le ser${nonLues>1?'ont':'a'} d’abord (un appel IA par photo, une seule fois).`:'';
      if(choisies.length){
        const aJour=choisies.filter(a=>!aFaire.includes(a)&&r.lignes.find(l=>l.article===a)?.fiche);
        return frappe.confirm(aJour.length?`${aJour.length} des ${choisies.length} fiche${choisies.length>1?'s':''} cochée${choisies.length>1?'s':''} ${aJour.length>1?'sont':'est'} à jour : l’IA réécrira leurs spécificités (un appel par variante), et vos corrections de ces spécificités seront remplacées. Continuer ?`:`Créer ou actualiser ${choisies.length} fiche${choisies.length>1?'s':''} ?${lectures} L’IA adapte la fiche du produit à chaque variante dont les données, ou le texte de la fiche du produit, ont changé (un appel par variante).`,
          ()=>this.lancer('variantes',{articles:JSON.stringify(choisies),forcer:aJour.length?1:0}));
      }
      if(!aFaire.length)return frappe.msgprint('Toutes les fiches sont à jour. Pour faire réécrire les spécificités d’une variante, cochez-la puis relancez.');
      frappe.confirm(`Créer ou actualiser ${aFaire.length} fiche${aFaire.length>1?'s':''} ?${lectures} L’IA adapte la fiche du produit à chaque variante dont les données, ou le texte de la fiche du produit, ont changé (un appel par variante) ; les autres sont reprises sans appel IA.`,
        ()=>this.lancer('variantes',{articles:JSON.stringify(aFaire)}));
    });
    z.find('.dp-fv-valider').on('click',()=>{
      const choisies=cochees(),pretes=r.lignes.filter((l,i)=>etats[i].cle==='prete'&&(!choisies.length||choisies.includes(l.article))).map(l=>l.article);
      if(!pretes.length)return frappe.msgprint('Aucune fiche prête à valider : une fiche se valide quand elle est à jour et sans point à vérifier. Ouvrez les fiches signalées pour résoudre leurs points.');
      frappe.confirm(`Valider ${pretes.length} fiche${pretes.length>1?'s':''} sans point à vérifier ? Le PDF définitif de chacune sera joint à l’article de sa variante.`,
        ()=>this.lancer('valider_variantes',{articles:JSON.stringify(pretes)}));
    });
    this.showState(this.data.dossier);
  }
  async ouvrirObservations() {
    // Ce que l'IA a vu sur chaque photo des variantes, à relire : une correction enregistrée n'est plus relue par l'IA.
    const VUES={face:'Vue de face',ensemble:'Vue d’ensemble',cote:'Vue de côté',arriere:'Vue arrière',dessus:'Vue de dessus',detail:'Détail',accessoires:'Accessoires fournis',emballage:'Emballage',schema:'Schéma',autre:'Autre'};
    const d=new frappe.ui.Dialog({title:'Observations des photos des variantes',size:'extra-large',fields:[{fieldtype:'HTML',fieldname:'zone'}]});
    const zone=d.fields_dict.zone.$wrapper;zone.html('<p class="dp-muted">Chargement…</p>');d.show();
    const rows=await dpCall('observations_photos',{name:this.name});
    const nonLues=rows.filter(p=>!p.observation||p.observation.perimee).length,ecrire=this.data.peut_ecrire&&!this.busy();
    const lignes=v=>(v||[]).join('\n');
    zone.html(`<p class="dp-muted">L’IA décrit ce qui est visible sur chaque photo (vue, composants, éléments comptables, textes lisibles) ; elle n’en tire ni dimension, ni performance, ni norme. Une image partagée par plusieurs variantes n’est lue qu’une fois. Corrigez ce qui est faux : une observation corrigée n’est plus relue, et les fiches qui montrent la photo passent « à actualiser ».</p>
      <div class="dp-actions" style="margin:10px 0"><b>${rows.length-nonLues} / ${rows.length} photo${rows.length>1?'s':''} lue${rows.length-nonLues>1?'s':''}</b>${nonLues?`<button type="button" class="btn btn-primary btn-sm dp-obs-lire" ${ecrire?'':'disabled'}>Lire les ${nonLues} photo${nonLues>1?'s':''} non lue${nonLues>1?'s':''}</button>`:''}</div>
      <div class="dp-obs-liste">${rows.map(p=>{const o=p.observation||{};return `<div class="dp-obs" data-empreinte="${dpEsc(p.empreinte)}"><a href="${dpUrl(p.image)}" target="_blank" rel="noopener"><img src="${dpUrl(p.image)}" alt="" loading="lazy"></a>
        <div class="dp-obs-champs"><div class="dp-actions"><b>${dpEsc(p.nom)}</b><span class="dp-badge dp-obs-etat">${!p.observation?'Non lue':o.corrigee?'Corrigée':o.perimee?'À relire':'Lue par l’IA'}</span><span class="dp-muted" title="${dpEsc(p.articles.join(', '))}">${p.articles.length} variante${p.articles.length>1?'s':''} : ${dpEsc(p.articles.slice(0,3).join(', '))}${p.articles.length>3?'…':''}</span></div>
        <div class="dp-grid"><label class="dp-label">Vue<select class="form-control input-sm dp-obs-vue">${Object.entries(VUES).map(([k,l])=>`<option value="${k}" ${(o.vue||'autre')===k?'selected':''}>${l}</option>`).join('')}</select></label><label class="dp-label">Légende dans le document<input class="form-control input-sm dp-obs-legende" maxlength="120" value="${dpEsc(o.legende||'')}"></label>
        <label class="dp-label dp-full">Ce que montre la photo<textarea class="form-control dp-obs-description" rows="2">${dpEsc(o.description||'')}</textarea></label>
        <label class="dp-label">Éléments visibles (un par ligne)<textarea class="form-control dp-obs-elements" rows="4">${dpEsc(lignes(o.elements))}</textarea></label><label class="dp-label">Textes lus sur la photo (un par ligne)<textarea class="form-control dp-obs-textes" rows="4">${dpEsc(lignes(o.textes_lus))}</textarea></label></div>
        ${(o.incertitudes||[]).length?`<div class="dp-muted">Incertitudes signalées par l’IA : ${dpEsc(o.incertitudes.join(' · '))}</div>`:''}
        <div class="dp-actions" style="margin-top:8px"><button type="button" class="btn btn-default btn-sm dp-obs-enregistrer" ${ecrire?'':'disabled'}>Enregistrer la correction</button></div></div></div>`;}).join('')||'<p class="dp-muted">Les variantes du dossier n’ont aucune photo (image de l’article ou pièce jointe image).</p>'}</div>`);
    zone.find('.dp-obs-lire').on('click',async()=>{d.hide();await this.lancer('photos');});
    zone.find('.dp-obs-enregistrer').on('click',async e=>{
      const q=$(e.currentTarget).closest('.dp-obs'),avant=rows.find(p=>p.empreinte===q.attr('data-empreinte'))?.observation||{};
      const observation={vue:q.find('.dp-obs-vue').val(),legende:q.find('.dp-obs-legende').val(),description:q.find('.dp-obs-description').val(),elements:q.find('.dp-obs-elements').val(),textes_lus:q.find('.dp-obs-textes').val(),incertitudes:avant.incertitudes||[]};
      await dpCall('enregistrer_observation',{name:this.name,empreinte:q.attr('data-empreinte'),observation:JSON.stringify(observation)});
      q.find('.dp-obs-etat').text('Corrigée');frappe.show_alert({message:'Observation enregistrée',indicator:'green'});
      this.data=await dpCall('charger',{name:this.name});this.renderFichesVariantes();
    });
  }
  showState(s) {
    const busy=['En attente','En cours'].includes(s.etat_traitement),zone=this.root.find('.dp-progress');
    if(s.etat_traitement){zone.show().html(`<div class="${s.etat_traitement==='Échec'?'dp-error':''}">${dpEsc(s.message_traitement||s.etat_traitement)}</div>${busy?`<progress max="100" value="${s.progression||0}"></progress>`:''}`);}else zone.hide();
    this.root.find('button,input,textarea,select').prop('disabled',busy||!!this.switchingTab||!this.data.peut_ecrire);
    this.root.find('.dp-versions,.dp-tab').prop('disabled',busy||!!this.switchingTab);
    // Naviguer entre les étapes et lire le guide reste possible pendant un traitement.
    this.root.find('.dp-step-btn,.dp-guide,[data-goto]').prop('disabled',false);
    this.root.find('.dp-order-row').attr('draggable',!busy&&!this.switchingTab&&!!this.data.peut_ecrire);
    this.root.find('.dp-load-free-background').prop('disabled',busy||!!this.switchingTab||!!this.freePreviewLoading);
    this.root.find('.dp-free-brand').attr({'aria-disabled':String(!this.canMoveLogo()),tabindex:this.canMoveLogo()?0:-1});
    this.updateBar();
  }
  async poll() {
    clearTimeout(this.timer);if(frappe.get_route()[0]!=='documents-produit'||frappe.get_route()[1]!==this.name)return;
    try{
      const s=await dpCall('etat',{name:this.name}),wasBusy=['En attente','En cours'].includes(this.data.dossier.etat_traitement);
      const {modified,...etat}=s;Object.assign(this.data.dossier,etat);this.showState(s);
      if(wasBusy&&!['En attente','En cours'].includes(s.etat_traitement)){
        this.data=await dpCall('charger',{name:this.name});this.rendre();
        const target=this.jobTarget&&this.documentsActifs().find(v=>(!this.jobTarget.type||v.type_document===this.jobTarget.type)&&v.langue===this.jobTarget.langue);
        if(target)await this.loadDocument(target.name);this.jobTarget=null;
      }
    }catch(e){console.error(e);}
    this.timer=setTimeout(()=>this.poll(),2500);
  }
}
