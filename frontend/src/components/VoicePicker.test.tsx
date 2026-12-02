import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../api";
import { VoicePicker } from "./VoicePicker";

class FakeAudio {
  static urls: string[] = [];
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(url: string) { FakeAudio.urls.push(url); }
  play() { return Promise.resolve(); }
  pause() {}
}

const VBEE = [
  { id: "hn_a", label: "HN - A", region: "Bắc", demo: "https://cdn/hn_a.mp3", credit_factor: 1 },
  { id: "hue_b", label: "Huế - B", region: "Trung", demo: null, credit_factor: 2 },
  { id: "sg_c", label: "SG - C", region: "Nam", demo: "https://cdn/sg_c.mp3", credit_factor: 1 },
];
const values = { voice: "hn_a", voice_trung: "hue_b", voice_nam: "sg_c" };

function picker(props: Partial<Parameters<typeof VoicePicker>[0]> = {}) {
  return render(<VoicePicker values={values} saved={values} disabled={false} provider="vbee" onChange={() => {}} {...props} />);
}

describe("VoicePicker with Vbee", () => {
  beforeEach(() => {
    FakeAudio.urls = [];
    (globalThis as unknown as { Audio: unknown }).Audio = FakeAudio;
    vi.spyOn(api, "voices").mockResolvedValue(VBEE);
  });
  afterEach(() => vi.restoreAllMocks());

  it("names the provider in its legend", () => {
    picker().unmount();
    picker();
    expect(screen.getByText("Giọng Vbee theo vùng miền")).toBeTruthy();
    picker({ provider: "vieneu" });
    expect(screen.getByText("Giọng VieNeu theo vùng miền")).toBeTruthy();
  });

  it("groups voices by their region field and marks costly ones", async () => {
    picker();
    const trung = screen.getByLabelText("Miền Trung");
    fireEvent.focus(trung);
    const own = await screen.findAllByRole("group", { name: "Miền Trung" });
    expect(own[0].textContent).toContain("Huế - B · ×2 credit");
  });

  it("lists the account's and the community's voices in their own groups after Vbee's", async () => {
    vi.spyOn(api, "voices").mockResolvedValue([
      { ...VBEE[0], group: "Vbee" },
      { id: "n_x", label: "Giọng riêng", region: "Bắc", group: "Của tôi" },
      { id: "n_y", label: "Cộng đồng Y", region: "Bắc", group: "Cộng đồng" },
      { id: "s_z", label: "Cộng đồng Z", region: "Nam", group: "Cộng đồng" },
    ]);
    picker();
    fireEvent.focus(screen.getByLabelText("Miền Bắc"));
    await screen.findAllByRole("group", { name: "Miền Bắc · Cộng đồng" });
    const select = screen.getByLabelText("Miền Bắc");
    const labels = [...select.querySelectorAll("optgroup")].map((g) => g.label);
    expect(labels).toEqual(["Miền Bắc", "Miền Bắc · Của tôi", "Miền Bắc · Cộng đồng", "Vùng khác"]);
    expect(select.querySelector('optgroup[label="Vùng khác"]')?.textContent).toContain("Cộng đồng Z");
  });

  it("plays Vbee's own demo at 1x and synthesizes at another speed", async () => {
    const first = picker();
    fireEvent.click(screen.getByRole("button", { name: "Nghe thử giọng miền Bắc" }));
    await waitFor(() => expect(FakeAudio.urls).toEqual(["https://cdn/hn_a.mp3"]));
    first.unmount();
    FakeAudio.urls = [];
    picker({ speed: 1.2 });
    fireEvent.click(screen.getByRole("button", { name: "Nghe thử giọng miền Bắc" }));
    await waitFor(() => expect(FakeAudio.urls).toEqual(["/api/voices/preview?voice_id=hn_a&speed=1.2"]));
  });

  it("a voice without demo falls back to the synthesized preview", async () => {
    picker();
    fireEvent.focus(screen.getByLabelText("Miền Trung"));
    await screen.findAllByRole("group", { name: "Miền Trung" });
    fireEvent.click(screen.getByRole("button", { name: "Nghe thử giọng miền Trung" }));
    await waitFor(() => expect(FakeAudio.urls).toEqual(["/api/voices/preview?voice_id=hue_b"]));
  });

  it("always offers Mặc định so a picked Vbee voice can go back to the default", async () => {
    const onChange = vi.fn();
    picker({ onChange });
    const bac = screen.getByLabelText("Miền Bắc") as HTMLSelectElement;
    fireEvent.focus(bac);
    await screen.findAllByRole("group", { name: "Miền Bắc" });
    const blank = Array.from(bac.options).filter((o) => o.value === "");
    expect(blank.map((o) => o.textContent)).toEqual(["Mặc định (tool tự chọn)"]);
    fireEvent.change(bac, { target: { value: "" } });
    expect(onChange).toHaveBeenCalledWith("voice", "");
    expect(screen.getByText(/Mặc định: tool tự chọn một giọng Vbee của miền đó/)).toBeTruthy();
  });

  it("greys the central row when Vbee has no central voice", () => {
    picker({ hasCentral: false });
    const trung = screen.getByLabelText("Miền Trung") as HTMLSelectElement;
    expect(trung.disabled).toBe(true);
    expect(trung.title).toBe("Vbee chưa có giọng miền Trung ở chế độ này — dòng miền Trung dùng giọng Bắc");
    expect((screen.getByLabelText("Miền Bắc") as HTMLSelectElement).disabled).toBe(false);
  });
});
