// ob-status layout sizing, pure (no Herdr or kit imports so unit tests run it under node).
// Chooses the widest non-clipping representation for the measured logical bar width,
// keeping trailing high-priority badges (scanner alert, zoom reset) always visible.

const CHAR_W = 7;

function textW(s) {
  return Math.ceil(String(s ?? "").length * CHAR_W);
}

function logoWidth(mode) {
  if (mode === "full") return 10 + 14 + 6 + textW("Vaultr");
  if (mode === "icon") return 10 + 14;
  return 0;
}

function agentsWidth(mode, present, counts, labels) {
  if (!present.length) return mode === "compact" ? textW("0") : textW("0 active");
  if (mode === "compact") {
    const chips = present.reduce((sum, s) => sum + 10 + 4 + textW(String(counts[s] ?? 0)), 0);
    return 8 + chips + 8 * (present.length - 1);
  }
  const chips = present.reduce((sum, s) => sum + 10 + 5 + textW(labels[s] ?? String(counts[s] ?? 0)), 0);
  return 12 + chips + 12 * (present.length - 1);
}

export function statusLayout({
  width = 0,
  zoom = 1,
  logoShown = true,
  present = [],
  counts = {},
  labels = {},
  hasAlert = false,
  zoomPct = 100,
} = {}) {
  const safeZoom = Number(zoom) > 0 ? Number(zoom) : 1;
  const avail = Number(width) > 0 ? Number(width) / safeZoom : 0;
  const alertW = hasAlert ? 12 : 0;
  const zoomW = zoomPct !== 100 ? 8 + textW(`${zoomPct}%`) : 0;
  const rightItems = 1 + (hasAlert ? 1 : 0) + (zoomW > 0 ? 1 : 0);

  const build = (logoMode, agentsMode, tight) => {
    const padX = tight ? 8 : 12;
    const rootGap = tight ? 8 : 14;
    const rightGap = tight ? 8 : 14;
    const lw = logoWidth(logoMode);
    const aw = agentsWidth(agentsMode, present, counts, labels);
    const rw = aw + alertW + zoomW + rightGap * (rightItems - 1);
    const estimatedWidth = padX * 2 + (lw > 0 ? lw + rootGap : 0) + rw;
    return {
      logoMode,
      agentsMode,
      tight,
      padX,
      rootGap,
      rightGap,
      agentsPadX: agentsMode === "compact" ? 4 : 6,
      agentsGap: agentsMode === "compact" ? 8 : 12,
      itemGap: agentsMode === "compact" ? 4 : 5,
      estimatedWidth,
      avail,
    };
  };

  const baseLogo = logoShown ? "full" : "none";
  const tiers = present.length > 0
    ? [
      build(baseLogo, "full", false),
      build(baseLogo, "compact", true),
      ...(logoShown ? [build("icon", "compact", true), build("none", "compact", true)] : []),
    ]
    : [
      build(baseLogo, "full", false),
      build(baseLogo, "full", true),
      ...(logoShown ? [build("icon", "full", true), build("none", "full", true)] : []),
      build("none", "compact", true),
    ];

  if (avail <= 0) return tiers[0];
  return tiers.find((tier) => tier.estimatedWidth <= avail) ?? tiers[tiers.length - 1];
}
