import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import App from "./App";
import { api, type Item, type Settings } from "./api";

vi.mock("./ws", () => ({ connectEvents: () => () => {} }));

const settings: Settings = {
  voice: "voice-1", voice_trung: "voice-t", voice_nam: "voice-n", wer_threshold: 0, stt_timeout_s: 30, reject_warn_ratio: 0.1,
  voice_speed: 1, wyoming_host: "localhost", wyoming_port: 10300, wyoming_cmd: [], port: 8765,
};

afterEach(() => vi.restoreAllMocks());

it("edits run settings from the action bar and saves MER as a ratio", async () => {
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  vi.spyOn(api, "sets").mockResolvedValue([]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: false, wyoming_error: null, gpu: false, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "voices").mockResolvedValue([{ id: "voice-2", label: "Giọng thử — Nữ · Bắc · Tự nhiên" }]);
  const save = vi.spyOn(api, "saveSettings").mockImplementation(async (values) => values);

  render(<App />);
  const bar = screen.getAllByRole("button", { name: "Nạp file" })[0].closest(".runbar") as HTMLElement;
  const controls = within(bar);
  // The bar shows the settings in effect; editing happens in one panel behind that summary.
  const trigger = await controls.findByRole("button", { name: /voice-1 \/ voice-t \/ voice-n · MER ≤ 0% · 30s/ });
  expect(controls.queryByRole("combobox", { name: "Miền Bắc" })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Cài đặt$/ })).toBeNull();
  fireEvent.click(trigger);
  const panel = within(controls.getByRole("dialog", { name: "Cài đặt chạy" }));
  const voice = panel.getByRole("combobox", { name: "Miền Bắc" });
  expect((panel.getByRole("combobox", { name: "Miền Trung" }) as HTMLSelectElement).value).toBe("voice-t");
  fireEvent.focus(voice);
  await within(voice).findByRole("option", { name: /Giọng thử/ });
  fireEvent.change(panel.getByRole("combobox", { name: "Miền Nam" }), { target: { value: "voice-2" } });
  fireEvent.change(voice, { target: { value: "voice-2" } });
  expect(trigger.textContent).toContain("voice-2");
  expect(trigger.textContent).toContain("chưa lưu");

  const info = panel.getByRole("button", { name: "Cách chấm MER và CER" });
  fireEvent.click(info);
  expect(panel.getByRole("dialog", { name: "Cách chấm MER và CER" }).textContent).toContain("chỉ để tham khảo");
  fireEvent.click(info);
  expect(panel.queryByRole("dialog", { name: "Cách chấm MER và CER" })).toBeNull();

  const wer = panel.getByRole("spinbutton", { name: /Ngưỡng MER/ });
  expect((wer as HTMLInputElement).value).toBe("0");
  expect(panel.getByText("0% là khớp hoàn toàn")).toBeTruthy();
  fireEvent.change(wer, { target: { value: "25" } });
  fireEvent.change(panel.getByRole("spinbutton", { name: "Thời gian chờ STT (giây)" }), { target: { value: "45" } });
  const reject = panel.getByRole("spinbutton", { name: /Cảnh báo khi tỉ lệ loại/ });
  expect((reject as HTMLInputElement).value).toBe("10");
  fireEvent.change(reject, { target: { value: "20" } });
  const speed = panel.getByRole("slider", { name: "Tốc độ giọng (x)" });
  expect((speed as HTMLInputElement).value).toBe("1");
  // Out-of-range speeds are blocked by the input itself (the browser refuses to submit).
  expect([speed.getAttribute("min"), speed.getAttribute("max")]).toEqual(["0.7", "1.3"]);
  fireEvent.change(speed, { target: { value: "1.2" } });
  fireEvent.click(panel.getByRole("button", { name: "Lưu cài đặt" }));

  await waitFor(() => expect(save).toHaveBeenCalledWith({
    ...settings, voice: "voice-2", voice_nam: "voice-2", voice_speed: 1.2, wer_threshold: 0.25, stt_timeout_s: 45,
    reject_warn_ratio: 0.2,
  }));
  expect(trigger.textContent).toContain("1.2x");
  // Saved: the panel closes and the summary shows the new values.
  await waitFor(() => expect(controls.queryByRole("dialog", { name: "Cài đặt chạy" })).toBeNull());
  expect(trigger.textContent).toContain("MER ≤ 25% · 45s");
  expect(trigger.textContent).not.toContain("chưa lưu");
});

it("asks before saving settings whether to wipe the progress of existing sets", async () => {
  const mk = (id: number, name: string) => ({ id, name, source_file: "f.xlsx", sheets: ["S1"], voice: null,
    created_at: "", summary: { "Chờ": 1 } });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  const sets = vi.spyOn(api, "sets").mockResolvedValue([mk(2, "Bộ B"), mk(1, "Bộ A")]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "voices").mockResolvedValue([]);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  vi.spyOn(api, "items").mockResolvedValue([]);
  const save = vi.spyOn(api, "saveSettings").mockImplementation(async (values) => values);
  const reset = vi.spyOn(api, "resetProgress").mockResolvedValue({ ok: true, items: 2 });
  const del = vi.spyOn(api, "deleteSet");

  render(<App />);
  const bar = (await screen.findAllByRole("button", { name: "Nạp file" }))[0].closest(".runbar") as HTMLElement;
  const trigger = await within(bar).findByRole("button", { name: /MER ≤ 0%/ });
  await screen.findByRole("button", { name: "Xóa bộ Bộ B" });
  fireEvent.click(trigger);
  const panel = within(within(bar).getByRole("dialog", { name: "Cài đặt chạy" }));
  const timeout = panel.getByRole("spinbutton", { name: "Thời gian chờ STT (giây)" });

  // Cancel: nothing is saved or deleted.
  fireEvent.change(timeout, { target: { value: "45" } });
  fireEvent.click(panel.getByRole("button", { name: "Lưu cài đặt" }));
  const ask = within(screen.getByRole("alertdialog", { name: "Xóa tiến trình cũ?" }));
  expect(ask.getByText(/2 bộ audio/)).toBeTruthy();
  fireEvent.click(ask.getByRole("button", { name: "Hủy" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(save).not.toHaveBeenCalled();

  // Accept: settings are saved, then progress is wiped; the sets and their rows stay.
  fireEvent.click(panel.getByRole("button", { name: "Lưu cài đặt" }));
  const reloads = sets.mock.calls.length;
  fireEvent.click(screen.getByRole("button", { name: "Lưu & xóa tiến trình" }));
  await waitFor(() => expect(save).toHaveBeenCalledWith({ ...settings, stt_timeout_s: 45 }));
  await waitFor(() => expect(reset).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(sets.mock.calls.length).toBeGreaterThan(reloads));
  expect(del).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Xóa bộ Bộ B" })).toBeTruthy();
});

it("deletes the open audio set and opens the next one", async () => {
  const mk = (id: number, name: string) => ({ id, name, source_file: "f.xlsx", sheets: ["S1"], voice: null,
    created_at: "", summary: { "Chờ": 1 } });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  const sets = vi.spyOn(api, "sets").mockResolvedValue([mk(2, "Bộ B"), mk(1, "Bộ A")]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  const items = vi.spyOn(api, "items").mockResolvedValue([]);
  const del = vi.spyOn(api, "deleteSet").mockResolvedValue({ ok: true });
  vi.spyOn(window, "confirm").mockReturnValue(true);

  render(<App />);
  await waitFor(() => expect(items).toHaveBeenCalledWith(2));
  sets.mockResolvedValue([mk(1, "Bộ A")]);
  fireEvent.click(await screen.findByRole("button", { name: "Xóa bộ Bộ B" }));

  await waitFor(() => expect(del).toHaveBeenCalledWith(2));
  await waitFor(() => expect(items).toHaveBeenCalledWith(1));
  expect(screen.queryByText("Bộ B")).toBeNull();
});

it("clears all data and leaves no set open", async () => {
  const mk = (id: number, name: string) => ({ id, name, source_file: "f.xlsx", sheets: ["S1"], voice: null,
    created_at: "", summary: { "Chờ": 1 } });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  const sets = vi.spyOn(api, "sets").mockResolvedValue([mk(2, "Bộ B"), mk(1, "Bộ A")]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  const items = vi.spyOn(api, "items").mockResolvedValue([]);
  const clear = vi.spyOn(api, "clearAllData").mockResolvedValue({ ok: true, sets: 2 });
  vi.spyOn(window, "confirm").mockReturnValue(true);

  render(<App />);
  await waitFor(() => expect(items).toHaveBeenCalledWith(2));
  sets.mockResolvedValue([]);
  fireEvent.click(await screen.findByRole("button", { name: "Xóa toàn bộ dữ liệu" }));

  await waitFor(() => expect(clear).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Xóa bộ Bộ B" })).toBeNull());
  expect(screen.queryByText("Bộ A")).toBeNull();
  expect(await screen.findByText(/Đã xóa toàn bộ dữ liệu/)).toBeTruthy();
});

it("opens the imported audio set and warns about sentences without audio", async () => {
  const mk = (id: number, name: string) => ({ id, name, source_file: "f.xlsx", sheets: ["S1"], voice: null,
    created_at: "", summary: { "Chờ": 1 } });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  const sets = vi.spyOn(api, "sets").mockResolvedValue([mk(2, "Bộ B")]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  const items = vi.spyOn(api, "items").mockResolvedValue([]);
  const imp = vi.spyOn(api, "importSet").mockResolvedValue({ id: 9, missing_audio: 2 });

  const { container } = render(<App />);
  await waitFor(() => expect(items).toHaveBeenCalledWith(2));
  sets.mockResolvedValue([mk(9, "Bộ mới"), mk(2, "Bộ B")]);
  const file = new File(["x"], "bo.zip");
  fireEvent.change(container.querySelector('input[type="file"][accept=".zip"]') as HTMLInputElement,
    { target: { files: [file] } });

  await waitFor(() => expect(imp).toHaveBeenCalledWith(file));
  await waitFor(() => expect(items).toHaveBeenCalledWith(9));
  expect(await screen.findByText(/2 câu thiếu audio/)).toBeTruthy();
});

it("exports a set from the sidebar", async () => {
  const mk = (id: number, name: string) => ({ id, name, source_file: "f.xlsx", sheets: ["S1"], voice: null,
    created_at: "", summary: { "Chờ": 1 } });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "sets").mockResolvedValue([mk(2, "Bộ B")]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  vi.spyOn(api, "items").mockResolvedValue([]);
  const exp = vi.spyOn(api, "exportSet").mockResolvedValue();

  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Xuất bộ Bộ B" }));
  await waitFor(() => expect(exp).toHaveBeenCalledWith(2));
});

it("saves a human check and filters the wrong rows nobody checked yet", async () => {
  const mkSet = { id: 2, name: "Bộ B", source_file: "f.xlsx", sheets: ["S1"], voice: null, created_at: "",
    summary: { "Audio không đạt": 2, "Đạt": 1 } };
  const row = (i: number, status: Item["status"]): Item => ({
    id: i, audio_set_id: 2, sheet: "S1", tc_id: `TC-${i}`, turn: "1", feature: "", priority: "", region: "",
    speaker: "", expected: "", source_row: 5 + i, text_raw: `câu ${i}`, text_tts: `câu ${i}`, skip_reason: null,
    enabled: 1, status, audio_path: `${i}.wav`, attempts: 1, ref_text: "x", wer: 1, cer: 1, ops: [], error: null,
    verify: "Chưa", human_check: null, r2_status: status as Item["r2_status"],
  });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  vi.spyOn(api, "sets").mockResolvedValue([mkSet]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  vi.spyOn(api, "items").mockResolvedValue([row(1, "Audio không đạt"), row(2, "Audio không đạt"), row(3, "Đạt")]);
  const check = vi.spyOn(api, "humanCheckItem").mockResolvedValue({ ...row(1, "Audio không đạt"), human_check: "Đúng" });

  // jsdom has no layout: give the table's scroll box a size so the virtualized rows render
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(1200);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width: 1200, height: 600 } as DOMRect);
  render(<App />);
  fireEvent.change(await screen.findByLabelText("Human check TC-1"), { target: { value: "Đúng" } });
  await waitFor(() => expect(check).toHaveBeenCalledWith(1, "Đúng"));

  fireEvent.click(await screen.findByRole("button", { name: /Chưa human check/ }));
  await waitFor(() => expect(screen.queryByText("TC-1")).toBeNull());
  expect(screen.getByText("TC-2")).toBeTruthy();
  expect(screen.queryByText("TC-3")).toBeNull();
});

it("step 2 locks the rows Block 1 has not approved and filters them", async () => {
  const mkSet = { id: 2, name: "Bộ B", source_file: "f.xlsx", sheets: ["S1"], voice: null, created_at: "",
    summary: { "Cần nghe lại": 1, "Đạt": 1 } };
  const row = (i: number, status: Item["status"], human_check: Item["human_check"] = null): Item => ({
    id: i, audio_set_id: 2, sheet: "S1", tc_id: `TC-${i}`, turn: "1", feature: "", priority: "", region: "",
    speaker: "", expected: "", source_row: 5 + i, text_raw: `câu ${i}`, text_tts: `câu ${i}`, skip_reason: null,
    enabled: 1, status, audio_path: `${i}.wav`, attempts: 1, ref_text: "x", wer: 0, cer: 0, ops: [], error: null,
    verify: status === "Đạt" ? "Đạt" : "Cần nghe lại", human_check, r2_status: status as Item["r2_status"],
  });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  vi.spyOn(api, "sets").mockResolvedValue([mkSet]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  const items = vi.spyOn(api, "items").mockResolvedValue([row(1, "Cần nghe lại", "Sai")]);

  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(1200);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width: 1200, height: 600 } as DOMRect);
  const first = render(<App />);
  await screen.findByText("TC-1");
  // nothing approved yet: step 2 still opens (old runs stay reachable), only running is blocked
  expect((screen.getByText("Bước 2 — Test app").closest("button") as HTMLButtonElement).disabled).toBe(false);
  first.unmount();

  items.mockResolvedValue([row(0, "Đạt"), row(1, "Cần nghe lại", "Sai")]);
  render(<App />);
  await screen.findByText("TC-1");
  fireEvent.click(screen.getByText("Bước 2 — Test app"));
  await waitFor(() => expect((screen.getByLabelText("Chọn TC-1") as HTMLInputElement).disabled).toBe(true));
  expect((screen.getByLabelText("Chọn TC-0") as HTMLInputElement).disabled).toBe(false);

  const chip = screen.getByRole("button", { name: /Chưa qua bước 1/ });
  expect(chip.textContent).toContain("1");
  fireEvent.click(chip);
  await waitFor(() => expect(screen.queryByText("TC-0")).toBeNull());
  expect(screen.getByText("TC-1")).toBeTruthy();
});

it("step 1: picks the round for step 2, filters on Round 2 and reports a rules save", async () => {
  const mkSet = { id: 2, name: "Bộ B", source_file: "f.xlsx", sheets: ["S1"], voice: null, created_at: "",
    summary: { "Audio không đạt": 1, "Đạt": 1 }, step2_round: 2 as const };
  const row = (i: number, status: Item["status"], r2: Item["r2_status"]): Item => ({
    id: i, audio_set_id: 2, sheet: "S1", tc_id: `TC-${i}`, turn: "1", feature: "", priority: "", region: "",
    speaker: "", expected: "", source_row: 5 + i, text_raw: `câu ${i}`, text_tts: `câu ${i}`, skip_reason: null,
    enabled: 1, status, audio_path: `${i}.wav`, attempts: 1, ref_text: "x", wer: 0, cer: 0, ops: [], error: null,
    verify: status === "Đạt" ? "Đạt" : "Không đạt", human_check: null, r2_status: r2, r2_wer: 0, r2_ops: [],
  });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  const sets = vi.spyOn(api, "sets").mockResolvedValue([mkSet]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  const items = vi.spyOn(api, "items").mockResolvedValue([row(0, "Đạt", "Đạt"), row(1, "Audio không đạt", "Đạt"),
    row(2, "Audio không đạt", "Audio không đạt")]);
  const setRound = vi.spyOn(api, "setStep2Round").mockResolvedValue({ ...mkSet, step2_round: 1 });
  vi.spyOn(api, "rules").mockResolvedValue({ equivalents: { nha: "nhé" }, ignore: [] });
  vi.spyOn(api, "saveRules").mockResolvedValue({ rules: { equivalents: { nha: "nhé" }, ignore: [] }, changed: 4 });
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(1200);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width: 1200, height: 600 } as DOMRect);

  render(<App />);
  await screen.findByText("TC-2");
  // pass rate of each round, next to the title
  expect(screen.getByText("Đạt R1").closest(".kpi")?.textContent).toContain("33,3%");
  expect(screen.getByText("Đạt R2").closest(".kpi")?.textContent).toContain("66,7%");

  fireEvent.click(screen.getByRole("button", { name: /R2 Đạt/ }));
  await waitFor(() => expect(screen.queryByText("TC-2")).toBeNull());
  expect(screen.getByText("TC-1")).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Round sang Bước 2"), { target: { value: "1" } });
  await waitFor(() => expect(setRound).toHaveBeenCalledWith(2, 1));
  expect((screen.getByLabelText("Round sang Bước 2") as HTMLSelectElement).value).toBe("1");

  fireEvent.click(screen.getByText("Rules"));
  await screen.findByDisplayValue("nha");
  items.mockClear();
  sets.mockClear();
  fireEvent.click(screen.getByText("Lưu"));
  expect(await screen.findByText("Đã lưu rules · Round 2 chấm lại: 4 câu đổi trạng thái")).toBeTruthy();
  await waitFor(() => expect(items).toHaveBeenCalledWith(2));
  await waitFor(() => expect(sets).toHaveBeenCalled()); // every set's Round 2 changed, not only the open one
});

it("a new MER threshold alone saves without wiping progress and reloads the re-scored rows", async () => {
  const mk = (id: number, name: string) => ({ id, name, source_file: "f.xlsx", sheets: ["S1"], voice: null,
    created_at: "", summary: { "Chờ": 1 } });
  vi.spyOn(api, "profiles").mockResolvedValue([]);
  vi.spyOn(api, "device").mockResolvedValue({ adb: false, devices: [], error: null });
  vi.spyOn(api, "ttsDevice").mockRejectedValue(new Error("offline"));
  vi.spyOn(api, "sets").mockResolvedValue([mk(2, "Bộ B")]);
  vi.spyOn(api, "jobs").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ wyoming: true, wyoming_error: null, gpu: true, job: null });
  vi.spyOn(api, "settings").mockResolvedValue(settings);
  vi.spyOn(api, "voices").mockResolvedValue([]);
  vi.spyOn(api, "appRuns").mockResolvedValue([]);
  const items = vi.spyOn(api, "items").mockResolvedValue([]);
  const save = vi.spyOn(api, "saveSettings").mockImplementation(async (values) => values);
  const reset = vi.spyOn(api, "resetProgress");

  render(<App />);
  const bar = (await screen.findAllByRole("button", { name: "Nạp file" }))[0].closest(".runbar") as HTMLElement;
  fireEvent.click(await within(bar).findByRole("button", { name: /MER ≤ 0%/ }));
  await waitFor(() => expect(items).toHaveBeenCalledWith(2));
  const panel = within(within(bar).getByRole("dialog", { name: "Cài đặt chạy" }));
  fireEvent.change(panel.getByRole("spinbutton", { name: /Ngưỡng MER/ }), { target: { value: "5" } });
  items.mockClear();
  fireEvent.click(panel.getByRole("button", { name: "Lưu cài đặt" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  await waitFor(() => expect(save).toHaveBeenCalledWith({ ...settings, wer_threshold: 0.05 }));
  await waitFor(() => expect(items).toHaveBeenCalledWith(2));
  expect(reset).not.toHaveBeenCalled();
});
