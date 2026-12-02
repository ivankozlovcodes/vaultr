// Pure Vaultr appearance/UI settings rules (shared("ob.settings")). No Herdr imports, so tests run it under node.

// Whether the Vaultr logo is shown in the Herdr app UI. Default: true (shown unless explicitly disabled).
export function showLogoOn(s) {
  return s?.showLogo !== false;
}

// Return a new settings object with showLogo updated, keeping all other keys (e.g. windowButtons) intact.
export function patchShowLogo(s, on) {
  const base = s && typeof s === "object" && !Array.isArray(s) ? s : {};
  return { ...base, showLogo: Boolean(on) };
}
