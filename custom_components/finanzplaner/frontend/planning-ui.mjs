import { formatEuro } from "./panel-utils.mjs";

export const planningStyles = `
  .planning-toolbar { grid-column: 1 / -1; }
  .planning-work .section-actions { align-items: center; }
  .planning-work { grid-column: 1 / -1; min-inline-size: 0; display: grid; gap: 1rem; margin-block-start: 1rem; }
  .planning-work > * { min-inline-size: 0; }
  .planning-work .section-actions { margin: 0; }
  .planning-work .section-action[aria-pressed=true] { background: var(--fp-ink); color: var(--fp-paper-strong); }
  .planning-work .section-table-number { white-space: nowrap; font-variant-numeric: tabular-nums; }
  .planning-work .section-data-table-wrap { max-inline-size: 100%; overflow-x: auto; }
  .planning-work details { padding-block: .8rem; border-block-start: 1px solid var(--fp-control-border); }
  .planning-work summary { cursor: pointer; min-block-size: 2.75rem; padding-block: .65rem; font-weight: 700; }
  .planning-work progress { accent-color: var(--fp-green); max-inline-size: 100%; }
  .planning-form, .amount-row { display: flex; flex-wrap: wrap; align-items: end; gap: .75rem; margin-block: .75rem; }
  .planning-form label, .amount-row label { flex: 1 1 10rem; min-inline-size: 0; }
  .planning-form select { max-inline-size: 100%; text-overflow: ellipsis; }
  .planning-form [data-save-status], .amount-row [role=status] { flex-basis: 100%; overflow-wrap: anywhere; font-size: .85rem; }
  .planning-form [role=alert], .amount-row [role=alert] { color: var(--fp-ink); font-weight: 700; }
  .amount-history { min-inline-size: 0; border: 0; margin: 0; padding: 0; }
  .amount-history legend { font-weight: 800; }
  .amount-history p { color: var(--fp-muted); font-size: .85rem; }
  .planning-work :focus-visible, .amount-history :focus-visible { outline: 3px solid var(--fp-ink); outline-offset: 3px; }
  .planning-work button, .amount-history button { min-block-size: 2.75rem; }
  .planning-work button:disabled, .amount-history button:disabled { opacity: .6; cursor: default; }
  @media (max-width: 40rem) {
    .planning-form label, .amount-row label { flex-basis: 100%; }
    .planning-work .section-actions { flex-wrap: wrap; }
  }
`;
export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(`${value}T12:00:00`);
  return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
}

const esc = escapeHtml;
const euro = (value) => `<td class="section-table-number">${formatEuro(value)}</td>`;
const dateLabel = (value) => esc(formatDate(value));

export function amountHistory(rows) {
  return `<fieldset class="amount-history"><legend>Beträge pro Zahlung</legend>
    <p>Der erste Betrag gilt ohne Datum ab Planbeginn. Jede Änderung gilt bis zum nächsten Stichtag.
    „Gültig von erkennen“ sucht die erste Buchung mit diesem Betrag und derselben Richtung auf allen Konten.</p>
    ${rows.map((row, i) => `<div class="amount-row" data-amount-row>
      <label class="plan-item-field">Betrag in Euro<input type="text" inputmode="decimal" data-plan-item-field="amount" required value="${esc(row.amount)}"></label>
      <label class="plan-item-field">Gültig von<input type="date" data-plan-item-field="valid_from" ${i ? "required" : ""} value="${esc(row.valid_from)}"></label>
      <button class="section-action" type="button" data-detect-start>Gültig von erkennen</button>
      ${rows.length > 1 ? `<button class="section-action" type="button" data-remove-amount="${i}" aria-label="Betrag ${i + 1} entfernen">Entfernen</button>` : ""}
      <span role="status"></span>
    </div>`).join("")}
    <button class="section-action" type="button" data-add-amount>Betrag hinzufügen</button>
  </fieldset>`;
}

function table(title, columns, rows, empty) {
  if (!rows.length) return `<p class="section-empty">${esc(empty)}</p>`;
  return `<div class="section-data-table-wrap" role="region" aria-label="${esc(title)}" tabindex="0">
    <table class="section-data-table"><caption class="visually-hidden">${esc(title)}</caption>
    <thead><tr>${columns.map(label => `<th scope="col">${esc(label)}</th>`).join("")}</tr></thead>
    <tbody>${rows.join("")}</tbody></table></div>`;
}

function input(name, label, value = "", type = "text", attrs = "") {
  return `<label class="plan-item-field">${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs} required></label>`;
}

function money(name, label, value) {
  return input(name, label, value, "text", 'inputmode="decimal"');
}

function select(name, label, entries, selected = "") {
  return `<label class="plan-item-field">${esc(label)}<select name="${name}" required>
    <option value="">Bitte auswählen</option>${entries.map(([key, text]) =>
      `<option value="${esc(key)}"${key === selected ? " selected" : ""}>${esc(text)}</option>`).join("")}
    </select></label>`;
}

function form(action, fields, label, id = "", immediate = false) {
  return `<form class="planning-form" data-planning-action="${action}" data-id="${esc(id)}">
    ${fields}<button type="submit" class="section-action${immediate ? "" : " section-action--primary"}"${immediate ? "" : " disabled"}>${esc(label)}</button>
    <span role="status" data-save-status>${immediate ? "" : "Unverändert"}</span></form>`;
}

function calendar(events) {
  return table("Zahlungstermine", ["Planposten", "Fällig am", "Geplant", "Gebucht", "Offen", "Status"],
    events.map(e => `<tr><th scope="row">${esc(e.name)}</th><td>${dateLabel(e.date)}</td>
      ${euro(e.planned)}${euro(e.paid)}${euro(e.remaining)}<td>${esc(e.status)}${e.overdue ? " · Überfällig" : ""}</td></tr>`),
    "Für diesen Monat sind keine Zahlungen geplant.");
}

function reconciliation(data) {
  const names = new Map(data.accounts.map(account => [account.id, account.name]));
  const label = row => `${formatDate(row.date)} · ${names.get(row.account_id) || "Konto"} · ${row.label} · ${formatEuro(row.amount)}`;
  const free = data.bookings.filter(row => !row.transfer_id && !row.plan_item_id);
  const links = data.bookings.filter(row => row.transfer_id || row.plan_item_id);
  const suggestions = free.filter(row => row.suggestion);
  const open = data.events.filter(e => e.id && e.remaining);
  return `<h3>Plan-Ist-Abgleich</h3>${calendar(data.events)}
    <p>Verknüpfe übernommene Buchungen mit einer Zahlung im selben Monat. Teilzahlungen reduzieren den offenen Betrag.</p>
    ${suggestions.map(row => {
      const event = open.find(e => e.id === row.suggestion);
      return form("link", `<span>${esc(label(row))} · Vorschlag für <strong>${esc(event.name)}</strong></span>
        <input type="hidden" name="booking_id" value="${esc(row.id)}"><input type="hidden" name="plan_item_id" value="${esc(event.id)}">`,
      "Vorschlag übernehmen", "", true);
    }).join("")}
    ${free.length && open.length ? `<details><summary>Manuell zuordnen oder Teilzahlung erfassen</summary>
      ${form("link", select("booking_id", "Buchung", free.map(row => [row.id, label(row)]))
        + select("plan_item_id", "Offene Zahlung", open.map(e => [e.id, `${e.name} · ${formatEuro(e.remaining)}`]))
        + '<label class="account-toggle"><input type="checkbox" name="settled">Auch bei kleinerem Betrag abschließen</label>', "Verknüpfen")}</details>`
      : `<p>${free.length ? "Keine offenen Planposten." : "Keine freien übernommenen Buchungen für diesen Monat."}</p>`}
    <details><summary>Interne Umbuchung bestätigen</summary>
      <p>Wähle die beiden Seiten derselben Überweisung. Sie bleiben im Kontostand und entfallen im Haushaltsergebnis.</p>
      ${free.length ? form("transfer", select("booking_id", "Buchung", free.map(row => [row.id, label(row)]))
        + select("other_id", "Gegenbuchung auf anderem Konto", []), "Umbuchung bestätigen") : "<p>Beide Seiten müssen zuerst übernommen werden.</p>"}
    </details>
    ${links.length ? `<details><summary>Verknüpfungen und Umbuchungen (${links.length})</summary>${links.map(row =>
      form("unlink", `<input type="hidden" name="booking_id" value="${esc(row.id)}"><span>${esc(label(row))} ·
        ${row.transfer_id ? "Umbuchung" : esc(data.events.find(e => e.id === row.plan_item_id)?.name || "Planposten")}</span>`,
      "Verknüpfung lösen", "", true)).join("")}</details>` : ""}`;
}

export function transferOptions(data, bookingId) {
  const row = data.bookings.find(item => item.id === bookingId);
  if (!row?.account_id) return "";
  return data.peers.filter(peer => peer.account_id && peer.account_id !== row.account_id && peer.amount === -row.amount)
    .map(peer => `<option value="${esc(peer.id)}">${dateLabel(peer.date)} · ${esc(data.accounts.find(a => a.id === peer.account_id)?.name)}
      · ${esc(peer.label)} · ${formatEuro(peer.amount)}</option>`).join("");
}

function liquidity({ liquidity: result, today }) {
  return `<h3>Kontostände am ${dateLabel(today)}</h3>
    <p>Hinterlege den Endstand je Konto. Spätere Buchungen zählen auch vor der Zuordnung, erkannte Duplikate bleiben außen vor.</p>
    ${result.accounts.map(a => `<details><summary>${esc(a.name)} · ${a.balance == null ? "Endstand fehlt" : formatEuro(a.balance)}</summary>
      ${form("balance", input("date", "Stichtag", a.anchor?.date || today, "date", `max="${today}"`)
        + money("amount", "Endstand in Euro", a.anchor?.amount), "Endstand speichern", a.id)}
      ${a.anchor ? form("clear_balance", "", "Endstand entfernen", a.id, true) : ""}</details>`).join("")}
    ${result.current == null ? "<p>Die Vorschau benötigt einen Endstand für jedes aktive Konto.</p>" :
      `<h3>Liquidität der nächsten 30 Tage</h3>
      <p>Heute ${formatEuro(result.current)} · Tiefststand ${formatEuro(result.lowest)} · Am Ende ${formatEuro(result.end)}</p>
      <p>Enthält offene Zahlungen mit Termin. Überfällige Posten dieses Monats zählen heute.</p>
      ${table("Liquidität", ["Datum", "Veränderung", "Stand"], result.days.map(day =>
        `<tr><th scope="row">${dateLabel(day.date)}</th>${euro(day.change)}${euro(day.balance)}</tr>`), "Keine offenen Zahlungstermine.")}`}`;
}

function goals(data) {
  const editor = (g = {}) => form("goal",
    input("name", "Sparziel", g.name) + select("plan_item_id", "Rücklage", data.saving_items.map(i => [i.id, i.name]), g.plan_item_id)
    + money("target", "Ziel in Euro", g.target) + input("date", "Stichtag", g.date || data.today, "date", `max="${data.today}"`)
    + money("opening", "Stand am Stichtag", g.opening ?? 0), "Sparziel speichern", g.id);
  return `<h3>Rücklagen und Sparziele</h3><p>Zum Stand am Stichtag kommen spätere, mit der Rücklage verknüpfte Zahlungen bis heute hinzu.</p>
    ${data.goals.map(g => `<details><summary>${esc(g.name)} · ${formatEuro(g.saved)} von ${formatEuro(g.target)}
      <progress aria-label="${esc(g.name)}" value="${Math.max(0, Math.min(g.saved, g.target))}" max="${g.target}"></progress></summary>
      ${editor(g)}${form("remove_goal", "", "Sparziel entfernen", g.id, true)}</details>`).join("")}
    ${data.saving_items.length ? `<details><summary>Sparziel anlegen</summary>${editor()}</details>` : "<p>Lege zuerst einen Planposten mit der Richtung Rücklage an.</p>"}`;
}

function annual({ annual: { scenarios, months }, month }) {
  const limits = `min="${months[0].month}" max="${months[11].month}"`;
  const editor = (s = {}) => form("scenario", input("name", "Szenario", s.name)
    + money("amount", "Monatliche Änderung in Euro", s.amount)
    + input("start", "Von", s.start || month, "month", limits)
    + input("end", "Bis", s.end || month, "month", limits), "Szenario speichern", s.id);
  const totals = Array(scenarios.length + 1).fill(0);
  const rows = months.map(m => {
    const values = [m.baseline, ...m.variants];
    values.forEach((v, i) => { totals[i] += Math.round(v * 100); });
    return `<tr><th scope="row">${esc(m.month)}</th>${values.map(euro).join("")}</tr>`;
  });
  rows.push(`<tr><th scope="row">Gesamt</th>${totals.map(v => euro(v / 100)).join("")}</tr>`);
  return `<h3>Jahresplanung ${esc(month.slice(0, 4))}</h3>
    <p>Der Basisplan zeigt die fälligen Planposten. Jedes Szenario verändert ihn separat. Zusätzliche Kosten mit Minuszeichen eintragen.</p>
    ${table("Jahresplanung", ["Monat", "Basisplan", ...scenarios.map(s => s.name)], rows)}
    ${scenarios.map(s => `<details><summary>${esc(s.name)} · ${formatEuro(s.amount)} pro Monat</summary>${editor(s)}
      ${form("remove_scenario", "", "Szenario entfernen", s.id, true)}</details>`).join("")}
    <details><summary>Szenario anlegen</summary>${editor()}</details>`;
}

export function planningContent(view, data, tab = "match") {
  if (view === "calendar") return calendar(data.events);
  if (view === "energy") {
    const energy = data.energy;
    return `${table("Energie im Monatsvergleich", ["Bereich", "Plan", "Erlöse", "Kosten", "Saldo"],
      energy.groups.map(g => `<tr><th scope="row">${esc(g.name)}</th>${euro(g.plan)}${euro(g.income)}${euro(g.expense)}${euro(g.income + g.expense)}</tr>`),
      "Ordne Energieposten einem passenden Projekt, Bereich oder einer Kategorie zu.")}
      <h3>PV-Ergebnis ${esc(data.month.slice(0, 4))}</h3>
      <p>Erlöse ${formatEuro(energy.pv_income)} · Kosten ${formatEuro(energy.pv_cost)} · Saldo ${formatEuro(energy.pv_net)}</p>
      <p>Die Auswertung erkennt Energie und Photovoltaik am Namen von Projekt, Kategorie oder Bereich. Jede Aufteilung zählt einmal.</p>`;
  }
  const tabs = { match: "Abgleich", liquidity: "Liquidität", goals: "Sparziele", annual: "Jahresplanung" };
  return `<div class="section-actions" role="group" aria-label="Planungsbereich">
    ${Object.entries(tabs).map(([key, name]) => `<button class="section-action" type="button" data-plan-tab="${key}" aria-pressed="${tab === key}">${name}</button>`).join("")}
    </div>${({ match: reconciliation, liquidity, goals, annual })[tab](data)}`;
}
