import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../api";
import { RunSettings } from "./RunSettings";

const settings = {
  voice: "voice-1", voice_trung: "voice-t", voice_nam: "voice-n", voice_speed: 1,
  wer_threshold: 0, stt_timeout_s: 30, reject_warn_ratio: 0.1,
};

class FakeAudio {
  static urls: string[] = [];
  static paused = 0;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(url: string) { FakeAudio.urls.push(url); }
  play() { return Promise.resolve(); }
  pause() { FakeAudio.paused += 1; }
}

function openPanel() {
  render(<RunSettings settings={settings} busy={false} saving={false} setCount={0} onSave={async () => {}} />);
  fireEvent.click(screen.getByRole("button", { name: /voice-1/ }));
  return within(screen.getByRole("dialog", { name: "Cài đặt chạy" }));
}

describe("RunSettings speed preview", () => {
  beforeEach(() => {
    FakeAudio.urls = [];
    FakeAudio.paused = 0;
    (globalThis as unknown as { Audio: unknown }).Audio = FakeAudio;
  });

  it("plays the Bắc voice at the unsaved speed, and stops on a second press", async () => {
    const panel = openPanel();
    fireEvent.change(panel.getByRole("slider", { name: "Tốc độ giọng (x)" }), { target: { value: "1.2" } });
    fireEvent.click(panel.getByRole("button", { name: "Nghe thử tốc độ giọng" }));
    expect(FakeAudio.urls).toEqual(["/api/voices/preview?voice_id=voice-1&speed=1.2"]);
    const stop = await panel.findByRole("button", { name: "Dừng nghe tốc độ giọng" });
    fireEvent.click(stop);
    await waitFor(() => expect(panel.getByRole("button", { name: "Nghe thử tốc độ giọng" })).toBeTruthy());
    expect(FakeAudio.paused).toBe(1);
  });

  it("normal speed asks for the plain preview", () => {
    const panel = openPanel();
    fireEvent.click(panel.getByRole("button", { name: "Nghe thử tốc độ giọng" }));
    expect(FakeAudio.urls).toEqual(["/api/voices/preview?voice_id=voice-1"]);
  });

  it("shows the value, and resets to 1x", () => {
    const panel = openPanel();
    const slider = panel.getByRole("slider", { name: "Tốc độ giọng (x)" }) as HTMLInputElement;
    expect(slider.type).toBe("range");
    expect(panel.getByText("1.00x")).toBeTruthy();
    expect(panel.queryByRole("button", { name: "Về 1x" })).toBeNull();
    fireEvent.change(slider, { target: { value: "0.85" } });
    expect(panel.getByText("0.85x")).toBeTruthy();
    expect(slider.getAttribute("aria-valuetext")).toBe("0.85x");
    fireEvent.click(panel.getByRole("button", { name: "Về 1x" }));
    expect(slider.value).toBe("1");
    expect(panel.getByText("1.00x")).toBeTruthy();
  });

  it("stops the clip when the speed changes", async () => {
    const panel = openPanel();
    fireEvent.click(panel.getByRole("button", { name: "Nghe thử tốc độ giọng" }));
    await panel.findByRole("button", { name: "Dừng nghe tốc độ giọng" });
    fireEvent.change(panel.getByRole("slider", { name: "Tốc độ giọng (x)" }), { target: { value: "0.9" } });
    expect(FakeAudio.paused).toBe(1);
  });
});

describe("RunSettings providers", () => {
  const vbeeSettings = {
    ...settings, tts_provider: "vbee" as const, stt_provider: "wyoming" as const,
    vbee_app_id: "app", vbee_token_set: true, vbee_token_exp: null,
    vbee_voice: "hn_a", vbee_voice_trung: null, vbee_voice_nam: null,
  };
  const ok = { ok: true, message: "Đã kết nối Vbee", token_exp: null, has_central: true };

  function open(props: Partial<Parameters<typeof RunSettings>[0]> = {}) {
    render(<RunSettings settings={vbeeSettings} busy={false} saving={false} setCount={0} onSave={async () => {}}
      vbee={ok} onProviders={async () => {}} onVbeeConnected={() => {}} {...props} />);
    fireEvent.click(screen.getByRole("button", { name: /TTS Vbee/ }));
    return within(screen.getByRole("dialog", { name: "Cài đặt chạy" }));
  }

  afterEach(() => vi.restoreAllMocks());

  it("switching TTS to VieNeu calls the provider API with the current STT", async () => {
    const onProviders = vi.fn(async () => {});
    const panel = open({ onProviders });
    fireEvent.click(panel.getByRole("button", { name: "VieNeu" }));
    expect(onProviders).toHaveBeenCalledWith("vieneu", "wyoming");
    const sttVbee = within(panel.getByRole("radiogroup", { name: "STT kiểm audio" })).getByRole("button", { name: "Vbee" });
    await waitFor(() => expect((sttVbee as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(sttVbee);
    expect(onProviders).toHaveBeenLastCalledWith("vbee", "vbee");
  });

  it("edits and saves the Vbee voice fields, not the VieNeu ones", async () => {
    vi.spyOn(api, "voices").mockResolvedValue([{ id: "hn_a", label: "HN - A", region: "Bắc" },
      { id: "hn_b", label: "HN - B", region: "Bắc" }]);
    const onSave = vi.fn(async () => {});
    const panel = open({ onSave });
    const bac = panel.getByLabelText("Miền Bắc") as HTMLSelectElement;
    expect(bac.value).toBe("hn_a");
    fireEvent.focus(bac);
    await waitFor(() => expect(within(bac).getByRole("option", { name: "HN - B" })).toBeTruthy());
    fireEvent.change(bac, { target: { value: "hn_b" } });
    fireEvent.click(panel.getByRole("button", { name: "Lưu cài đặt" }));
    await waitFor(() => expect(onSave).toHaveBeenCalled());
    const [values] = onSave.mock.calls[0] as unknown as [Record<string, unknown>];
    expect(values).toMatchObject({ vbee_voice: "hn_b", vbee_voice_trung: null, vbee_voice_nam: null });
    expect(values).not.toHaveProperty("voice");
  });

  it("greys the voices until Vbee is connected and shows the status", () => {
    const panel = open({ settings: { ...vbeeSettings, vbee_token_set: false }, vbee: undefined });
    expect((panel.getByLabelText("Miền Bắc") as HTMLSelectElement).disabled).toBe(true);
    expect(panel.getByText("Chưa kết nối Vbee")).toBeTruthy();
    expect(panel.getByRole("button", { name: "Kết nối…" })).toBeTruthy();
  });

  it("opens the connect dialog", () => {
    const panel = open();
    fireEvent.click(panel.getByRole("button", { name: "Kết nối…" }));
    expect(screen.getByRole("dialog", { name: "Kết nối Vbee" })).toBeTruthy();
  });

});
