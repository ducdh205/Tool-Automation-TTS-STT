import type { AppResult, AppStatus, HumanCheck, Item, Round } from "./api";

/** One color per verdict, shared by the filter chips and the table badges. */
export const STATUS_CLASS: Record<string, string> = {
  "Chờ": "st-pending", "Không áp dụng": "st-skip", "Đã sinh audio": "st-gen",
  "Đạt": "st-pass", "Audio không đạt": "st-fail", "Cần nghe lại": "st-review", "Lỗi": "st-error",
  "Đúng": "st-pass", "Sai": "st-fail", "Lỗi thao tác": "st-error",
  "R2 Đạt": "st-pass", "R2 Audio không đạt": "st-fail", "R2 Cần nghe lại": "st-review",
};

export const VERIFY_CLASS: Record<string, string> = {
  "Đạt": "st-pass", "Không đạt": "st-fail", "Cần nghe lại": "st-review", "Chưa": "st-pending",
};

export const APP_STATUSES: AppStatus[] = ["Chờ", "Đúng", "Sai", "Lỗi thao tác"];

/** Filter chip for the wrong cases nobody has listened to yet. */
export const HUMAN_PENDING = "Chưa human check";

/** Filter chip and label for step 2 rows Block 1 has not approved yet. */
export const NOT_APPROVED = "Chưa qua bước 1";

/** Step 1 filter chips on the Round 2 verdict. */
export const R2_FILTERS = ["R2 Đạt", "R2 Audio không đạt", "R2 Cần nghe lại"] as const;

/** Block 1 verdict of a round: Round 1 is the row's status, Round 2 its rules-scored status (null = not scored). */
export function roundStatus(it: Item, round: Round): string | null {
  return round === 1 ? it.status : it.r2_status ?? null;
}

/** Block 1 approved the row for step 2: the set's round passed it, or a person listened and said Đúng. */
export function step2Approved(it: Item, round: Round): boolean {
  return roundStatus(it, round) === "Đạt" || it.human_check === "Đúng";
}

/** A person may confirm or overturn only a failed verdict: the app's in step 2 (`ar` given), else the set's round
 *  in step 1 — or a row already judged, so the answer can still be changed after a round switch. */
export function canHumanCheck(it: Item, ar?: AppResult, round: Round = 1): boolean {
  if (ar) return ar.status === "Sai";
  const st = roundStatus(it, round);
  return st === "Audio không đạt" || st === "Cần nghe lại" || !!it.human_check;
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
