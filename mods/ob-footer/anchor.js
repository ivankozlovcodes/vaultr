// anchor.js: where the footer's Machines menu opens (above the trigger button, not over the footer bar).
// Pure: no Herdr or kit imports, so test/test_ob_footer.py can run it through node.

// Matches kit/kit.js:openMenu height calculation.
export function menuHeight(items, title = null) {
  const rows = (items ?? []).filter(Boolean);
  const h = rows.reduce((n, it) => n + (it.separator ? 9 : 30), 10) + (title ? 26 : 0);
  return Math.min(h, 560);
}

// bounds: the trigger button's box in window pixels ({ x, y, width, height }), from on_mouse_down.
// Returns the menu's top-left in window pixels directly above the button, clamped inside the window.
// Returns null when bounds or height are missing/invalid so the caller falls back cleanly.
export function menuAboveAnchor(bounds, height, gap = 8) {
  if (!bounds || !Number.isFinite(bounds.x) || !Number.isFinite(bounds.y) || !Number.isFinite(height)) return null;
  const g = Number.isFinite(gap) ? gap : 8;
  return {
    x: Math.max(4, Math.round(bounds.x)),
    y: Math.max(8, Math.round(bounds.y - height - g)),
  };
}
