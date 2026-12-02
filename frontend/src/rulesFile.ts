import type { Rules } from "./api";

/** One line of the rules popup: an equivalent word (`to` = its replacement) or an ignored word. */
export interface RuleRow { kind: "eq" | "ignore"; word: string; to: string }

export interface Overwrite { word: string; from: string; to: string }

const IGNORED = "(bỏ qua)";

export const RULES_TEMPLATE = {
  _huong_dan: "equivalents: từ trái được đổi thành từ phải trước khi so sánh. ignore: từ/cụm từ bị bỏ khỏi cả câu gốc"
    + " và câu STT. Không phân biệt hoa thường, chỉ khớp nguyên từ. Chỉ áp ở Round 2.",
  equivalents: { nha: "nhé", sđt: "số điện thoại" },
  ignore: ["ạ", "ơi", "làm ơn"],
};

const empty = (): Rules => ({ equivalents: {}, ignore: [] });

// Two tone-placement conventions ("hòa" / "hoà"): the server keeps the tone on the second vowel of an open syllable.
const TONE = `[${String.fromCharCode(0x300, 0x301, 0x303, 0x309, 0x323)}]`; // huyền, sắc, ngã, hỏi, nặng (combining)
const OLD_TONE = new RegExp(String.raw`(o)(${TONE})([ae])(?![\p{L}\p{M}\p{N}])|(u)(${TONE})(y)(?![\p{L}\p{M}\p{N}])`, "gu");

/** A word as the server compares it: lower case, one tone convention, punctuation dropped, single spaces.
 *  (The server also reads numbers out; the preview does not, so "2" and "hai" still look different here.) */
export function wordKey(w: string): string {
  const toned = w.toLowerCase().normalize("NFD")
    .replace(OLD_TONE, (_m, o, t1, v, u, t2, y) => (o ? o + v + t1 : u + y + t2)).normalize("NFC");
  return toned.replace(/[^\p{L}\p{M}\p{N}\s]|_/gu, " ").split(/\s+/).filter(Boolean).join(" ");
}
const key = wordKey;

export function rulesToRows(r: Rules): RuleRow[] {
  return [
    ...Object.entries(r.equivalents).map(([word, to]) => ({ kind: "eq" as const, word, to })),
    ...r.ignore.map((word) => ({ kind: "ignore" as const, word, to: "" })),
  ];
}

export function rowsToRules(rows: RuleRow[]): Rules {
  const out = empty();
  for (const row of rows) {
    if (row.kind === "eq") out.equivalents[row.word] = row.to;
    else out.ignore.push(row.word);
  }
  return out;
}

/** A rules file read in the browser; entries of the wrong type are reported and left out. ``fatal``: the file
 *  itself is unusable (not JSON, wrong shape) — nothing from it may be applied. */
export function parseRulesFile(text: string): { rules: Rules; errors: string[]; fatal: boolean } {
  let data: unknown;
  try {
    data = JSON.parse(text.replace(/^﻿/, ""));
  } catch {
    return { rules: empty(), errors: ["File không phải JSON hợp lệ"], fatal: true };
  }
  if (typeof data !== "object" || data === null || Array.isArray(data)) {
    return { rules: empty(), errors: ["File rules phải là một object JSON có \"equivalents\" và/hoặc \"ignore\""],
      fatal: true };
  }
  const obj = data as Record<string, unknown>;
  const rules = empty();
  const errors: string[] = [];
  let fatal = false;
  const eq = obj.equivalents ?? {};
  if (typeof eq !== "object" || eq === null || Array.isArray(eq)) {
    errors.push("\"equivalents\" phải là object dạng {\"từ\": \"thay bằng\"}");
    fatal = true;
  } else {
    for (const [w, to] of Object.entries(eq as Record<string, unknown>)) {
      if (w.startsWith("_")) continue;
      if (typeof to === "string") rules.equivalents[w] = to;
      else errors.push(`"${w}": thay bằng phải là chữ`);
    }
  }
  const ig = obj.ignore ?? [];
  if (!Array.isArray(ig)) {
    errors.push("\"ignore\" phải là danh sách [\"từ\", ...]");
    fatal = true;
  } else {
    for (const w of ig) {
      if (typeof w === "string") rules.ignore.push(w);
      else errors.push(`Từ bỏ qua ${JSON.stringify(w)}: phải là chữ`);
    }
  }
  return { rules: fatal ? empty() : rules, errors, fatal };
}

/** Words typed more than once (the server would refuse them; a plain object would keep only the last). */
export function duplicateWords(rows: RuleRow[]): string[] {
  const seen = new Set<string>();
  const dups: string[] = [];
  for (const r of rows) {
    const k = key(r.word);
    if (!k) continue;
    if (seen.has(k)) dups.push(r.word.trim());
    seen.add(k);
  }
  return dups;
}

/** Rules after an import: "merge" adds the file's words to the current ones (the file wins), "replace" keeps only the file. */
export function mergeRules(current: Rules, incoming: Rules, mode: "merge" | "replace"):
  { rules: Rules; added: number; overwritten: Overwrite[] } {
  const inRows = rulesToRows(incoming);
  if (mode === "replace") return { rules: rowsToRules(inRows), added: inRows.length, overwritten: [] };
  const rows = rulesToRows(current);
  const at = new Map(rows.map((r, i) => [key(r.word), i]));
  const overwritten: Overwrite[] = [];
  let added = 0;
  for (const r of inRows) {
    const i = at.get(key(r.word));
    if (i === undefined) {
      at.set(key(r.word), rows.length);
      rows.push(r);
      added++;
      continue;
    }
    const old = rows[i];
    const from = old.kind === "eq" ? old.to : IGNORED;
    const to = r.kind === "eq" ? r.to : IGNORED;
    if (old.kind !== r.kind || key(from) !== key(to)) overwritten.push({ word: old.word, from, to });
    rows[i] = { ...r, word: old.word };
  }
  return { rules: rowsToRules(rows), added, overwritten };
}

/** Save ``data`` as a pretty-printed JSON file. */
export function downloadJson(name: string, data: unknown): void {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
