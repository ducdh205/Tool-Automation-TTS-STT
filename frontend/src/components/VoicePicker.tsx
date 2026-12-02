import { useCallback, useEffect, useRef, useState } from "react";
import { api, type TtsProvider, type Voice } from "../api";

export type VoiceField = "voice" | "voice_trung" | "voice_nam";

/** One voice per region; rows whose region column is blank or unknown use the Bắc voice. */
export const VOICE_REGIONS: { field: VoiceField; region: string; preferred: string[] }[] = [
  { field: "voice", region: "Bắc", preferred: ["Ngọc Huyền", "Hải Đăng", "Mai Anh"] },
  { field: "voice_trung", region: "Trung", preferred: ["Quang Sơn", "Ngọc Trân"] },
  { field: "voice_nam", region: "Nam", preferred: ["Thùy Dung", "Adam", "Minh Triết"] },
];

interface Props {
  values: Record<VoiceField, string>;
  saved: Record<VoiceField, string>;
  disabled: boolean;
  /** Speed the preview is spoken at (the unsaved draft, so the user hears it before saving). */
  speed?: number;
  /** Whose voices are listed (the list reloads when it changes). */
  provider?: TtsProvider;
  /** False when Vbee fell back to its sync voices: none of them is central, the row is greyed. */
  hasCentral?: boolean;
  onChange: (field: VoiceField, voice: string) => void;
}

const regionOf = (v: Voice) => v.region ?? v.label.split("·")[1]?.trim();
const optionLabel = (v: Voice) => (v.credit_factor && v.credit_factor > 1 ? `${v.label} · ×${v.credit_factor} credit` : v.label);
const NO_CENTRAL = "Vbee chưa có giọng miền Trung ở chế độ này — dòng miền Trung dùng giọng Bắc";
const NAMES: Record<TtsProvider, string> = { vieneu: "VieNeu", vbee: "Vbee" };

export function VoicePicker({ values, saved, disabled, speed = 1, provider = "vieneu", hasCentral = true, onChange }: Props) {
  const [voices, setVoices] = useState<Voice[]>([]);
  const [voiceStatus, setVoiceStatus] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [previewStatus, setPreviewStatus] = useState<"idle" | "loading" | "playing" | "error">("idle");
  const [previewField, setPreviewField] = useState<VoiceField | null>(null);
  const preview = useRef<HTMLAudioElement | null>(null);
  const pending = useRef<Promise<Voice[]> | null>(null);

  const stopAudio = useCallback(() => {
    const audio = preview.current;
    preview.current = null;
    audio?.pause();
  }, []);

  const stopPreview = useCallback((status: "idle" | "error" = "idle") => {
    stopAudio();
    setPreviewStatus(status);
  }, [stopAudio]);

  useEffect(() => stopAudio, [stopAudio]);
  useEffect(() => {  // another provider: its own voices, listed on next focus
    setVoices([]);
    setVoiceStatus("idle");
    pending.current = null;
  }, [provider]);
  useEffect(() => {
    if (disabled) stopPreview();
  }, [disabled, stopPreview]);

  const loadVoices = (): Promise<Voice[]> => {
    if (voiceStatus === "ready") return Promise.resolve(voices);
    if (pending.current) return pending.current;
    setVoiceStatus("loading");
    const p = api.voices().then((list) => {
      setVoices(list);
      setVoiceStatus("ready");
      return list;
    }).catch(() => {
      setVoiceStatus("error");
      return [] as Voice[];
    }).finally(() => { pending.current = null; });
    pending.current = p;
    return p;
  };

  const playPreview = async (field: VoiceField) => {
    const wasPlaying = preview.current !== null && previewField === field;
    stopPreview();
    if (wasPlaying) return;
    // Vbee ships a sample of each voice: free and instant at normal speed.
    const listed = provider === "vbee" && speed === 1 ? await loadVoices() : [];
    const demo = listed.find((v) => v.id === values[field])?.demo;
    const audio = new Audio(demo || api.voicePreviewUrl(values[field], speed));
    preview.current = audio;
    setPreviewField(field);
    setPreviewStatus("loading");
    const finish = (status: "idle" | "error") => {
      if (preview.current === audio) stopPreview(status);
    };
    audio.onended = () => finish("idle");
    audio.onerror = () => finish("error");
    try {
      await audio.play();
      if (preview.current === audio) setPreviewStatus("playing");
    } catch {
      finish("error");
    }
  };

  const optionsFor = (region: string, preferred: string[]) => {
    const own = voices.filter((v) => regionOf(v) === region);
    const rank = (v: Voice) => (preferred.includes(v.id) ? preferred.indexOf(v.id) : preferred.length);
    // Vbee lists its own voices, the account's and the community's: one group each, in that order.
    const groups = new Map<string, Voice[]>();
    for (const v of [...own].sort((a, b) => rank(a) - rank(b))) {
      const key = v.group && v.group !== "Vbee" ? `Miền ${region} · ${v.group}` : `Miền ${region}`;
      groups.set(key, [...(groups.get(key) ?? []), v]);
    }
    return { own: [...groups], other: voices.filter((v) => regionOf(v) !== region) };
  };

  return (
    <fieldset className="field run-voice">
      <legend>Giọng {NAMES[provider]} theo vùng miền</legend>
      {VOICE_REGIONS.map(({ field, region, preferred }) => {
        const { own, other } = optionsFor(region, preferred);
        const savedVoice = saved[field];
        const listed = voices.some(({ id }) => id === savedVoice);
        const active = previewField === field && (previewStatus === "loading" || previewStatus === "playing");
        const id = `run-${field.replace("_", "-")}`;
        const noCentral = field === "voice_trung" && provider === "vbee" && !hasCentral;
        return (
          <div className="voice-row" key={field}>
            <label htmlFor={id}>Miền {region}</label>
            <div className="voice-picker">
              <select id={id} value={values[field]} disabled={disabled || noCentral} title={noCentral ? NO_CENTRAL : undefined}
                onFocus={() => void loadVoices()} onPointerDown={() => void loadVoices()}
                onChange={(event) => {
                  stopPreview();
                  onChange(field, event.target.value);
                }} aria-describedby="run-voice-note">
                {provider === "vbee" ? <>
                  {/* Vbee: "" lets the job pick a voice of the region, and stays pickable after choosing one */}
                  <option value="">Mặc định (tool tự chọn)</option>
                  {!listed && savedVoice && <option value={savedVoice}>{savedVoice}</option>}
                </> : !listed && <option value={savedVoice}>{savedVoice || "Mặc định"}</option>}
                {own.map(([label, list]) => (
                  <optgroup key={label} label={label}>
                    {list.map((o) => <option key={o.id} value={o.id}>{optionLabel(o)}</option>)}
                  </optgroup>
                ))}
                {other.length > 0 && (
                  <optgroup label="Vùng khác">
                    {other.map((o) => <option key={o.id} value={o.id}>{optionLabel(o)}</option>)}
                  </optgroup>
                )}
              </select>
              <button className="btn" type="button" disabled={disabled || noCentral || !values[field]}
                aria-label={`${active ? "Dừng nghe" : "Nghe thử"} giọng miền ${region}`} onClick={() => playPreview(field)}>
                {active ? "Dừng nghe" : "Nghe thử"}
              </button>
            </div>
          </div>
        );
      })}
      <small id="run-voice-note" className="muted" aria-live="polite">
        {voiceStatus === "loading" ? "Đang tải danh sách giọng…" :
          voiceStatus === "error" ? "Chưa tải được danh sách giọng. Bấm lại để thử." :
            (provider === "vbee" ? "Mặc định: tool tự chọn một giọng Vbee của miền đó. " : "")
            + "Mỗi câu dùng giọng theo cột vùng miền; dòng trống/không rõ vùng dùng giọng Bắc. Áp dụng cho bộ audio tạo mới."}
      </small>
      {previewStatus === "loading" && <small role="status" className="muted">Đang tải audio nghe thử…</small>}
      {previewStatus === "error" && <small role="alert" className="warn">Chưa phát được mẫu giọng. Bấm Nghe thử để thử lại.</small>}
    </fieldset>
  );
}
