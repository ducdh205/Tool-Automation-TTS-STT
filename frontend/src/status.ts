import type { AppResult, AppStatus, HumanCheck, Item } from "./api";

/** One color per verdict, shared by the filter chips and the table badges. */
export const STATUS_CLASS: Record<string, string> = {
  "Chờ": "st-pending", "Không áp dụng": "st-skip", "Đã sinh audio": "st-gen",
  "Đạt": "st-pass", "Audio không đạt": "st-fail", "Cần nghe lại": "st-review", "Lỗi": "st-error",
  "Đúng": "st-pass", "Sai": "st-fail", "Lỗi thao tác": "st-error",
};

export const VERIFY_CLASS: Record<string, string> = {
  "Đạt": "st-pass", "Không đạt": "st-fail", "Cần nghe lại": "st-review", "Chưa": "st-pending",
};

export const APP_STATUSES: AppStatus[] = ["Chờ", "Đúng", "Sai", "Lỗi thao tác"];

/** Filter chip for the wrong cases nobody has listened to yet. */
export const HUMAN_PENDING = "Chưa human check";

/** A person may confirm or overturn only a failed verdict: the app's in step 2 (`ar` given), else Block 1's. */
export function canHumanCheck(it: Item, ar?: AppResult): boolean {
  if (ar) return ar.status === "Sai";
  return it.status === "Audio không đạt" || it.status === "Cần nghe lại";
}

/** The shown run's results with ``updated`` in place; unchanged when the user switched to another run meanwhile. */
export function withHumanCheck(shown: Map<number, AppResult>, updated: AppResult, shownRunId: number | null): Map<number, AppResult> {
  if (updated.app_run_id !== shownRunId) return shown;
  return new Map(shown).set(updated.item_id, updated);
}

export function humanCheckOf(it: Item, ar?: AppResult): HumanCheck | null {
  return (ar ? ar.human_check : it.human_check) ?? null;
}

/** Share of the scored cases that came out right (null before anything was scored). */
export function passRate(ok: number, bad: number): number | null {
  return ok + bad ? ok / (ok + bad) : null;
}
