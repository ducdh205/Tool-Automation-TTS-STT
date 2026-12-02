# Chỉ audio đã duyệt ở Bước 1 mới sang Bước 2

## Mục đích
Nối Bước 1 với Bước 2: app trên điện thoại chỉ được test bằng audio mà Bước 1 đã xác nhận là tốt, để kết quả Bước 2 không bị sai vì lỗi audio TTS.

Một câu được coi là **đã duyệt** khi:
- máy verify ra `Đạt`, hoặc
- máy đánh `Audio không đạt` / `Cần nghe lại`, nhưng người nghe lại chọn human check `Đúng`.

Human check cho Bước 1 đã có sẵn (xem `2026-12-01-human-check-design.md`). Lần này không đổi phần đó.

## Mục tiêu / không làm
- Có: chặn câu chưa duyệt ở mọi đường vào Bước 2 (tạo lần test, chạy lại, chạy tiếp).
- Có: màn Bước 2 vẫn hiện câu chưa duyệt, nhưng không chọn được.
- Không làm: tự động chạy Bước 2 khi verify xong.
- Không làm: đổi kết quả cũ của các lần test đã chạy.
- Không làm: thay đổi Excel export.

## Các cách đã cân nhắc
- **Đặt luật ở tầng dữ liệu, giao diện làm theo** (đã chọn): một điều kiện SQL dùng chung, đường nào vào Bước 2 cũng qua đó.
- Chỉ chặn ở giao diện: loại, vì chạy tiếp một lần test cũ hoặc gọi API trực tiếp vẫn lọt audio chưa duyệt.
- Thêm trạng thái mới cho kết quả Bước 2 ("Không đủ điều kiện"): loại, vì phải sửa enum, thống kê và Excel mà không thêm được gì.

## Thiết kế
**Backend (`store/db.py`)**
- Thêm hằng điều kiện dùng chung `_APPROVED`: `(status = 'Đạt' OR human_check = 'Đúng')`, kết hợp với `_HAS_AUDIO`.
- Áp điều kiện này vào:
  - `create_app_run`: chỉ chèn câu đã duyệt.
  - `rerun_app_results`: chỉ reset hoặc thêm câu đã duyệt. Câu chưa duyệt giữ nguyên kết quả cũ.
  - `pending_for_block2`: bỏ qua câu chờ đã mất trạng thái duyệt, ví dụ vì bị sinh lại audio hoặc đổi human check thành Sai. Câu đó vẫn ở trạng thái `Chờ` và sẽ chạy khi được duyệt lại rồi bấm chạy tiếp.
- Human check đã tự bị xoá khi sinh lại audio, verify lại hoặc sửa text, nên câu tự mất trạng thái duyệt mà không cần thêm logic.

**API (`api/routes.py`)**
- Khi không có câu nào đã duyệt, trả lỗi 422 với câu báo: "Chưa có câu nào qua Bước 1 (Đạt hoặc human check Đúng) — verify hoặc human check ở Bước 1 trước".
- Áp cho cả tạo lần test và chạy lại.

**Frontend (`App.tsx`, `ItemTable.tsx`, `status.ts`)**
- Thêm hàm `step2Approved(it)` cùng luật với backend.
- `step2Listed` giữ nguyên: mọi câu có audio đều hiện.
- `step2Selectable` thêm điều kiện `step2Approved`.
- Câu có audio nhưng chưa duyệt:
  - hiện mờ, không tick chọn được;
  - có nhãn "Chưa qua bước 1".
- Bộ lọc Bước 2 thêm mục "Chưa qua bước 1".
- Tab Bước 2 chỉ mở được khi có ít nhất một câu đã duyệt (`step2Ready` dùng `step2Selectable` mới).
- Sửa comment ở `App.tsx:39`, vì nó đang ghi "tests every row with audio".

**Test**
- Store:
  - tạo lần test, chạy lại và hàng chờ đều loại câu chưa duyệt;
  - human check `Đúng` thì cho câu qua;
  - sinh lại audio thì câu mất trạng thái duyệt.
- API: trả 422 khi không có câu đã duyệt.
- Frontend:
  - câu chưa duyệt không chọn được, có nhãn;
  - bộ lọc "Chưa qua bước 1" hoạt động.
- Sửa các test cũ đang giả định "mọi câu có audio đều chạy".

## Để builder tự quyết
- Tên hàm và hằng, theo convention sẵn có.
- Kiểu dáng hàng mờ và nhãn, theo CSS hiện tại.
- Vị trí mục lọc mới trong danh sách bộ lọc.
