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

// ─── place du panneau et du bouton (géométrie pure, testée sans navigateur) ────────
// Une place est retenue par rapport au bord le plus proche — {g | d, h | b} : distances aux bords gauche / droit,
// haut / bas — pour qu'un panneau rangé à droite reste à droite quand la fenêtre change de taille.
aquaworld_ia.ASSISTANT_MARGE = 6;

/** Coin haut-gauche ramené dans la fenêtre : le panneau ne peut pas sortir de l'écran (on ne le perd jamais). */
aquaworld_ia.assistant_borner = function (x, y, taille, fenetre) {
	const m = aquaworld_ia.ASSISTANT_MARGE;
	return {
		x: Math.round(Math.max(m, Math.min(x, fenetre.l - taille.l - m))),
		y: Math.round(Math.max(m, Math.min(y, fenetre.h - taille.h - m))),
	};
};

aquaworld_ia.assistant_ancrer = function (x, y, taille, fenetre) {
	const place = {};
	if (x + taille.l / 2 > fenetre.l / 2) place.d = Math.round(fenetre.l - x - taille.l); else place.g = Math.round(x);
	if (y + taille.h / 2 > fenetre.h / 2) place.b = Math.round(fenetre.h - y - taille.h); else place.h = Math.round(y);
	return place;
};

/** Place retenue -> coin haut-gauche dans la fenêtre actuelle, ou null si elle est illisible. */
aquaworld_ia.assistant_position = function (place, taille, fenetre) {
	const nombre = v => typeof v === "number" && Number.isFinite(v);
	if (!place || typeof place !== "object") return null;
	if (!(nombre(place.g) || nombre(place.d)) || !(nombre(place.h) || nombre(place.b))) return null;
	const x = nombre(place.g) ? place.g : fenetre.l - taille.l - place.d;
	const y = nombre(place.h) ? place.h : fenetre.h - taille.h - place.b;
	return aquaworld_ia.assistant_borner(x, y, taille, fenetre);
};

/** Les niveaux d'empilement du bouton et du panneau quand des fenêtres sont ouvertes : juste au-dessus de la plus
 *  haute. `niveaux` : le z-index de chaque fenêtre visible. Aucune fenêtre -> null (les niveaux de la feuille de style). */
aquaworld_ia.assistant_niveaux = function (niveaux) {
	const valides = (niveaux || []).map(Number).filter(n => Number.isFinite(n));
	if (!(niveaux || []).length) return null;
	const sommet = Math.max(1050, ...valides);      // 1050 : une fenêtre sans niveau lisible est une fenêtre ordinaire
	return { bouton: sommet + 5, panneau: sommet + 6 };
};

/** La fenêtre (modale) du dessus, lue telle que l'employé la voit : {titre, boutons, champs}, ou null.
 *  Bornée ici comme sur le serveur : ce sont des libellés d'écran, jamais le contenu des champs. */
aquaworld_ia.assistant_fenetre = function (racine) {
	const visibles = [...racine.querySelectorAll(".modal.show")].filter(m => m.offsetParent !== null || m.getClientRects().length);
	const fenetre = visibles[visibles.length - 1];
	if (!fenetre) return null;
	const texte = n => String(n.innerText || n.textContent || "").replace(/\s+/g, " ").trim();
	const libelles = (selecteur, maximum) => [...new Set([...fenetre.querySelectorAll(selecteur)]
		.filter(n => n.getClientRects().length).map(texte).filter(t => t && t.length <= 60))].slice(0, maximum);
	const lue = {
		titre: texte(fenetre.querySelector(".modal-title") || fenetre).slice(0, 120),
		boutons: libelles("button:not(.btn-modal-close):not(.close), a.btn", 14),
		champs: libelles("label.control-label, .modal-body label, .modal-body h6", 16),
	};
	// Un message de l'écran (erreur, avertissement) : son texte, pour pouvoir demander « c'est quoi ce message ? ».
	const message = fenetre.querySelector(".msgprint");
	if (message && texte(message)) lue.message = texte(message).slice(0, 400);
	return lue;
};

aquaworld_ia.assistant_css = function () {
	if (document.getElementById("aqia-assistant-css")) return;
	const style = document.createElement("style");
	style.id = "aqia-assistant-css";
	style.textContent = `
/* Au repos : au-dessus des barres d’alerte fixes du haut (1030 à 1033), sous les messages furtifs de l’écran (1050).
   Dès qu’une fenêtre s’ouvre, le script les fait passer juste au-dessus d’elle (voir « niveler ») : une fenêtre
   ordinaire est à 1050, un message de Frappe à 2000 — aucun niveau fixe ne convient aux deux. */
.aqia-as-bouton{position:fixed;right:18px;z-index:1038;display:flex;align-items:center;gap:8px;border:0;border-radius:999px;
  padding:11px 16px;background:#087e8b;color:#fff;font-weight:600;font-size:14px;box-shadow:0 6px 18px rgba(0,0,0,.22);cursor:pointer}
.aqia-as-bouton{touch-action:none;user-select:none;-webkit-user-select:none}
.aqia-as-bouton:hover{background:#066a75}.aqia-as-bouton[hidden]{display:none}.aqia-as-bouton svg{width:18px;height:18px;flex:none}
.aqia-as-panneau{position:fixed;right:18px;bottom:18px;z-index:1039;width:400px;max-width:calc(100vw - 24px);height:620px;
  max-height:calc(100vh - 90px);display:flex;flex-direction:column;background:var(--card-bg,#fff);color:var(--text-color,#1f272e);
  border:1px solid var(--border-color,#d9dee3);border-radius:14px;box-shadow:0 14px 40px rgba(0,0,0,.25);overflow:hidden}
.aqia-as-panneau[hidden]{display:none}
.aqia-as-tete{display:flex;align-items:center;gap:8px;padding:10px 12px;background:#087e8b;color:#fff}
.aqia-as-tete{cursor:grab;touch-action:none;user-select:none;-webkit-user-select:none}
.aqia-as-tete .prise{flex:none;width:10px;height:16px;opacity:.7}
.aqia-as-glisse,.aqia-as-glisse *{cursor:grabbing!important}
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
  /* Plein écran sur téléphone. */
  /* Le plein écran l’emporte sur une place choisie à la souris sur un écran large (d’où !important). */
  .aqia-as-panneau{right:0!important;bottom:0!important;left:0!important;top:0!important;width:auto;max-width:none;height:auto;max-height:none;border-radius:0;border:0}
  .aqia-as-tete{cursor:default}.aqia-as-tete .prise{display:none}
  .aqia-as-bouton{right:12px;padding:12px 15px}
}`;
	document.head.appendChild(style);
};

aquaworld_ia.AssistantOutil = class {
	/** opts : {parent, espace, bas, ecran(), ouvrir(bouton) -> vrai si la page s'en est chargée,
	 *  avant_action(proposition), apres_action(resultat), apres_reponse(reponse) — reponse.cout = {document, total}} */
	constructor(opts) {
		this.opts = opts;
		this.espace = opts.espace;
		this.fil = [];          // {role: "user" | "assistant", content}
		this.occupe = false;
		aquaworld_ia.assistant_css();
		this.$bouton = $(`<button type="button" class="aqia-as-bouton" aria-label="Ouvrir l’assistant" title="Ouvrir l’assistant — glissez-le pour le déplacer">
			<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>
			<span>Assistant</span></button>`).css("bottom", (opts.bas || 18) + "px").appendTo(opts.parent);
		this.$panneau = $(`<section class="aqia-as-panneau" role="dialog" aria-label="Assistant" hidden>
			<div class="aqia-as-tete" title="Glissez pour déplacer l’assistant — double-clic : le remettre à sa place">
				<svg class="prise" viewBox="0 0 10 16" fill="currentColor" aria-hidden="true"><circle cx="2" cy="2" r="1.6"/><circle cx="8" cy="2" r="1.6"/><circle cx="2" cy="8" r="1.6"/><circle cx="8" cy="8" r="1.6"/><circle cx="2" cy="14" r="1.6"/><circle cx="8" cy="14" r="1.6"/></svg>
				<b>Assistant<small data-role="outil"></small></b>
				<button type="button" data-role="nouveau" title="Effacer la discussion et repartir de zéro">Nouvelle discussion</button>
				<button type="button" data-role="fermer" title="Fermer l’assistant" aria-label="Fermer l’assistant">✕</button></div>
			<div class="aqia-as-fil" data-role="fil" aria-live="polite"></div>
			<form class="aqia-as-saisie"><textarea rows="1" maxlength="1200" placeholder="Écrivez votre question…" aria-label="Votre question"></textarea>
				<button type="submit">Envoyer</button></form>
			<div class="aqia-as-pied">L’assistant peut se tromper : vérifiez avant de valider un document.</div>
		</section>`).appendTo(opts.parent);
		this.$fil = this.$panneau.find('[data-role="fil"]');
		this.$texte = this.$panneau.find("textarea");
		this.$bouton.on("click", () => { if (!this.vient_de_glisser()) this.afficher(true); });
		// L'assistant ne doit jamais empêcher d'atteindre ce qu'il recouvre : le panneau se tire par son bandeau,
		// le bouton se glisse, et leur place est retenue (sur cet appareil, pour cet outil).
		this.deplacable("panneau", this.$panneau, this.$panneau.find(".aqia-as-tete"));
		this.deplacable("bouton", this.$bouton, this.$bouton);
		this.$panneau.find(".aqia-as-tete").on("dblclick", e => { if (!$(e.target).closest("button").length) this.remettre_en_place(); });
		$(window).on("resize.aqia-assistant-" + this.espace, () => this.replacer());
		// La page est encore invisible quand elle se construit : le bouton n'a pas de taille, donc pas de place possible.
		// On le replace dès qu'il en prend une (page affichée, panneau ouvert ou fermé).
		if (window.ResizeObserver) {
			const guet = new ResizeObserver(() => this.replacer());
			guet.observe(this.$bouton[0]); guet.observe(this.$panneau[0]);
		}
		this.replacer();
		this.$panneau.find('[data-role="fermer"]').on("click", () => this.afficher(false));
		this.$panneau.find('[data-role="nouveau"]').on("click", () => this.recommencer());
		// Échap ferme l'assistant seulement : la fenêtre ouverte derrière lui ne doit pas se fermer du même geste.
		this.$panneau.on("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); this.afficher(false); } });
		// Une fenêtre ouverte (modale) reprend le clavier dès qu'on clique ailleurs : sans ceci, impossible d'écrire
		// dans l'assistant pendant qu'elle est là. L'événement s'arrête au panneau, la fenêtre ne le voit pas.
		this.$panneau[0].addEventListener("focusin", e => e.stopPropagation());
		// L'assistant reste disponible quand une fenêtre de l'écran s'ouvre : il passe juste au-dessus d'elle.
		$(document).on(["show", "shown", "hidden"].map(e => `${e}.bs.modal.aqia-assistant-${this.espace}`).join(" "),
			() => { this.niveler(); setTimeout(() => this.niveler(), 0); });
		this.niveler();
		this.$panneau.find("form").on("submit", e => { e.preventDefault(); this.envoyer(this.$texte.val()); });
		this.$texte.on("keydown", e => {
			if (e.key === "Enter" && !e.shiftKey && !e.originalEvent?.isComposing) { e.preventDefault(); this.envoyer(this.$texte.val()); }
		}).on("input", () => { const t = this.$texte[0]; t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 120) + "px"; });
	}

	// ─── déplacement ────────────────────────────────────────────────────────────
	telephone() { return window.matchMedia("(max-width: 600px)").matches; }

	vient_de_glisser() { return Date.now() - (this.fin_glisse || 0) < 400; }

	places() {
		try {
			const lu = JSON.parse(localStorage.getItem("aqia-assistant-place:" + this.espace) || "{}");
			return lu && typeof lu === "object" && !Array.isArray(lu) ? lu : {};
		} catch { return {}; }
	}

	retenir(cle, place) {
		const toutes = this.places();
		if (place) toutes[cle] = place; else delete toutes[cle];
		try { localStorage.setItem("aqia-assistant-place:" + this.espace, JSON.stringify(toutes)); } catch { /* sans stockage, la place vaut pour cette page */ }
		this["place_" + cle] = place || null;
	}

	poser($el, x, y) {
		const taille = { l: $el[0].offsetWidth, h: $el[0].offsetHeight }, fenetre = { l: window.innerWidth, h: window.innerHeight };
		const p = aquaworld_ia.assistant_borner(x, y, taille, fenetre);
		$el.css({ left: p.x + "px", top: p.y + "px", right: "auto", bottom: "auto" });
		return aquaworld_ia.assistant_ancrer(p.x, p.y, taille, fenetre);
	}

	/** Le panneau (sur écran large) ou le bouton suit le pointeur tant qu'on le tient par sa poignée. */
	deplacable(cle, $el, $poignee) {
		let depart = null;
		const fin = e => {
			if (!depart || e.pointerId !== depart.id) return;
			if (depart.bouge) { this.retenir(cle, depart.place); this.fin_glisse = Date.now(); }
			depart = null;
			$el.removeClass("aqia-as-glisse");
		};
		$poignee.on("pointerdown", e => {
			if (e.button > 0 || depart) return;
			if (cle === "panneau" && (this.telephone() || $(e.target).closest("button").length)) return;
			const r = $el[0].getBoundingClientRect();
			depart = { id: e.pointerId, x: e.clientX, y: e.clientY, gauche: r.left, haut: r.top, bouge: false };
			try { $poignee[0].setPointerCapture(e.pointerId); } catch { /* le déplacement marche aussi sans capture */ }
		}).on("pointermove", e => {
			if (!depart || e.pointerId !== depart.id) return;
			const dx = e.clientX - depart.x, dy = e.clientY - depart.y;
			// Un clic tremble de quelques pixels : en dessous, ce n'est pas un déplacement.
			if (!depart.bouge && Math.hypot(dx, dy) < 6) return;
			depart.bouge = true;
			$el.addClass("aqia-as-glisse");
			depart.place = this.poser($el, depart.gauche + dx, depart.haut + dy);
		}).on("pointerup pointercancel", fin);
	}

	/** Remet à leur place choisie ce qui est affiché (ouverture, fenêtre redimensionnée, téléphone tourné). */
	replacer() {
		if (!this.places_lues) {
			const lues = this.places();
			this.place_panneau = lues.panneau || null; this.place_bouton = lues.bouton || null; this.places_lues = true;
		}
		[["panneau", this.$panneau], ["bouton", this.$bouton]].forEach(([cle, $el]) => {
			const place = this["place_" + cle];
			if (!place || $el.prop("hidden") || !$el[0].offsetWidth) return;
			const p = aquaworld_ia.assistant_position(place, { l: $el[0].offsetWidth, h: $el[0].offsetHeight }, { l: window.innerWidth, h: window.innerHeight });
			if (p) $el.css({ left: p.x + "px", top: p.y + "px", right: "auto", bottom: "auto" });
		});
	}

	remettre_en_place() {
		this.retenir("panneau", null); this.retenir("bouton", null);
		this.$panneau.css({ left: "", top: "", right: "", bottom: "" });
		this.$bouton.css({ left: "", top: "", right: "", bottom: (this.opts.bas || 18) + "px" });
	}

	// ─── ouverture ──────────────────────────────────────────────────────────────
	async afficher(ouvert) {
		this.$panneau.prop("hidden", !ouvert);
		this.$bouton.prop("hidden", ouvert);
		this.replacer();
		if (!ouvert) return;
		await this.pret();
		this.$texte.trigger("focus");
	}

	/** L'état du panneau, chargé une seule fois — une question tapée très vite après l'ouverture l'attend. */
	pret() { return this.etat ? Promise.resolve() : (this.chargement ||= this.charger_etat()); }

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

	/** Les candidats trouvés dans la base (designs, dossiers, articles…) : un clic répond à la place de la frappe. */
	choix(liste) {
		if (!(liste || []).length) return;
		const $choix = $('<div class="aqia-as-amorces aqia-as-choix"></div>').appendTo(this.$fil);
		liste.forEach(texte => $('<button type="button"></button>').text(texte).on("click", () => this.envoyer(texte)).appendTo($choix));
		this.$fil.scrollTop(this.$fil[0].scrollHeight);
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

	/** Place le bouton et le panneau au-dessus des fenêtres ouvertes, ou les rend aux niveaux de la feuille de style. */
	niveler() {
		const fenetres = [...document.querySelectorAll(".modal")].filter(m => m.getClientRects().length && getComputedStyle(m).display !== "none");
		const n = aquaworld_ia.assistant_niveaux(fenetres.map(m => parseInt(getComputedStyle(m).zIndex, 10)));
		this.$bouton.css("z-index", n ? n.bouton : "");
		this.$panneau.css("z-index", n ? n.panneau : "");
	}

	// ─── ce que l'employé a devant lui ───────────────────────────────────────────
	/** L'état de la page, plus la fenêtre ouverte par-dessus : son titre, ses boutons et ses champs tels qu'affichés. */
	ecran() {
		const page = this.opts.ecran ? this.opts.ecran() : {};
		try { const f = aquaworld_ia.assistant_fenetre(document); if (f) page.fenetre = f; } catch (e) { console.error(e); }
		return page;
	}

	// ─── question ───────────────────────────────────────────────────────────────
	async envoyer(texte) {
		texte = String(texte || "").trim();
		if (!texte || this.occupe) return;
		await this.pret();
		if (this.occupe || !this.etat?.disponible) return;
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
				args: { espace: this.espace, question: texte, historique: JSON.stringify(historique), ecran: JSON.stringify(this.ecran()) },
			})).message;
		} catch (e) {
			r = { reponse: "Je n’ai pas pu répondre (connexion ou serveur). Réessayez dans un instant.", reessayer: true };
		}
		$attente.remove();
		const $b = this.bulle("lui", r.reponse);
		this.choix(r.choix);
		this.boutons($b, r.boutons);
		if (r.proposition) this.carte(r.proposition);
		// Le coût de la question vient de s'ajouter à celui du document ouvert : la page met son total à jour.
		try { if (r.cout && this.opts.apres_reponse) this.opts.apres_reponse(r); } catch (e) { console.error(e); }
		if (!r.reessayer && !r.refus) {
			this.fil.push({ role: "user", content: texte }, { role: "assistant", content: r.reponse + (r.proposition ? "\n[Action préparée, en attente de confirmation : " + r.proposition.titre + "]" : "") });
			this.memoriser();
		}
		this.occupe = false;
		this.$panneau.find("form button").prop("disabled", false);
		this.$texte.trigger("focus");
	}
};
