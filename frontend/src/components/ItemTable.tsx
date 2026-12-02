import { useEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { api, type AppResult, type HumanCheck, type Item, type Round, type WordOp } from "../api";
import { formatPct, renderOps } from "../format";
import {
  NOT_APPROVED, STATUS_CLASS, VERIFY_CLASS, canHumanCheck, humanCheckOf, roundStatus, step2Approved,
} from "../status";
import { Icon } from "./Icon";

const ROW_H = 34;
const NONE: ReadonlySet<number> = new Set();

interface Props {
  items: Item[];
  onPatch: (id: number, patch: { text_tts?: string; enabled?: boolean }) => void;
  /** Block 2: results of the selected app run, keyed by item id. Switches the STT columns to the app's. */
  app?: Map<number, AppResult>;
  /** Show the Sheet column (only worth its width when the set spans several sheets). */
  showSheet?: boolean;
  /** Case selection (ids). Without `onRowSelect` the checkboxes are inert. */
  selected?: ReadonlySet<number>;
  isSelectable?: (it: Item) => boolean;
  onRowSelect?: (index: number, shift: boolean) => void;
  onToggleAll?: () => void;
  /** Step 1: a ⟳ button on rows that have audio. */
  onRegenerate?: (id: number) => void;
  /** A person's Đúng/Sai (null = clear) on a case the machine graded wrong; without it the picks are read-only. */
  onHumanCheck?: (it: Item, value: HumanCheck | null) => void;
  /** The set's Block 1 round that approves rows for step 2 (also the one a person checks in step 1). */
  round?: Round;
}

const VERIFY_OF: Record<string, string> = { "Đạt": "Đạt", "Audio không đạt": "Không đạt", "Cần nghe lại": "Cần nghe lại" };
const R1_FAILED = new Set(["Audio không đạt", "Cần nghe lại"]);

/** Wrong words as "a→b; -c; +d" for a tooltip. */
function opsText(ops: WordOp[]): string {
  return ops.filter((o) => o.op !== "equal")
    .map((o) => (o.op === "sub" ? `${o.ref}→${o.hyp}` : o.op === "del" ? `-${o.ref}` : `+${o.hyp}`)).join("; ");
}

/** Round 2 verdict: the STT text scored again with the rules. */
function Round2Cell({ it }: { it: Item }) {
  if (!it.r2_status) return <span className="muted">—</span>;
  const rescued = it.r2_status === "Đạt" && R1_FAILED.has(it.status);
  const lines = [`Round 2 (có rules): ${it.r2_status}`];
  if (rescued) lines.push("Đạt nhờ rules — Round 1 trượt");
  // the two sentences exactly as compared, rebuilt from the word alignment
  const ops = it.r2_ops ?? [];
  if (ops.length) {
    lines.push(`Câu gốc (sau rules): ${ops.flatMap((o) => (o.ref ? [o.ref] : [])).join(" ")}`);
    lines.push(`STT (sau rules): ${ops.flatMap((o) => (o.hyp ? [o.hyp] : [])).join(" ") || "(trống)"}`);
  }
  const wrong = opsText(ops);
  if (wrong) lines.push(`Từ sai: ${wrong}`);
  if (it.r2_wer == null) lines.push("Câu không còn từ nào sau khi áp rules — nghe lại để quyết định");
  return (
    <>
      <span className={`badge ${STATUS_CLASS[it.r2_status] ?? ""}`} title={lines.join("\n")}>{it.r2_status}</span>
      {rescued && <span className="r2-rules" title="Đạt nhờ rules (Round 1 trượt)">✓</span>}
      {it.r2_wer != null && <small className="muted">{formatPct(it.r2_wer)}</small>}
    </>
  );
}

function HumanCheckPick({ it, ar, app, round, onHumanCheck }:
  { it: Item; ar: AppResult | undefined; app: boolean; round: Round; onHumanCheck?: Props["onHumanCheck"] }) {
  // step 2 judges the app's result (none yet = nothing to judge); step 1 the STT check of the set's round
  if (app ? !ar || !canHumanCheck(it, ar) : !canHumanCheck(it, undefined, round)) return <span className="muted">—</span>;
  const value = humanCheckOf(it, ar);
  return (
    <select
      className={`human-check ${value ? STATUS_CLASS[value === "Đúng" ? "Đúng" : "Sai"] : ""}`}
      aria-label={`Human check ${it.tc_id}`}
      title="Nghe lại rồi chốt: câu này thực ra Đúng hay Sai"
      value={value ?? ""}
      disabled={!onHumanCheck}
      onChange={(e) => onHumanCheck?.(it, (e.target.value || null) as HumanCheck | null)}
    >
      <option value="">—</option>
      <option value="Đúng">Đúng</option>
      <option value="Sai">Sai</option>
    </select>
  );
}

function HeadCheckbox({ checked, indeterminate, disabled, onChange }:
  { checked: boolean; indeterminate: boolean; disabled: boolean; onChange: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = indeterminate; }, [indeterminate]);
  return <input ref={ref} type="checkbox" aria-label="Chọn tất cả" title="Chọn / bỏ chọn các dòng đang hiển thị"
    checked={checked} disabled={disabled} onChange={onChange} />;
}

function Ops({ ops }: { ops: WordOp[] }) {
  return (
    <span>
      {renderOps(ops).map((s, i) => (
        <span key={i}><span className={`op-${s.kind}`} title={s.title}>{s.text}</span>{" "}</span>
      ))}
    </span>
  );
}

function AppText({ r }: { r: AppResult | undefined }) {
  if (!r) return <span className="muted">chưa test</span>;
  if (r.status === "Lỗi thao tác") return <span className="muted" title={r.log ?? ""}>{r.error}</span>;
  if (r.status === "Chờ") return <span className="muted">chưa test</span>;
  if (!r.ops.length) return <span>{r.app_text || <i className="muted">(app không trả câu)</i>}</span>;
  return <Ops ops={r.ops} />;
}

/** The badge tooltip: the error or status, then the earlier attempts of a case run again. */
function appTitle(r: AppResult | undefined): string {
  if (!r) return "";
  const now = r.error ?? r.status;
  if (!r.history?.length) return now;
  const past = r.history.map((h, i) =>
    `Lần ${r.history!.length - i}: ${h.status}${h.app_text ? ` — "${h.app_text}"` : h.error ? ` — ${h.error}` : ""}`);
  return [`Lần ${r.history.length + 1} (hiện tại): ${now}`, ...past].join("\n");
}

function SttText({ item }: { item: Item }) {
  if (item.error && item.status === "Lỗi") return <span className="muted" title={item.error}>{item.error}</span>;
  if (!item.ref_text && !item.ops.length) return <span className="muted">—</span>;
  if (!item.ops.length) return <span>{item.ref_text}</span>;
  return <Ops ops={item.ops} />;
}

function EditableText({ item, onSave, readOnly }: { item: Item; onSave: (t: string) => void; readOnly?: boolean }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(item.text_tts ?? "");
  if (editing) {
    return (
      <input
        autoFocus
        className="cell-input"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => setEditing(false)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && value.trim()) { onSave(value.trim()); setEditing(false); }
          if (e.key === "Escape") setEditing(false);
        }}
      />
    );
  }
  return (
    <span
      className={`cell-text ${item.text_tts ? "" : "muted"}`}
      title={readOnly ? item.text_tts ?? item.text_raw : "Nhấp đúp để sửa câu đọc"}
      onDoubleClick={() => { if (readOnly) return; setValue(item.text_tts ?? item.text_raw); setEditing(true); }}
    >
      {/* A row without a reading text still shows what the sheet said, dimmed. */}
      {item.text_tts ?? item.text_raw}
    </span>
  );
}

function PlayButton({ item }: { item: Item }) {
  if (!item.audio_path) return <span className="play-slot" />;
  // The file name is the cache key (text+voice+attempt): it changes whenever the audio does.
  const version = item.audio_path.split(/[\\/]/).pop() ?? "";
  const play = () => { void new Audio(api.audioUrl(item.id, version)).play(); };
  return <button className="icon-btn play-slot" title="Nghe audio" onClick={play}><Icon name="play" size={12} /></button>;
}

function columns(app: boolean, sheet: boolean): string {
  return [
    "32px", "minmax(90px, 130px)", sheet && "minmax(90px, 150px)", "minmax(180px, 1fr)", "minmax(180px, 1.2fr)",
    "96px", app && "104px", "152px", !app && "152px", "100px", !app && "64px",
  ].filter(Boolean).join(" ");
}

export function ItemTable({
  items, onPatch, app, showSheet = false, selected = NONE, isSelectable = () => false, onRowSelect, onToggleAll, onRegenerate,
  onHumanCheck, round = 2,
}: Props) {
  const selectable = items.filter(isSelectable);
  const picked = selectable.filter((it) => selected.has(it.id)).length;
  const parentRef = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ROW_H,
    // Key measured heights by item, matching React's `key`: when filtering/re-runs shift rows, React reuses each
    // row's element (same size, so no ResizeObserver callback), and an index-keyed cache would hand a tall row
    // the height of whatever row used to sit at that index — rows then overlap.
    getItemKey: (i) => items[i].id,
    // Rows grow to fit wrapped text; fall back to the base height where layout is unavailable (tests).
    measureElement: (el) => Math.max(ROW_H, el.getBoundingClientRect().height),
    overscan: 12,
    initialRect: { width: 1200, height: 600 },
  });
  const grid = { gridTemplateColumns: columns(!!app, showSheet) };
  const verdict = app ? "Sai" : "Audio không đạt";

  return (
    <div className={`table ${app ? "app" : ""}`}>
      <div className="row head" style={grid}>
        <span>
          <HeadCheckbox
            checked={picked > 0 && picked === selectable.length}
            indeterminate={picked > 0 && picked < selectable.length}
            disabled={!onToggleAll || selectable.length === 0}
            onChange={() => onToggleAll?.()}
          />
        </span>
        <span>TC_ID</span>
        {showSheet && <span>Sheet</span>}
        <span>Câu đọc</span>
        <span>{app ? "Text app" : "Text STT tham chiếu"}</span>
        <span className="num hint" title={`MER: tỉ lệ lỗi theo từ, dùng để chấm. Đạt khi MER ≤ ngưỡng, vượt ngưỡng thì ${verdict}.\nCER (số nhỏ): lỗi theo ký tự, chỉ để tham khảo. CER thấp mà MER cao thường là sai dấu.`}>
          MER <small>CER</small>
        </span>
        {app && <span className="hint" title={`Kết quả verify audio ở Bước 1, Round ${round}. Chỉ câu Đạt, hoặc human check Đúng, mới được test trên app.`}>Verify</span>}
        <span className="hint" title={app ? undefined : "Round 1: câu STT nghe được, chấm không dùng rules"}>{app ? "Trạng thái" : "Round 1"}</span>
        {!app && <span className="hint" title="Round 2: cùng câu STT của Round 1, chấm lại có áp rules (tương đương / bỏ qua)">Round 2</span>}
        <span className="hint" title={`Người kiểm thử nghe lại câu ${verdict} rồi chốt Đúng / Sai. Ghi cạnh kết quả máy, có trong file Excel.`}>Human check</span>
        {!app && <span />}
      </div>
      <div ref={parentRef} className="table-body">
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((vr) => {
            const it = items[vr.index];
            const ar = app?.get(it.id);
            const wer = app ? ar?.wer : it.wer;
            const cer = app ? ar?.cer : it.cer;
            const rewritten = !!it.text_tts && it.text_tts !== it.text_raw;
            const locked = !!app && !step2Approved(it, round);
            const verify = VERIFY_OF[roundStatus(it, round) ?? ""] ?? "Chưa";
            return (
              <div
                key={it.id}
                data-row
                data-index={vr.index}
                ref={v.measureElement}
                className={`row ${it.enabled ? "" : "disabled"} ${locked ? "locked" : ""}`}
                style={{ ...grid, position: "absolute", top: 0, left: 0, right: 0, minHeight: ROW_H, transform: `translateY(${vr.start}px)` }}
              >
                <span>
                  <input
                    type="checkbox"
                    aria-label={`Chọn ${it.tc_id}`}
                    checked={selected.has(it.id)}
                    disabled={!onRowSelect || !isSelectable(it)}
                    onChange={() => {}}
                    onClick={(e) => onRowSelect?.(vr.index, e.shiftKey)}
                  />
                </span>
                <span className="cell-tc" title={`${it.sheet} · ${it.tc_id}${it.turn ? ` · lượt ${it.turn}` : ""} · dòng ${it.source_row}`}>
                  <span className="cell-wrap">{it.tc_id}</span>
                  {/* Only later turns are marked: a plain TC_ID reads as its first (often only) turn. */}
                  {it.turn && it.turn !== "1" && <small className="muted">·{it.turn}</small>}
                </span>
                {showSheet && <span className="cell-wrap muted" title={it.sheet}>{it.sheet}</span>}
                <span className="cell-tts">
                  <PlayButton item={it} />
                  <EditableText item={it} readOnly={!!app} onSave={(t) => onPatch(it.id, { text_tts: t })} />
                  {rewritten && (
                    <span className="raw-mark" title={`Câu gốc: ${it.text_raw}`} aria-label={`Câu gốc: ${it.text_raw}`}>
                      <Icon name="pencil" size={11} />
                    </span>
                  )}
                </span>
                <span className="cell-wrap">{app ? <AppText r={ar} /> : <SttText item={it} />}</span>
                <span className="num">{formatPct(wer)}{cer != null && <small className="muted cer">{formatPct(cer)}</small>}</span>
                {app && (
                  <span>
                    <span className={`badge ${VERIFY_CLASS[verify] ?? ""}`} title={`Verify audio Round ${round}: ${verify}`}>{verify}</span>
                  </span>
                )}
                <span>
                  {app && locked && (!ar || ar.status === "Chờ" || ar.status === "Lỗi thao tác") ? (
                    <span className="badge st-skip" title="Bước 1 chưa duyệt câu này: cần Đạt hoặc human check Đúng">
                      {NOT_APPROVED}
                    </span>
                  ) : app ? (
                    <span className={`badge ${STATUS_CLASS[ar?.status ?? ""] ?? ""}`} title={appTitle(ar)}>
                      {ar?.status ?? "—"}{ar?.history?.length ? ` ·${ar.history.length + 1}x` : ""}
                    </span>
                  ) : (
                    <span className={`badge ${STATUS_CLASS[it.status] ?? ""}`} title={it.skip_reason ?? it.error ?? it.status}>
                      {it.status}{it.attempts > 1 ? ` ·${it.attempts}x` : ""}
                    </span>
                  )}
                </span>
                {!app && <span className="cell-r2" data-testid={`round2-${it.id}`}><Round2Cell it={it} /></span>}
                <span><HumanCheckPick it={it} ar={ar} app={!!app} round={round} onHumanCheck={onHumanCheck} /></span>
                {!app && (
                  <span className="row-actions">
                    {onRegenerate && it.audio_path && (
                      <button className="icon-btn" title="Sinh lại audio" onClick={() => onRegenerate(it.id)}>
                        <Icon name="refresh" size={13} />
                      </button>
                    )}
                    <button
                      className={`icon-btn ${it.enabled ? "" : "off"}`}
                      title={it.text_tts ? "Bật/tắt câu này" : "Sửa câu đọc để bật lại"}
                      disabled={!it.text_tts}
                      onClick={() => onPatch(it.id, { enabled: !it.enabled })}
                    >
                      <Icon name="power" size={13} />
                    </button>
                  </span>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
