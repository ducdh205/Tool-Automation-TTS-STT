import type { Settings, VbeeHealth } from "./api";

export type VbeeLevel = "ok" | "warn" | "bad" | "off";
export interface VbeeState { connected: boolean; level: VbeeLevel; label: string }

const WEEK_S = 7 * 86400;

function day(unix: number): string {
  const d = new Date(unix * 1000);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(d.getDate())}/${two(d.getMonth() + 1)}/${d.getFullYear()}`;
}

/** What the page says about the Vbee connection; `connected` = generate / verify / pick voices may go ahead. */
export function vbeeState(settings: Pick<Settings, "vbee_token_set" | "vbee_token_exp">, health: VbeeHealth | undefined,
  now = Date.now() / 1000): VbeeState {
  if (!settings.vbee_token_set) return { connected: false, level: "bad", label: "Chưa kết nối Vbee" };
  const exp = settings.vbee_token_exp ?? health?.token_exp ?? null;
  if (exp !== null && exp <= now) return { connected: false, level: "bad", label: "Token hết hạn" };
  if (health?.ok === false) return { connected: false, level: "bad", label: health.message || "Chưa kết nối Vbee" };
  if (!health || health.ok === null) return { connected: true, level: "off", label: "Đang kiểm tra kết nối…" };
  const label = exp === null ? "Đã kết nối" : `Đã kết nối · hết hạn ${day(exp)}`;
  return { connected: true, level: exp !== null && exp - now < WEEK_S ? "warn" : "ok", label };
}
