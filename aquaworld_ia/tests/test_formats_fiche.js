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
