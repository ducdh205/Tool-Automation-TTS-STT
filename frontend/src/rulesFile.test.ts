import { duplicateWords, mergeRules, parseRulesFile, RULES_TEMPLATE, rowsToRules, rulesToRows } from "./rulesFile";

test("parseRulesFile rejects a JSON that is not an object", () => {
  const r = parseRulesFile("[]");
  expect(r.errors.length).toBeGreaterThan(0);
  expect(r.rules).toEqual({ equivalents: {}, ignore: [] });
});

test("parseRulesFile rejects text that is not JSON", () => {
  expect(parseRulesFile("not json").errors.length).toBe(1);
});

test("parseRulesFile strips a BOM and skips keys starting with _", () => {
  const r = parseRulesFile("﻿" + JSON.stringify({ _huong_dan: "x", ignore: ["ạ"] }));
  expect(r.errors).toEqual([]);
  expect(r.rules).toEqual({ equivalents: {}, ignore: ["ạ"] });
});

test("parseRulesFile drops entries of the wrong type, keeping the rest", () => {
  const r = parseRulesFile(JSON.stringify({ equivalents: { a: 1, nha: "nhé" }, ignore: ["ạ", 2] }));
  expect(r.errors.length).toBe(2);
  expect(r.rules).toEqual({ equivalents: { nha: "nhé" }, ignore: ["ạ"] });
});

test("parseRulesFile reports a wrong shape for a whole part", () => {
  expect(parseRulesFile(JSON.stringify({ ignore: "ạ" })).errors.length).toBe(1);
  expect(parseRulesFile(JSON.stringify({ equivalents: ["a"] })).errors.length).toBe(1);
});

test("mergeRules counts added and overwritten words", () => {
  const r = mergeRules(
    { equivalents: { nha: "nhé" }, ignore: [] },
    { equivalents: { NHA: "nhá", sđt: "số điện thoại" }, ignore: ["ạ"] },
    "merge",
  );
  expect(r.added).toBe(2);
  expect(r.overwritten).toEqual([{ word: "nha", from: "nhé", to: "nhá" }]);
  expect(r.rules).toEqual({ equivalents: { nha: "nhá", sđt: "số điện thoại" }, ignore: ["ạ"] });
});

test("mergeRules: a word moving between kinds is an overwrite", () => {
  const r = mergeRules({ equivalents: { ạ: "à" }, ignore: [] }, { equivalents: {}, ignore: ["ạ"] }, "merge");
  expect(r.added).toBe(0);
  expect(r.overwritten).toEqual([{ word: "ạ", from: "à", to: "(bỏ qua)" }]);
  expect(r.rules).toEqual({ equivalents: {}, ignore: ["ạ"] });
});

test("mergeRules replace mode keeps only the file", () => {
  const incoming = { equivalents: { sđt: "số điện thoại" }, ignore: ["ạ"] };
  const r = mergeRules({ equivalents: { nha: "nhé" }, ignore: ["ơi"] }, incoming, "replace");
  expect(r.rules).toEqual(incoming);
  expect(r.added).toBe(2);
  expect(r.overwritten).toEqual([]);
});

test("rows round-trip to rules", () => {
  const rules = { equivalents: { nha: "nhé" }, ignore: ["ạ"] };
  const rows = rulesToRows(rules);
  expect(rows).toEqual([{ kind: "eq", word: "nha", to: "nhé" }, { kind: "ignore", word: "ạ", to: "" }]);
  expect(rowsToRules(rows)).toEqual(rules);
});

test("the template parses cleanly", () => {
  const r = parseRulesFile(JSON.stringify(RULES_TEMPLATE));
  expect(r.errors).toEqual([]);
  expect(Object.keys(r.rules.equivalents).length).toBeGreaterThan(0);
  expect(r.rules.ignore.length).toBeGreaterThan(0);
});

test("a file-level problem is fatal; a bad entry is not", () => {
  expect(parseRulesFile("[]").fatal).toBe(true);
  expect(parseRulesFile("not json").fatal).toBe(true);
  expect(parseRulesFile(JSON.stringify({ ignore: "ạ" })).fatal).toBe(true);
  expect(parseRulesFile(JSON.stringify({ equivalents: { a: 1, nha: "nhé" } })).fatal).toBe(false);
});

test("words compare like the server: tone placement, spaces and punctuation", () => {
  const r = mergeRules({ equivalents: { hoà: "x" }, ignore: ["làm ơn"] },
    { equivalents: { "Hòa": "y" }, ignore: ["làm  ơn!"] }, "merge");
  expect(r.added).toBe(0);
  expect(r.overwritten).toEqual([{ word: "hoà", from: "x", to: "y" }]);
});

test("duplicateWords finds rows that are the same word for the server", () => {
  expect(duplicateWords([
    { kind: "eq", word: "nha", to: "nhé" }, { kind: "ignore", word: "ạ", to: "" },
    { kind: "eq", word: "NHA ", to: "nhá" }, { kind: "eq", word: "", to: "" },
  ])).toEqual(["NHA"]);
});
