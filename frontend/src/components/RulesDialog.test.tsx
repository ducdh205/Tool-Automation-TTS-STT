import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ApiError, api } from "../api";
import * as rulesFile from "../rulesFile";
import { RulesDialog } from "./RulesDialog";

const SAVED = { equivalents: { nha: "nhé", sđt: "số điện thoại" }, ignore: ["ạ"] };

function setup(busy = false) {
  vi.spyOn(api, "rules").mockResolvedValue(structuredClone(SAVED));
  const save = vi.spyOn(api, "saveRules").mockImplementation(async (r) => ({ rules: r, changed: 3 }));
  const onClose = vi.fn();
  const onSaved = vi.fn();
  render(<RulesDialog open busy={busy} onClose={onClose} onSaved={onSaved} />);
  return { save, onClose, onSaved };
}

const words = () => screen.getAllByLabelText("Từ").map((el) => (el as HTMLInputElement).value);

afterEach(() => vi.restoreAllMocks());

test("shows the saved rules, one row each", async () => {
  setup();
  await waitFor(() => expect(words()).toEqual(["nha", "sđt", "ạ"]));
  expect(screen.getByText("3 luật · chỉ áp ở Round 2")).toBeTruthy();
});

test("search filters on the word and its replacement", async () => {
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.change(screen.getByLabelText("Tìm rules"), { target: { value: "điện" } });
  expect(words()).toEqual(["sđt"]);
});

test("add, edit, delete then save sends the edited rules", async () => {
  const { save, onSaved, onClose } = setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("+ Thêm"));
  const row = screen.getAllByTestId("rule-row")[0];
  fireEvent.change(within(row).getByLabelText("Loại"), { target: { value: "ignore" } });
  fireEvent.change(within(row).getByLabelText("Từ"), { target: { value: "ơi" } });
  const nha = screen.getAllByTestId("rule-row").find((r) => (within(r).getByLabelText("Từ") as HTMLInputElement).value === "nha")!;
  fireEvent.change(within(nha).getByLabelText("Thay bằng"), { target: { value: "nhá" } });
  const sdt = screen.getAllByTestId("rule-row").find((r) => (within(r).getByLabelText("Từ") as HTMLInputElement).value === "sđt")!;
  fireEvent.click(within(sdt).getByTitle("Xoá"));
  fireEvent.click(screen.getByText("Lưu"));
  await waitFor(() => expect(save).toHaveBeenCalledWith({ equivalents: { nha: "nhá" }, ignore: ["ơi", "ạ"] }));
  expect(onSaved).toHaveBeenCalledWith(3);
  expect(onClose).toHaveBeenCalled();
});

test("Huỷ closes without saving", async () => {
  const { save, onClose } = setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("Huỷ"));
  expect(onClose).toHaveBeenCalled();
  expect(save).not.toHaveBeenCalled();
});

test("a 422 lists the problems and keeps the popup open", async () => {
  const { save, onClose } = setup();
  save.mockRejectedValueOnce(new ApiError("x", 422, ["\"a\": từ và thay bằng giống nhau"]));
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("Lưu"));
  expect(await screen.findByText("\"a\": từ và thay bằng giống nhau")).toBeTruthy();
  expect(onClose).not.toHaveBeenCalled();
});

test("busy (a step 1 job runs) locks Lưu", async () => {
  setup(true);
  await waitFor(() => expect(words().length).toBe(3));
  expect((screen.getByText("Lưu") as HTMLButtonElement).disabled).toBe(true);
});

test("import previews a merge, then fills the table (not saved yet)", async () => {
  const { save } = setup();
  await waitFor(() => expect(words().length).toBe(3));
  const file = new File([JSON.stringify({ equivalents: { nha: "nhe", đt: "điện thoại" }, ignore: [5] })], "r.json",
    { type: "application/json" });
  fireEvent.change(screen.getByLabelText("Chọn file rules"), { target: { files: [file] } });
  expect(await screen.findByText("1 mới, 1 ghi đè")).toBeTruthy();
  expect(screen.getByText("nha: nhé → nhe")).toBeTruthy();
  expect(screen.getByText(/Từ bỏ qua 5/)).toBeTruthy();
  expect((screen.getByLabelText("Gộp") as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByText("Áp vào bảng"));
  expect(words()).toEqual(["nha", "sđt", "đt", "ạ"]);
  expect(save).not.toHaveBeenCalled();
});

test("import with Thay toàn bộ keeps only the file", async () => {
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  const file = new File([JSON.stringify({ ignore: ["ơi"] })], "r.json", { type: "application/json" });
  fireEvent.change(screen.getByLabelText("Chọn file rules"), { target: { files: [file] } });
  await screen.findByText("Áp vào bảng");
  fireEvent.click(screen.getByLabelText("Thay toàn bộ"));
  fireEvent.click(screen.getByText("Áp vào bảng"));
  expect(words()).toEqual(["ơi"]);
});

test("Tải mẫu and Xuất download JSON files", async () => {
  const dl = vi.spyOn(rulesFile, "downloadJson").mockImplementation(() => {});
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("Tải mẫu"));
  expect(dl).toHaveBeenCalledWith("rules-mau.json", rulesFile.RULES_TEMPLATE);
  fireEvent.click(screen.getByText("Xuất"));
  expect(dl).toHaveBeenCalledWith("rules.json", SAVED);
});

test("an invalid file shows the problem and offers nothing to apply", async () => {
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.change(screen.getByLabelText("Chọn file rules"),
    { target: { files: [new File(["[1, 2]"], "r.json", { type: "application/json" })] } });
  expect(await screen.findByText(/phải là một object JSON/)).toBeTruthy();
  expect(screen.queryByText("Áp vào bảng")).toBeNull();
  expect(screen.queryByLabelText("Thay toàn bộ")).toBeNull();
  expect(words()).toEqual(["nha", "sđt", "ạ"]);
});

test("reopening drops cancelled edits; Lưu waits for the stored rules", async () => {
  vi.spyOn(api, "rules").mockResolvedValue(structuredClone(SAVED));
  const save = vi.spyOn(api, "saveRules");
  const { rerender } = render(<RulesDialog open busy={false} onClose={() => {}} onSaved={() => {}} />);
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("+ Thêm"));
  rerender(<RulesDialog open={false} busy={false} onClose={() => {}} onSaved={() => {}} />);
  vi.spyOn(api, "rules").mockRejectedValue(new Error("mất kết nối"));
  rerender(<RulesDialog open busy={false} onClose={() => {}} onSaved={() => {}} />);
  expect(await screen.findByText("mất kết nối")).toBeTruthy();
  expect(screen.queryAllByLabelText("Từ")).toEqual([]);
  expect((screen.getByText("Lưu") as HTMLButtonElement).disabled).toBe(true);
  expect(save).not.toHaveBeenCalled();
});

test("the same word typed twice is reported instead of silently dropped", async () => {
  const { save } = setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("+ Thêm"));
  fireEvent.change(within(screen.getAllByTestId("rule-row")[0]).getByLabelText("Từ"), { target: { value: "Nha" } });
  fireEvent.click(screen.getByText("Lưu"));
  expect(await screen.findByText(/"nha": trùng với một từ khác/i)).toBeTruthy();
  expect(save).not.toHaveBeenCalled();
});

test("a broken rules.json on the server is shown", async () => {
  vi.spyOn(api, "rules").mockResolvedValue({ ...structuredClone(SAVED), error: "File rules.json lỗi (x)" });
  render(<RulesDialog open busy={false} onClose={() => {}} onSaved={() => {}} />);
  expect(await screen.findByText("File rules.json lỗi (x)")).toBeTruthy();
});

test("a file that cannot be read is reported", async () => {
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  vi.spyOn(FileReader.prototype, "readAsText").mockImplementation(function (this: FileReader) {
    this.onerror?.(new ProgressEvent("error") as ProgressEvent<FileReader>);
  });
  fireEvent.change(screen.getByLabelText("Chọn file rules"), { target: { files: [new File(["{}"], "r.json")] } });
  expect(await screen.findByText(/Không đọc được file/)).toBeTruthy();
});

test("the preview counts follow the chosen mode", async () => {
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  const file = new File([JSON.stringify({ equivalents: { đt: "điện thoại" }, ignore: ["ơi", "à"] })], "r.json");
  fireEvent.change(screen.getByLabelText("Chọn file rules"), { target: { files: [file] } });
  expect(await screen.findByText("3 mới, 0 ghi đè")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Thay toàn bộ"));
  expect(screen.getByText("Thay 3 luật đang có bằng 3 luật trong file")).toBeTruthy();
});

test("applying an import clears the search so the new rows show", async () => {
  setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.change(screen.getByLabelText("Tìm rules"), { target: { value: "sđt" } });
  fireEvent.change(screen.getByLabelText("Chọn file rules"),
    { target: { files: [new File([JSON.stringify({ ignore: ["ơi"] })], "r.json")] } });
  fireEvent.click(await screen.findByText("Áp vào bảng"));
  expect(words()).toEqual(["nha", "sđt", "ạ", "ơi"]);
  expect((screen.getByLabelText("Tìm rules") as HTMLInputElement).value).toBe("");
});

test("an ignore row with no word is blank even if it once had a replacement", async () => {
  const { save } = setup();
  await waitFor(() => expect(words().length).toBe(3));
  const nha = screen.getAllByTestId("rule-row")[0];
  fireEvent.change(within(nha).getByLabelText("Loại"), { target: { value: "ignore" } });
  fireEvent.change(within(nha).getByLabelText("Từ"), { target: { value: "" } });
  fireEvent.click(screen.getByText("Lưu"));
  await waitFor(() => expect(save).toHaveBeenCalledWith({ equivalents: { sđt: "số điện thoại" }, ignore: ["ạ"] }));
});

test("clicking outside does not throw the edits away", async () => {
  const { onClose } = setup();
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(document.querySelector(".modal-backdrop")!);
  expect(onClose).not.toHaveBeenCalled();
});

test("a row the server refused is marked", async () => {
  const { save } = setup();
  save.mockRejectedValueOnce(new ApiError("x", 422, ["\"sđt\": từ và thay bằng giống nhau"]));
  await waitFor(() => expect(words().length).toBe(3));
  fireEvent.click(screen.getByText("Lưu"));
  await screen.findByText(/giống nhau/);
  const rows = screen.getAllByTestId("rule-row");
  expect(rows[1].className).toContain("invalid");
  expect(rows[0].className).not.toContain("invalid");
});
