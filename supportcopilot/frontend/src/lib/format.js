// Presentation helpers to turn raw backend action/args into admin-friendly text.

// "reactivate_account" -> "Reactivate account"; "issue_refund" -> "Issue refund"
export function humanizeAction(action) {
  if (!action) return "Action";
  return action
    .replace(/_/g, " ")
    .replace(/^\w/, (c) => c.toUpperCase());
}

// "new_plan" -> "New plan"; "confirm_reason" -> "Confirm reason"
export function humanizeKey(key) {
  return key
    .replace(/_/g, " ")
    .replace(/^\w/, (c) => c.toUpperCase());
}

// Format a single arg value by heuristics: money for amount-like keys,
// plain string otherwise. Returns a string.
export function formatValue(key, value) {
  if (value === null || value === undefined || value === "") return "—";
  const k = key.toLowerCase();
  if ((k.includes("amount") || k.includes("price") || k.includes("charge")) && !isNaN(Number(value))) {
    return `$${Number(value).toFixed(2)}`;
  }
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

// Turn an args object into an ordered list of {label, value} rows.
export function argRows(args) {
  if (!args || typeof args !== "object") return [];
  return Object.entries(args).map(([k, v]) => ({
    label: humanizeKey(k),
    value: formatValue(k, v),
  }));
}
