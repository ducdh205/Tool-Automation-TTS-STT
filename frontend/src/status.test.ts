import { canHumanCheck, humanCheckOf, roundStatus, step2Approved, withHumanCheck } from "./status";
import type { AppResult, Item } from "./api";

const item = (status: Item["status"], human_check: Item["human_check"] = null) => ({ status, human_check }) as Item;
const result = (status: AppResult["status"], human_check: AppResult["human_check"] = null) =>
  ({ status, human_check }) as AppResult;

it("only failed verdicts can be human checked", () => {
  expect(canHumanCheck(item("Audio không đạt"))).toBe(true);
  expect(canHumanCheck(item("Cần nghe lại"))).toBe(true);
  expect(canHumanCheck(item("Đạt"))).toBe(false);
  expect(canHumanCheck(item("Audio không đạt"), result("Đúng"))).toBe(false);
  expect(canHumanCheck(item("Đạt"), result("Sai"))).toBe(true);
  expect(canHumanCheck(item("Đạt"), result("Lỗi thao tác"))).toBe(false);
});

it("reads the check from the app result in step 2", () => {
  expect(humanCheckOf(item("Audio không đạt", "Đúng"))).toBe("Đúng");
  expect(humanCheckOf(item("Audio không đạt", "Đúng"), result("Sai"))).toBe(null);
  expect(humanCheckOf(item("Đạt"), result("Sai", "Sai"))).toBe("Sai");
});

it("applies a human check answer only to the run still shown", () => {
  const r = (run: number, human_check: AppResult["human_check"]) =>
    ({ id: 10 + run, app_run_id: run, item_id: 1, status: "Sai", human_check }) as AppResult;
  const shown = new Map([[1, r(2, null)]]);
  expect(withHumanCheck(shown, r(1, "Đúng"), 2)).toBe(shown); // answer of a run switched away from
  expect(withHumanCheck(shown, r(2, "Đúng"), 2).get(1)?.human_check).toBe("Đúng");
  expect(shown.get(1)?.human_check).toBe(null);
});

it("only rows Block 1 approved go to step 2", () => {
  expect(step2Approved(item("Đạt"), 1)).toBe(true);
  expect(step2Approved(item("Audio không đạt", "Đúng"), 1)).toBe(true);
  expect(step2Approved(item("Cần nghe lại", "Sai"), 1)).toBe(false);
  expect(step2Approved(item("Đã sinh audio"), 1)).toBe(false);
});

it("step 2 approval follows the set's round", () => {
  const row = (status: Item["status"], r2: Item["r2_status"], human_check: Item["human_check"] = null) =>
    ({ status, r2_status: r2, human_check }) as Item;
  expect(step2Approved(row("Audio không đạt", "Đạt"), 2)).toBe(true);
  expect(step2Approved(row("Audio không đạt", "Đạt"), 1)).toBe(false);
  expect(step2Approved(row("Đạt", "Audio không đạt"), 1)).toBe(true);
  expect(step2Approved(row("Audio không đạt", "Audio không đạt", "Đúng"), 2)).toBe(true);
  expect(roundStatus(row("Đạt", null), 2)).toBe(null);
  expect(roundStatus(row("Đạt", null), 1)).toBe("Đạt");
});

it("step 1 human check follows the set's round", () => {
  const row = (status: Item["status"], r2: Item["r2_status"], human_check: Item["human_check"] = null) =>
    ({ status, r2_status: r2, human_check }) as Item;
  expect(canHumanCheck(row("Audio không đạt", "Đạt"), undefined, 2)).toBe(false);
  expect(canHumanCheck(row("Audio không đạt", "Đạt"), undefined, 1)).toBe(true);
  expect(canHumanCheck(row("Đạt", "Cần nghe lại"), undefined, 2)).toBe(true);
  expect(canHumanCheck(row("Đạt", "Đạt", "Đúng"), undefined, 2)).toBe(true); // already judged: can be changed
});
