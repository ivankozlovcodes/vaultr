// The Appearance tab: toggles Vaultr UI chrome options stored in shared("ob.settings").
// Commands (ob-settings.<cmd>): logo:on  logo:off  logo:toggle
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { S, icon, alpha, isLogoShown, setLogoShown } from "./kit.js";

export function init(host) {
  host.state.appearance = {};
}

export function command(_host, verb, arg, cx) {
  if (verb !== "logo") return false;
  if (arg === "on") setLogoShown(true);
  else if (arg === "off") setLogoShown(false);
  else if (arg === "toggle") setLogoShown(!isLogoShown());
  else return false;
  cx?.notify?.();
  return true;
}

export function render(_host, t, cx) {
  const on = isLogoShown();
  const toggle = () => {
    setLogoShown(!on);
    cx.notify();
  };
  return v_flex().w_full().gap(16)
    .child(h_flex().id("ap-logo-row").w_full().p(14).gap(14).items_center().rounded(S.radiusLg)
      .bg(t.raised).border_1().border_color(t.border)
      .child(h_flex().size(36).flex_none().items_center().justify_center().rounded(S.radius).bg(t.chrome)
        .child(icon("vaultr", 22, on ? t.foreground : t.dim)))
      .child(v_flex().flex_1().min_w(0).gap(2)
        .child(div().text_size(S.text).font_semibold().text_color(t.foreground).child("Show Vaultr logo"))
        .child(div().text_size(S.textSm).text_color(t.muted).child("Display the Vaultr logo in the bottom status bar.")))
      .child(h_flex().id("ap-logo-toggle").h(28).px(12).flex_none().items_center().justify_center().rounded(S.radius).cursor_pointer()
        .text_size(S.textSm).font_medium()
        .when(on, (e) => e.bg(t.accent).text_color(t.accent_foreground))
        .when(!on, (e) => e.bg(alpha(t.border, 0.5)).text_color(t.muted).hover((s) => s.bg(t.hover).text_color(t.foreground)))
        .on_click(toggle)
        .child(on ? "On" : "Off")));
}
