# Round 2 (rules) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chấm lại câu STT của Bước 1 bằng rules (tương đương + bỏ qua) thành Round 2, quản lý rules qua popup, chọn round duyệt sang Bước 2, kẻ dọc các cột bảng.

**Architecture:** `compare/rules.py` giữ kiểu `Rules` + đọc/ghi/kiểm `<data_dir>/rules.json`; `normalize/compare` nhận `rules=None` (không rules = Round 1 và Bước 2). `pipeline/rounds.py` chấm cả hai round và chấm lại hàng loạt (khi lưu rules, đổi ngưỡng, migration, nhập zip). Store lưu `r2_*` trên `items` và `step2_round` trên `audio_sets`; điều kiện duyệt `_APPROVED` đọc round của bộ. Frontend thêm popup rules, cột Round 2, select round.

**Tech Stack:** Python 3.12, FastAPI, SQLite, jiwer, openpyxl, pytest; React + TypeScript, vitest.

**Spec:** `docs/superpowers/specs/2026-12-02-round-2-rules-design.md`

## Global Constraints

- Round 1 và Bước 2 (app) chấm **không** dùng rules; chỉ Round 2 dùng rules.
- Rules chỉ có 2 loại: `equivalents` (dict khóa→giá trị) và `ignore` (list). Khớp nguyên từ, không phân biệt hoa thường, lưu chữ thường NFC. Bỏ qua các khóa JSON bắt đầu bằng `_`.
- Thứ tự chuẩn hoá Round 2: hạ chữ thường + sửa dấu thanh → tương đương → bỏ qua → phần chuẩn hoá số/giờ/% hiện có.
- Rules lưu ở `<data_dir>/rules.json`; lần đầu tạo từ `backend/tts_stt_tool/compare/rules.json` đóng gói.
- Chỉ câu `status` ∈ {`Đạt`, `Audio không đạt`, `Cần nghe lại`} mới được chấm lại; câu `Lỗi` không bao giờ được chấm lại.
- Câu gốc rỗng sau khi áp rules → Round 2 = `Cần nghe lại`, MER/CER/ops = NULL.
- `step2_round` mặc định 2 cho mọi bộ.
- Human check không bị xoá khi sửa rules, đổi round, đổi ngưỡng hay chấm lại.
- Lưu rules và đổi `wer_threshold` bị từ chối (409) khi đang có job lane `block1`.
- Chữ trên UI: "Round 1", "Round 2", "Rules", "Sang Bước 2: Round 1 / Round 2", "Tương đương", "Bỏ qua", "Gộp", "Thay toàn bộ", "Tải mẫu", "Xuất", tên file mẫu `rules-mau.json`.
- Python test chạy từ thư mục gốc repo: `.venv/Scripts/python -m pytest …`; frontend: `npm --prefix frontend test -- <file>`.
- Giữ nguyên kiểu xuống dòng của file khi sửa (xem memory line endings); so diff bằng `git diff --stat --ignore-cr-at-eol`.

## Review Focus

1. Khóa rules viết kiểu dấu cũ/hoa/NFD ("Hòa", "NHA") vẫn khớp text đã chuẩn hoá — thêm test ở Task 1.
2. Từ bỏ qua là một phần của từ khác (`a` trong `ca`, `ơi` trong `với`) không bị xoá — thêm test ở Task 1.
3. Khóa có dấu câu hoặc chỉ là khoảng trắng (`"ạ!"`, `"  "`) bị từ chối với lỗi đọc được — test ở Task 1.
4. Đổi round khi một lần test Bước 2 đang chờ: câu mất duyệt bị `pending_for_block2` bỏ qua, câu mới được duyệt thì chạy — test ở Task 2.
5. File import là mảng JSON, có BOM, hoặc giá trị không phải chuỗi → báo lỗi, không đổi bảng — test ở Task 6.

---

### Task 1: Rules module + chấm có/không rules

**Files:**
- Create: `backend/tts_stt_tool/compare/rules.py`
- Modify: `backend/tts_stt_tool/compare/normalize.py`, `backend/tts_stt_tool/compare/score.py`, `backend/tts_stt_tool/compare/rules.json`
- Test: `backend/tests/compare/test_rules.py`, `backend/tests/compare/test_normalize.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Rules: equivalents: dict[str, str]; ignore: tuple[str, ...]` + `Rules.empty() -> Rules`
  - `class RulesError(ValueError)` với `errors: list[str]` (mỗi lỗi một câu tiếng Việt nêu từ bị lỗi)
  - `parse_rules(data: Any) -> Rules` — kiểm hợp lệ, chuẩn hoá khóa/giá trị (NFC, chữ thường, sửa dấu thanh, trim, gộp khoảng trắng); raise `RulesError`
  - `rules_to_json(rules: Rules) -> dict` → `{"equivalents": {...}, "ignore": [...]}` (sắp xếp theo khóa)
  - `load_rules(data_dir: Path) -> Rules` — chưa có file thì chép file đóng gói `DEFAULT_RULES_PATH` sang rồi đọc
  - `save_rules(data_dir: Path, rules: Rules) -> None` — ghi atomic (file `.tmp` rồi `replace`), UTF-8, `ensure_ascii=False`, giữ khóa `_huong_dan`
  - `normalize(text: str, rules: Rules | None = None) -> str`
  - `compare(ref: str, hyp: str, wer_threshold: float = 0.0, rules: Rules | None = None) -> CompareResult` (vẫn raise `ValueError` khi ref rỗng sau chuẩn hoá)

- [ ] **Step 1: Write the failing tests** (`test_rules.py`, thêm vào `test_normalize.py`)

```python
def test_normalize_without_rules_keeps_equivalent_words():
    assert normalize("Mở nhạc nha") == "mở nhạc nha"

def test_equivalents_apply_only_with_rules():
    r = Rules({"nha": "nhé", "sđt": "số điện thoại"}, ())
    assert normalize("Mở nhạc NHA", r) == "mở nhạc nhé"
    assert normalize("gọi sđt", r) == "gọi số điện thoại"

def test_ignore_whole_words_both_sides_after_equivalents():
    r = Rules({"nha": "nhé"}, ("nhé", "ạ", "làm ơn"))
    assert normalize("làm ơn mở nhạc nha ạ", r) == "mở nhạc"
    assert normalize("cá ca với", Rules({}, ("a", "ơi"))) == "cá ca với"   # Review Focus 2

def test_parse_rules_normalizes_keys():                                    # Review Focus 1
    r = parse_rules({"equivalents": {"Hòa": "HOÀ BÌNH", "NHA": "nhé"}, "ignore": [" Ạ "], "_huong_dan": "x"})
    assert r.equivalents == {"hoà": "hoà bình", "nha": "nhé"} and r.ignore == ("ạ",)

@pytest.mark.parametrize("data", [
    {"equivalents": {"": "x"}}, {"equivalents": {"a": "a"}}, {"equivalents": {"a": ""}},
    {"equivalents": {"ạ!": "x"}}, {"ignore": ["  "]}, {"equivalents": {"nha": "nhé"}, "ignore": ["nha"]},
    {"equivalents": {"Nha": "nhé", "nha": "nhá"}}, {"ignore": "ạ"}, [],
])
def test_parse_rules_rejects(data):                                        # Review Focus 3
    with pytest.raises(RulesError) as e:
        parse_rules(data)
    assert e.value.errors

def test_load_seeds_from_bundled_default(tmp_path):
    r = load_rules(tmp_path)
    assert r.equivalents["nha"] == "nhé" and (tmp_path / "rules.json").is_file()

def test_save_then_load_roundtrip(tmp_path):
    save_rules(tmp_path, Rules({"sđt": "số điện thoại"}, ("ạ",)))
    assert load_rules(tmp_path) == Rules({"sđt": "số điện thoại"}, ("ạ",))

def test_compare_rules_param():
    assert not compare("mở nhạc nhé", "mở nhạc nha").correct
    assert compare("mở nhạc nhé", "mở nhạc nha", rules=Rules({"nha": "nhé"}, ())).correct
```

- [ ] **Step 2: Run, expect FAIL** — `.venv/Scripts/python -m pytest backend/tests/compare -q` → ImportError `Rules`.

- [ ] **Step 3: Implement** `rules.py` và sửa `normalize`/`compare` theo Interfaces. Bỏ `_equivalents()` + `lru_cache` + `RULES_PATH` khỏi `normalize.py`; regex được dựng từ `Rules` (cache theo `id`/hash của `Rules` bằng `lru_cache` trên hàm nhận `Rules` — `Rules` phải hashable: dùng `tuple(sorted(equivalents.items()))` làm khóa cache). Từ hợp lệ: sau chuẩn hoá chỉ gồm chữ/số Unicode và khoảng trắng đơn (`re.fullmatch(r"\w+( \w+)*", s)` và không chứa `_`). Thêm `"ignore": []` và cập nhật `_comment` → `_huong_dan` trong `compare/rules.json` đóng gói (giữ nguyên các cặp hiện có).

- [ ] **Step 4: Run, expect PASS** — cùng lệnh, cả thư mục `backend/tests/compare` xanh.

- [ ] **Step 5: Commit** — `feat(compare): rules (equivalents + ignore) apply only when passed`

---

### Task 2: Store — cột Round 2, round duyệt, human check theo round

**Files:**
- Modify: `backend/tts_stt_tool/store/db.py`
- Test: `backend/tests/store/test_rounds.py` (mới), sửa `backend/tests/store/test_human_check.py` nếu cần

**Interfaces:**
- Consumes: `CompareResult` (Task 1).
- Produces:
  - Cột `items.r2_wer REAL, r2_cer REAL, r2_ops_json TEXT, r2_status TEXT`; `audio_sets.step2_round INTEGER NOT NULL DEFAULT 2` (migration `ALTER TABLE` như các cột cũ; thêm vào `SCHEMA` và `_ITEM_COLUMNS`).
  - `_item_row` trả thêm `r2_ops: list[dict]` (từ `r2_ops_json`, bỏ khóa json); `list_audio_sets` trả `step2_round`.
  - `VERDICT_STATUSES = (Đạt, Audio không đạt, Cần nghe lại)` (giá trị chuỗi).
  - `record_verify(item_id, ref_text, result, status, text_tts=None, *, r2: CompareResult | None = None, r2_status: ItemStatus | None = None) -> bool`
  - `verified_items(audio_set_id: int | None = None) -> list[dict]` — các câu `status IN VERDICT_STATUSES` có `ref_text` (khoá: `id, text_tts, ref_text, status, r2_status`).
  - `update_scores(rows: list[ScoreUpdate]) -> int` với `@dataclass ScoreUpdate: item_id: int; ref_text: str; r1: tuple[CompareResult, ItemStatus] | None; r2: CompareResult | None; r2_status: ItemStatus` — chỉ ghi khi câu vẫn có `status IN VERDICT_STATUSES` và `ref_text` không đổi; không đụng `human_check`; trả số câu có `r2_status` đổi.
  - `set_step2_round(audio_set_id: int, round_: int) -> bool`
  - `rounds_migrated() -> bool` / `mark_rounds_migrated() -> None` (dùng `PRAGMA user_version`: đặt 1).
  - `export_audio_set` mang `step2_round`; `import_audio_set` đọc nó (thiếu → 2).

- [ ] **Step 1: Write failing tests** (`test_rounds.py`, fixture giống `test_human_check.py::env`)

```python
def test_record_verify_stores_round2(env): ...
    # r2 truyền vào → item["r2_status"] == "Đạt", item["r2_ops"] là list

def test_clearing_paths_clear_round2(env):
    # record_generated, record_error, set_item_text, reset_progress → r2_status/r2_wer/r2_ops_json đều None

def test_approval_follows_set_round(env):
    store, set_id = env                      # câu A: R1 Audio không đạt, R2 Đạt; câu B: R1 Đạt, R2 Audio không đạt
    assert store.get_audio_set(set_id)["step2_round"] == 2
    assert approved_ids(store, set_id) == {A}            # qua count_approved + create_app_run
    store.set_step2_round(set_id, 1)
    assert approved_ids(store, set_id) == {B}

def test_pending_for_block2_rechecks_round(env):         # Review Focus 4
    # tạo run khi round=2 (A chờ); set_step2_round(1) → pending_for_block2 bỏ A; đặt lại 2 → A có lại

def test_rerun_uses_round(env): ...                       # rerun_app_results chỉ reset câu duyệt theo round

def test_human_check_follows_round(env):
    # round 2: câu A (R2 Đạt) → set_item_human_check False; câu B (R2 trượt) → True
    # đổi sang round 1 khi B đã có human_check "Đúng": vẫn sửa/xoá được (giá trị sẵn có)

def test_update_scores_keeps_human_check_and_skips_changed_rows(env):
    # human_check giữ nguyên; ref_text khác hoặc status Lỗi → không ghi; trả số câu r2_status đổi

def test_export_import_carries_step2_round(env): ...
def test_rounds_migrated_flag(tmp_path): ...              # False ở DB mới, True sau mark
```

- [ ] **Step 2: Run, expect FAIL** — `.venv/Scripts/python -m pytest backend/tests/store -q`.

- [ ] **Step 3: Implement.**
  - `_RESET_SQL`, `record_generated`, `record_error` xoá thêm `r2_wer, r2_cer, r2_ops_json, r2_status`. `record_error` vẫn giữ `ref_text` như cũ.
  - Biểu thức trạng thái theo round (dùng chung):
    `_ROUND_STATUS = "(CASE WHEN (SELECT step2_round FROM audio_sets s WHERE s.id = items.audio_set_id) = 1 THEN items.status ELSE items.r2_status END)"`
    `_APPROVED = f"({_ROUND_STATUS}=? OR items.human_check=?)"` — các chỗ đang dùng `_APPROVED` giữ nguyên tham số.
  - `_RESULT_SELECT`: `item_status` lấy cùng biểu thức (alias `i` → viết bản cho alias `i`), để `verify` và `pending_for_block2` theo round mà không sửa logic Python.
  - `set_item_human_check`: `WHERE id=? AND ({_ROUND_STATUS} IN (Audio không đạt, Cần nghe lại) OR human_check IS NOT NULL)`.

- [ ] **Step 4: Run, expect PASS** — `.venv/Scripts/python -m pytest backend/tests/store -q`.

- [ ] **Step 5: Commit** — `feat(store): Round 2 columns and per-set round for Block 2 approval`

---

### Task 3: Chấm hai round — verify, chấm lại hàng loạt, migration

**Files:**
- Create: `backend/tts_stt_tool/pipeline/rounds.py`
- Modify: `backend/tts_stt_tool/pipeline/block1.py`, `backend/tts_stt_tool/api/app.py`
- Test: `backend/tests/pipeline/test_rounds.py`, sửa `backend/tests/pipeline/test_block1.py`, thêm vào `backend/tests/pipeline/test_block2_one.py`

**Interfaces:**
- Consumes: `Rules`, `load_rules`, `compare(…, rules=)` (Task 1); `record_verify(r2=, r2_status=)`, `verified_items`, `update_scores`, `ScoreUpdate`, `rounds_migrated`, `mark_rounds_migrated` (Task 2).
- Produces:
  - `verdict(result: CompareResult) -> ItemStatus` (Đạt / Cần nghe lại / Audio không đạt — chuyển từ `run_verify`)
  - `score_round2(text: str, hyp: str, threshold: float, rules: Rules) -> tuple[CompareResult | None, ItemStatus]` — ref rỗng sau rules → `(None, NEEDS_REVIEW)`
  - `rescore(store: Store, rules: Rules, threshold: float, *, round1: bool, audio_set_id: int | None = None) -> int` — số câu `r2_status` đổi
  - `migrate_rounds(store: Store, data_dir: Path, threshold: float) -> None` — chạy `rescore(round1=True)` một lần nếu `not rounds_migrated()`, rồi đánh dấu

- [ ] **Step 1: Write failing tests**

```python
def test_score_round2_all_ignored_needs_review():
    assert score_round2("ạ", "ạ", 0.0, Rules({}, ("ạ",))) == (None, ItemStatus.NEEDS_REVIEW)

async def test_verify_records_both_rounds(...):
    # rules nha→nhé ở data_dir; STT nghe "mở nhạc nha" cho câu "mở nhạc nhé"
    # → status "Audio không đạt", r2_status "Đạt"

def test_rescore_round2_only_changes_r2(...):   # round1=False: status/wer giữ nguyên, r2 đổi theo rules mới
def test_rescore_round1_uses_threshold(...):     # round1=True với ngưỡng mới đổi cả status
def test_rescore_skips_error_rows(...):          # câu Lỗi còn ref_text không thành Đạt
def test_migrate_rounds_runs_once(...):          # câu cũ chấm có rules (Đạt) → Round 1 thô "Audio không đạt", R2 "Đạt"; lần 2 không chạy

async def test_block2_scores_without_rules(...): # app trả "nha" cho câu "nhé" → "Sai" dù rules.json có nha→nhé
```

- [ ] **Step 2: Run, expect FAIL** — `.venv/Scripts/python -m pytest backend/tests/pipeline -q`.

- [ ] **Step 3: Implement.** `run_verify` nạp `load_rules(settings.data_dir)` một lần mỗi job, chấm Round 1 không rules + `score_round2`, ghi qua `record_verify(..., r2=, r2_status=)`. `rescore` đọc `verified_items`, dựng `ScoreUpdate` (r1 chỉ khi `round1=True`) và gọi `update_scores`. `create_app` gọi `migrate_rounds(store, settings.data_dir, settings.wer_threshold)` sau khi tạo Store.

- [ ] **Step 4: Run, expect PASS** — `.venv/Scripts/python -m pytest backend/tests -q` (toàn bộ backend xanh; sửa test cũ đang giả định Round 1 có rules).

- [ ] **Step 5: Commit** — `feat(block1): score Round 1 raw and Round 2 with rules; one-time rescore`

---

### Task 4: API — rules, round, ngưỡng, nhập zip

**Files:**
- Modify: `backend/tts_stt_tool/api/routes.py`
- Test: `backend/tests/api/test_rules_routes.py` (mới), sửa `backend/tests/api/test_block2_routes.py`

**Interfaces:**
- Consumes: `parse_rules`, `rules_to_json`, `load_rules`, `save_rules`, `RulesError` (Task 1); `set_step2_round` (Task 2); `rescore` (Task 3).
- Produces (HTTP):
  - `GET /api/rules` → `{"equivalents": {...}, "ignore": [...]}`
  - `PUT /api/rules` body như trên → `200 {"rules": {...}, "changed": int}`; `422 {"detail": {"errors": [str, ...]}}`; `409` khi có job lane `block1`
  - `PUT /api/audio-sets/{id}/step2-round` body `{"round": 1|2}` → bộ audio (như một phần tử của `GET /api/audio-sets`); 404 bộ không có
  - `PUT /api/settings`: nếu `wer_threshold` khác giá trị cũ → 409 khi có job `block1` (trước khi lưu gì), sau khi lưu gọi `rescore(round1=True)`
  - `POST /api/audio-sets/import`: sau khi nhập gọi `rescore(round1=True, audio_set_id=new_id)`
  - Thông báo 422 Bước 2: `f"Chưa có câu nào qua Bước 1 ở Round {n} (Đạt hoặc human check Đúng) — verify, đổi round hoặc human check ở Bước 1 trước"` (cả tạo lần test và chạy lại; sửa `NONE_APPROVED_PICKED` tương tự nếu nó nói về duyệt)

- [ ] **Step 1: Write failing tests**

```python
def test_get_rules_seeded(client): assert client.get("/api/rules").json()["equivalents"]["nha"] == "nhé"
def test_put_rules_rescores_round2(client, tmp_path): ...   # verify xong; PUT ignore ["…"] → changed > 0, items r2_status đổi
def test_put_rules_422_lists_errors(client): ...            # {"equivalents": {"a": "a"}} → 422, detail.errors không rỗng
def test_put_rules_409_while_block1_job(client): ...
def test_step2_round_switch_changes_app_run_gate(ctx): ...   # round 1 không câu nào Đạt → 422 với "Round 1"
def test_threshold_change_rescores_both_rounds(client): ...
def test_import_zip_rescores(client): ...                    # zip có status chấm có rules → sau import Round 1 thô
```

- [ ] **Step 2: Run, expect FAIL** — `.venv/Scripts/python -m pytest backend/tests/api -q`.
- [ ] **Step 3: Implement** theo Interfaces; kiểm job `block1` bằng `ctx.runner.jobs()` (lọc `lane == "block1"`), thông báo 409 theo mẫu `_require_no_job`.
- [ ] **Step 4: Run, expect PASS** — `.venv/Scripts/python -m pytest backend/tests -q`.
- [ ] **Step 5: Commit** — `feat(api): rules endpoints, step-2 round, rescore on threshold change and import`

---

### Task 5: Excel Round 2

**Files:**
- Modify: `backend/tts_stt_tool/report/excel.py`
- Test: `backend/tests/report/test_excel.py`

**Interfaces:**
- Consumes: `load_rules` (Task 1), item fields `r2_wer, r2_status`, set field `step2_round` (Task 2).
- Produces: `DETAIL_HEADERS` = `[..., "Số lần sinh", "Trạng thái Round 1", "MER Round 2", "Trạng thái Round 2", "Human check"]` ("MER Round 2" định dạng %). Tổng quan thêm các dòng: `("Round sang Bước 2", "Round N")`, `("Tỉ lệ Đạt Round 1", x, PCT)`, `("Tỉ lệ Đạt Round 2", y, PCT)`, `("Rules Round 2", "a tương đương, b bỏ qua")`. Tỉ lệ Đạt = Đạt / (Đạt + Audio không đạt + Cần nghe lại) của round đó, 0 khi chưa chấm.

- [ ] **Step 1: Write failing test** — `test_block1_report_has_round2_columns_and_overview`: header đúng thứ tự trên; dòng câu A có "Đạt" ở "Trạng thái Round 2"; tổng quan có 4 dòng mới với giá trị đúng.
- [ ] **Step 2: Run, expect FAIL** — `.venv/Scripts/python -m pytest backend/tests/report -q`.
- [ ] **Step 3: Implement** (`_detail_row`, `_overview`; CSV `export_block1_csv` dùng chung header thì đi theo).
- [ ] **Step 4: Run, expect PASS** — `.venv/Scripts/python -m pytest backend/tests -q`.
- [ ] **Step 5: Commit** — `feat(report): Round 2 columns and pass rates in Block 1 workbook`

---

### Task 6: Frontend — kiểu dữ liệu, API, round helpers, xử lý file rules

**Files:**
- Modify: `frontend/src/api.ts`, `frontend/src/status.ts`
- Create: `frontend/src/rulesFile.ts`
- Test: `frontend/src/rulesFile.test.ts`, `frontend/src/status.test.ts`, `frontend/src/api.test.ts`

**Interfaces:**
- Consumes: HTTP của Task 4.
- Produces:
  - `Item` thêm `r2_wer: number | null; r2_cer: number | null; r2_ops: WordOp[]; r2_status: "Đạt" | "Audio không đạt" | "Cần nghe lại" | null`
  - `AudioSet` thêm `step2_round: Round` với `export type Round = 1 | 2`
  - `export interface Rules { equivalents: Record<string, string>; ignore: string[] }`
  - `api.rules(): Promise<Rules>`; `api.saveRules(r: Rules): Promise<{ rules: Rules; changed: number }>` (422 → ném lỗi mang `errors: string[]`); `api.setStep2Round(setId: number, round: Round): Promise<AudioSet>`
  - `status.ts`: `roundStatus(it: Item, round: Round): string | null`; `step2Approved(it: Item, round: Round): boolean`; `canHumanCheck(it: Item, ar?: AppResult, round?: Round): boolean` (Bước 1: round status trượt hoặc đã có human_check); `R2_FILTERS = ["R2 Đạt", "R2 Audio không đạt", "R2 Cần nghe lại"]`
  - `rulesFile.ts`:
    - `type RuleRow = { kind: "eq" | "ignore"; word: string; to: string }`
    - `rulesToRows(r: Rules): RuleRow[]`, `rowsToRules(rows: RuleRow[]): Rules`
    - `parseRulesFile(text: string): { rules: Rules; errors: string[] }` — bỏ BOM; JSON không phải object / `equivalents` không phải object / `ignore` không phải mảng chuỗi → `errors` và `rules` rỗng; từng mục sai kiểu → vào `errors`, bỏ mục đó; bỏ khóa `_…`
    - `mergeRules(current: Rules, incoming: Rules, mode: "merge" | "replace"): { rules: Rules; added: number; overwritten: { word: string; from: string; to: string }[] }` (gộp: so khóa sau `trim().toLowerCase().normalize("NFC")`; một từ chuyển loại cũng tính là ghi đè)
    - `RULES_TEMPLATE` (đúng nội dung ví dụ trong spec, có `_huong_dan`), `downloadJson(name: string, data: unknown): void`

- [ ] **Step 1: Write failing tests**

```ts
test("parseRulesFile rejects non-object and strips BOM", () => {          // Review Focus 5
  expect(parseRulesFile("[]").errors.length).toBeGreaterThan(0);
  expect(parseRulesFile("﻿" + JSON.stringify({ ignore: ["ạ"] })).rules.ignore).toEqual(["ạ"]);
  expect(parseRulesFile(JSON.stringify({ equivalents: { a: 1 } })).errors.length).toBe(1);
});
test("mergeRules counts added and overwritten", () => {
  const r = mergeRules({ equivalents: { nha: "nhé" }, ignore: [] }, { equivalents: { NHA: "nhá", sđt: "số điện thoại" }, ignore: ["ạ"] }, "merge");
  expect(r.added).toBe(2); expect(r.overwritten).toEqual([{ word: "nha", from: "nhé", to: "nhá" }]);
});
test("replace mode drops current", () => { /* rules === incoming */ });
test("step2Approved follows round", () => { /* status Audio không đạt + r2 Đạt: round 2 true, round 1 false; human_check Đúng: true cả hai */ });
test("canHumanCheck step 1 follows round", () => { /* ... */ });
```

- [ ] **Step 2: Run, expect FAIL** — `npm --prefix frontend test -- src/rulesFile.test.ts src/status.test.ts`.
- [ ] **Step 3: Implement** theo Interfaces; cập nhật mọi chỗ gọi `step2Approved`/`canHumanCheck` để TypeScript biên dịch được (truyền round của bộ đang chọn; tạm `2` ở chỗ chưa có, Task 8 nối đúng).
- [ ] **Step 4: Run, expect PASS** — `npm --prefix frontend test` và `npm --prefix frontend run build` (tsc không lỗi).
- [ ] **Step 5: Commit** — `feat(ui): Round 2 types, rules API and rules file import/merge helpers`

---

### Task 7: Popup Rules

**Files:**
- Create: `frontend/src/components/RulesDialog.tsx`
- Test: `frontend/src/components/RulesDialog.test.tsx`

**Interfaces:**
- Consumes: `api.rules`, `api.saveRules`, `rulesToRows`, `rowsToRules`, `parseRulesFile`, `mergeRules`, `RULES_TEMPLATE`, `downloadJson` (Task 6).
- Produces: `RulesDialog({ open, busy, onClose, onSaved }: { open: boolean; busy: boolean; onClose: () => void; onSaved: (changed: number) => void })` — `busy` = đang có job Bước 1 (khoá nút Lưu, tooltip "Đang chạy job Bước 1 — chờ xong rồi lưu").

Hành vi (theo spec, phần Popup rules): bảng một danh sách cột Loại / Từ / Thay bằng / thao tác; ô tìm kiếm lọc theo Từ và Thay bằng; "+ Thêm" thêm dòng trống đang sửa; sửa ngay trên dòng (Loại là select "Tương đương"/"Bỏ qua"; "Thay bằng" ẩn với Bỏ qua); xoá dòng bằng nút thùng rác (không hỏi lại — có Huỷ để bỏ toàn bộ); Huỷ đóng và bỏ thay đổi; Lưu gọi `api.saveRules`, lỗi 422 hiện danh sách lỗi trên popup, thành công gọi `onSaved(changed)` và đóng. Import: chọn file → khung xem trước (số mới, danh sách ghi đè cũ → mới, danh sách lỗi), radio Gộp (mặc định) / Thay toàn bộ, "Áp vào bảng" đổ vào danh sách (chưa lưu). Tải mẫu → `downloadJson("rules-mau.json", RULES_TEMPLATE)`. Xuất → `downloadJson("rules.json", rules đã lưu)`. Dùng khung `modal-backdrop`/`modal` như `ExportZipDialog`.

- [ ] **Step 1: Write failing tests** — mock `api`: hiển thị luật đã lưu; tìm "sđt" chỉ còn 1 dòng; thêm + sửa + xoá rồi Lưu gửi đúng `Rules`; Huỷ không gọi `saveRules`; 422 hiện lỗi và không đóng; import file gộp hiện "1 mới, 1 ghi đè" và Áp vào bảng đổi danh sách; `busy` khoá Lưu.
- [ ] **Step 2: Run, expect FAIL** — `npm --prefix frontend test -- src/components/RulesDialog.test.tsx`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `feat(ui): rules popup with search, edit, import preview, template and export`

---

### Task 8: Bảng Round 1/Round 2, select round, KPI, lọc, kẻ dọc

**Files:**
- Modify: `frontend/src/components/ItemTable.tsx`, `frontend/src/components/RunBar.tsx`, `frontend/src/App.tsx`, `frontend/src/styles.css`
- Test: `frontend/src/components/ItemTable.test.tsx`, `frontend/src/components/RunBar.test.tsx`, `frontend/src/App.test.tsx`

**Interfaces:**
- Consumes: Task 6 helpers, `RulesDialog` (Task 7), `api.setStep2Round`.
- Produces:
  - `ItemTable` prop mới `round: Round` (round của bộ). Bước 1: tiêu đề "Trạng thái" → "Round 1"; cột mới "Round 2" sau nó (badge `r2_status` + MER nhỏ; "—" khi null; tooltip = `ops` Round 2 dạng chữ + "Đạt nhờ rules" khi R1 trượt mà R2 Đạt; dấu nhỏ cạnh badge cho trường hợp đó). Bước 2: cột Verify hiện `verify_status` của `roundStatus(it, round)`, tooltip "Kết quả Round N ở Bước 1…"; khoá dòng bằng `step2Approved(it, round)`.
  - `RunBar` (chế độ step1) thêm nút "Rules" (`onOpenRules`) và select "Sang Bước 2: Round 1 / Round 2" (`round`, `onRound`), title "Câu Đạt ở round này, hoặc human check Đúng, mới được test trên app".
  - `App.tsx`: giữ `rulesOpen`; `onRound` gọi `api.setStep2Round` rồi cập nhật bộ trong danh sách; `onSaved(changed)` → toast "Đã lưu · Round 2 chấm lại: {changed} câu đổi trạng thái" và tải lại items; `step2Selectable`/`step2Ready`/`NOT_APPROVED` dùng round; chip lọc Bước 1 thêm `R2_FILTERS` (khớp `r2_status`); KPI Bước 1: "x% Đạt R1" và "y% Đạt R2" (`passRate` theo từng round).
  - CSS: vạch dọc 1px `var(--border)` giữa các ô của mọi `.row` (head và body), kéo hết chiều cao hàng, không có sau ô cuối; chữ không chạm vạch; sáng/tối đều dùng biến màu.

- [ ] **Step 1: Write failing tests** — ItemTable: Bước 1 có tiêu đề "Round 1", "Round 2", badge R2 đúng; Bước 2 với `round={1}` khoá câu R1 trượt dù R2 Đạt. RunBar: đổi select gọi `onRound(1)`. App: đổi round gọi `api.setStep2Round`; chip "R2 Đạt" lọc đúng; lưu rules hiện toast có số câu.
- [ ] **Step 2: Run, expect FAIL** — `npm --prefix frontend test -- src/components/ItemTable.test.tsx src/components/RunBar.test.tsx src/App.test.tsx`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS** — `npm --prefix frontend test` và `npm --prefix frontend run build`.
- [ ] **Step 5: Kiểm tra bằng mắt** — chạy app (skill `run`), xem Bước 1/Bước 2/popup ở theme sáng và tối: vạch dọc đủ cao, không lệch cột, chữ không dính vạch.
- [ ] **Step 6: Commit** — `feat(ui): Round 1/2 columns, step-2 round select, Round 2 filters and column dividers`
