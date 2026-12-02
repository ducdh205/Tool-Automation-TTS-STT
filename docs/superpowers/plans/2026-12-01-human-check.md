# Human check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Người kiểm thử chốt Đúng/Sai cho case máy chấm sai (Bước 1 verify, Bước 2 app). Kết quả hiện cạnh kết quả máy và có trong Excel.

**Architecture:** Thêm cột `human_check` vào `items`, `app_results` và `app_attempts`. Cột này bị xoá mỗi khi kết quả máy của dòng đổi. Có 2 route PATCH. ItemTable có thêm cột select. Excel có thêm cột và dòng tổng hợp.

**Tech Stack:** Python/FastAPI/sqlite/openpyxl (pytest), React+TS (vitest).

**Spec:** `docs/superpowers/specs/2026-12-01-human-check-design.md`

## Global Constraints
- Giá trị hợp lệ: `"Đúng"`, `"Sai"`, `None`. Không có giá trị nào khác.
- Đối tượng được chọn:
  - Bước 1: item có status `Audio không đạt` / `Cần nghe lại`.
  - Bước 2: app_result có status `Sai`.
- Các tỉ lệ (tỉ lệ loại, tỉ lệ đúng của app) vẫn tính theo máy. Không đổi.
- Header Excel: `"Human check"`.
- Text UI bằng tiếng Việt. Giữ nguyên line ending của file khi sửa.

## Review Focus
- Đổi ngưỡng MER (`set_app_threshold`) làm case `Sai` thành `Đúng` → human_check của case đó phải bị xoá. Test thuộc Task 1.
- Chạy lại case ở Bước 2 → human_check cũ chuyển vào `app_attempts`, còn dòng hiện tại bị xoá. Test thuộc Task 1.
- Sửa câu đọc / sinh lại / verify lại ở Bước 1 → human_check bị xoá. Test thuộc Task 1.
- PATCH lên case không đủ điều kiện (ví dụ `Đạt`, `Lỗi thao tác`) → 422, không ghi gì. Test thuộc Task 2.
- DB cũ chưa có cột → tự thêm cột khi mở app. Test thuộc Task 1.

---

### Task 1: Store

**Files:**
- Modify: `backend/tts_stt_tool/store/db.py`
- Test: `backend/tests/store/test_db.py` (hoặc file test store tương ứng sẵn có)

**Interfaces — Produces:**
- `HUMAN_CHECK_VALUES = ("Đúng", "Sai")`
- `HUMAN_CHECK_ITEM_STATUSES = (ItemStatus.AUDIO_FAILED.value, ItemStatus.NEEDS_REVIEW.value)`
- `HUMAN_CHECK_APP_STATUSES = (AppStatus.FAILED.value,)`
- `Store.set_item_human_check(item_id: int, value: str | None) -> bool`: trả False khi item không đủ điều kiện hoặc không tồn tại.
- `Store.set_app_human_check(result_id: int, value: str | None) -> bool`
- Dict của item và app_result có thêm key `human_check`. Mỗi phần tử `history` cũng có `human_check`.

- [ ] Viết test (fail trước):
  - `test_item_human_check_only_on_failed_rows`: item `Đạt` → False. Item `Audio không đạt` → True, `get_item(...)["human_check"] == "Đúng"`.
  - `test_item_human_check_cleared_on_text_edit_verify_regenerate`: lần lượt `set_item_text`, `record_verify`, `record_generated`, `record_error` → `human_check is None`.
  - `test_app_human_check_only_on_sai`.
  - `test_rerun_moves_human_check_to_history`: `app_results(run)[0]["human_check"] is None` và `history[0]["human_check"] == "Sai"`.
  - `test_threshold_regrade_to_dung_clears_human_check`; case vẫn `Sai` thì giữ nguyên.
  - `test_old_db_gets_human_check_column`: tạo bảng thiếu cột, mở `Store` → có cột.
- [ ] Implement:
  - Thêm cột `human_check TEXT` vào SCHEMA của cả 3 bảng, kèm migration trong vòng lặp `added`. `app_attempts` cũng thêm vào vòng lặp đó.
  - `_RESET_SQL` thêm `human_check=NULL`. `record_generated`, `record_verify`, `record_error`, `record_app_result` và câu UPDATE reset trong `rerun_app_results` cũng set `human_check=NULL`.
  - `_ATTEMPT_COLS` thêm `human_check`.
  - `_ITEM_COLUMNS` thêm `human_check` để export/import bộ audio mang theo.
  - `set_app_threshold`: khi status mới là `Đúng` thì `human_check=NULL`.
  - Các setter là `UPDATE ... WHERE id=? AND status IN (...)`, trả về `rowcount > 0`.
- [ ] `pytest backend/tests/store -q` → PASS. Commit `feat(store): human_check column for failed cases`.

### Task 2: API

**Files:** Modify `backend/tts_stt_tool/api/routes.py`. Test `backend/tests/api/test_routes.py`, `backend/tests/api/test_block2_routes.py`.

**Interfaces — Consumes:** các setter ở Task 1. **Produces:**
- `PATCH /api/items/{item_id}/human-check` body `{"value": "Đúng"|"Sai"|null}` → trả về item.
- `PATCH /api/app-results/{result_id}/human-check` → trả về `get_app_result`.
- Mã lỗi: 404 khi không tìm thấy, 422 `"Chỉ chấm lại được câu bị chấm sai"` khi không đủ điều kiện. Pydantic `Literal["Đúng","Sai"] | None` → giá trị lạ trả 422.

- [ ] Test: 200 + giá trị được lưu; 422 cho item `Đạt` và app_result `Lỗi thao tác`; 422 cho value `"x"`; 404.
- [ ] Implement, chạy `pytest backend/tests/api -q`. Commit.

### Task 3: Excel

**Files:**
- Modify: `backend/tts_stt_tool/report/excel.py`, `backend/tts_stt_tool/report/result_export.py`
- Test: `backend/tests/report/test_excel.py`, test của result_export

**Interfaces — Produces:** `human_check_summary(rows: list[dict], statuses: tuple[str, ...]) -> str` trong excel.py. Trả về dạng `"x Đúng / y Sai / z chưa chấm"`, với z = số dòng thuộc `statuses` mà chưa có human_check.

- [ ] Test:
  - `DETAIL_HEADERS[-1] == "Human check"` và `APP_HEADERS[-1] == "Human check"`. Ô của dòng đã chấm có giá trị `"Đúng"`.
  - Sheet tổng hợp có dòng `"Human check (Bước 1)"` và `"Human check (app)"` với chuỗi đúng.
  - result_export: `RESULT_HEADERS == ["Text app nghe được", "Kết quả", "Human check", "Ghi chú", "Ảnh màn hình"]`. Case `Sai` đã chấm → ô Human check có giá trị. Ảnh chụp nằm ở cột thứ 5.
- [ ] Implement:
  - `_detail_row` / `_app_row` thêm `human_check or None` vào cuối dòng.
  - `_overview` và `_app_overview` thêm cặp label/value.
  - `result_values` trả 4 giá trị (text, verdict, human_check, note). `_RESULT_WIDTHS = (40, 14, 14, 50, 34)`, `_RESULT_WRAP = (True, False, False, True, True)`. Screenshot ghi ở `first_col + 4`. Sửa các chỗ khác đang gọi `result_values` (history_text, history sheet) cho khớp tuple mới.
- [ ] Sửa các test cũ bị lệch cột. `pytest backend/tests/report -q` → PASS. Commit.

### Task 4: Frontend

**Files:**
- Modify: `frontend/src/api.ts`, `frontend/src/status.ts`, `frontend/src/components/ItemTable.tsx`, `frontend/src/App.tsx`, `frontend/src/styles.css`
- Test: `frontend/src/components/ItemTable.test.tsx`, `frontend/src/App.test.tsx`

**Interfaces — Produces:**
- `type HumanCheck = "Đúng" | "Sai"`. `Item.human_check?: HumanCheck | null`, `AppResult.human_check?`, `AppAttempt.human_check?`.
- `api.humanCheckItem(id: number, value: HumanCheck | null): Promise<Item>`, `api.humanCheckApp(id: number, value: HumanCheck | null): Promise<AppResult>`.
- status.ts:
  - `HUMAN_PENDING = "Chưa human check"`
  - `canHumanCheck(it: Item, ar?: AppResult): boolean`: có `ar` thì xét `ar.status === "Sai"`, không thì xét item status.
  - `humanCheckOf(it, ar?)`
- ItemTable prop: `onHumanCheck?: (it: Item, value: HumanCheck | null) => void`.

- [ ] Test ItemTable:
  - Dòng `Audio không đạt` có `<select aria-label="Human check {tc_id}">` với các option `—`, `Đúng`, `Sai`. Đổi sang `Đúng` → gọi `onHumanCheck(it, "Đúng")`.
  - Dòng `Đạt` không có select.
  - App mode: dòng `ar.status === "Sai"` có select; `Lỗi thao tác` thì không.
- [ ] Test App: chip `Chưa human check` lọc ra đúng các dòng sai chưa chấm.
- [ ] Implement:
  - Thêm cột header "Human check" ngay sau "Trạng thái". `columns()` thêm `"104px"`.
  - App: handler gọi API rồi cập nhật `items` hoặc `appResults`, lỗi thì `notify`.
  - Thêm `HUMAN_PENDING` vào cuối `statuses` của RunBar. `summary[HUMAN_PENDING]` = số dòng thoả `canHumanCheck && !humanCheckOf`. `visible` xử lý riêng filter này.
  - Màu của select theo giá trị, dùng lại `st-pass` / `st-fail`.
- [ ] `npm test` (trong frontend) và `npx tsc --noEmit` → PASS. Commit.
