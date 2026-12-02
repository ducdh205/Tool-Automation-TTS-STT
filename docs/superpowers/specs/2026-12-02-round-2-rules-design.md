# Round 2 chấm lại bằng rules, popup quản lý rules, kẻ dọc bảng

## Mục đích
Ở Bước 1, STT tham chiếu hay nghe lệch những từ không quan trọng (nha/nhé, "ạ", "ơi"…), làm audio tốt bị đánh trượt. Người kiểm thử muốn **tự quyết** những từ nào được coi là tương đương hoặc bỏ qua, rồi thấy tỉ lệ Đạt tăng theo từng round, và chọn round nào làm căn cứ duyệt câu sang Bước 2.

- **Round 1** = kết quả verify STT như hiện nay, nhưng **không dùng rules** (chỉ chuẩn hoá cố định trong code: số, giờ, %, dấu thanh, mốt/một…).
- **Round 2** = lấy câu STT đã nghe ở Round 1 (`items.ref_text`), chấm lại **có áp rules**. Không gọi lại STT.
- **Bước 2 (app)** chấm **không dùng rules** (giống Round 1). Người dùng đã chọn điều này; câu app lệch "nha/nhé" sẽ là Sai, chốt tay bằng human check.

## Mục tiêu / không làm
- Có: cột Round 2 ở bảng Bước 1; popup rules (thêm, sửa, xoá, tìm kiếm); import JSON, tải file mẫu, xuất rules hiện tại; ô chọn round sang Bước 2; đường kẻ dọc giữa các cột bảng.
- Có: Round 2 tự chấm lại ngay khi rules được lưu và sau mỗi lần verify.
- Không làm: rules dạng regex; rules riêng theo TC/sheet; rules chỉ áp một phía.
- Không làm: chấm lại kết quả app của các lần test Bước 2 đã chạy (giữ nguyên số cũ, lần test mới mới chấm không rules).
- Không làm: thêm round thứ 3 trở lên.
- Anti-goal: Round 2 hiển thị kết quả cũ trong khi rules đã đổi (người dùng tưởng đã áp luật mới).

## Các cách đã cân nhắc
- **Lưu kết quả Round 2 vào DB, tự chấm lại khi rules đổi** (đã chọn): điều kiện duyệt vẫn nằm ở một chỗ trong SQL (`_APPROVED`) nên mọi đường vào Bước 2 tiếp tục bị chặn đúng; Excel dễ thêm cột. Chấm lại là thao tác text thuần, vài nghìn câu dưới 1 giây.
- Tính Round 2 mỗi lần hiển thị, không lưu: loại, vì điều kiện duyệt phải chuyển từ SQL sang Python ở nhiều chỗ (tạo lần test, chạy lại, chạy tiếp, Excel), dễ sót.
- Lưu nhưng người dùng tự bấm "Chạy Round 2": loại, vì quên bấm thì kết quả cũ hiện như mới (đúng anti-goal).

## Thiết kế

### Rules: hai loại luật
1. **Tương đương** (`equivalents`, đã có): khóa → giá trị. Khớp nguyên từ, không phân biệt hoa thường, khóa có thể nhiều chữ (`sđt → số điện thoại`). Áp một lượt, khóa dài trước (như hiện nay), không áp chuỗi A→B→C.
2. **Bỏ qua** (`ignore`, mới): từ hoặc cụm từ bị xoá khỏi **cả câu gốc lẫn câu STT** trước khi chấm. Khớp nguyên từ, không phân biệt hoa thường.

Thứ tự trong chuẩn hoá Round 2: hạ chữ thường + sửa dấu thanh → **tương đương** → **bỏ qua** → phần chuẩn hoá số/giờ/% còn lại như hiện nay. (Bỏ qua sau tương đương: bỏ `nhé` là `nha/nhá/nhe` cũng mất theo.)

Định dạng file (tương thích file hiện tại, chỉ thêm `ignore`):
```json
{
  "_huong_dan": "equivalents: từ trái được đổi thành từ phải trước khi so sánh. ignore: từ/cụm từ bị bỏ khỏi cả câu gốc và câu STT. Không phân biệt hoa thường, chỉ khớp nguyên từ. Chỉ áp ở Round 2.",
  "equivalents": { "nha": "nhé", "sđt": "số điện thoại" },
  "ignore": ["ạ", "ơi", "làm ơn"]
}
```

**Kiểm tra hợp lệ** (backend, khi lưu): khóa/từ không rỗng sau khi trim; khóa ≠ giá trị; không trùng khóa (so sau khi hạ chữ thường + NFC); một từ không được vừa là khóa tương đương vừa nằm trong `ignore`; giá trị tương đương không rỗng. Lưu luôn ở dạng chữ thường, NFC.

**Nơi lưu (quyết định của builder-designer):** rules người dùng nằm ở `<data_dir>/rules.json`, để bản cập nhật tool (chép đè thư mục `dist`) không xoá mất. Lần đầu chạy, nếu file chưa có thì tạo từ `compare/rules.json` đóng gói kèm (giữ các luật nha/nhá/nhe/nhen → nhé, sđt, đt làm mặc định). Rules là chung cho mọi bộ audio.

### Chấm điểm (`compare/`)
- `normalize(text, rules=None)`: không truyền rules → không áp tương đương/bỏ qua (Round 1 và Bước 2). Có rules → áp như trên (Round 2).
- `compare(ref, hyp, threshold, rules=None)` truyền tiếp xuống.
- Bỏ cache `lru_cache` đọc file: rules được nạp từ store/file mỗi lần chấm lại (hoặc cache có xoá khi lưu).
- Câu gốc rỗng sau khi bỏ qua từ (mọi từ đều bị bỏ): Round 2 = `Cần nghe lại` (quyết định của designer, tránh lỗi `ValueError` và tránh tự cho Đạt).
- Ngưỡng MER và luật `Cần nghe lại` (câu ≤ 3 từ) của Round 2 giống Round 1, ngưỡng lấy từ Settings hiện tại.
- **Đổi ngưỡng MER Bước 1 trong Settings → chấm lại cả Round 1 và Round 2** cho mọi câu đã có kết quả verify (từ câu STT đã lưu), để hai round luôn chung một ngưỡng và chênh lệch giữa chúng chỉ do rules. Người dùng đã chọn điều này, chấp nhận trạng thái câu cũ đổi theo ngưỡng mới. Human check **không** bị xoá khi chấm lại do đổi ngưỡng. Ngưỡng app của Bước 2 không thuộc phần này.

### DB (`store/db.py`)
- `items` thêm cột: `r2_wer REAL`, `r2_cer REAL`, `r2_ops_json TEXT`, `r2_status TEXT` (`Đạt` / `Audio không đạt` / `Cần nghe lại` / NULL khi chưa có kết quả Round 1 để chấm).
- `audio_sets` thêm `step2_round INTEGER NOT NULL DEFAULT 2` — round dùng để duyệt sang Bước 2. Mặc định 2 cho cả bộ cũ lẫn bộ mới (quyết định của designer: câu đang được duyệt không bị khoá bất ngờ sau nâng cấp).
- `_APPROVED` thành: `((CASE WHEN <round của bộ>=2 THEN r2_status ELSE status END)='Đạt' OR human_check='Đúng')`. Builder tự chọn cách lấy round (JOIN `audio_sets` hoặc truyền tham số). Áp vào đúng các chỗ đang dùng `_APPROVED` (đếm câu duyệt, `create_app_run`, `rerun_app_results`, `pending_for_block2`) và chỗ kiểm duyệt bằng Python ở dòng ~633.
- Đổi round khi một lần test Bước 2 đang chạy: có hiệu lực từ câu kế tiếp (vì `pending_for_block2` đọc lại điều kiện duyệt mỗi câu). Không cần chặn.
- Mọi chỗ đang xoá kết quả verify (sinh lại audio, sửa text, reset, `record_error`, `record_generated`) cũng xoá 4 cột `r2_*`.
- `record_verify` ghi cả Round 1 và Round 2 trong cùng một lệnh UPDATE (có guard `text_tts` như hiện nay).
- Hàm chấm lại Round 2 cho mọi item **đã có kết quả verify** — `status` là `Đạt` / `Audio không đạt` / `Cần nghe lại` (mọi bộ audio), gọi khi rules được lưu. Câu `Lỗi` không được chấm lại dù còn `ref_text` (quyết định của designer: `record_error` giữ nguyên hành vi hiện tại, chỉ thêm xoá `r2_*`), để câu lỗi không bao giờ thành Đạt.
- **Nhập bộ audio từ zip** (`import_audio_set`): sau khi chép dữ liệu, chấm lại Round 1 (không rules) và Round 2 (rules của máy này) cho các câu đã có kết quả verify, giống migration. `step2_round` đi theo zip nếu có, không có thì mặc định 2. Xuất zip mang theo `step2_round` (quyết định của designer).

**Migration một lần:**
1. Thêm các cột mới.
2. Chấm lại **Round 1** cho mọi item đã có kết quả verify (Đạt / Audio không đạt / Cần nghe lại) mà không dùng rules (từ text đã lưu, không chạy STT), cập nhật `wer/cer/ops_json/status`. Một số câu đang Đạt có thể thành Audio không đạt — đúng chủ ý "Round 1 thô".
3. Chấm **Round 2** cho các item đó.
4. Đánh dấu đã migrate (ví dụ `PRAGMA user_version` hoặc cờ trong bảng) để không chạy lại.

### Human check
- Vẫn một ô mỗi câu (`items.human_check`), là phán xét của người về audio, độc lập với rules.
- Được chọn khi **round đang được chọn** của bộ chấm câu đó trượt (`Audio không đạt` / `Cần nghe lại`), hoặc khi câu đã có giá trị human check (để vẫn sửa/xoá được sau khi đổi round).
- **Không** bị xoá khi sửa rules hoặc đổi round. Vẫn bị xoá ở các trường hợp cũ (sinh lại audio, verify lại, sửa text, reset).
- API `PATCH /api/items/{id}/human-check` kiểm theo luật mới này.

### API (`api/routes.py`)
- `GET /api/rules` → `{equivalents, ignore}`.
- `PUT /api/rules` → thay toàn bộ, kiểm hợp lệ (422 kèm danh sách lỗi theo từng dòng), lưu file, chấm lại Round 2 toàn bộ, trả về rules đã lưu + số câu Round 2 đổi trạng thái.
- `PUT /api/settings`: khi `wer_threshold` đổi, chấm lại cả hai round (xem phần Chấm điểm). Không cho đổi khi đang có job verify chạy, giống nút Lưu rules.
- `PUT /api/audio-sets/{id}/step2-round` body `{"round": 1|2}`.
- `GET /api/audio-sets/{id}/items` trả thêm `r2_wer, r2_cer, r2_ops, r2_status`; danh sách bộ audio trả thêm `step2_round`.
- `summary` trả thêm đếm theo `r2_status`.
- Thông báo 422 "chưa có câu nào qua Bước 1" sửa lời để nói theo round đang chọn.
- Không cần route import/template/export riêng: frontend tự đọc file JSON, dựng bản xem trước, rồi gọi `PUT /api/rules`; file mẫu và file xuất được tạo ở trình duyệt.

### Popup rules (frontend, component mới `RulesDialog`)
Mở bằng nút "Rules" trên thanh của Bước 1.

```
┌ Rules chấm Round 2 ─────────────────────────────── ✕ ┐
│ [🔍 Tìm từ...        ]  [+ Thêm]  [Import] [Tải mẫu] [Xuất] │
│ ┌──────────┬──────────────┬──────────────────┬─────┐ │
│ │ Loại     │ Từ           │ Thay bằng        │     │ │
│ ├──────────┼──────────────┼──────────────────┼─────┤ │
│ │Tương đương│ nha          │ nhé              │ ✎ 🗑 │ │
│ │Tương đương│ sđt          │ số điện thoại    │ ✎ 🗑 │ │
│ │Bỏ qua    │ ạ            │ —                │ ✎ 🗑 │ │
│ └──────────┴──────────────┴──────────────────┴─────┘ │
│ 3 luật · chỉ áp ở Round 2            [Huỷ] [Lưu]     │
└──────────────────────────────────────────────────────┘
```
- Một bảng chung, cột Loại (Tương đương / Bỏ qua). Tìm kiếm lọc theo cả "Từ" và "Thay bằng".
- Thêm/sửa ngay trên dòng; xoá có xác nhận nhẹ (hoặc hoàn tác). Mọi thay đổi chỉ áp khi bấm **Lưu**; Huỷ bỏ hết.
- Lưu xong báo: "Đã lưu · Round 2 chấm lại: X câu đổi trạng thái".
- Lỗi hợp lệ hiện ngay trên dòng lỗi.
- Không cho lưu khi đang có job verify chạy (tránh ghi đè lẫn nhau); nút Lưu disabled kèm tooltip.

**Import JSON:** chọn file → đọc ở trình duyệt → bản xem trước:
- số luật mới, số luật trùng khóa (sẽ ghi đè, liệt kê cũ → mới), các dòng lỗi (bị bỏ qua, nêu lý do);
- chọn **Gộp** (mặc định) hoặc **Thay toàn bộ**;
- xác nhận → kết quả đổ vào bảng trong popup (chưa lưu) để người dùng xem lại rồi bấm Lưu.
- File không phải JSON / sai cấu trúc → báo lỗi, không đổi gì. Chấp nhận file thiếu `ignore` hoặc thiếu `equivalents`. Bỏ qua các khóa bắt đầu bằng `_`.

**Tải mẫu:** tải `rules-mau.json` như ví dụ ở phần định dạng (có `_huong_dan` và vài ví dụ mỗi loại).

**Xuất:** tải `rules.json` đang lưu (cùng định dạng), để chép sang máy khác.

### Bảng Bước 1 (`ItemTable.tsx`)
```
☐ │ TC_ID │ Câu đọc │ Text STT tham chiếu │ MER R1 │ Round 1 │ Round 2      │ Human check │ ⟳⏻
  │       │         │ (từ sai theo R1)    │ CER    │ [Đạt]   │ [Đạt] 0,0%   │             │
```
- Đổi tiêu đề cột "Trạng thái" thành "Round 1"; thêm cột "Round 2" sau nó: badge trạng thái + MER nhỏ bên cạnh. Tooltip badge Round 2: câu gốc và câu STT sau khi áp rules, kèm các từ sai.
- Cột Text STT vẫn hiện các từ sai theo Round 1.
- Câu Round 1 trượt mà Round 2 Đạt: badge Round 2 có dấu nhỏ "nhờ rules" (builder tự chọn kiểu).
- Trạng thái vòng đời khác (Chờ, Đã sinh audio, Lỗi, Không áp dụng) chỉ hiện ở cột Round 1; Round 2 hiện "—".
- Bộ lọc Bước 1 và chọn câu "verify lại" vẫn theo Round 1 (trạng thái vòng đời). Thêm vài chip lọc Round 2: "R2 Đạt", "R2 Audio không đạt", "R2 Cần nghe lại" (builder chọn cách trình bày).
- KPI thanh trên: hiện tỉ lệ Đạt của cả Round 1 và Round 2.

**Ô chọn round sang Bước 2:** select "Sang Bước 2: Round 1 / Round 2" trên thanh Bước 1, cạnh nút Rules; lưu ngay qua API khi đổi; tooltip "Câu Đạt ở round này, hoặc human check Đúng, mới được test trên app".

### Bảng Bước 2
- `step2Approved(it)` dùng round của bộ (`r2_status` hoặc `status`) — cùng luật với backend.
- Cột "Verify" hiện kết quả của round đang chọn, tiêu đề tooltip ghi rõ "Round N".

### Đường kẻ dọc
- Mọi bảng dùng `.row` (Bước 1, Bước 2, popup rules): thêm đường kẻ dọc 1px màu `var(--border)` giữa các cột, cả hàng tiêu đề lẫn hàng dữ liệu, không kẻ sau cột cuối. Chỉnh `gap`/padding để chữ không dính vạch. Kiểm tra cả theme sáng/tối.

### Excel (`report/excel.py`)
- Sheet "Khối 1 – Verify": đổi "Trạng thái" → "Trạng thái Round 1", thêm "MER Round 2", "Trạng thái Round 2" ngay sau.
- Tổng quan: thêm "Round sang Bước 2: N", tỉ lệ Đạt Round 1, tỉ lệ Đạt Round 2, và số luật đang dùng (x tương đương, y bỏ qua).
- Các sheet lọc ("Audio không đạt", "Cần nghe lại") giữ theo Round 1.

### Test
- `normalize`/`compare`: không rules = không áp tương đương; có rules: tương đương, bỏ qua, nhiều chữ, khớp nguyên từ, thứ tự tương đương → bỏ qua, câu rỗng sau khi bỏ qua.
- Rules: kiểm hợp lệ; lưu ở `data_dir`; tạo từ file mặc định lần đầu.
- Store: migration chấm lại Round 1 + Round 2; `record_verify` ghi cả hai; xoá `r2_*` cùng các trường hợp xoá kết quả; `_APPROVED` theo round; đổi round đổi tập câu duyệt; chấm lại khi lưu rules.
- API: GET/PUT rules (422 có lỗi dòng), đổi round, human check theo round.
- Bước 2: chấm app không dùng rules (sửa test cũ đang giả định có rules).
- Frontend: popup thêm/sửa/xoá/tìm/lưu/huỷ; import gộp và thay toàn bộ, file lỗi; tải mẫu; cột Round 2; select round; Bước 2 khoá theo round.

## Để builder tự quyết
- Tên hàm, hằng, component; vị trí route theo convention sẵn có.
- Kiểu dáng popup, dấu "nhờ rules", chip lọc Round 2, theo CSS hiện tại.
- Cách đánh dấu migration đã chạy.
- Xác nhận xoá hay hoàn tác trong popup.
