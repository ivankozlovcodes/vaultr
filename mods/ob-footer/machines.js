// machines.js: which machine a panel shows. Pure (no Herdr imports), so tests run it under node.
//
// A panel has a machine mode ("follow", "local" or "remote:<name>"), a list of machines it may show (the configured
// list, or every remote plus "local"), and picks one: null means this computer.

// A stored machine mode, or "follow" for anything else.
export function normMachineMode(v) {
  if (v === "follow" || v === "local") return v;
  if (typeof v === "string" && v.startsWith("remote:") && v.length > 7) return v;
  return "follow";
}

// A configured machine list without blanks and repeats; null when it is not a list or holds nothing.
export function normMachinesList(raw) {
  if (!Array.isArray(raw)) return null;
  const out = [];
  const seen = new Set();
  for (const x of raw) {
    const s = String(x ?? "").trim();
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out.length ? out : null;
}

// The machines a panel may show: the configured list, else every remote and then "local".
export function allowedMachines(remotes, configured) {
  const cfg = normMachinesList(configured);
  if (cfg) return cfg;
  const list = Array.isArray(remotes) ? remotes.filter(Boolean) : [];
  return [...list, "local"];
}

// The machine to show (null: this computer). An explicit mode wins when its machine is allowed; "follow" takes the
// focused pane's machine, then the space's, then the first allowed one. With no focused or space machine, that is
// this computer; a panel that passes preferRemote takes the first allowed remote machine instead.
export function pickMachine({ mode = "follow", allowed = [], focusedMachine = null, spaceMachine = null, preferRemote = false } = {}) {
  if (!allowed.length) return null;
  const has = (id) => allowed.includes(id);
  const toTarget = (id) => (id === "local" ? null : id);
  if (mode === "local" && has("local")) return null;
  if (typeof mode === "string" && mode.startsWith("remote:")) {
    const name = mode.slice(7);
    if (has(name)) return name;
  }
  const fm = focusedMachine ?? (preferRemote ? null : "local");
  if (fm && has(fm)) return toTarget(fm);
  const sm = spaceMachine ?? (preferRemote ? null : "local");
  if (sm && has(sm)) return toTarget(sm);
  if (preferRemote) {
    const firstRemote = allowed.find((id) => id !== "local");
    if (firstRemote) return firstRemote;
  }
  return toTarget(allowed[0]);
}
