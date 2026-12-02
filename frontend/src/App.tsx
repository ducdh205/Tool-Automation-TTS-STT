import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api, ApiError, STATUSES, type AppProfile, type AppResult, type AppRun, type AudioSet, type Health,
  type HumanCheck, type Item, type Job, type ProgressEvent, type Round, type Settings, type SttProvider,
  type TtsProvider,
} from "./api";
import { formatPct } from "./format";
import {
  APP_STATUSES, HUMAN_PENDING, NOT_APPROVED, R2_FILTERS, canHumanCheck, humanCheckOf, passRate, step2Approved,
  withHumanCheck,
} from "./status";
import { classifyEvent } from "./events";
import { AppRunPanel } from "./components/AppRunPanel";
import { connectEvents } from "./ws";
import {
  addJobLog, blockReason, jobAfterStart, jobsFromServer, laneBlocker, logsFor, progressJob, removeJob, upsertJob,
  type JobLog,
} from "./jobState";
import { Sidebar, type Section } from "./components/Sidebar";
import { RunBar } from "./components/RunBar";
import { RunSettings } from "./components/RunSettings";
import { ItemTable } from "./components/ItemTable";
import { ImportDialog } from "./components/ImportDialog";
import { DevicePanel } from "./components/DevicePanel";
import { PairTabs } from "./components/PairTabs";
import { ExportZipDialog, type ZipAudio } from "./components/ExportZipDialog";
import { RulesDialog } from "./components/RulesDialog";
import { clickRow, emptySelection, prune, toggleAllVisible, type Selection } from "./selection";
import { useToast } from "./useToast";
import { useDeviceStatus } from "./useDeviceStatus";

function countBy<T>(rows: Iterable<T>, key: (r: T) => string | undefined): Record<string, number> {
  const out: Record<string, number> = {};
  for (const r of rows) {
    const k = key(r);
    if (k !== undefined) out[k] = (out[k] ?? 0) + 1;
  }
  return out;
}

const step1Selectable = (it: Item) => !!it.enabled && !!it.text_tts;
/** A set's voice for the header: Vbee sets store codes, shown by their recorded names. */
const voiceName = (s: AudioSet, voice: string | null | undefined) => (voice ? s.voice_names?.[voice] ?? voice : "mặc định");
// Step 2 lists every row with audio; only rows the set's round approved (Đạt, or human check Đúng) can be picked.
const step2Listed = (it: Item) => !!it.audio_path && it.status !== "Không áp dụng";
const VERDICTS = ["Đạt", "Audio không đạt", "Cần nghe lại"];
/** Đạt share of the rows a round scored. */
const roundPass = (rows: Item[], of: (it: Item) => string | null | undefined) => {
  const scored = rows.map(of).filter((s): s is string => !!s && VERDICTS.includes(s));
  return passRate(scored.filter((s) => s === "Đạt").length, scored.filter((s) => s !== "Đạt").length);
};

export default function App() {
  const [section, setSection] = useState<Section>("step1");
  const [sel1, setSel1] = useState<Selection>(emptySelection);
  const [sel2, setSel2] = useState<Selection>(emptySelection);
  const [health, setHealth] = useState<Health | null>(null);
  const [sets, setSets] = useState<AudioSet[]>([]);
  const [setId, setSetId] = useState<number | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  // Block 1 and Block 2 may run side by side (on different audio sets).
  const [jobs, setJobs] = useState<Job[]>([]);
  const jobsRef = useRef<Job[]>([]);
  jobsRef.current = jobs;
  const [filter, setFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState<"import" | "zip" | "rules" | null>(null);
  const { toast, notify } = useToast();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [settingsLoadFailed, setSettingsLoadFailed] = useState(false);
  const [settingsSaving, setSettingsSaving] = useState(false);
  // One poller for the sidebar, the app run panel and the phone panel: faster while the phone panel shows (step 2).
  const device = useDeviceStatus(section === "step2" ? 2000 : 4000);
  const deviceStatus = device.status;
  const devices = deviceStatus?.devices ?? [];
  const [profiles, setProfiles] = useState<AppProfile[]>([]);
  const [appRuns, setAppRuns] = useState<AppRun[]>([]);
  const [appRunId, setAppRunId] = useState<number | null>(null);
  const [appResults, setAppResults] = useState<Map<number, AppResult>>(new Map());
  const [jobLogs, setJobLogs] = useState<JobLog[]>([]);
  const appRunRef = useRef<number | null>(null);
  appRunRef.current = appRunId;
  const setIdRef = useRef<number | null>(null);
  const finishedJobs = useRef(new Set<string>());
  setIdRef.current = setId;
  // The open set's Block 1 round that approves rows for step 2.
  const round: Round = sets.find((s) => s.id === setId)?.step2_round ?? 2;
  const step2Selectable = useCallback((it: Item) => step2Listed(it) && !!it.enabled && step2Approved(it, round),
    [round]);

  // 422 = "nothing to do" (e.g. Verify with no generated audio): information, not a failure.
  const notifyError = (e: unknown) =>
    notify((e as Error).message, e instanceof ApiError && e.status === 422 ? "info" : "error");

  const loadSets = useCallback(async () => {
    const s = await api.sets();
    setSets(s);
    return s;
  }, []);

  const loadItems = useCallback(async (id: number) => {
    setItems(await api.items(id));
  }, []);

  const loadAppRuns = useCallback(async (id: number, select?: number) => {
    const runs = await api.appRuns(id);
    setAppRuns(runs);
    setAppRunId((cur) => select ?? (runs.some((r) => r.id === cur) ? cur : runs[0]?.id ?? null));
  }, []);

  const loadAppResults = useCallback(async (runId: number) => {
    const rows = await api.appResults(runId);
    // Switching phones quickly: an older answer must not paint the other phone's results.
    if (appRunRef.current !== runId) return;
    setAppResults(new Map(rows.map((r) => [r.item_id, r])));
  }, []);

  const loadSettings = useCallback(() => {
    setSettingsLoadFailed(false);
    api.settings().then(setSettings).catch(() => setSettingsLoadFailed(true));
  }, []);
  const refreshHealth = useCallback(() => { api.health().then(setHealth).catch(() => {}); }, []);
  const changeProviders = async (tts: TtsProvider, stt: SttProvider) => {
    setSettings(await api.setProviders(tts, stt));
    refreshHealth();
  };

  const setRunThreshold = async (runId: number, werThreshold: number) => {
    try {
      const saved = await api.setRunThreshold(runId, werThreshold);
      setAppRuns((rs) => rs.map((r) => (r.id === saved.id ? saved : r)));
      setSettings((s) => (s ? { ...s, app_wer_threshold: saved.wer_threshold } : s));
      if (appRunRef.current === runId) await loadAppResults(runId);
      const pct = Math.round(saved.wer_threshold * 1000) / 10;
      notify(`Đã chấm lại lần test #${runId}: Đúng khi MER ≤ ${pct.toLocaleString("vi-VN")}%.`);
    } catch (e) {
      notifyError(e);
      throw e;
    }
  };

  const saveProfile = async (p: AppProfile) => {
    try {
      const saved = await api.saveProfile(p);
      setProfiles((ps) => ps.map((x) => (x.name === saved.name ? saved : x)));
      notify(`Đã lưu: nghỉ ${saved.between_delay_s ?? 0}s giữa các câu (${saved.name}).`);
    } catch (e) {
      notifyError(e);
      throw e;
    }
  };

  const saveSettings = async (changes: Partial<Settings>, resetProgress = false) => {
    if (!settings) return;
    setSettingsSaving(true);
    try {
      setSettings(await api.saveSettings({ ...settings, ...changes }));
      if (!resetProgress) {
        const rescored = changes.wer_threshold !== undefined && changes.wer_threshold !== settings.wer_threshold;
        notify(rescored ? "Đã lưu cài đặt và chấm lại Round 1, Round 2 theo ngưỡng MER mới." : "Đã lưu cài đặt.");
        // the server scored both rounds again: show the new verdicts
        const open = setIdRef.current;
        if (rescored) await Promise.all([loadSets(), open !== null && loadItems(open)]).catch(() => {});
        return;
      }
      // Settings are saved either way; a failed reset is reported, not thrown back into the panel.
      try {
        await api.resetProgress();
        notify("Đã lưu cài đặt và xóa toàn bộ tiến trình cũ.");
      } catch (e) {
        notify(`Đã lưu cài đặt, nhưng chưa xóa được tiến trình cũ: ${(e as Error).message}`, "error");
      }
      const open = setIdRef.current;
      await Promise.all([loadSets(), open !== null && loadItems(open), open !== null && loadAppRuns(open)]).catch(() => {});
    } finally {
      setSettingsSaving(false);
    }
  };

  useEffect(() => {
    api.profiles().then(setProfiles).catch(() => {});
  }, []);

  useEffect(() => {
    if (setId !== null) loadAppRuns(setId).catch(() => {});
    else { setAppRuns([]); setAppRunId(null); }
  }, [setId, loadAppRuns]);

  useEffect(() => {
    if (appRunId !== null) loadAppResults(appRunId).catch(() => {});
    else setAppResults(new Map());
  }, [appRunId, loadAppResults]);

  useEffect(() => {
    loadSets().then((s) => { if (s[0]) setSetId(s[0].id); }).catch((e) => notify(e.message, "error"));
    api.jobs().then((cur) => setJobs((js) => jobsFromServer(js, cur))).catch(() => {});
    loadSettings();
    const poll = () => api.health()
      .then((h) => { setHealth(h); setJobs((js) => jobsFromServer(js, h.jobs ?? (h.job ? [h.job] : []))); })
      .catch(() => setHealth(null));
    poll();
    const t = window.setInterval(poll, 5000);
    return () => window.clearInterval(t);
  }, [loadSets, loadSettings]);

  useEffect(() => {
    setSel1(emptySelection);
    setSel2(emptySelection);
    if (setId !== null) loadItems(setId).catch((e) => notify(e.message, "error"));
    else setItems([]);
  }, [setId, loadItems]);

  // Rows can stop being selectable (edited, disabled, failed verify): drop them from the selection.
  useEffect(() => {
    setSel1((s) => prune(s, new Set(items.filter(step1Selectable).map((i) => i.id))));
    setSel2((s) => prune(s, new Set(items.filter(step2Selectable).map((i) => i.id))));
  }, [items, step2Selectable]);

  // The tab opens once any row has audio, so earlier runs stay reachable; running needs approved rows (readyCount).
  const step2Ready = items.some(step2Listed);
  useEffect(() => {
    if (section === "step2" && !step2Ready && items.length > 0) setSection("step1");
  }, [section, step2Ready, items.length]);

  useEffect(() => connectEvents((e: ProgressEvent) => {
    const kind = classifyEvent(e);
    const track = () => setJobs((js) => progressJob(js, e));
    if (kind === "block1-item") {
      const it = e.item as Item;
      if (it.audio_set_id === setIdRef.current) setItems((prev) => prev.map((p) => (p.id === it.id ? it : p)));
      track();
    } else if (kind === "app-item") {
      const r = e.item as AppResult;
      if (r.app_run_id === appRunRef.current) setAppResults((prev) => new Map(prev).set(r.item_id, r));
      track();
    } else if (kind === "log") {
      const time = new Date().toLocaleTimeString("vi-VN");
      setJobLogs((l) => addJobLog(l, e, time));
    } else if (kind === "progress") {
      track();
    } else {
      finishedJobs.current.add(e.job_id);
      const name = jobsRef.current.find((j) => j.id === e.job_id)?.name;
      setJobs((js) => removeJob(js, e.job_id));
      loadSets().catch(() => {});
      if (setIdRef.current !== null) {
        loadItems(setIdRef.current).catch(() => {});
        loadAppRuns(setIdRef.current).catch(() => {});
      }
      if (appRunRef.current !== null) loadAppResults(appRunRef.current).catch(() => {});
      const of = name ? ` (${name})` : "";
      if (e.kind === "done") notify(`Đã chạy xong${of}.`);
      if (e.kind === "cancelled") notify(`Đã dừng${of}. Bấm chạy lại để tiếp tục từ câu chưa xong.`);
      if (e.kind === "error") notify(`Job dừng vì lỗi${of}: ${e.message}`, "error");
    }
  }, (up) => {
    // After a (re)connect we may have missed a terminal event: ask the server.
    if (up) api.jobs().then((cur) => setJobs((js) => jobsFromServer(js, cur))).catch(() => {});
  }), [loadItems, loadSets, loadAppRuns, loadAppResults]);

  const appMode = section === "step2";
  // Step 2 filters on the app verdict of the selected run; step 1 on the Block 1 status.
  const statusOf = useCallback((it: Item) => (appMode ? appResults.get(it.id)?.status : it.status),
    [appMode, appResults]);
  // A wrong case (by the machine) that no person has listened to and checked yet.
  const awaitsHumanCheck = useCallback((it: Item) => {
    const ar = appMode ? appResults.get(it.id) : undefined;
    if (appMode && !ar) return false;
    return canHumanCheck(it, ar, round) && !humanCheckOf(it, ar);
  }, [appMode, appResults, round]);
  const matchesFilter = useCallback((it: Item) => {
    if (filter === "all") return true;
    if (filter === HUMAN_PENDING) return awaitsHumanCheck(it);
    if (filter === NOT_APPROVED) return appMode && !step2Approved(it, round);
    if ((R2_FILTERS as readonly string[]).includes(filter)) return !appMode && it.r2_status === filter.slice(3);
    return statusOf(it) === filter;
  }, [filter, appMode, awaitsHumanCheck, statusOf, round]);
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((it) =>
      (!appMode || step2Listed(it)) && matchesFilter(it) &&
      (!q || it.text_raw.toLowerCase().includes(q) || it.tc_id.toLowerCase().includes(q) ||
        (it.text_tts ?? "").toLowerCase().includes(q)));
  }, [items, search, appMode, matchesFilter]);
  const selection = appMode ? sel2 : sel1;
  const setSelection = appMode ? setSel2 : setSel1;
  const isSelectable = appMode ? step2Selectable : step1Selectable;
  const visibleSelectable = visible.filter(isSelectable).map((i) => i.id);
  const selectedIds = selection.ids.size ? [...selection.ids] : null;

  const startApp = async (serial: string, profile: string, serial2?: string) => {
    if (setId === null) return;
    try {
      setJobLogs([]);
      const r = await api.startAppRun(setId, serial, profile, sel2.ids.size ? [...sel2.ids] : null, serial2);
      setJobs((js) => upsertJob(js, jobAfterStart(r.job_id, finishedJobs.current, "block2", setId)));
      await loadAppRuns(setId, r.id);
    } catch (e) {
      notifyError(e);
    }
  };

  // Cases of the shown run that "Chạy lại câu sai" runs again.
  const failedCases = useMemo(() => {
    const wrong: number[] = [];
    const opError: number[] = [];
    for (const it of items) {
      if (!step2Selectable(it)) continue;
      const st = appResults.get(it.id)?.status;
      if (st === "Sai") wrong.push(it.id);
      else if (st === "Lỗi thao tác") opError.push(it.id);
    }
    return { wrong, opError };
  }, [items, appResults, step2Selectable]);

  /** Runs ``itemIds`` (from the wrong-case menu) or the picked cases again inside ``runId``. */
  const rerunApp = async (runId: number, serial: string, itemIds?: number[]) => {
    const ids = itemIds ?? [...sel2.ids];
    if (setId === null || !ids.length) return;
    try {
      setJobLogs([]);
      const r = await api.rerunAppRun(runId, serial, ids);
      if (itemIds) {
        // the re-run rows turn "Chờ": a "Sai" filter would hide exactly the rows being run
        setFilter("all");
        notify(`Đang chạy lại ${ids.length} câu trong lần test #${runId}; kết quả cũ được giữ làm lịch sử.`);
      }
      setJobs((js) => upsertJob(js, jobAfterStart(r.job_id, finishedJobs.current, "block2", setId)));
      await Promise.all([loadAppRuns(setId, runId), loadAppResults(runId)]);
    } catch (e) {
      notifyError(e);
    }
  };

  const resumeApp = async (runId: number) => {
    try {
      const r = await api.resumeAppRun(runId);
      setJobs((js) => upsertJob(js, jobAfterStart(r.job_id, finishedJobs.current, "block2", setIdRef.current)));
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const patch = async (id: number, p: { text_tts?: string; enabled?: boolean }) => {
    try {
      const updated = await api.patchItem(id, p);
      setItems((prev) => prev.map((x) => (x.id === id ? updated : x)));
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  /** Step 2 checks the shown run's result for the row, step 1 the row's own verify verdict. */
  const humanCheck = async (it: Item, value: HumanCheck | null) => {
    try {
      const ar = appMode ? appResults.get(it.id) : undefined;
      if (ar) {
        const updated = await api.humanCheckApp(ar.id, value);
        // switching phone/run while the request ran must not paint this run's result on the other one
        setAppResults((prev) => withHumanCheck(prev, updated, appRunRef.current));
      } else {
        const updated = await api.humanCheckItem(it.id, value);
        setItems((prev) => prev.map((x) => (x.id === it.id ? updated : x)));
      }
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const changeRound = async (r: Round) => {
    if (setId === null) return;
    try {
      const saved = await api.setStep2Round(setId, r);
      setSets((ss) => ss.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)));
      notify(`Bước 2 dùng kết quả Round ${r} của Bước 1.`);
    } catch (e) {
      notifyError(e);
    }
  };

  const rulesSaved = (changed: number) => {
    notify(`Đã lưu rules · Round 2 chấm lại: ${changed} câu đổi trạng thái`);
    // Round 2 was scored again in every set: refresh the list too, not only the open set's rows
    loadSets().catch(() => {});
    if (setIdRef.current !== null) loadItems(setIdRef.current).catch(() => {});
  };

  const startBlock1 = async (action: "generate" | "verify" | "regenerate", ids: number[] | null) => {
    if (setId === null) return;
    try {
      const r = await api[action](setId, ids);
      setJobs((js) => upsertJob(js, jobAfterStart(r.job_id, finishedJobs.current, "block1", setId,
        action === "regenerate")));
    } catch (e) {
      notifyError(e);
    }
  };

  const exportForm = async () => {
    if (appRunId === null) return;
    try {
      await api.downloadFormReport(appRunId);
    } catch (e) {
      notifyError(e);
    }
  };

  const exportZip = async (audio: ZipAudio) => {
    if (appRunId === null) return;
    try {
      await api.downloadSessionZip(appRunId, audio, audio === "selected" ? [...sel2.ids] : null);
      setDialog(null);
    } catch (e) {
      notifyError(e);
    }
  };

  const stop = async (jobId: string) => {
    await api.cancelJob(jobId).catch((e) => notify(e.message, "error"));
  };

  const deleteSet = async (id: number) => {
    const name = sets.find((s) => s.id === id)?.name ?? `#${id}`;
    try {
      await api.deleteSet(id);
      const left = await loadSets();
      // The open set is gone: open the next one (the list is newest first) instead of a dangling id.
      if (setIdRef.current === id) setSetId(left[0]?.id ?? null);
      notify(`Đã xóa bộ "${name}".`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const exportSet = async (id: number) => {
    try {
      await api.exportSet(id);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const importSet = async (file: File) => {
    try {
      const r = await api.importSet(file);
      await loadSets();
      setSetId(r.id);
      notify(r.missing_audio > 0
        ? `Đã nạp bộ audio. ${r.missing_audio} câu thiếu audio, cần sinh lại.`
        : "Đã nạp bộ audio.");
    } catch (e) {
      notifyError(e);
    }
  };

  const clearAll = async () => {
    try {
      const { sets: n } = await api.clearAllData();
      const left = await loadSets();
      setSetId(left[0]?.id ?? null);
      notify(`Đã xóa toàn bộ dữ liệu (${n} bộ audio).`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const report = async (format: "xlsx" | "csv") => {
    if (setId === null) return;
    try {
      await api.downloadReport(setId, format, appMode ? appRunId : null);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const block1Blocked = blockReason(laneBlocker(jobs, "block1", setId), "block1");
  // "Sinh lại" swaps WAVs an app test on this set may be playing: it also waits for Block 2 here.
  const regenBlocked = blockReason(laneBlocker(jobs, "block1", setId, true), "block1");
  const block2Blocked = blockReason(laneBlocker(jobs, "block2", setId), "block2");
  const anyJob = jobs[0] ?? null;
  const current = sets.find((s) => s.id === setId);
  // A set holding another provider's audio: Sinh / Sinh lại are refused (RunBar says why).
  const mixedProvider = !!current?.tts_provider && current.tts_provider !== (settings?.tts_provider ?? "vieneu");
  const currentRun = appRuns.find((r) => r.id === appRunId);
  const pairRun = currentRun?.pair_run_id ? appRuns.find((r) => r.id === currentRun.pair_run_id) : undefined;
  // Both runs of one job in a fixed order (the older run = the first phone picked).
  const pair = currentRun && pairRun ? ([currentRun, pairRun].sort((a, b) => a.id - b.id) as [AppRun, AppRun]) : null;
  // Watching another phone in the device panel shows its results: the other run of this pair,
  // else that phone's newest run in this set.
  const followPhone = (serial: string) => {
    if (!currentRun || currentRun.serial === serial) return;
    const run = pairRun?.serial === serial ? pairRun : appRuns.find((r) => r.serial === serial);
    if (run) setAppRunId(run.id);
  };
  const listedItems = items.filter(step2Listed);
  const readyCount = items.filter(step2Selectable).length;
  const summary = appMode ? countBy(listedItems, (it) => appResults.get(it.id)?.status) : countBy(items, (it) => it.status);
  summary[HUMAN_PENDING] = (appMode ? listedItems : items).filter(awaitsHumanCheck).length;
  if (appMode) summary[NOT_APPROVED] = listedItems.filter((it) => !step2Approved(it, round)).length;
  else for (const f of R2_FILTERS) summary[f] = items.filter((it) => it.r2_status === f.slice(3)).length;
  const total = appMode ? listedItems.length : items.length;

  // Headline numbers next to the title: what the user checks after every run.
  let kpis = null;
  if (current && !appMode) {
    // "Cần nghe lại" counts as checked but neither passed nor rejected.
    const review = summary["Cần nghe lại"] ?? 0;
    const failed = summary["Audio không đạt"] ?? 0;
    const passRatio = passRate(summary["Đạt"] ?? 0, failed + review);
    const rejectRatio = passRatio === null ? null : failed / ((summary["Đạt"] ?? 0) + failed + review);
    const tooMany = rejectRatio !== null && rejectRatio > (settings?.reject_warn_ratio ?? 0.1);
    kpis = (
      <>
        <span className="kpi"><b>{items.length}</b> câu</span>
        <span className="kpi ok" title="Round 1: câu STT chấm không dùng rules"><b>{formatPct(passRatio)}</b> <span>Đạt R1</span></span>
        <span className="kpi ok" title="Round 2: cùng câu STT, chấm có áp rules">
          <b>{formatPct(roundPass(items, (it) => it.r2_status))}</b> <span>Đạt R2</span>
        </span>
        <span className={`kpi ${tooMany ? "bad" : ""}`} title={tooMany ? "Tỉ lệ loại vượt ngưỡng cảnh báo" : undefined}>
          <b>{formatPct(rejectRatio)}</b> Loại
        </span>
        {review > 0 && (
          <span className="kpi warn" title="Câu ngắn (≤ 3 chữ) STT nghe sai: nghe lại audio để quyết định">
            <b>{review}</b> Cần nghe lại
          </span>
        )}
      </>
    );
  } else if (current && currentRun) {
    kpis = (
      <>
        <span className="kpi ok"><b>{formatPct(passRate(currentRun.summary["Đúng"] ?? 0, currentRun.summary["Sai"] ?? 0))}</b> Đúng</span>
        <span className="kpi muted">#{currentRun.id} · {currentRun.device_model ?? currentRun.serial}
          {currentRun.app_version ? ` · app ${currentRun.app_version}` : ""}</span>
        {pair && <PairTabs runs={pair} devices={devices} current={currentRun.id} onSelect={setAppRunId} />}
      </>
    );
  } else if (current) {
    kpis = <span className="kpi"><b>{readyCount}</b> câu có audio sẵn sàng</span>;
  }

  return (
    <div className={`layout ${appMode ? "" : "no-device"}`}>
      <Sidebar
        section={section}
        step2Ready={step2Ready}
        onSection={(s) => {
          setSection(s);
          setFilter("all");
        }}
        health={health}
        sets={sets}
        currentSetId={setId}
        onSelectSet={setSetId}
        onDeleteSet={deleteSet}
        onExportSet={exportSet}
        onImportSet={importSet}
        onClearAll={clearAll}
        deleteLocked={anyJob ? `Đang chạy: ${anyJob.name} — dừng job trước khi xóa, xuất hoặc nạp bộ audio` : null}
        device={deviceStatus}
      />
      <main className="center">
        <header className="center-head">
          <div className="title-block">
            <h1 className="ellipsis">{current ? current.name : "Chưa có bộ audio"}</h1>
            {current && (
              <span className="muted small ellipsis" title={current.sheets.join(", ")}>
                {current.source_file} · {current.sheets.length} sheet · giọng Bắc {voiceName(current, current.voice)}
                {" · "}Trung {voiceName(current, current.voice_trung || current.voice)}
                {" · "}Nam {voiceName(current, current.voice_nam || current.voice)}
              </span>
            )}
          </div>
          {kpis && <div className="kpis">{kpis}</div>}
        </header>
        <RunBar
          mode={appMode ? "step2" : "step1"}
          selectedCount={selection.ids.size}
          onClearSelection={() => setSelection(emptySelection)}
          hasSet={setId !== null}
          ttsProvider={settings?.tts_provider}
          sttProvider={settings?.stt_provider}
          setProvider={current?.tts_provider}
          jobs={jobs}
          blocked={appMode ? block2Blocked : block1Blocked}
          regenBlocked={regenBlocked}
          statuses={appMode ? [...APP_STATUSES, HUMAN_PENDING, NOT_APPROVED] : [...STATUSES, ...R2_FILTERS, HUMAN_PENDING]}
          round={round}
          onRound={changeRound}
          onOpenRules={() => setDialog("rules")}
          summary={summary}
          total={total}
          filter={filter}
          search={search}
          onFilter={setFilter}
          onSearch={setSearch}
          onImport={() => setDialog("import")}
          onGenerate={() => startBlock1("generate", selectedIds)}
          onVerify={() => startBlock1("verify", selectedIds)}
          onRegenerate={() => startBlock1("regenerate", selectedIds)}
          onStop={stop}
          onReport={report}
          settingsSaving={settingsSaving}
          settingsControls={settings ? (
            <RunSettings settings={settings} busy={!!anyJob} saving={settingsSaving} setCount={sets.length} onSave={saveSettings}
              vbee={health?.vbee} onProviders={changeProviders} onVbeeConnected={() => { loadSettings(); refreshHealth(); }} />
          ) : settingsLoadFailed ? (
            <span className="small">Chưa tải được cài đặt. <button className="link-btn" onClick={loadSettings}>Thử lại</button></span>
          ) : <span className="muted small">Đang tải cài đặt…</span>}
          appActions={appMode && setId !== null && (
          <AppRunPanel
            devices={devices}
            profiles={profiles}
            runs={appRuns}
            runId={appRunId}
            busy={!!block2Blocked || settingsSaving}
            blockedReason={block2Blocked}
            readyCount={readyCount}
            selectedCount={sel2.ids.size}
            onExportForm={exportForm}
            onExportZip={() => setDialog("zip")}
            onStart={startApp}
            onSaveProfile={saveProfile}
            onResume={resumeApp}
            onRerun={rerunApp}
            failed={failedCases}
            onSelectRun={setAppRunId}
            onSetThreshold={setRunThreshold}
          />
          )}
        />
        {setId === null ? (
          <div className="empty">
            <p>Nạp file testcase (.xlsx / .csv) để bắt đầu.</p>
            <button className="btn primary" disabled={settingsSaving} onClick={() => setDialog("import")}>Nạp file</button>
          </div>
        ) : (
          <ItemTable
            items={visible}
            onPatch={patch}
            onHumanCheck={humanCheck}
            round={round}
            app={appMode ? appResults : undefined}
            showSheet={(current?.sheets.length ?? 0) > 1}
            selected={selection.ids}
            isSelectable={isSelectable}
            onRowSelect={(index, shift) => {
              const id = visible[index]?.id;
              const pos = visibleSelectable.indexOf(id);
              if (pos >= 0) setSelection((s) => clickRow(s, visibleSelectable, pos, shift));
            }}
            onToggleAll={() => setSelection((s) => toggleAllVisible(s, visibleSelectable))}
            onRegenerate={appMode || regenBlocked || settingsSaving || mixedProvider ? undefined
              : (id) => startBlock1("regenerate", [id])}
          />
        )}
      </main>
      {appMode && (
        <DevicePanel
          device={device}
          jobLogs={logsFor(jobLogs, appRunId)}
          serial={currentRun?.serial ?? null}
          onPick={followPhone}
          profile={profiles[0] ?? null}
          onProfileSaved={(p) => { setProfiles((ps) => ps.map((x) => (x.name === p.name ? p : x))); notify(`Đã lưu hồ sơ ${p.name}`); }}
        />
      )}

      {dialog === "import" && (
        <ImportDialog
          onClose={() => setDialog(null)}
          onCreated={async (id) => {
            await loadSets();
            setSetId(id);
            setFilter("all");
            notify("Đã tạo bộ audio.");
          }}
        />
      )}
      {dialog === "zip" && currentRun && (
        <ExportZipDialog
          totalCount={appResults.size}
          failedCount={(currentRun.summary["Sai"] ?? 0) + (currentRun.summary["Lỗi thao tác"] ?? 0)}
          selectedCount={sel2.ids.size}
          onClose={() => setDialog(null)}
          onExport={exportZip}
        />
      )}
      <RulesDialog open={dialog === "rules"} busy={jobs.some((j) => j.lane === "block1")}
        onClose={() => setDialog(null)} onSaved={rulesSaved} />
      {toast && <div className={`toast ${toast.kind}`}>{toast.text}</div>}
    </div>
  );
}
