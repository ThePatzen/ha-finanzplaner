const euroNumber = new Intl.NumberFormat("de-DE", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const PAGINATION_PAGE_SIZES = new Set([0, 25, 50, 100]);

function paginationStorageKey(listKey) {
  return `finanzplaner.pagination.${String(listKey || "default").trim()}`;
}

export function readPaginationPageSize(storage, listKey, fallback = 25) {
  const safeFallback = PAGINATION_PAGE_SIZES.has(Number(fallback)) ? Number(fallback) : 25;
  try {
    const stored = storage?.getItem?.(paginationStorageKey(listKey));
    if (stored === null || stored === undefined || String(stored).trim() === "") return safeFallback;
    const value = Number(stored);
    return PAGINATION_PAGE_SIZES.has(value) ? value : safeFallback;
  } catch {
    return safeFallback;
  }
}

export function writePaginationPageSize(storage, listKey, pageSize) {
  const value = Number(pageSize);
  if (!PAGINATION_PAGE_SIZES.has(value) || typeof storage?.setItem !== "function") return false;
  try {
    storage?.setItem?.(paginationStorageKey(listKey), String(value));
    return true;
  } catch {
    return false;
  }
}

export function formatEuro(value) {
  const amount = Number(value) || 0;
  const sign = amount < 0 ? "−" : "";
  return `${sign}${euroNumber.format(Math.abs(amount))} €`;
}

export function comparisonDimensionLabel(dimension) {
  return ({ categories: "Kategorien", areas: "Bereiche", projects: "Projekte" })[dimension] || "Kategorien";
}

export function comparisonEntries(comparison, dimension) {
  return Array.isArray(comparison?.[dimension]) ? comparison[dimension] : [];
}

export function overviewRequestUrl(baseUrl, month, categoryGrouping = "structure") {
  const query = `month=${encodeURIComponent(month)}`;
  return `${String(baseUrl).replace(/\/$/, "")}?${categoryGrouping === "name" ? `${query}&category_grouping=name` : query}`;
}

export function breakdownRequestUrl(baseUrl, month, dimension, key, categoryGrouping = "structure") {
  const query = `month=${encodeURIComponent(month)}&dimension=${encodeURIComponent(dimension)}&key=${encodeURIComponent(key)}`;
  return `${String(baseUrl).replace(/\/$/, "")}?${dimension === "categories" && categoryGrouping === "name" ? `${query}&category_grouping=name` : query}`;
}

export function bookingDetailsRequestUrl(baseUrl, bookingId) {
  return String(baseUrl).replace(/\/$/, "") + "/" + encodeURIComponent(String(bookingId)) + "/details";
}

export function bookingHistoryRequestUrl(baseUrl, filters = {}) {
  const order = ["q", "from", "to", "status", "account_id", "target", "category_id", "area_id", "project_id", "limit", "offset"];
  const params = new URLSearchParams();
  order.forEach((key) => {
    const value = filters?.[key];
    if (value !== undefined && value !== null && String(value).trim() !== "") params.set(key, String(value).trim());
  });
  const query = params.toString();
  return `${String(baseUrl).replace(/\/$/, "")}${query ? `?${query}` : ""}`;
}

export function bookingGroups(bookings = [], accounts = []) {
  const accountLabels = new Map(
    accounts
      .filter((account) => account?.id !== undefined && account?.id !== null)
      .map((account) => [String(account.id), String(account.label || account.name || "").trim()]),
  );
  const groups = new Map();

  bookings.forEach((booking) => {
    const accountKey = String(
      booking?.account_id || booking?.account_reference || booking?.account || "unassigned",
    );
    const label = String(
      booking?.account_label
        || accountLabels.get(String(booking?.account_id))
        || booking?.account_reference
        || booking?.account
        || "Konto nicht zugeordnet",
    ).trim() || "Konto nicht zugeordnet";
    if (!groups.has(accountKey)) groups.set(accountKey, { key: accountKey, label, bookings: [] });
    groups.get(accountKey).bookings.push(booking);
  });

  return [...groups.values()].sort(
    (left, right) => left.label.localeCompare(right.label, "de", { sensitivity: "base" })
      || left.key.localeCompare(right.key),
  );
}

export function reportRequestUrl(baseUrl, from, to, view = "month") {
  const params = new URLSearchParams({ from: String(from), to: String(to), view: String(view) });
  return `${String(baseUrl).replace(/\/$/, "")}?${params.toString()}`;
}

export function reportRangeLabel(view, from, to) {
  const start = new Date(`${from}T00:00:00`);
  if (view === "year") return `Jahr ${start.getFullYear()}`;
  return new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric" }).format(start);
}

export function repairTargetsPayload(repairs = []) {
  return { repairs: repairs.map(({ from, to }) => ({ from: String(from || ""), to: String(to || "") })) };
}

export function bookingDetailRawJson(detail) {
  return JSON.stringify(detail, null, 2);
}

export function trendSummary(trend) {
  const last = (key) => Number(trend?.[key]?.at(-1) || 0);
  const todayIndex = Number(trend?.today_index ?? 0);
  const periods = Math.max(
    trend?.planned?.length || 0,
    trend?.forecast?.length || 0,
    trend?.actual?.length || 0,
  );
  const todayText = todayIndex >= periods - 1 ? "am Ende des Zeitraums" : `bei Tag ${todayIndex + 1}`;
  return `Plan ${formatEuro(last("planned"))}, Prognose ${formatEuro(last("forecast"))}, Ist ${formatEuro(last("actual"))}; Heute ${todayText}.`;
}

export function homeAssistantPath(currentHref, panelPath = "/finanzplaner") {
  const url = new URL(currentHref);
  const normalizedPanel = `/${panelPath.replace(/^\/+|\/+$/g, "")}`;
  const panelPattern = new RegExp(`${normalizedPanel}/?$`);
  return url.pathname.replace(panelPattern, "/") || "/";
}

export function selectedSuggestionSummary(suggestions = []) {
  return suggestions.reduce(
    (summary, suggestion) => {
      if (!suggestion?.selected) return summary;
      summary.count += 1;
      summary.amount += Number(suggestion.amount) || 0;
      return summary;
    },
    { count: 0, amount: 0 },
  );
}

export function bookingSelectionState(bookings = [], selectedIds = []) {
  const selected = new Set([...selectedIds].map((id) => String(id)));
  const selectedCount = bookings.reduce(
    (count, booking) => count + (selected.has(String(booking?.id)) ? 1 : 0),
    0,
  );
  return {
    selectedCount,
    allSelected: bookings.length > 0 && selectedCount === bookings.length,
    someSelected: selectedCount > 0 && selectedCount < bookings.length,
  };
}

export function ruleSelectionState(rules = [], selectedIds = []) {
  const selected = new Set([...selectedIds].map((id) => String(id)));
  const selectedCount = rules.reduce(
    (count, rule) => count + (selected.has(String(rule?.id)) ? 1 : 0),
    0,
  );
  return {
    selectedCount,
    allSelected: rules.length > 0 && selectedCount === rules.length,
    someSelected: selectedCount > 0 && selectedCount < rules.length,
  };
}

export function suggestionDraft(booking, current = []) {
  const suggestion = booking?.status === "suggested" ? booking.suggestion
    : booking?.status === "unresolved" && !conflictRuleIds(booking).length ? booking.smart_suggestion : null;
  if (["similarity", "keyword", "merchant", "recurring", "refund", "assist"].includes(suggestion?.source) && suggestion.category_id) {
    if (!current.some((row) => !row.category_id && !row.category)) return [];
    return current.map((row) => row.category_id || row.category
      ? { ...row } : { ...row, category_id: suggestion.category_id });
  }
  return (suggestion?.allocations || []).map((row) => ({ ...row }));
}

export function ruleStatusLabel(status) {
  const labels = {
    unresolved: "Manuelle Zuordnung erforderlich",
    suggested: "Regelvorschlag",
    conflict: "Regelkonflikt",
    duplicate: "Duplikat prüfen",
  };
  return Object.hasOwn(labels, status) ? labels[status] : "Prüfung erforderlich";
}

export function resolvedBookingSourceLabel(booking) {
  const matchedRule = booking?.matched_rule;
  if (matchedRule?.rule_label) return `Automatisch über Regel „${matchedRule.rule_label}“`;
  if (matchedRule?.rule_id) return "Automatisch über Regel";
  return "Manuell zugeordnet";
}

export function acceptSuggestionDraft(booking, current) {
  return { bookingId: booking.id, allocations: suggestionDraft(booking, current) };
}

export const conditionLabels = {
  account_id: "Konto",
  counterparty: "Gegenpartei enthält",
  sender: "Absender enthält",
  recipient: "Zahlungsempfänger enthält",
  purpose_contains: "Verwendungszweck enthält",
  direction: "Richtung",
  counterparty_account: "Gegenkonto",
  amount_min: "Mindestbetrag",
  amount_max: "Höchstbetrag",
};

export function ruleConditionDraft(rule) {
  function draft(group) {
    return {
      operator: group.operator,
      items: group.items.map((item) => {
        if (item.operator) return draft(item);
        const [field, value] = Object.entries(item)[0];
        return { field, value: String(value) };
      }),
    };
  }
  if (rule.conditions) return draft(rule.conditions);
  // Bookings prefill the editor with the individual fields.
  const items = Object.keys(conditionLabels)
    .filter((field) => String(rule[field] ?? "").trim())
    .map((field) => ({ field, value: String(rule[field]) }));
  if (!items.length) items.push({ field: "counterparty", value: "" });
  return { operator: "and", items };
}

export function ruleConditionErrors(group, accounts, path = "conditions") {
  const errors = {};
  if (!group.items.length) errors[path] = "Eine Gruppe benötigt mindestens eine Bedingung.";
  let minimum = 0;
  let maximum = Infinity;
  let maximumKey;
  group.items.forEach((item, index) => {
    const key = `${path}-${index}`;
    if (item.operator) {
      Object.assign(errors, ruleConditionErrors(item, accounts, key));
      return;
    }
    const value = item.value.trim().replace(/\s+/gu, " ");
    if (!value) {
      errors[key] = "Gib einen Wert ein oder entferne die Bedingung.";
    } else if (item.field === "account_id") {
      if (!accounts.some((a) => a.id === value && a.active !== false)) errors[key] = "Konto fehlt oder ist archiviert. Bitte ein aktives Konto wählen.";
    } else if (item.field === "direction") {
      if (!["income", "expense", "saving"].includes(value)) errors[key] = "Bitte eine Richtung wählen.";
    } else if (item.field === "amount_min" || item.field === "amount_max") {
      const amount = Number(value);
      if (!Number.isFinite(amount) || amount < 0) errors[key] = "Bitte einen Betrag ab 0 eingeben.";
      else if (item.field === "amount_min") minimum = Math.max(minimum, amount);
      else if (amount < maximum) {
        maximum = amount;
        maximumKey = key;
      }
    } else {
      const limit = item.field === "counterparty_account" ? 80 : 160;
      if (value.length > limit) errors[key] = `Bitte höchstens ${limit} Zeichen eingeben.`;
    }
  });
  if (group.operator === "and" && minimum > maximum) errors[maximumKey] = "Der Höchstbetrag muss mindestens dem Mindestbetrag entsprechen.";
  return errors;
}

function conditionPayload(group) {
  return {
    operator: group.operator,
    items: group.items.map((item) => {
      if (item.operator) return conditionPayload(item);
      const value = item.value.trim();
      return { [item.field]: item.field.startsWith("amount_") ? Number(value) : value };
    }),
  };
}

export function rulePayloadFromForm(form) {
  return {
    label: form.label.trim(),
    active: Boolean(form.active),
    priority: Number(form.priority),
    conditions: conditionPayload(form.conditions),
    allocations: form.allocations.map((row) => ({ ...row })),
  };
}

export function conflictRuleIds(booking) {
  if (booking?.status !== "unresolved" && booking?.status !== "conflict") return [];
  return Array.isArray(booking.conflicts) ? [...booking.conflicts] : [];
}

export function ruleImportMessage(result) {
  const imported = Math.max(0, Number(result?.imported) || 0);
  const skipped = Math.max(0, Number(result?.skipped_duplicates) || 0);
  const added = imported === 1 ? "1 Regel wurde ergänzt" : `${imported} Regeln wurden ergänzt`;
  if (!skipped) return `${added}.`;
  const skippedText = skipped === 1
    ? "1 identisches Duplikat wurde übersprungen"
    : `${skipped} identische Duplikate wurden übersprungen`;
  return imported ? `${added}; ${skippedText}.` : `Keine neue Regel ergänzt; ${skippedText}.`;
}

export function ruleConflictIds(rule) {
  return Array.isArray(rule?.conflict_rule_ids)
    ? rule.conflict_rule_ids.map((ruleId) => ruleId)
    : [];
}

export async function readApiResponse(response) {
  const contentType = response.headers?.get?.("Content-Type") || "";
  const mediaType = contentType.split(";", 1)[0].trim().toLowerCase();
  return mediaType === "application/json" ? response.json() : response.text();
}

function euroToCents(value) {
  const amount = Number(value);
  return Number.isFinite(amount) ? Math.round(amount * 100) : 0;
}

export function equalAllocationDraft(total, targets = []) {
  if (!targets.length) return [];
  const totalCents = Math.abs(euroToCents(total));
  const centsPerTarget = Math.floor(totalCents / targets.length);
  const remainder = totalCents - (centsPerTarget * targets.length);
  return targets.map((target, index) => ({
    target,
    amount: (centsPerTarget + (index < remainder ? 1 : 0)) / 100,
    area: null,
    category: null,
    project: null,
  }));
}

export function allocationRemaining(total, allocations = []) {
  const allocatedCents = allocations.reduce(
    (sum, allocation) => sum + euroToCents(allocation?.amount),
    0,
  );
  return (Math.abs(euroToCents(total)) - allocatedCents) / 100;
}

export function addAllocationDraftRow(total, allocations = []) {
  return equalAllocationDraft(
    total,
    [...allocations.map((row) => row.target || ""), ""],
  ).map((row, index) => {
    const current = allocations[index];
    return current ? {
      ...row,
      area: current.area ?? null,
      category: current.category ?? null,
      project: current.project ?? null,
      ...(Object.hasOwn(current, "pet_id") ? { pet_id: current.pet_id ?? null } : {}),
      ...(Object.hasOwn(current, "area_id") ? { area_id: current.area_id ?? null } : {}),
      ...(Object.hasOwn(current, "category_id") ? { category_id: current.category_id ?? null } : {}),
      ...(Object.hasOwn(current, "project_id") ? { project_id: current.project_id ?? null } : {}),
      ...(current && Object.hasOwn(current, "amount_input")
        ? { amount_input: current.amount_input }
        : {}),
    } : row;
  });
}

export function updateAllocationDraftRow(allocations = [], index, field, value) {
  return allocations.map((row, rowIndex) => {
    if (rowIndex !== index) return { ...row };
    if (field === "amount") {
      const amount = Number(String(value).trim().replace(",", "."));
      return {
        ...row,
        amount: Number.isFinite(amount) ? amount : 0,
        amount_input: String(value).trim(),
      };
    }
    return { ...row, [field]: value || null };
  });
}

export function removeAllocationDraftRow(allocations = [], index) {
  return allocations.filter((row, rowIndex) => rowIndex !== index).map((row) => ({ ...row }));
}

export function allocationSubmitState(total, allocations = [], submitting = false) {
  const remaining = allocationRemaining(total, allocations);
  const missingTarget = !allocations.length || allocations.some((row) => !row.target);
  const invalidAmount = allocations.some((row) => {
    const value = row?.amount_input ?? row?.amount;
    const amount = Number(String(value ?? "").trim().replace(",", "."));
    return !Number.isFinite(amount)
      || Math.abs(Math.round(amount * 100) - amount * 100) > 1e-7;
  });
  return {
    missingTarget,
    invalidAmount,
    remaining,
    disabled: missingTarget || invalidAmount || remaining !== 0 || submitting,
  };
}

export function allocationErrorMessage(response, body) {
  const fallback = response.status === 400
    ? "Die Aufteilung wurde nicht akzeptiert. Bitte prüfe Ziele und Centbeträge."
    : "Die Aufteilung konnte nicht gespeichert werden. Bitte versuche es erneut.";
  if (typeof body === "string") return body || fallback;
  return typeof body?.message === "string" && body.message ? body.message : fallback;
}

export function accountOwnerStatus(ownerTargets = []) {
  if (!ownerTargets.length) return "Inhaber noch nicht konfiguriert";
  return `${ownerTargets.length} Kontoinhaber`;
}

export function accountActiveStatus(active) {
  return active ? "Aktiv" : "Archiviert";
}

export function planItemFrequencyLabel(frequency) {
  const labels = {
    1: "monatlich",
    2: "alle 2 Monate",
    3: "vierteljährlich",
    6: "halbjährlich",
    12: "jährlich",
  };
  return labels[frequency] || "einmalig";
}

export function planItemStatus(active) {
  return active ? "Aktiv" : "Archiviert";
}

export function fetchWithHomeAssistantAuth(hass, path, options = {}) {
  if (typeof hass?.fetchWithAuth !== "function") {
    throw new Error("Die Home-Assistant-Anmeldung ist noch nicht bereit.");
  }
  return hass.fetchWithAuth(path, options);
}
