import { useEffect, useRef, useState } from "react";
import { ApiError, api, type Rules } from "../api";
import {
  RULES_TEMPLATE, downloadJson, duplicateWords, mergeRules, parseRulesFile, rowsToRules, rulesToRows, wordKey,
  type RuleRow,
} from "../rulesFile";
import { Icon } from "./Icon";

interface Props {
  open: boolean;
  /** A step 1 job is running: saving would race the verify, so Lưu is locked. */
  busy: boolean;
  onClose: () => void;
  /** After a save; `changed` = rows whose Round 2 verdict changed. */
  onSaved: (changed: number) => void;
}

type Row = RuleRow & { id: number };

/** ``fatal``: the file itself is unusable, so only its problem is shown and nothing can be applied. */
interface Preview { incoming: Rules; replaceAdded: number; errors: string[]; fatal: boolean }

const GRID = { gridTemplateColumns: "130px minmax(120px, 1fr) minmax(120px, 1fr) 40px" };
let nextId = 1;
const withIds = (rows: RuleRow[]): Row[] => rows.map((r) => ({ ...r, id: nextId++ }));
/** A row with nothing to save (an ignore row's hidden replacement does not count). */
const blank = (r: RuleRow) => !r.word.trim() && (r.kind === "ignore" || !r.to.trim());
/** Words quoted in error messages ("nha": …), as rows compare them: the rows to mark. */
const quotedWords = (errors: string[]) =>
  new Set(errors.flatMap((e) => [...e.matchAll(/"([^"]+)"/g)].map((m) => wordKey(m[1]))));

function readText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(reader.error ?? new Error("Không đọc được file"));
    reader.readAsText(file, "utf-8");
  });
}

export function RulesDialog({ open, busy, onClose, onSaved }: Props) {
  const [saved, setSaved] = useState<Rules>({ equivalents: {}, ignore: [] });
  const [rows, setRows] = useState<Row[]>([]);
  const [search, setSearch] = useState("");
  const [errors, setErrors] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mode, setMode] = useState<"merge" | "replace">("merge");
  // Lưu waits for the stored rules: saving a table that never loaded would overwrite them.
  const [loaded, setLoaded] = useState(false);
  const [fileProblem, setFileProblem] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    // a reopened popup starts from the stored rules, never from edits cancelled last time
    setSearch(""); setErrors([]); setPreview(null); setRows([]); setLoaded(false); setFileProblem(null);
    let live = true;
    api.rules().then(({ error, ...r }) => {
      if (!live) return;
      setSaved(r);
      setRows(withIds(rulesToRows(r)));
      setFileProblem(error ?? null);
      setLoaded(true);
    }).catch((e: Error) => { if (live) setErrors([e.message]); });
    return () => { live = false; };
  }, [open]);

  if (!open) return null;

  const q = search.trim().toLowerCase();
  const shown = q ? rows.filter((r) => r.word.toLowerCase().includes(q) || r.to.toLowerCase().includes(q)) : rows;
  const count = rows.filter((r) => !blank(r)).length;
  const update = (id: number, patch: Partial<RuleRow>) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  const save = async () => {
    const dups = duplicateWords(rows);
    if (dups.length) {
      setErrors(dups.map((w) => `"${w}": trùng với một từ khác trong bảng — sửa hoặc xoá một dòng`));
      return;
    }
    setSaving(true);
    setErrors([]);
    try {
      const res = await api.saveRules(rowsToRules(rows.filter((r) => !blank(r))));
      setSaved(res.rules);
      onSaved(res.changed);
      onClose();
    } catch (e) {
      setErrors(e instanceof ApiError && e.errors.length ? e.errors : [(e as Error).message]);
    } finally {
      setSaving(false);
    }
  };

  const readFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      const { rules: incoming, errors: bad, fatal } = parseRulesFile(await readText(file));
      setMode("merge");
      setPreview({ incoming, replaceAdded: rulesToRows(incoming).length, errors: bad, fatal });
    } catch (e) {
      setErrors([`Không đọc được file ${file.name}: ${(e as Error)?.message ?? e}`]);
    } finally {
      if (fileRef.current) fileRef.current.value = ""; // the same file can be picked again
    }
  };

  const current = () => rowsToRules(rows.filter((r) => !blank(r)));
  // counted against the table as it is now, for the mode picked
  const merged = preview && !preview.fatal ? mergeRules(current(), preview.incoming, "merge") : null;

  const applyImport = () => {
    if (!preview) return;
    const res = mergeRules(current(), preview.incoming, mode);
    setRows(withIds(rulesToRows(res.rules)));
    setSearch(""); // imported rows must not hide behind an old search
    setPreview(null);
  };

  const refused = quotedWords(errors);

  return (
    // clicking outside keeps the popup: only Huỷ / ✕ throw the edits away
    <div className="modal-backdrop">
      <div className="modal rules-modal" role="dialog" aria-label="Rules chấm Round 2" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>Rules chấm Round 2</h2>
          <button className="icon-btn" title="Đóng" onClick={onClose} disabled={saving}>✕</button>
        </header>
        <div className="rules-toolbar">
          <label className="search">
            <Icon name="search" size={13} />
            <input aria-label="Tìm rules" placeholder="Tìm từ..." value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <button className="btn" onClick={() => { setSearch(""); setRows((rs) => [...withIds([{ kind: "eq", word: "", to: "" }]), ...rs]); }}>
            + Thêm
          </button>
          <span className="spacer" />
          <button className="btn" onClick={() => fileRef.current?.click()} title="Nạp rules từ file JSON">
            <Icon name="upload" size={13} />Import
          </button>
          <input ref={fileRef} type="file" accept=".json,application/json" hidden aria-label="Chọn file rules"
            onChange={(e) => void readFile(e.target.files?.[0])} />
          <button className="btn" onClick={() => downloadJson("rules-mau.json", RULES_TEMPLATE)} title="File mẫu có hướng dẫn">
            <Icon name="download" size={13} />Tải mẫu
          </button>
          <button className="btn" onClick={() => downloadJson("rules.json", saved)} title="Rules đang lưu, để chép sang máy khác">
            <Icon name="download" size={13} />Xuất
          </button>
        </div>

        {preview && (
          <div className="rules-preview" role="region" aria-label="Xem trước import">
            {preview.fatal || !merged ? <b>Không dùng được file này</b>
              : mode === "merge" ? <b>{merged.added} mới, {merged.overwritten.length} ghi đè</b>
                : <b>Thay {count} luật đang có bằng {preview.replaceAdded} luật trong file</b>}
            {mode === "merge" && merged && merged.overwritten.length > 0 && (
              <ul>{merged.overwritten.map((o, i) => <li key={i}>{o.word}: {o.from} → {o.to}</li>)}</ul>
            )}
            {preview.errors.length > 0 && (
              <ul className="rules-errors">{preview.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
            )}
            <div className="rules-preview-actions">
              {!preview.fatal && (
                <>
                  <label className="radio-line">
                    <input type="radio" name="rules-import" checked={mode === "merge"} onChange={() => setMode("merge")} />Gộp
                  </label>
                  <label className="radio-line" title={`Bỏ hết rules đang có, chỉ giữ ${preview.replaceAdded} luật trong file`}>
                    <input type="radio" name="rules-import" checked={mode === "replace"} onChange={() => setMode("replace")} />Thay toàn bộ
                  </label>
                </>
              )}
              <span className="spacer" />
              <button className="btn" onClick={() => setPreview(null)}>{preview.fatal ? "Đóng" : "Bỏ"}</button>
              {!preview.fatal && <button className="btn primary" onClick={applyImport}>Áp vào bảng</button>}
            </div>
          </div>
        )}

        <div className="table rules-table">
          <div className="row head" style={GRID}>
            <span>Loại</span><span>Từ</span><span>Thay bằng</span><span />
          </div>
          <div className="table-body">
            {shown.map((r) => (
              <div key={r.id} className={`row ${refused.has(wordKey(r.word)) ? "invalid" : ""}`} style={GRID}
                data-testid="rule-row" aria-invalid={refused.has(wordKey(r.word)) || undefined}>
                <span>
                  <select aria-label="Loại" value={r.kind} onChange={(e) => update(r.id, { kind: e.target.value as RuleRow["kind"] })}>
                    <option value="eq">Tương đương</option>
                    <option value="ignore">Bỏ qua</option>
                  </select>
                </span>
                <span><input className="cell-input" aria-label="Từ" value={r.word} onChange={(e) => update(r.id, { word: e.target.value })} /></span>
                <span>
                  {r.kind === "eq"
                    ? <input className="cell-input" aria-label="Thay bằng" value={r.to} onChange={(e) => update(r.id, { to: e.target.value })} />
                    : <span className="muted">—</span>}
                </span>
                <span>
                  <button className="icon-btn" title="Xoá" onClick={() => setRows((rs) => rs.filter((x) => x.id !== r.id))}>
                    <Icon name="trash" size={13} />
                  </button>
                </span>
              </div>
            ))}
            {shown.length === 0 && <div className="muted rules-empty">{q ? "Không có luật nào khớp" : "Chưa có luật nào"}</div>}
          </div>
        </div>

        {fileProblem && <div className="rules-errors" role="status">{fileProblem}</div>}
        {errors.length > 0 && <ul className="rules-errors" role="alert">{errors.map((e, i) => <li key={i}>{e}</li>)}</ul>}

        <footer>
          <span className="small muted">{count} luật · chỉ áp ở Round 2</span>
          <button className="btn" onClick={onClose} disabled={saving}>Huỷ</button>
          <button className="btn primary" onClick={() => void save()} disabled={saving || busy || !loaded}
            title={busy ? "Đang chạy job Bước 1 — chờ xong rồi lưu" : "Lưu và chấm lại Round 2"}>
            {saving ? "Đang lưu…" : "Lưu"}
          </button>
        </footer>
      </div>
    </div>
  );
}
