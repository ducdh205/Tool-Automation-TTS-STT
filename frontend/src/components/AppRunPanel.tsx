import { useEffect, useState } from "react";
import type { AppProfile, AppRun, DeviceInfo } from "../api";
import { Icon } from "./Icon";
import { Popover } from "./Popover";

interface Props {
  devices: DeviceInfo[];
  profiles: AppProfile[];
  runs: AppRun[];
  runId: number | null;
  busy: boolean;
  /** Why a run cannot start now (a conflicting job runs): shown as the start buttons' tooltip. */
  blockedReason?: string | null;
  /** Rows with audio (verified or not): what a run without a selection tests. */
  readyCount: number;
  /** Rows picked in the Step 2 table (0 = run every row with audio). */
  selectedCount: number;
  /** ``serial2``: a second phone that hears the same playback (one run per phone). */
  onStart: (serial: string, profile: string, serial2?: string) => void;
  /** Saves an edited profile (the pause between sentences lives on the app profile). */
  onSaveProfile?: (profile: AppProfile) => Promise<void>;
  onExportForm: () => void;
  onExportZip: () => void;
  onResume: (runId: number) => void;
  /** Runs cases again inside the selected run (its other results stay): ``itemIds``, or the picked cases. */
  onRerun?: (runId: number, serial: string, itemIds?: number[]) => void;
  /** Item ids of the shown run's "Sai" and "Lỗi thao tác" cases that can be run again. */
  failed?: { wrong: number[]; opError: number[] };
  onSelectRun: (runId: number | null) => void;
  /** Grades the selected run again: "Đúng" when MER ≤ the new threshold (0..1). */
  onSetThreshold?: (runId: number, werThreshold: number) => Promise<void>;
}

/** Same upper bound as the backend (ProfileIn.between_delay_s). */
const MAX_GAP_S = 60;

const RECENT_RUNS = 5;
const MORE = "__more__";
const PAIR = "__pair__";
const phoneName = (d: DeviceInfo) => d.model ?? d.serial;
const runLabel = (r: AppRun) => `#${r.id} · ${r.device_model ?? r.serial} · ${r.created_at.slice(5, 16).replace("T", " ")}`;

/** Step 2 actions, rendered inside the RunBar toolbar: start a run on the left, past runs and exports on the right. */
export function AppRunPanel(p: Props) {
  const ready = p.devices.filter((d) => d.state === "device");
  // What the user picked (null = not yet): until then, two ready phones mean "both phones".
  const [chosen, setChosen] = useState<string | null>(null);
  const [second, setSecond] = useState<string>("");
  const [profile, setProfile] = useState<string>("");
  const chosenOk = chosen === PAIR ? ready.length > 1 : ready.some((d) => d.serial === chosen);
  const serial = chosenOk && chosen !== null ? chosen : ready.length > 1 ? PAIR : ready[0]?.serial ?? "";
  const pairMode = serial === PAIR;
  // Both phones: the first ready one plus the one picked (the only other one when there are two).
  const others = ready.slice(1);
  useEffect(() => { if (!others.some((d) => d.serial === second)) setSecond(others[0]?.serial ?? ""); }, [others, second]);
  const first = pairMode ? ready[0].serial : serial;
  useEffect(() => { if (!profile && p.profiles[0]) setProfile(p.profiles[0].name); }, [p.profiles, profile]);

  const current = p.profiles.find((x) => x.name === profile);
  const savedGap = String(current?.between_delay_s ?? 0);
  const [gap, setGap] = useState<string | null>(null); // null = show the saved value
  useEffect(() => setGap(null), [profile, savedGap]);
  const gapValue = gap ?? savedGap;
  const gapValid = gapValue.trim() !== "" && Number(gapValue) >= 0 && Number(gapValue) <= MAX_GAP_S;
  const commitGap = async () => {
    if (gap === null || !current || !p.onSaveProfile) return;
    if (!gapValid || Number(gap) === Number(savedGap)) {
      setGap(null);
      return;
    }
    try {
      await p.onSaveProfile({ ...current, between_delay_s: Number(gap) });
    } catch {
      setGap(null); // the caller reports the error; fall back to the saved value
    }
  };

  const run = p.runs.find((r) => r.id === p.runId);
  // MER threshold of the shown run, in % (the API keeps 0..1)
  const savedWer = run ? String(Math.round(run.wer_threshold * 1000) / 10) : "";
  const [wer, setWer] = useState<string | null>(null); // null = show the saved value
  useEffect(() => setWer(null), [run?.id, savedWer]);
  const werValue = wer ?? savedWer;
  const werValid = werValue.trim() !== "" && Number(werValue) >= 0 && Number(werValue) <= 100;
  const commitWer = async () => {
    if (wer === null || !run || !p.onSetThreshold) return;
    if (!werValid || Number(wer) === Number(savedWer)) {
      setWer(null);
      return;
    }
    try {
      await p.onSetThreshold(run.id, Number(wer) / 100);
    } catch {
      setWer(null);
    }
  };
  const pending = run ? (run.summary["Chờ"] ?? 0) + (run.summary["Lỗi thao tác"] ?? 0) : 0;
  const canStart = !!serial && !!profile && !p.busy && p.readyCount > 0;
  // Picking cases while a run is shown means "run these again": keep them in that run.
  const rerun = !!run && p.selectedCount > 0 && !!p.onRerun;
  // A re-run stays on the shown run's own phone, whatever the phone picker says.
  const samePhone = !!run && ready.some((d) => d.serial === run.serial);
  // "Chạy lại câu sai": always on the shown run's own phone, whatever the phone picker says.
  const wrong = p.failed?.wrong ?? [];
  const opError = p.failed?.opError ?? [];
  const nFailed = wrong.length + opError.length;
  const runPhone = !!run && ready.some((d) => d.serial === run.serial);
  const failedBlocked = !run ? null
    : p.blockedReason ?? (p.busy ? "Đang bận" : !nFailed ? `Lần test #${run.id} không còn câu Sai / Lỗi thao tác`
      : !runPhone ? `Lần test #${run.id} chạy trên máy ${run.device_model ?? run.serial}: Cắm lại máy đó để chạy lại` : null);
  const rerunFailed = (ids: number[]) => run && p.onRerun?.(run.id, run.serial, ids);

  // Past runs: only the newest few until asked for more; the selected run always stays listed.
  const [showAllRuns, setShowAllRuns] = useState(false);
  const shownRuns = showAllRuns ? p.runs : p.runs.filter((r, i) => i < RECENT_RUNS || r.id === p.runId);
  const hiddenRuns = p.runs.length - shownRuns.length;

  return (
    <>
      {/* One phone is the usual case and the device panel already names it: only ask when there is a choice. */}
      {ready.length === 0 && <span className="muted small">Chưa có thiết bị</span>}
      {ready.length > 1 && (
        <select className="compact-select" aria-label="Thiết bị" value={serial} onChange={(e) => setChosen(e.target.value)}
          title="Cả 2 máy: hai máy cùng nghe một lần phát, mỗi máy ghi kết quả vào lần test riêng">
          <option value={PAIR}>{ready.length === 2 ? `Cả 2 máy (${phoneName(ready[0])} + ${phoneName(ready[1])})` : "Cả 2 máy"}</option>
          {ready.map((d) => <option key={d.serial} value={d.serial}>Chỉ {phoneName(d)}</option>)}
        </select>
      )}
      {pairMode && ready.length > 2 && (
        <select className="compact-select" aria-label="Máy thứ hai" value={second} onChange={(e) => setSecond(e.target.value)}>
          {others.map((d) => <option key={d.serial} value={d.serial}>{phoneName(d)}</option>)}
        </select>
      )}
      <select className="compact-select" aria-label="Hồ sơ app" title="Hồ sơ app" value={profile}
        onChange={(e) => setProfile(e.target.value)}>
        {p.profiles.map((x) => <option key={x.name}>{x.name}</option>)}
      </select>
      {p.onSaveProfile && (
        <label className="gap-field" title="Thời gian nghỉ sau mỗi câu trước khi phát câu tiếp theo (lưu vào hồ sơ app)">
          <span>Nghỉ giữa câu</span>
          <input type="number" min={0} max={MAX_GAP_S} step={0.5} aria-label="Nghỉ giữa các câu (giây)"
            aria-invalid={!gapValid} value={gapValue} disabled={p.busy || !current}
            onChange={(e) => setGap(e.target.value)} onBlur={() => void commitGap()}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.currentTarget.blur();
              if (e.key === "Escape") setGap(null);
            }} />
          <span>s</span>
        </label>
      )}
      {rerun && run && (
        <button className="btn primary" disabled={!canStart || !samePhone}
          onClick={() => p.onRerun?.(run.id, run.serial)}
          title={p.blockedReason ?? (samePhone
            ? `Chạy lại ${p.selectedCount} case đã chọn trong lần test #${run.id} trên ${run.device_model ?? run.serial}; kết quả các case khác giữ nguyên, kết quả cũ lưu vào lịch sử`
            : `Lần test #${run.id} chạy trên máy ${run.device_model ?? run.serial}: cắm lại máy đó, hoặc tạo lần test mới`)}>
          <Icon name="refresh" />Chạy lại ({p.selectedCount}) vào #{run.id}
        </button>
      )}
      <button className={`btn ${rerun ? "" : "primary"}`} disabled={!canStart} onClick={() => (pairMode ? p.onStart(first, profile, second) : p.onStart(serial, profile))}
        title={p.blockedReason ?? (p.readyCount ? (rerun ? "Tạo lần test mới chỉ gồm các case đã chọn" : "") : "Sinh audio ở Khối 1 trước")}>
        <Icon name="play" />{rerun ? `Lần test mới (${p.selectedCount})`
          : pairMode ? `Chạy trên 2 máy (${p.selectedCount || "tất cả"})` : `Chạy trên app (${p.selectedCount || "tất cả"})`}
      </button>
      <Popover iconOnly buttonClassName="info-btn" panelLabel="Chuẩn bị trước khi chạy" label={<Icon name="info" />}>
        {() => (
          <div className="tip">
            Đặt âm lượng loa máy tính ~70%, điện thoại cách loa 20–40 cm, phòng yên tĩnh.
          </div>
        )}
      </Popover>
      <span className="spacer" />
      <select className="compact-select" aria-label="Lần test" title="Lần test" value={p.runId ?? ""}
        onChange={(e) => {
          if (e.target.value === MORE) return setShowAllRuns(true);
          setShowAllRuns(false);
          p.onSelectRun(e.target.value ? Number(e.target.value) : null);
        }} disabled={!p.runs.length}>
        {!p.runs.length && <option value="">Chưa có lần test</option>}
        {shownRuns.map((r) => <option key={r.id} value={r.id}>{runLabel(r)}</option>)}
        {hiddenRuns > 0 && <option value={MORE}>Xem thêm ({hiddenRuns} lần test cũ hơn)…</option>}
      </select>
      {p.onSetThreshold && run && (
        <label className="gap-field"
          title={"Câu được chấm Đúng khi MER ≤ ngưỡng này (0% = phải khớp hoàn toàn). Đổi ngưỡng sẽ chấm lại"
            + ` các câu đã chạy của lần test #${run.id}; lần test mới cũng dùng ngưỡng này.`}>
          <span>Đúng khi MER ≤</span>
          <input type="number" min={0} max={100} step={5} aria-label="Ngưỡng MER để chấm Đúng (%)"
            aria-invalid={!werValid} value={werValue}
            onChange={(e) => setWer(e.target.value)} onBlur={() => void commitWer()}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.currentTarget.blur();
              if (e.key === "Escape") setWer(null);
            }} />
          <span>%</span>
        </label>
      )}
      {p.onRerun && p.failed && run && (
        <Popover buttonClassName={`btn ${nFailed && !failedBlocked ? "danger-soft" : ""}`} panelLabel="Chạy lại câu sai"
          align="right" disabled={!!failedBlocked}
          title={failedBlocked ?? `Chạy lại các câu chưa đúng ngay trong lần test #${run.id}`}
          label={<><Icon name="refresh" />Chạy lại câu sai{nFailed ? ` (${nFailed})` : ""}<Icon name="chevron" size={13} /></>}>
          {(_open, close) => (
            <div className="menu">
              <button className="menu-item" onClick={() => { close(); rerunFailed([...wrong, ...opError]); }}>
                Sai + Lỗi thao tác ({nFailed})<small>Mọi câu chưa đúng của lần test #{run.id}</small>
              </button>
              <button className="menu-item" disabled={!wrong.length} onClick={() => { close(); rerunFailed(wrong); }}>
                Chỉ câu Sai ({wrong.length})<small>App nghe ra chữ khác câu đọc</small>
              </button>
              <button className="menu-item" disabled={!opError.length} onClick={() => { close(); rerunFailed(opError); }}>
                Chỉ câu Lỗi thao tác ({opError.length})<small>Không bấm được mic, app không trả lời…</small>
              </button>
              <div className="menu-note">
                Chạy trên {run.device_model ?? run.serial}. Kết quả cũ được giữ làm lịch sử
                (rê chuột lên trạng thái để xem) và có trong file Excel xuất ra.
              </div>
            </div>
          )}
        </Popover>
      )}
      <button className="btn" disabled={!run || p.busy || pending === 0} onClick={() => run && p.onResume(run.id)}
        title="Chạy các câu còn Chờ (dừng giữa chừng) hoặc Lỗi thao tác; không lưu lịch sử">
        <Icon name="refresh" />Chạy tiếp{pending ? ` (${pending})` : ""}
      </button>
      <Popover buttonClassName="btn" panelLabel="Xuất phiên test" align="right" disabled={!run}
        label={<><Icon name="download" />Xuất<Icon name="chevron" size={13} /></>}>
        {(_open, close) => (
          <div className="menu">
            <button className="menu-item" onClick={() => { close(); p.onExportForm(); }}>
              Excel kết quả<small>File input gốc + cột Text app, Kết quả, Ghi chú, Ảnh</small>
            </button>
            <button className="menu-item" onClick={() => { close(); p.onExportZip(); }}>
              Zip phiên…<small>Mỗi testcase một folder: kết quả, log, ảnh, audio</small>
            </button>
          </div>
        )}
      </Popover>
    </>
  );
}
