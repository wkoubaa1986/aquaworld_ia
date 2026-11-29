// Assistant des outils — le panneau de discussion commun à « Documents produit IA » et « Studio emballage ».
//
// Inclus dans le script de chaque page (directive d’inclusion de Frappe) : tout vit sous `aquaworld_ia.*`, sans déclaration globale,
// pour qu'une seconde inclusion ne casse rien. La page fournit trois choses : ce qu'elle affiche (`ecran`), comment
// ouvrir un écran sans la recharger (`ouvrir`) et quoi faire avant / après une action confirmée.
// Le serveur (aquaworld_ia/assistant/api.py) fait tout le reste : le navigateur ne décide d'aucun droit.
// `globalThis` et non `frappe.provide` : le fichier se charge aussi dans les tests Node des pages, sans Desk.
globalThis.aquaworld_ia = globalThis.aquaworld_ia || {};

aquaworld_ia.ASSISTANT_API = "aquaworld_ia.assistant.api.";

/** Texte de l'assistant -> HTML sûr : tout est échappé, puis **gras** et retours à la ligne. */
aquaworld_ia.assistant_html = function (texte) {
	const propre = frappe.utils.escape_html(String(texte ?? ""));
	return propre.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/\n/g, "<br>");
};

aquaworld_ia.assistant_css = function () {
	if (document.getElementById("aqia-assistant-css")) return;
	const style = document.createElement("style");
	style.id = "aqia-assistant-css";
	style.textContent = `
.aqia-as-bouton{position:fixed;right:18px;z-index:1020;display:flex;align-items:center;gap:8px;border:0;border-radius:999px;
  padding:11px 16px;background:#087e8b;color:#fff;font-weight:600;font-size:14px;box-shadow:0 6px 18px rgba(0,0,0,.22);cursor:pointer}
.aqia-as-bouton:hover{background:#066a75}.aqia-as-bouton[hidden]{display:none}.aqia-as-bouton svg{width:18px;height:18px;flex:none}
.aqia-as-panneau{position:fixed;right:18px;bottom:18px;z-index:1021;width:400px;max-width:calc(100vw - 24px);height:620px;
  max-height:calc(100vh - 90px);display:flex;flex-direction:column;background:var(--card-bg,#fff);color:var(--text-color,#1f272e);
  border:1px solid var(--border-color,#d9dee3);border-radius:14px;box-shadow:0 14px 40px rgba(0,0,0,.25);overflow:hidden}
.aqia-as-panneau[hidden]{display:none}
.aqia-as-tete{display:flex;align-items:center;gap:8px;padding:10px 12px;background:#087e8b;color:#fff}
.aqia-as-tete b{flex:1;font-size:14px;line-height:1.25}.aqia-as-tete small{display:block;font-weight:400;opacity:.85;font-size:11px}
.aqia-as-tete button{border:0;background:rgba(255,255,255,.16);color:#fff;border-radius:8px;padding:6px 9px;font-size:12px;cursor:pointer}
.aqia-as-tete button:hover{background:rgba(255,255,255,.3)}
.aqia-as-fil{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:10px;background:var(--bg-color,#f7f8fa)}
.aqia-as-msg{max-width:92%;padding:9px 11px;border-radius:12px;font-size:13.5px;line-height:1.45;overflow-wrap:anywhere}
.aqia-as-msg.moi{align-self:flex-end;background:#087e8b;color:#fff;border-bottom-right-radius:4px}
.aqia-as-msg.lui{align-self:flex-start;background:var(--card-bg,#fff);border:1px solid var(--border-color,#e2e6ea);border-bottom-left-radius:4px}
.aqia-as-msg.info{align-self:center;max-width:100%;background:transparent;color:var(--text-muted,#6b7683);font-size:12px;text-align:center;padding:2px 6px}
.aqia-as-msg.attente{color:var(--text-muted,#6b7683);font-style:italic}
.aqia-as-liens{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.aqia-as-liens button,.aqia-as-amorces button{border:1px solid #087e8b;background:transparent;color:#087e8b;border-radius:999px;
  padding:5px 11px;font-size:12.5px;cursor:pointer;text-align:left}
.aqia-as-liens button:hover,.aqia-as-amorces button:hover{background:#087e8b;color:#fff}
.aqia-as-amorces{display:flex;flex-direction:column;align-items:flex-start;gap:6px}
.aqia-as-carte{align-self:stretch;background:var(--card-bg,#fff);border:1px solid #e0a43a;border-left:4px solid #e0a43a;border-radius:10px;padding:10px 12px;font-size:13px}
.aqia-as-carte h5{margin:0 0 6px;font-size:13.5px;font-weight:700}
.aqia-as-carte dl{margin:0 0 6px;display:grid;grid-template-columns:auto 1fr;gap:2px 10px}
.aqia-as-carte dt{color:var(--text-muted,#6b7683);font-weight:400}.aqia-as-carte dd{margin:0;overflow-wrap:anywhere}
.aqia-as-carte .cout{font-size:12px;color:var(--text-muted,#6b7683);margin-bottom:8px}
.aqia-as-carte .actions{display:flex;gap:8px}.aqia-as-carte .actions button{flex:1}
.aqia-as-carte.fini{border-color:var(--border-color,#d9dee3);border-left-color:var(--border-color,#d9dee3);opacity:.8}
.aqia-as-saisie{display:flex;gap:8px;align-items:flex-end;padding:10px;border-top:1px solid var(--border-color,#e2e6ea);background:var(--card-bg,#fff)}
.aqia-as-saisie textarea{flex:1;resize:none;min-height:40px;max-height:120px;border:1px solid var(--border-color,#d9dee3);border-radius:10px;
  padding:9px 10px;font-size:14px;line-height:1.35;background:var(--control-bg,#f4f5f6);color:inherit}
.aqia-as-saisie button{border:0;border-radius:10px;background:#087e8b;color:#fff;font-weight:600;padding:10px 14px;cursor:pointer}
.aqia-as-saisie button:disabled{opacity:.5;cursor:default}
.aqia-as-pied{font-size:11px;color:var(--text-muted,#6b7683);text-align:center;padding:0 10px 8px;background:var(--card-bg,#fff)}
@media (max-width:600px){
  /* Plein écran sur téléphone, au-dessus des barres d’alerte fixes du haut (z-index 1030 à 1033), sous les fenêtres (1050). */
  .aqia-as-panneau{right:0;bottom:0;left:0;top:0;width:auto;max-width:none;height:auto;max-height:none;border-radius:0;border:0;z-index:1040}
  .aqia-as-bouton{right:12px;padding:12px 15px}
}`;
	document.head.appendChild(style);
};

aquaworld_ia.AssistantOutil = class {
	/** opts : {parent, espace, bas, ecran(), ouvrir(bouton) -> vrai si la page s'en est chargée,
	 *  avant_action(proposition), apres_action(resultat)} */
	constructor(opts) {
		this.opts = opts;
		this.espace = opts.espace;
		this.fil = [];          // {role: "user" | "assistant", content}
		this.occupe = false;
		aquaworld_ia.assistant_css();
		this.$bouton = $(`<button type="button" class="aqia-as-bouton" aria-label="Ouvrir l’assistant">
			<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>
			<span>Assistant</span></button>`).css("bottom", (opts.bas || 18) + "px").appendTo(opts.parent);
		this.$panneau = $(`<section class="aqia-as-panneau" role="dialog" aria-label="Assistant" hidden>
			<div class="aqia-as-tete"><b>Assistant<small data-role="outil"></small></b>
				<button type="button" data-role="nouveau" title="Effacer la discussion et repartir de zéro">Nouvelle discussion</button>
				<button type="button" data-role="fermer" aria-label="Fermer l’assistant">✕</button></div>
			<div class="aqia-as-fil" data-role="fil" aria-live="polite"></div>
			<form class="aqia-as-saisie"><textarea rows="1" maxlength="1200" placeholder="Écrivez votre question…" aria-label="Votre question"></textarea>
				<button type="submit">Envoyer</button></form>
			<div class="aqia-as-pied">L’assistant peut se tromper : vérifiez avant de valider un document.</div>
		</section>`).appendTo(opts.parent);
		this.$fil = this.$panneau.find('[data-role="fil"]');
		this.$texte = this.$panneau.find("textarea");
		this.$bouton.on("click", () => this.afficher(true));
		this.$panneau.find('[data-role="fermer"]').on("click", () => this.afficher(false));
		this.$panneau.find('[data-role="nouveau"]').on("click", () => this.recommencer());
		this.$panneau.on("keydown", e => { if (e.key === "Escape") this.afficher(false); });
		this.$panneau.find("form").on("submit", e => { e.preventDefault(); this.envoyer(this.$texte.val()); });
		this.$texte.on("keydown", e => {
			if (e.key === "Enter" && !e.shiftKey && !e.originalEvent?.isComposing) { e.preventDefault(); this.envoyer(this.$texte.val()); }
		}).on("input", () => { const t = this.$texte[0]; t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 120) + "px"; });
	}

	// ─── ouverture ──────────────────────────────────────────────────────────────
	async afficher(ouvert) {
		this.$panneau.prop("hidden", !ouvert);
		this.$bouton.prop("hidden", ouvert);
		if (!ouvert) return;
		if (!this.etat) await this.charger_etat();
		this.$texte.trigger("focus");
	}

	async charger_etat() {
		try {
			this.etat = (await frappe.call({ method: aquaworld_ia.ASSISTANT_API + "etat", args: { espace: this.espace } })).message;
		} catch (e) {
			this.etat = { disponible: false, accueil: "L’assistant est indisponible pour le moment.", amorces: [] };
		}
		this.$panneau.find('[data-role="outil"]').text(this.etat.outil || "");
		this.$panneau.find("textarea, form button").prop("disabled", !this.etat.disponible);
		this.reprendre();
		if (!this.fil.length) this.accueil();
		// Visible du seul responsable : sans le mode d'emploi de l'app sur le serveur, l'assistant n'a que sa notice.
		if (this.etat.guide_detaille === false) this.bulle("info", "Responsable : le mode d’emploi détaillé de l’app est introuvable sur ce serveur, l’assistant répond avec sa seule notice.");
	}

	accueil() {
		this.$fil.empty();
		this.bulle("lui", this.etat.accueil);
		if (!this.etat.disponible || !(this.etat.amorces || []).length) return;
		const $amorces = $('<div class="aqia-as-amorces"></div>').appendTo(this.$fil);
		this.etat.amorces.forEach(texte => $('<button type="button"></button>').text(texte).on("click", () => this.envoyer(texte)).appendTo($amorces));
	}

	recommencer() {
		if (this.occupe) return;
		this.fil = [];
		this.memoriser();
		if (this.etat) this.accueil();
	}

	// ─── mémoire de la discussion (onglet du navigateur) ─────────────────────────
	memoriser() {
		try { sessionStorage.setItem("aqia-assistant:" + this.espace, JSON.stringify(this.fil.slice(-12))); } catch { /* sans stockage, la discussion vit le temps de la page */ }
	}

	reprendre() {
		try {
			const lu = JSON.parse(sessionStorage.getItem("aqia-assistant:" + this.espace) || "[]");
			this.fil = Array.isArray(lu) ? lu.filter(m => m && ["user", "assistant"].includes(m.role) && typeof m.content === "string") : [];
		} catch { this.fil = []; }
		this.$fil.empty();
		if (this.fil.length) this.bulle("info", "Suite de votre discussion");
		this.fil.forEach(m => this.bulle(m.role === "user" ? "moi" : "lui", m.content));
	}

	// ─── affichage ──────────────────────────────────────────────────────────────
	bulle(genre, texte) {
		const $b = $('<div class="aqia-as-msg"></div>').addClass(genre).html(aquaworld_ia.assistant_html(texte)).appendTo(this.$fil);
		this.$fil.scrollTop(this.$fil[0].scrollHeight);
		return $b;
	}

	boutons($bulle, boutons) {
		if (!(boutons || []).length) return;
		const $liens = $('<div class="aqia-as-liens"></div>').appendTo($bulle);
		boutons.forEach(b => $('<button type="button"></button>').text(b.libelle).on("click", () => this.ouvrir(b)).appendTo($liens));
	}

	/** Ouvre l'écran d'un bouton : la page d'abord (même document : simple changement d'étape), sinon la route. */
	async ouvrir(b) {
		try {
			if (this.opts.ouvrir && await this.opts.ouvrir(b)) return this.replier_sur_telephone();
			if (b.cible === "dossier" && b.etape) {
				try { sessionStorage.setItem("dp-step:" + b.nom, b.etape); } catch { /* l'étape par défaut s'ouvrira */ }
			}
			if (b.route) { frappe.set_route(b.route); this.replier_sur_telephone(); }
		} catch (e) { console.error(e); }
	}

	replier_sur_telephone() { if (window.matchMedia("(max-width: 600px)").matches) this.afficher(false); }

	carte(p) {
		const $c = $('<div class="aqia-as-carte"></div>').appendTo(this.$fil);
		$("<h5></h5>").text(p.titre).appendTo($c);
		const $dl = $("<dl></dl>").appendTo($c);
		(p.lignes || []).forEach(([cle, valeur]) => { $("<dt></dt>").text(cle).appendTo($dl); $("<dd></dd>").text(valeur).appendTo($dl); });
		$('<div class="cout"></div>').text(p.cout || "").appendTo($c);
		const $actions = $('<div class="actions"></div>').appendTo($c);
		const $oui = $('<button type="button" class="btn btn-primary btn-sm">Confirmer</button>').appendTo($actions);
		const $non = $('<button type="button" class="btn btn-default btn-sm">Annuler</button>').appendTo($actions);
		const finir = texte => { $actions.remove(); $c.addClass("fini"); $('<div class="cout"></div>').text(texte).appendTo($c); };
		$non.on("click", () => {
			finir("Annulée : rien n’a été fait.");
			frappe.call({ method: aquaworld_ia.ASSISTANT_API + "annuler", args: { espace: this.espace, jeton: p.jeton } }).catch(() => {});
		});
		$oui.on("click", async () => {
			$oui.prop("disabled", true).text("En cours…"); $non.prop("disabled", true);
			let r;
			try {
				if (this.opts.avant_action) await this.opts.avant_action(p);
				r = (await frappe.call({ method: aquaworld_ia.ASSISTANT_API + "confirmer", args: { espace: this.espace, jeton: p.jeton } })).message;
			} catch (e) {
				r = { ok: false, message: "L’action n’a pas pu être exécutée. Réessayez depuis l’écran." };
			}
			finir(r.ok ? "Confirmée." : "Non exécutée.");
			const $b = this.bulle("lui", (r.ok ? "✔ " : "✖ ") + (r.message || ""));
			this.fil.push({ role: "assistant", content: (r.ok ? "Action exécutée : " : "Action refusée : ") + p.titre + ". " + (r.message || "") });
			this.memoriser();
			if (!r.ok) return;
			let gere = false;
			try { gere = this.opts.apres_action ? await this.opts.apres_action(r, p) : false; } catch (e) { console.error(e); }
			if (!gere && r.ouvrir) {
				// Un document créé ou lancé ailleurs que sur la page affichée : on y va, et le bouton reste pour y revenir.
				const libelle = r.ouvrir.cible === "dossier" ? "Ouvrir le dossier " + r.ouvrir.nom : "Ouvrir le design " + r.ouvrir.nom;
				const bouton = { ...r.ouvrir, libelle, route: [r.ouvrir.cible === "dossier" ? "documents-produit" : "studio-emballage", r.ouvrir.nom] };
				this.boutons($b, [bouton]);
				this.ouvrir(bouton);
			}
		});
		this.$fil.scrollTop(this.$fil[0].scrollHeight);
	}

	// ─── question ───────────────────────────────────────────────────────────────
	async envoyer(texte) {
		texte = String(texte || "").trim();
		if (!texte || this.occupe || !this.etat?.disponible) return;
		this.occupe = true;
		this.$fil.find(".aqia-as-amorces").remove();
		this.$texte.val("").trigger("input");
		this.$panneau.find("form button").prop("disabled", true);
		this.bulle("moi", texte);
		const $attente = this.bulle("lui attente", "Je regarde…");
		const historique = this.fil.slice(-8);
		let r;
		try {
			r = (await frappe.call({
				method: aquaworld_ia.ASSISTANT_API + "demander", type: "POST",
				args: { espace: this.espace, question: texte, historique: JSON.stringify(historique), ecran: JSON.stringify(this.opts.ecran ? this.opts.ecran() : {}) },
			})).message;
		} catch (e) {
			r = { reponse: "Je n’ai pas pu répondre (connexion ou serveur). Réessayez dans un instant.", reessayer: true };
		}
		$attente.remove();
		const $b = this.bulle("lui", r.reponse);
		this.boutons($b, r.boutons);
		if (r.proposition) this.carte(r.proposition);
		if (!r.reessayer && !r.refus) {
			this.fil.push({ role: "user", content: texte }, { role: "assistant", content: r.reponse + (r.proposition ? "\n[Action préparée, en attente de confirmation : " + r.proposition.titre + "]" : "") });
			this.memoriser();
		}
		this.occupe = false;
		this.$panneau.find("form button").prop("disabled", false);
		this.$texte.trigger("focus");
	}
};
