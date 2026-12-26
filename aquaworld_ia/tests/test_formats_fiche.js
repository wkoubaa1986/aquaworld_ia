const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

function ecran() {
  const fichier = path.join(__dirname, '../aquaworld_ia/page/documents_produit/documents_produit.js');
  const js = fs.readFileSync(fichier,'utf8').replace(/{% include "aquaworld_ia\/([^"]+)" %}/g,
    (_,source)=>fs.readFileSync(path.join(__dirname,'..',source),'utf8'));
  const appels = [];
  const frappe = {
    pages:{'documents-produit':{}}, utils:{escape_html:v=>v.replaceAll('<','&lt;')},
    msgprint:()=>{}, show_alert:()=>{},
    confirm:(texte,action)=>{frappe.texte=texte; frappe.confirmer=action;},
    call:async ({method,args})=>{
      appels.push({method,args});
      return {message:{format:{id:'B · v2'},note:'Conservé',regles:'<texte>',changements:{
        format_fiche:{actuel:null,attendu:'B · v2'},
        mise_en_page:{actuel:{},attendu:{modele:'une_page'}},
        mise_en_page_variantes:{actuel:null,attendu:{qr_taille:30}},
        plan:{actuel:[],attendu:[{titre:'Usage',sous:[]}]}
      }}};
    }
  };
  const page = vm.runInNewContext(js+'\nObject.create(DocumentsProduit.prototype)',{frappe});
  Object.assign(page, {name:'D',unsaved:()=>false,rendre:()=>{},
    data:{dossier:{modified:'hier'},peut_ecrire:true,formats:[{id:'B · v2',description:'<test>'}],
      format_applique:{id:'B · v1',actif:1,ancienne_version:true,derniere:'B · v2',ecarts:{mise_en_page:{}}}},
    root:{find:()=>({val:()=>'B · v2'})}});
  return {page,frappe,appels};
}

test('format enregistré, écart et comparaison avant confirmation',async()=>{
  const {page,frappe,appels}=ecran();
  const html=page.formatFicheHtml();
  assert.match(html,/version disponible B · v2/);
  assert.match(html,/différents du format · mise en page/);
  assert.doesNotMatch(html,/<test>/);
  await page.comparerFormat();
  assert.equal(appels.length,1);
  assert.equal(appels[0].args.appliquer,undefined);
  assert.match(frappe.texte,/Fiche détaillée → Fiche 1 page/);
  assert.match(frappe.texte,/activer des réglages distincts/);
  assert.match(frappe.texte,/Usage/);
  assert.doesNotMatch(frappe.texte,/<texte>/);
  await frappe.confirmer();
  assert.equal(appels[1].args.appliquer,1);
  assert.equal(appels[1].args.modifie_le,'hier');
  assert.match(appels[2].method,/\.charger$/);
});

test('lecture seule et modifications non enregistrées',async()=>{
  const {page,appels}=ecran();
  page.data.peut_ecrire=false;
  assert.doesNotMatch(page.formatFicheHtml(),/button/);
  page.unsaved=()=>true;
  await page.comparerFormat();
  assert.equal(appels.length,0);
});

test('disposition indépendante, aperçu de la bonne version et retour à la mère',()=>{
  const {page}=ecran();
  page.activeTab='fiche';
  page.layouts={fiche:{qr_taille:30,ordre:['presentation']},manuel:{hauteur_photo:25}};
  const doc={name:'M',type_document:page.typeActif(),langue:'fr'};
  const variante={...doc,name:'V',variante:'Produit-B'};
  page.current={doc};
  page.data.documents=[variante,doc];
  assert.equal(page.layoutValues().regrouper_photos_qr,1);
  assert.equal(page.layoutValues().conserver_galerie_sur_une_page,1);
  assert.equal(page.cleDisposition(true),'fiche');
  page.separerVariantes(true);
  assert.match(page.choixDisposition(),/Toutes les fiches de variantes/);
  assert.equal(page.cleDisposition(),'variante');
  assert.equal(page.layoutValues().qr_taille,30);
  page.layouts.variante.qr_taille=15;
  page.layouts.variante.ordre.push('illustrations');
  assert.equal(page.layouts.fiche.ordre.length,1);
  assert.equal(page.versionApercu('layout').derniere.name,'V');
  assert.equal(page.versionApercu('review').doc.name,'M');
  assert.equal(page.layoutValues(page.versionApercu('review').cle).qr_taille,30);
  page.editionVariantes=false;
  page.current={doc:variante};
  assert.equal(page.versionApercu('layout').derniere.name,'M');
  assert.equal(page.layoutValues(page.versionApercu('review').cle).qr_taille,15);
  page.editionVariantes=true;
  page.data.dossier.images=[{}, {image:'/files/mere.jpg'}];
  page.current.contexte={images:[{}, {image:'/files/B.jpg'}]};
  page.layouts.variante.largeurs_photos={'/files/A.jpg':25};
  const galerie=page.blocSettingsHtml('illustrations',page.layoutValues(),()=> '');
  assert.match(galerie,/B\.jpg/);
  assert.doesNotMatch(galerie,/mere\.jpg|dp-photo-up/);
  const mesures=page.largeursDisposition({find:()=>({each:f=>f(0,{dataset:{image:'/files/B.jpg'},value:55})})});
  assert.deepEqual({...mesures},{'/files/A.jpg':25,'/files/B.jpg':55});
  page.activeTab='manuel';
  assert.equal(page.choixDisposition(),'');
  assert.equal(page.layoutValues().hauteur_photo,25);
  page.activeTab='fiche';
  page.separerVariantes(false);
  assert.ok(!('variante' in page.layouts));
  assert.equal(page.layoutValues(page.versionApercu('review').cle).qr_taille,30);
});

test('les constats bloquants restent visibles avec zéro point, les données sont échappées',()=>{
  const {page}=ecran();
  const p={endroit:'sections.0',code:'source_inconnue',libelle_endroit:'Rubrique 1 — <test>',
    valeur:'<fausse>',source:'<source>',gravite:'bloquant',raison:'Inconnue',solution:'Corriger'};
  page.current={diagnostic:{bloquants:1,avertissements:1,nombre_leves:1,controle_ecran:true,
    constats:[p,{...p,code:'confirmation_ancienne',gravite:'avertissement'}],leves:[{...p,justification:'<preuve>'}]},
    confirmables:[p]};
  const etat=page.etatControles(0);
  assert.ok(etat.some(x=>!x.ok&&x.txt==='1 constat bloquant'));
  assert.ok(etat.some(x=>x.txt==='1 avertissement'));
  assert.doesNotMatch(JSON.stringify(etat),/aucun point en attente/i);
  const html=page.diagnosticHtml();
  assert.match(html,/Constats levés/);
  assert.match(html,/résolvez les constats bloquants/i);
  assert.doesNotMatch(html,/<test>|<source>|<fausse>|<preuve>/);
  assert.equal((html.match(/dp-confirmer/g)||[]).length,1);
  page.data.peut_ecrire=false;
  assert.doesNotMatch(page.diagnosticHtml(),/dp-confirmer/);
  page.unsaved=()=>true;
  assert.ok(page.etatControles(2).some(x=>x.txt.includes('recalculer')));
});

test('le journal montre les origines, les paroles et les états en texte seul',()=>{
  const {page}=ecran();
  const lignes=['écran','agent MCP','V1'].map(origine=>({origine,document_produit:'V1',endroit:'sections.0',
    intitule:'Filtre',texte:'<ligne>',confirme_par:'agent',confirme_le:'26/12',justification:'<script>',etat:'Remplacée'}));
  const html=page.confirmationsHtml(lignes);
  for(const terme of ['écran','agent MCP','reprise','Remplacée','26/12','Justification','V1','Filtre'])
    assert.ok(html.includes(terme));
  assert.doesNotMatch(html,/<script>|<ligne>/);
  assert.equal(html.match(/<details><summary>/g).length,3);
  const info=page.confirmationsHtml([{...lignes[1],genre:'conformité',sigle:'NSF',objet:'Composant',
    composant:'Filtre',article:'REFERENCE',texte:'Texte long',justification:'Explication'}]);
  const [visible,details]=info.split('<details>');
  for(const terme of ['NSF','Composant','Filtre','REFERENCE','agent MCP','26/12'])assert.ok(visible.includes(terme));
  assert.doesNotMatch(visible,/Texte long|Explication/);
  assert.match(details,/Texte long[\s\S]+Explication/);
});
