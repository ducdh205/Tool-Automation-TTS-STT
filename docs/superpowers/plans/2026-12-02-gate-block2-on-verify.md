# Chặn Bước 2 theo kết quả Bước 1 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chỉ câu đã duyệt ở Bước 1 mới được test ở Bước 2. Đã duyệt nghĩa là verify `Đạt`, hoặc human check `Đúng`.

**Architecture:**
- Một điều kiện SQL dùng chung trong `store/db.py`, áp cho 3 đường vào Bước 2: tạo lần test, chạy lại, hàng chờ.
- Route chỉ đổi câu báo lỗi 422.
- Frontend có hàm `step2Approved` cùng luật. Câu chưa duyệt vẫn hiện ở Bước 2 nhưng mờ, không chọn được, có nhãn và có bộ lọc riêng.

**Tech Stack:** Python/FastAPI/sqlite (pytest qua `uv run pytest`), React+TS (vitest qua `npm test` trong `frontend/`).

**Spec:** `docs/superpowers/specs/2026-12-02-gate-block2-on-verify-design.md`

## Global Constraints
- Luật đã duyệt: `items.status = 'Đạt'` **hoặc** `items.human_check = 'Đúng'`. Câu còn phải thoả `_HAS_AUDIO`: enabled, có audio, không phải `Không áp dụng`.
- Nhãn và mục lọc ở UI: `"Chưa qua bước 1"`.
- Câu báo 422:
  - Khi bộ có audio nhưng chưa câu nào đã duyệt: `"Chưa có câu nào qua Bước 1 (Đạt hoặc human check Đúng) — verify hoặc human check ở Bước 1 trước"`.
  - Khi các case đã chọn không có câu nào đã duyệt: `"Không có câu nào đã qua Bước 1 trong các case đã chọn"`.
- Không đổi Excel. Không đổi kết quả cũ của các lần test.
- Text UI bằng tiếng Việt. Giữ nguyên line ending của file khi sửa: so diff bằng `git diff --stat --ignore-cr-at-eol`.

## Review Focus
- Câu `Audio không đạt` có human check `Đúng` → phải vào được lần test mới. Test thuộc Task 1.
- Câu đang `Chờ` trong một lần test, sau đó bị sinh lại audio (human check tự bị xoá) → `pending_for_block2` phải bỏ qua câu đó. Câu vẫn ở trạng thái `Chờ`. Test thuộc Task 1.
- Chạy lại một câu chưa duyệt đã có kết quả cũ → kết quả cũ giữ nguyên, không bị đẩy vào history. Test thuộc Task 1.
- Bộ có audio nhưng mọi câu chỉ `Đã sinh audio` (chưa verify) → tạo lần test trả 422 với câu báo mới, không tạo run rác. Test thuộc Task 2.
- Bước 2: câu `Cần nghe lại` + human check `Sai` → hàng mờ, checkbox bị khoá, có nhãn "Chưa qua bước 1". Test thuộc Task 3.

---

### Task 1: Store — điều kiện "đã duyệt"

**Files:**
- Modify: `backend/tts_stt_tool/store/db.py`
  - `_HAS_AUDIO` ở khoảng dòng 144
  - `_RESULT_SELECT` ở dòng 124–130
  - `count_with_audio`
  - `create_app_run`
  - `rerun_app_results`
  - `pending_for_block2`
- Test: `backend/tests/store/test_app_runs.py`

**Interfaces — Produces:**
- `_APPROVED: str`: một đoạn SQL dùng tham số, nói về bảng `items` (không alias), là `"(status=? OR human_check=?)"`. Tham số đi kèm `_APPROVED_ARGS = (ItemStatus.PASSED.value, "Đúng")`.
- `Store.count_approved(audio_set_id: int) -> int`: số câu thoả `_HAS_AUDIO AND _APPROVED`.
- `_RESULT_SELECT` thêm cột `i.human_check AS item_human_check`.
- `Store.pending_for_block2(run_id)`: như cũ, nhưng chỉ trả dòng có `item_status == "Đạt" or item_human_check == "Đúng"`.
- `create_app_run` và `rerun_app_results`: chỉ chèn hoặc reset câu thoả `_APPROVED`. Chữ ký giữ nguyên.

- [ ] **Step 1: Sửa fixture và test cũ, rồi viết test mới (đang fail)**

Trong fixture `env`: sau vòng lặp, gọi `store.set_item_human_check(<id câu "mở cốp">, "Đúng")`. Như vậy 3 câu đều đã duyệt và các test cũ giữ nguyên số dòng.

Sửa test cũ:
- Đổi tên `test_run_contains_every_item_with_audio` thành `test_run_contains_every_approved_item`. Nội dung giữ nguyên.
- `test_create_app_run_with_item_ids`: comment đổi thành `# audio failed runs once a person checked it Đúng`.
- `test_unverified_and_disabled_rows`: câu `a` chưa verify nên không vào run. Thay đoạn dưới `count_with_audio` bằng:

```python
assert store.count_approved(set_id) == 0
run_id = store.create_app_run(set_id, "SER", None, "p", None)
assert store.app_results(run_id) == []
store.record_verify(a["id"], "a", compare("a", "a"), ItemStatus.PASSED)
assert store.count_approved(set_id) == 1
run_id = store.create_app_run(set_id, "SER", None, "p", None)
assert [(r["item_id"], r["verify"]) for r in store.app_results(run_id)] == [(a["id"], "Đạt")]
```

Test mới:

```python
def test_run_skips_unapproved_rows(env):
    store, set_id = env
    a, b, c = store.get_items(set_id)
    store.set_item_human_check(c["id"], None)          # Audio không đạt, chưa ai nghe
    run_id = store.create_app_run(set_id, "SER", None, "p", None)
    assert [r["item_id"] for r in store.app_results(run_id)] == [a["id"], b["id"]]
    store.set_item_human_check(c["id"], "Sai")
    assert store.count_approved(set_id) == 2

def test_pending_skips_row_that_lost_approval(env):
    store, set_id = env
    run_id = store.create_app_run(set_id, "SER", None, "p", None)
    a, b, c = store.app_results(run_id)
    store.record_generated(c["item_id"], "new.wav", 2)  # sinh lại: status/human_check reset
    assert [r["id"] for r in store.pending_for_block2(run_id)] == [a["id"], b["id"]]
    assert store.get_app_result(c["id"])["status"] == AppStatus.PENDING.value

def test_rerun_leaves_unapproved_rows_alone(env):
    store, set_id = env
    run_id = store.create_app_run(set_id, "SER", None, "p", None)
    a, b, c = store.app_results(run_id)
    store.record_app_result(c["id"], AppStatus.FAILED, "x", compare("mở cốp", "x"), None, "")
    store.set_item_human_check(c["item_id"], None)
    assert store.rerun_app_results(run_id, [c["item_id"]]) == 0
    kept = store.get_app_result(c["id"])
    assert kept["status"] == AppStatus.FAILED.value and kept["history"] == []
```

(`record_generated` đặt lại status về `Đã sinh audio` và xoá `human_check`. Đây cũng là hàm luồng "Sinh lại" dùng.)

- [ ] **Step 2: Chạy, xác nhận fail**

Run: `uv run pytest backend/tests/store/test_app_runs.py -q`
Expected: các test mới và `test_unverified_and_disabled_rows` FAIL (`count_approved` chưa có, run vẫn chứa câu chưa duyệt).

- [ ] **Step 3: Cài đặt trong `db.py`**

- Thêm `_APPROVED` và `_APPROVED_ARGS` cạnh `_HAS_AUDIO`.
- Thêm `count_approved`.
- Trong `create_app_run`: thêm `AND {_APPROVED}` vào `WHERE`, kèm tham số. Comment "every row with audio goes to the app…" đổi thành "only rows Block 1 approved (Đạt, or human check Đúng) go to the app".
- Trong `rerun_app_results`: biến `playable` thêm `AND {_APPROVED}`, nối `_APPROVED_ARGS` vào `p_args`. Cả 3 câu lệnh đều dùng `playable`, nên cả ba cùng được chặn.
- Trong `_RESULT_SELECT`: thêm `i.human_check AS item_human_check`.
- `pending_for_block2` lọc thêm theo `item_status` / `item_human_check`.
- Docstring của `count_with_audio` đổi thành "Rows with audio (approved or not)".

- [ ] **Step 4: Chạy toàn bộ test backend**

Run: `uv run pytest -q`
Expected: PASS hết.

Nếu test ở chỗ khác (`pipeline/test_block2_*.py`, `report/*`) fail vì dựng câu chưa verify rồi chạy Bước 2: sửa phần dựng dữ liệu của test đó để câu được verify `Đạt` (hoặc human check `Đúng`). Không nới luật.

- [ ] **Step 5: Commit**

```bash
git add backend/tts_stt_tool/store/db.py backend/tests
git commit -m "feat(store): only Block 1 approved rows go to Block 2"
```

---

### Task 2: API — câu báo 422

**Files:**
- Modify: `backend/tts_stt_tool/api/routes.py`
  - `create_app_run` khoảng dòng 947–971
  - `rerun_app_run` khoảng dòng 1028–1040
  - comment `item_ids` ở dòng 896
- Test: `backend/tests/api/test_block2_routes.py`

**Interfaces — Consumes:** `Store.count_approved(audio_set_id) -> int` (Task 1).

- [ ] **Step 1: Viết test (đang fail)**

```python
def test_app_run_needs_approved_audio(ctx):
    c, _, _, tmp_path = ctx
    name = fast_profile(c)
    set_id = create_set(c, tmp_path)
    assert c.post(f"/api/audio-sets/{set_id}/generate").status_code == 200
    wait_job_end(c)                                    # có audio, chưa verify
    runs_before = len(c.get(f"/api/audio-sets/{set_id}/app-runs").json())
    r = c.post(f"/api/audio-sets/{set_id}/app-runs", json={"serial": "SER", "profile": name})
    assert r.status_code == 422
    assert r.json()["detail"] == ("Chưa có câu nào qua Bước 1 (Đạt hoặc human check Đúng)"
                                  " — verify hoặc human check ở Bước 1 trước")
    assert len(c.get(f"/api/audio-sets/{set_id}/app-runs").json()) == runs_before
```

Sửa `test_app_run_selection_without_audio_is_422`: `detail` mong đợi đổi thành `"Không có câu nào đã qua Bước 1 trong các case đã chọn"`.

Sửa `test_rerun_refuses_another_phone_and_empty_picks` theo cùng câu báo đó, nếu test đó kiểm `detail`.

- [ ] **Step 2: Chạy, xác nhận fail**

Run: `uv run pytest backend/tests/api/test_block2_routes.py -q`
Expected: 2 test vừa viết/sửa FAIL.

- [ ] **Step 3: Cài đặt**

Trong `create_app_run`:
- Giữ check `count_with_audio` với câu báo cũ.
- Ngay sau đó, nếu `count_approved == 0` thì `HTTPException(422, <câu báo 1>)`.
- Nhánh "run rỗng sau khi tạo" dùng `<câu báo 2>`.

Trong `rerun_app_run`: khi `rerun_app_results` trả 0 thì dùng `<câu báo 2>`.

Comment dòng 896 đổi thành `# None = every row that passed Block 1 (Đạt or human check Đúng)`.

- [ ] **Step 4: Chạy toàn bộ test backend**

Run: `uv run pytest -q`
Expected: PASS hết.

- [ ] **Step 5: Commit**

```bash
git add backend/tts_stt_tool/api/routes.py backend/tests/api/test_block2_routes.py
git commit -m "feat(api): explain why Block 2 has nothing to run"
```

---

### Task 3: Frontend — câu chưa duyệt hiện mờ, có nhãn và bộ lọc

**Files:**
- Modify: `frontend/src/status.ts`
- Modify: `frontend/src/App.tsx`
  - dòng 39–41 (`step2Listed`, `step2Selectable`)
  - dòng 250–258 (lọc)
  - dòng 452–455 (đếm)
  - dòng 539 (danh sách bộ lọc)
- Modify: `frontend/src/components/ItemTable.tsx`
  - header Verify ở dòng ~178
  - class của hàng ở dòng ~198
  - ô trạng thái Bước 2
- Modify: `frontend/src/styles.css`: dòng 264, đổi thành `.row.disabled, .row.locked { opacity: .55; }`
- Test: `frontend/src/status.test.ts`, `frontend/src/components/ItemTable.test.tsx`, `frontend/src/App.test.tsx`

**Interfaces — Produces (trong `status.ts`):**
- `export const NOT_APPROVED = "Chưa qua bước 1";`
- `export function step2Approved(it: Item): boolean`: trả về `it.status === "Đạt" || it.human_check === "Đúng"`.

**Interfaces — Consumes:** `ItemTable` nhận sẵn prop `app` (Map kết quả) và `isSelectable`. `ItemTable` tự import `step2Approved` từ `status.ts`. Không thêm prop mới.

- [ ] **Step 1: Viết test (đang fail)**

`status.test.ts`:
- `step2Approved` đúng với:
  - `{status:"Đạt"}`
  - `{status:"Audio không đạt", human_check:"Đúng"}`
- `step2Approved` sai với:
  - `{status:"Cần nghe lại", human_check:"Sai"}`
  - `{status:"Đã sinh audio"}`

`ItemTable.test.tsx`: render với `app={new Map()}` và 2 dòng:
- `makeItem(0, {audio_path:"a.wav", status:"Đạt", verify:"Đạt"})`
- `makeItem(1, {audio_path:"b.wav", status:"Cần nghe lại", verify:"Cần nghe lại", human_check:"Sai"})`

Kỳ vọng:
- Dòng 1 có class `locked`.
- Dòng 1 có text `"Chưa qua bước 1"` ở ô trạng thái.
- Dòng 0 không có class `locked` và không có nhãn đó.

`App.test.tsx`: theo mẫu các test Bước 2 sẵn có, mock `api.items` trả 2 dòng như trên.
- Chuyển sang Bước 2.
- Kỳ vọng checkbox `Chọn <tc_id dòng 1>` bị `disabled`.
- Có chip lọc `"Chưa qua bước 1"` với số đếm 1.
- Bấm chip đó thì chỉ còn dòng 1.

- [ ] **Step 2: Chạy, xác nhận fail**

Run: `cd frontend && npm test`
Expected: các test mới FAIL.

- [ ] **Step 3: Cài đặt**

`status.ts`: thêm `NOT_APPROVED` và `step2Approved`.

`App.tsx`:
- `step2Selectable = step2Listed(it) && !!it.enabled && step2Approved(it)`.
- Comment dòng 39 đổi thành: "Step 2 lists every row with audio; only rows Block 1 approved (Đạt, or human check Đúng) can be picked."
- Lọc: `filter === NOT_APPROVED` chọn các dòng `!step2Approved(it)`.
- Đếm: chỉ ở Bước 2, `summary[NOT_APPROVED]` là số dòng `listedItems` có `!step2Approved(it)`.
- Danh sách bộ lọc Bước 2: `[...APP_STATUSES, HUMAN_PENDING, NOT_APPROVED]`. Bước 1 giữ nguyên.
- `step2Ready` không cần sửa, vì nó dựa trên `step2Selectable` mới.

`ItemTable.tsx`, chỉ trong chế độ `app`, với dòng `!step2Approved(it)`:
- Hàng thêm class `locked` (CSS ở `styles.css` như trên).
- Ô trạng thái hiện badge `st-skip` với chữ `"Chưa qua bước 1"` thay cho `"—"`, nhưng chỉ khi chưa có kết quả `ar`. Nếu có `ar` cũ thì vẫn hiện `ar.status`; class `locked` đủ để báo câu đã mất trạng thái duyệt.
- Tooltip header Verify đổi thành: "Kết quả verify audio ở Bước 1 (STT tham chiếu). Chỉ câu Đạt, hoặc human check Đúng, mới được test trên app."

- [ ] **Step 4: Chạy test và build**

Run: `cd frontend && npm test && npm run build`
Expected: PASS, build không lỗi TypeScript.

- [ ] **Step 5: Commit**

```bash
git add frontend/src
git commit -m "feat(ui): step 2 locks rows not approved in step 1"
```
