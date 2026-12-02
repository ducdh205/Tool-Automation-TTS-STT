# Human check cho case sai (Bước 1 verify + Bước 2)

## Mục đích
Người kiểm thử nghe lại các case máy chấm sai và tự chốt Đúng/Sai. Kết quả này hiển thị cạnh kết quả máy và có trong file Excel export.

## Mục tiêu / không làm
- Có: chọn human check cho case sai, hiển thị trên bảng, có cột trong Excel.
- Không làm: thay kết quả máy trong các tỉ lệ tổng. Gợi ý thêm luật vào `rules.json` để lần sau.

## Các cách đã cân nhắc
- **Lưu cột riêng `human_check`** (đã chọn): giữ được kết quả máy, hiển thị song song đúng như yêu cầu "ghi bên cạnh".
- Ghi đè `status`: loại, vì mất kết quả máy.

## Thiết kế
- **DB**: `items.human_check`, `app_results.human_check`, `app_attempts.human_check` (TEXT, `Đúng`/`Sai`/NULL). DB cũ được thêm cột bằng migration.
- **Xoá human check** khi kết quả máy đổi:
  - Bước 1: sinh lại audio, verify lại, sửa text, reset.
  - Bước 2: chạy lại kết quả. Giá trị cũ được lưu theo lần chạy trong `app_attempts`.
- **Đối tượng được chọn**:
  - Bước 1: status `Audio không đạt` / `Cần nghe lại`.
  - Bước 2: status `Sai`.
  - API từ chối các status khác.
- **API**:
  - `PATCH /api/items/{id}/human-check`
  - `PATCH /api/app-results/{id}/human-check`
  - body `{"value": "Đúng" | "Sai" | null}`
- **UI**: cột "Human check" ngay sau badge kết quả, dạng select `— / Đúng / Sai` cho case hợp lệ. Bộ lọc "Chưa human check".
- **Excel**:
  - Sheet chi tiết Bước 1 và Bước 2 có cột "Human check" ngay sau cột kết quả máy.
  - Tổng hợp thêm dòng "Human check: x Đúng / y Sai / z chưa chấm" (z = số case sai chưa chấm).

## Để builder tự quyết
Tên hàm và vị trí route theo convention sẵn có. Kiểu dáng select theo CSS hiện tại.
