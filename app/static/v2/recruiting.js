/* The Recruiting and Portal screens (2026-12-24, Install 9A) on app/recruiting.py: the board, your targets, your class, and
   one recruit's card with the week's work, the pitch and the offer. Orders run every Monday; the portal has its own button. */
(() => {
  "use strict";
  const V = window.v2, LD = window.cbsLoad, $ = (s) => document.querySelector(s), $$ = (s) => Array.from(document.querySelectorAll(s));
  const { raw, esc, chip, toast, busy } = V;
  const R = { dyn: null, f: { hs: {}, portal: {} }, page: 0, view: null, sel: null, card: null, board: null, kind: "hs" };
  const usd = (v) => (v >= 1e6 ? `$${(v / 1e6).toFixed(2)}M` : v >= 1e3 ? `$${Math.round(v / 1e3)}K` : `$${Math.round(v || 0)}`);
  const stars = (n) => `<span class="stars" title="${n}-star recruit">${"★".repeat(n)}<i>${"★".repeat(5 - n)}</i></span>`;
  const RK = { bat: ["contact", "power", "eye", "speed"], pit: ["stuff", "control", "movement", "stamina"] };
  const pct = (a, b) => (b > 0 ? Math.min(100, (100 * a) / b) : 0);
  const url = (p) => `/api/dynasties/${window.dyn.id()}${p}`;
  const span = (r) => (r[1] - r[0] <= 1 ? `${r[1]}` : `${r[0]}–${r[1]}`);
  const band = (r) => { const m = (r[0] + r[1]) / 2; return m >= 70 ? "r70" : m >= 60 ? "r60" : m >= 50 ? "r50" : m >= 40 ? "r40" : "r20"; };
  const rcell = (k, r) => `<span class="rr ${band(r)}" title="${esc(V.RATING[k][1])}: your staff's range, 20–80">${span(r)}</span>`;
  let mirrorT = null;
  const mirrorSoon = () => { clearTimeout(mirrorT); mirrorT = setTimeout(() => window.dyn.mirror(), 30000); };

  async function load() {
    const f = R.f[R.kind], q = new URLSearchParams({ kind: R.kind, view: R.view, page: R.page });
    if (R.view === "all") for (const k of ["pos", "stars", "state", "q", "sort"]) if (f[k]) q.set(k, f[k]);
    R.board = await raw(url(`/recruiting?${q}`));
  }

  function strip(b) {
    const meter = (a, t, over) => `<div class="mbar"><i class="${over ? "over" : ""}" style="width:${pct(a, t).toFixed(0)}%"></i></div>`;
    const left = b.hours.total - b.hours.used, hs = b.kind === "hs";
    const when = b.closed ? (hs ? "Signing day is over" : "The portal is closed") : hs ? `Week ${b.week + 1} of ${b.weeks}` : `Round ${b.week + 1} of ${b.weeks}`;
    const need = b.need.map((n) => `<span class="need ${n.signed >= n.need ? "ok" : ""}" title="${n.label}: ${n.signed} signed of about ${n.need} needed"><b>${n.signed}/${n.need}</b> ${n.key === "P" ? "Pitch" : n.key}</span>`).join("");
    return `<div class="rec-strip panel">
      <div><span class="k">${hs ? "High school class" : "Transfer portal"}</span><b class="mono">${when}</b><span class="muted">${b.closed ? "" : hs ? "your work runs every Monday" : "your work runs when you play the round"}</span></div>
      <div><span class="k">Staff hours</span><b class="mono">${b.hours.used} / ${b.hours.total}</b>${meter(b.hours.used, b.hours.total)}<span class="muted">${b.closed ? "" : b.assist ? `your staff uses the other ${left}` : `${left} unused`}</span></div>
      <div><span class="k">Scholarships to offer</span><b class="mono">${b.budget.sch_used} / ${b.budget.sch}</b>${meter(b.budget.sch_used, b.budget.sch, b.budget.sch_used > b.budget.sch)}<span class="muted">in your offers and your staff's signees</span></div>
      <div><span class="k">NIL to offer</span><b class="mono">${usd(b.budget.nil_used)} / ${usd(b.budget.nil)}</b>${meter(b.budget.nil_used, b.budget.nil, b.budget.nil_used > b.budget.nil)}<span class="muted">the collective's money</span></div>
      <div class="wide"><span class="k">${b.signed} ${b.closed ? "signed" : "committed"}${b.class_rank ? ` · class ranked #${b.class_rank}` : ""}</span><div class="needs">${need}</div>${b.closed ? "" : `<label class="assist"><input type="checkbox" id="rec-assist" ${b.assist ? "checked" : ""}> Staff recruits with my leftover hours</label>`}</div>
    </div>`;
  }

  function filters(b) {
    if (R.view !== "all") return "";
    const f = R.f[R.kind], opt = (v, l, cur) => `<option value="${v}" ${String(cur || "") === String(v) ? "selected" : ""}>${l}</option>`;
    const pos = [["", "All positions"], ["C", "Catcher"], ["IF", "Infield"], ["1B", "First base"], ["2B", "Second base"], ["3B", "Third base"], ["SS", "Shortstop"], ["OF", "Outfield"], ["P", "All pitchers"], ["SP", "Starters"], ["RP", "Relievers"], ["LHP", "Left-handers"]];
    return `<div class="rec-filters"><select data-f="sort" aria-label="sort">${opt("", "Best first", f.sort)}${opt("interest", "Best players within reach", f.sort)}${opt("near", "Closest to campus", f.sort)}</select>
      <select data-f="pos" aria-label="position">${pos.map(([v, l]) => opt(v, l, f.pos)).join("")}</select>
      <select data-f="stars" aria-label="stars">${opt("", "Any stars", f.stars)}${opt(5, "5 stars", f.stars)}${opt(4, "4 stars and up", f.stars)}${opt(3, "3 stars and up", f.stars)}</select>
      <select data-f="state" aria-label="state">${opt("", "Any state", f.state)}${b.states.map((s) => opt(s, s, f.state)).join("")}</select>
      <input type="search" data-f="q" placeholder="Find a name" value="${esc(f.q || "")}"><span class="muted">${b.total.toLocaleString()} ${b.closed ? "players" : "available"}</span></div>`;
  }

  // the race in one bar: your interest against the leader's
  function raceCell(p) {
    if (p.to) return `<span class="pill ${p.to.me ? "success" : "plain"}">${p.stage}</span> ${p.to.me ? "" : `${chip(p.to.tid)}<span class="muted">${esc(p.to.team)}</span>`}`;
    if (p.stage === "Unsigned") return `<span class="muted">Unsigned</span>`;
    const me = p.me ? p.me.interest : 0, lead = p.leader && p.leader.me;
    return `<div class="race" title="${p.me ? (lead ? "You lead" : `You are number ${p.place}; ${esc(p.leader.team)} leads`) : `Not considering you yet; ${esc(p.leader.team)} leads`}"><div class="mbar"><i class="${lead ? "lead" : ""}" style="width:${me}%"></i></div><span class="${lead ? "up" : "muted"}">${lead ? "You lead" : p.me ? `#${p.place} · ${esc(p.leader.abbr)} leads` : `${esc(p.leader.abbr)} leads`}</span></div>`;
  }
  const ACT = { message: "Msg", call: "Call", scout: "Watch", pitch: "Pitch", visit: "Visit" };
  function workCell(p) {
    const o = p.offer ? `<span class="pill accent" title="your offer">${Math.round(p.offer.sch * 100)}%${p.offer.nil ? ` + ${usd(p.offer.nil)}` : ""}</span> ` : "";
    if (p.to) return o;
    return o + (p.plan ? p.plan.acts.map((a) => `<span class="pill warn">${ACT[a]}</span>`).join(" ") : p.staff ? `<span class="pill plain" title="your staff is recruiting him and has offered">Staff</span>` : "");
  }
  function table(b) {
    const portal = b.kind === "portal";
    if (!b.rows.length) return `<div class="body muted">${R.view === "targets" ? "No targets yet. Open the board, click a recruit, and put him to work." : R.view === "class" ? "Nobody has committed yet. The first commitments come in week 3." : "No recruit matches those filters."}</div>`;
    const one = (side) => {
      const rows = b.rows.filter((p) => p.side === side);
      return rows.map((p) => `<tr data-rec="${p.i}" class="${R.sel === p.i ? "now" : ""}"><td class="num">${p.rank}</td><td>${stars(p.stars)}</td><td>${p.pos}</td><td class="nm"><a class="rlink">${esc(p.name)}</a><div class="muted">${p.home} · ${p.miles.toLocaleString()} mi${portal ? ` · ${p.year} · ${esc(p.from)}` : p.role ? ` · ${p.role}` : ""}</div></td>${RK[side].map((k) => `<td class="ctr">${p.ratings[k] ? rcell(k, p.ratings[k]) : "–"}</td>`).join("")}<td>${raceCell(p)}</td><td>${workCell(p)}</td></tr>`).join("");
    };
    // one table in board order; the four rating columns read by side
    const rows = b.rows.map((p) => ({ p, html: null }));
    const bats = b.rows.some((p) => p.side === "bat"), arms = b.rows.some((p) => p.side === "pit");
    const headOf = (i) => [bats ? V.RATING[RK.bat[i]][0] : "", arms ? V.RATING[RK.pit[i]][0] : ""].filter(Boolean).join(" / ");
    const body = rows.map(({ p }) => { const keep = b.rows; b.rows = [p]; const h = one(p.side); b.rows = keep; return h; }).join("");
    return `<div class="body tight scroll-x"><table class="tbl rec"><tr><th class="num">Rank</th><th>Stars</th><th>Pos</th><th>Name</th>${[0, 1, 2, 3].map((i) => `<th class="ctr" title="hitters / pitchers">${headOf(i)}</th>`).join("")}<th>${b.closed ? "Result" : "Race"}</th><th>Your work</th></tr>${body}</table></div>
      ${b.pages > 1 ? `<div class="rec-pages"><button class="btn-sm" data-page="${b.page - 1}" ${b.page ? "" : "disabled"}>Previous</button><span class="muted">Page ${b.page + 1} of ${b.pages}</span><button class="btn-sm" data-page="${b.page + 1}" ${b.page + 1 < b.pages ? "" : "disabled"}>Next</button></div>` : ""}`;
  }

  // ---- one recruit's card ----
  function card() {
    const c = R.card;
    if (!c) return `<div class="panel rec-card"><div class="hdr">Recruit</div><div class="body muted">Click a recruit to see what he wants, who is in the race, and what you can do this ${R.kind === "hs" ? "week" : "round"}.</div></div>`;
    const h = c.head, live = !c.to && !h.closed, keys = Object.keys(c.ranges);
    const rng = `<table class="tbl dev"><tr><th>Rating</th><th class="num">Now</th><th class="num">Projected</th></tr>${keys.map((k) => `<tr><td>${esc(V.RATING[k][1].split(" (")[0])}</td><td class="num">${rcell(k, c.ranges[k].now)}</td><td class="num">${rcell(k, c.ranges[k].pot)}</td></tr>`).join("")}</table>`;
    const wants = c.wants.map((w, i) => `<span class="pill ${w ? "accent" : "plain"}" title="${w ? "one of his top three priorities" : "calls, pitches and visits reveal what he wants"}">${i + 1}. ${w ? esc(w) : "?"}</span>`).join(" ");
    const race = c.race.map((x) => `<div class="rrow ${x.me ? "me" : ""}"><span class="nm">${chip(x.tid)}${esc(x.team)}</span><div class="mbar"><i class="${x.me ? "lead" : ""}" style="width:${x.interest}%"></i></div><span class="muted">${x.offered ? (x.aid ? (x.aid.sch || x.aid.nil ? `${Math.round(x.aid.sch * 100)}%${x.aid.nil ? ` + ${usd(x.aid.nil)}` : ""}` : "no aid") : "offered") : ""}</span></div>`).join("");
    const acts = c.plan ? c.plan.acts : [], pitch = (c.plan && c.plan.pitch) || c.pitches[0].key;
    const work = live ? `<h3>${R.kind === "hs" ? "This week" : "This round"} <span class="sub">${c.hours} of ${h.cap} hours a recruit can take</span></h3>
      <div class="acts">${h.actions.map((a) => { const off = a.key === "visit" && (c.visited || !c.visits_open); return `<button class="act ${acts.includes(a.key) ? "on" : ""}" data-act="${a.key}" ${off ? "disabled" : ""} title="${esc(a.tip)}${a.key === "visit" && c.visited ? " He has already visited." : ""}${a.key === "visit" && !c.visits_open ? ` Opens in week ${h.visit_week}.` : ""}"><b>${esc(a.label)}</b><span>${a.hours} hrs${c.done[a.key] ? ` · done ${c.done[a.key]}×` : ""}</span></button>`; }).join("")}</div>
      <label class="pitchsel">Pitch <select id="rec-pitch">${c.pitches.map((p) => `<option value="${p.key}" ${p.key === pitch ? "selected" : ""}>${p.wants ? "★ " : ""}${esc(p.label)} (${p.grade})</option>`).join("")}</select></label>
      <div class="muted">The grade is yours with this recruit. ★ marks what he told you he wants. Work repeats every ${R.kind === "hs" ? "week" : "round"} until you change it, and the same thing wears thin.</div>
      <h3>Offer <span class="sub">he is asking for ${Math.round(c.ask.sch * 100)}%${c.ask.nil ? ` and ${usd(c.ask.nil)} NIL` : ""}</span></h3>
      <div class="offer"><label>Scholarship <select id="rec-sch">${c.steps.map((s) => `<option value="${s}" ${(c.offer ? c.offer.sch : c.ask.sch) === s ? "selected" : ""}>${Math.round(s * 100)}%</option>`).join("")}</select></label>
      <label>NIL $ <input type="number" id="rec-nil" min="0" step="1000" value="${c.offer ? c.offer.nil : Math.min(c.ask.nil, Math.max(0, c.left.nil))}"></label>
      <button class="${c.offer ? "" : "go"}" id="rec-offer">${c.offer ? "Change offer" : "Offer"}</button>${c.offer ? `<button class="btn-ghost" id="rec-withdraw">Withdraw</button>` : ""}</div>
      <div class="muted">You can still offer ${Math.max(0, c.left.sch).toFixed(2)} scholarships and ${usd(Math.max(0, c.left.nil))}. He cannot commit without an offer.</div>
      ${c.staff || c.offer || c.plan ? `<button class="btn-ghost" id="rec-drop">Stop recruiting him</button>` : ""}` : "";
    const line = c.line ? `<div class="mono line">${c.side === "bat" ? `${c.line.pa} PA · ${c.line.avg.toFixed(3).replace(/^0/, "")} · ${c.line.hr} HR · ${c.line.ops.toFixed(3).replace(/^0/, "")} OPS` : `${c.line.w}-${c.line.l} · ${c.line.era.toFixed(2)} ERA · ${c.line.ip} IP · ${c.line.k} K`}</div>` : "";
    return `<div class="panel rec-card"><div class="hdr">${esc(c.name)} <span class="sub">#${c.rank} · ${c.stage}</span></div><div class="body">
      <div>${stars(c.stars)} <b>${c.pos}</b> <span class="muted">${c.role ? c.role + " · " : ""}${c.side === "bat" ? "B/T " + c.hand : ""}${c.side === "bat" ? " · " : ""}${c.home} · ${c.miles.toLocaleString()} miles${c.from ? ` · ${c.year} from ${esc(c.from)}` : ""}</span></div>${line}
      ${c.to ? `<div class="banner-note">${c.to.me ? `He is yours.` : `He chose ${esc(c.to.team)}.`}</div>` : ""}
      <h3>What he wants</h3><div>${wants}</div>
      ${work}
      <h3>The race</h3>${race}
      <h3>Ratings <span class="sub">${c.scouted}% scouted · watch him play to narrow the ranges</span></h3>${rng}</div></div>`;
  }

  function paint() {
    const b = R.board, side = $("#rec-side");
    if (side) { side.innerHTML = card(); bindCard(); }
    const top = $("#rec-top"); if (top) { top.innerHTML = strip(b); bindTop(); }
  }
  async function pick(i) {
    R.sel = i;
    $$("#dyn-main tr[data-rec]").forEach((r) => r.classList.toggle("now", +r.dataset.rec === i));
    R.card = await raw(url(`/recruiting/${R.kind}/${i}`));
    const s = $("#rec-side"); if (s) { s.innerHTML = card(); bindCard(); if (window.innerWidth < 1100) s.scrollIntoView({ behavior: "smooth" }); }
  }
  async function order(body) {
    try { R.card = await raw(url("/recruiting"), "POST", Object.assign({ kind: R.kind, i: R.sel }, body)); }
    catch (e) { toast(e.message || String(e)); paint(); return; }
    Object.assign(R.board, R.card.head);
    const k = R.board.rows.findIndex((p) => p.i === R.sel);
    if (k >= 0) { R.board.rows[k] = R.card; $("#rec-table").innerHTML = table(R.board); bindTable(); }
    paint(); mirrorSoon();
  }
  function bindCard() {
    $$("#rec-side [data-act]").forEach((b) => b.addEventListener("click", () => {
      const cur = new Set(R.card.plan ? R.card.plan.acts : []), a = b.dataset.act;
      if (cur.has(a)) cur.delete(a); else cur.add(a);
      order({ what: "work", acts: Array.from(cur), pitch: $("#rec-pitch").value });
    }));
    const p = $("#rec-pitch"); if (p) p.addEventListener("change", () => { const a = R.card.plan ? R.card.plan.acts : []; order({ what: "work", acts: a.includes("pitch") ? a : a.concat("pitch"), pitch: p.value }); });
    const o = $("#rec-offer"); if (o) o.addEventListener("click", () => order({ what: "offer", sch: +$("#rec-sch").value, nil: Math.max(0, +$("#rec-nil").value || 0) }));
    const w = $("#rec-withdraw"); if (w) w.addEventListener("click", () => order({ what: "withdraw" }));
    const d = $("#rec-drop"); if (d) d.addEventListener("click", () => order({ what: "drop" }));
  }
  function bindTop() {
    const a = $("#rec-assist"); if (a) a.addEventListener("change", () => busy(async () => { await raw(url("/recruiting/assist"), "POST", { kind: R.kind, on: a.checked }); R.board.assist = a.checked; paint(); mirrorSoon(); }, { quiet: true }));
  }
  function bindTable() {
    $$("#rec-table tr[data-rec]").forEach((r) => r.addEventListener("click", () => busy(() => pick(+r.dataset.rec), { quiet: true })));
    $$("#rec-table [data-page]").forEach((b) => b.addEventListener("click", () => { R.page = +b.dataset.page; redraw(); }));
  }
  const redraw = () => busy(async () => { await load(); $("#rec-table").innerHTML = table(R.board); bindTable(); const c = $("#rec-filters"); if (c) { const n = c.querySelector(".muted"); if (n) n.textContent = `${R.board.total.toLocaleString()} ${R.board.closed ? "players" : "available"}`; } }, { quiet: true });

  function portalBar(b) {
    if (b.kind !== "portal") return "";
    return `<div class="panel rec-go"><div class="body row">${b.closed ? `<span>The portal is closed. Next, everyone reports, returning players develop, and you make your cuts.</span><button class="go" id="po-finish">Finish the offseason</button>`
      : `<span>Set your work below, then play the round. Every program recruits at the same time.</span><button class="go" id="po-round">Play round ${b.week + 1} of ${b.weeks}</button><button class="btn-ghost" id="po-skip" title="your staff plays the remaining rounds">Let the staff finish</button>`}</div></div>`;
  }
  async function finish() {
    const H = window.dyn.hub();
    const c = await LD.simAction($("#po-finish") || $("#po-skip"), "Reporting day…", { title: `Offseason: into Year ${H.year + 1}`, sub: "Arrivals, development and rosters for all 307 programs." }, () => raw(url("/offseason"), "POST"));
    if (c) { reset(); await window.dyn.reload("summary"); window.dyn.mirror(); window.scrollTo(0, 0); }
  }
  function bindPortal() {
    const r = $("#po-round"); if (r) r.addEventListener("click", () => busy(async () => {
      const b = await LD.simAction(r, "Playing the round…", { title: "Transfer portal", sub: "All 307 programs are working the portal." }, () => raw(url("/portal/week"), "POST"));
      if (b) { R.card = null; R.sel = null; await render("portal", R.view); window.dyn.mirror(); }
    }, { quiet: true }));
    const s = $("#po-skip"); if (s) s.addEventListener("click", () => busy(finish, { quiet: true }));
    const f = $("#po-finish"); if (f) f.addEventListener("click", () => busy(finish, { quiet: true }));
  }

  function reset() { R.card = null; R.sel = null; R.page = 0; }
  async function render(kind, view) {
    const H = window.dyn.hub(), key = `${H.id}:${H.year}`;
    if (R.dyn !== key) { R.dyn = key; R.f = { hs: {}, portal: {} }; reset(); }
    if (R.kind !== kind || R.view !== view) { R.kind = kind; R.view = view; reset(); }
    if (H.running && H.job_kind !== "background") { $("#dyn-main").innerHTML = `<div class="panel"><div class="hdr">Recruiting</div><div class="body muted">A sim is running. The board opens again when it stops.</div></div>`; return; }
    if (kind === "portal" && H.stage !== "done") {
      $("#dyn-main").innerHTML = `<div class="panel"><div class="hdr">Transfer portal</div><div class="body">The portal opens after Omaha. Players who leave other programs, and junior college players, are looking for a new school then. You will see last season's stats, and you fill the openings your leavers create.</div></div>`; return;
    }
    await load();
    const b = R.board;
    if (!b.open) {
      $("#dyn-main").innerHTML = `<div class="panel"><div class="hdr">${kind === "hs" ? "Recruiting" : "Transfer portal"}</div><div class="body">${kind === "hs" ? "There is no board open right now." : `<p>Settle who is staying first: once the portal opens you can no longer talk players out of leaving.</p><div class="row"><button class="go" id="po-open">Open the transfer portal</button><button class="btn-ghost" id="po-back">Back to players leaving</button></div>`}</div></div>`;
      const o = $("#po-open"); if (o) o.addEventListener("click", () => busy(openPortal, { quiet: true }));
      const k = $("#po-back"); if (k) k.addEventListener("click", () => window.dyn.go("summary"));
      return;
    }
    $("#dyn-main").innerHTML = `<div id="rec-top">${strip(b)}</div>${portalBar(b)}<div class="rec-grid"><div class="panel rec-list"><div class="hdr">${{ all: b.closed ? "Everyone" : "Available recruits", targets: "Your targets", class: "Your class" }[view]} <span class="sub">Con/Stf and the other ratings are your staff's ranges on the 20–80 scale</span></div><div id="rec-filters">${filters(b)}</div><div id="rec-table">${table(b)}</div></div><div id="rec-side">${card()}</div></div>`;
    bindTop(); bindTable(); bindCard(); bindPortal();
    $$("#rec-filters [data-f]").forEach((el) => {
      let t = null;
      el.addEventListener(el.tagName === "INPUT" ? "input" : "change", () => { clearTimeout(t); t = setTimeout(() => { R.f[R.kind][el.dataset.f] = el.value; R.page = 0; redraw(); }, el.tagName === "INPUT" ? 350 : 0); });
    });
  }
  async function openPortal() {
    if (!(await window.cbsDialog.confirm({ title: "Transfer portal", text: "Open the portal?", detail: "The players on your leaving list who have not agreed to stay are gone for good.", ok: "Open the portal" }))) return;
    const b = await LD.simAction($("#po-open") || $("#next-year"), "Opening the portal…", { title: "Transfer portal", sub: "Every program's leavers and the junior college players." }, () => raw(url("/portal/open"), "POST"));
    if (b) { reset(); await window.dyn.reload("portal"); window.dyn.mirror(); }
  }
  // the hub's card
  function hubCard(r) {
    if (!r) return "";
    if (!r.ready) return `<div class="panel"><div class="hdr">Recruiting</div><div class="body"><div class="muted">This year's high school class is waiting. Your staff works it until you take over.</div><div class="row"><button data-screen-link="recruiting">Open the board</button></div></div></div>`;
    const hs = r.kind === "hs", left = r.hours.total - r.hours.used;
    return `<div class="panel"><div class="hdr">Recruiting <span class="sub">${r.closed ? (hs ? "class signed" : "portal closed") : hs ? `week ${r.week + 1} of ${r.weeks}` : `round ${r.week + 1} of ${r.weeks}`}</span></div><div class="body"><div class="rec-facts"><div><span class="k">${r.closed ? "Signed" : "Committed"}</span><b class="mono">${r.signed} / ${r.need}</b></div><div><span class="k">Class rank</span><b class="mono">${r.class_rank ? "#" + r.class_rank : "–"}</b></div><div><span class="k">Targets</span><b class="mono">${r.targets}</b></div>${r.closed ? "" : `<div><span class="k">Hours free</span><b class="mono">${left}</b></div>`}</div><div class="row"><button data-screen-link="${hs ? "recruiting" : "portal"}">Open the board</button></div></div></div>`;
  }
  window.cbsRecruiting = { render, openPortal, hubCard, finish };
})();
