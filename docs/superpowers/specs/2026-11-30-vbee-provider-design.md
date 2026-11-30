# Tích hợp Vbee làm provider TTS và STT — Thiết kế

Ngày: 2026-11-30 · Trạng thái: chờ duyệt

## 1. Mục đích

Khối 1 hiện sinh audio test bằng VieNeu và kiểm lại bằng wyoming-vietnamese. Người dùng muốn thêm **Vbee**
([api-docs.vbee.vn](https://api-docs.vbee.vn/)) như một provider thứ hai để:

- audio test có **chất lượng cao hơn**;
- có **nhiều giọng hơn** để chọn khi sinh test.

Vbee được dùng cho cả TTS (sinh audio) và STT (kiểm audio ở khối 1). Người dùng muốn dùng được cặp Vbee–Vbee.

## 2. Mục tiêu / Không làm / Phản mục tiêu

**Mục tiêu**
- Chọn provider TTS (VieNeu | Vbee) và provider STT kiểm audio (Wyoming | Vbee), **độc lập nhau**, ngay trên web.
- Nhập App-Id + Token Vbee, bấm kiểm tra kết nối, thấy rõ trạng thái và hạn token.
- Khi đã kết nối: chọn giọng Vbee theo từng miền Bắc / Trung / Nam và nghe thử, như VoicePicker hiện có.
- Lúc sinh, web hiện rõ đang dùng provider nào.

**Không làm**
- Không trộn hai provider TTS trong một bộ audio.
- Báo cáo Excel/CSV **không** cần ghi provider.
- Không dùng STT streaming (WebSocket) của Vbee, không dùng giọng COMMUNITY/PERSONAL.
- Khối 2 không đổi: nó phát lại WAV đã sinh, không quan tâm provider.

**Phản mục tiêu** (nếu xảy ra thì coi như thất bại dù vẫn chạy được)
- Lặng lẽ trộn audio VieNeu và Vbee trong cùng một bộ.
- Token bị lộ: hiện lại trên web, ghi vào log, ghi vào file export hay zip phiên.
- Tốn credit Vbee vô ích: sinh lại cùng câu ra audio y hệt, nghe thử gọi lặp, gọi lại khi đã có cache.
- Khi đổi provider thì mất giọng đã chọn của provider kia.

## 3. Ràng buộc từ API Vbee (theo tài liệu, ngày 2026-11-30)

| Việc | Endpoint | Ghi chú |
|---|---|---|
| Xác thực | header `Authorization: Bearer <token>` + `App-Id: <id>` | Tạo App ở studio.vbee.vn/apps. Token là JWT, có hạn 7/30/60/90 ngày hoặc vĩnh viễn. **Không có userId.** |
| Danh sách giọng | `GET https://vbee.vn/api/public/v1/voices?voiceOwnership=VBEE&languageCode=vi-VN&limit=100&cursor=…` | Host là `vbee.vn`, không phải `api.vbee.vn`. Có phân trang. Mỗi giọng có `code`, `name`, `gender`, `credit_factor` và `demo` (link mp3). Tên tham số trong tài liệu chỗ thì snake_case, chỗ thì camelCase. |
| TTS sync | `POST https://api.vbee.vn/v1/tts` với `mode:"sync"` | Trả thẳng audio nhị phân. Text tối đa 300 ký tự. **Chỉ 5 giọng**: HN Ngọc Huyền, HN Mai Phương, SG Tường Vy, SG Lan Trinh, SG Thảo Trinh. Không có giọng miền Trung. |
| TTS async | cùng URL với `mode:"async"` | **Bắt buộc** `webhookUrl`. Trả `requestId`. Hỏi trạng thái bằng `GET /v1/tts/requests/{id}` → `audioLink`, link sống **3 phút**. |
| Tham số TTS | `voiceCode`, `outputFormat` (wav/mp3), `sampleRate`, `speed` 0.25–1.9, `clientPause{…}` | |
| STT sync | `POST https://api.vbee.vn/v1/stt` multipart, `audioContent` (WAV), `mode=sync` | WAV **dưới 10 giây**, dưới 10 MB. Sample rate thuộc 8000/16000/22050/32000/44100/48000. Trả `transcript`. |
| STT async | cùng URL, `mode=async` | Hỏi trạng thái bằng `GET /v1/stt/transcripts/{id}`, 2–5 giây một lần. Trạng thái: PENDING/PROCESSING/COMPLETED/FAILED. |
| Lỗi | `{"error":{"code","message"}}` | `UNAUTHORIZED` 401, `BAD_REQUEST` 400 (kể cả hết credit), `TTS_CCR_MAX_LIMIT_REACHED` 429. |
| Số dư / quota | — | Không có API. Chỉ biết hết credit qua lỗi. |

Mã giọng có tiền tố miền: `hn_` (Bắc), `hue_` (Trung), `sg_` (Nam). Ví dụ `hue_female_huonggiang_full_48k-fhg`.
Cùng một tên hiển thị có thể ứng với nhiều code, nên **định danh giọng bằng `code`**.

### Điểm chưa chắc chắn — cần script thử xác nhận

Script `vbee_spike.py` (bỏ đi sau khi dùng, không commit) được người dùng chạy bằng App-Id/Token của họ. Nó kiểm:

1. TTS async có chấp nhận `webhookUrl` giả (`https://example.com/...`) rồi cho hỏi trạng thái lấy audio không.
2. Cùng câu, cùng giọng sinh hai lần thì audio có giống hệt nhau không.
3. TTS sync với giọng Huế có bị từ chối không.
4. STT sync/async với WAV do Vbee sinh.
5. Tên tham số đúng của API giọng, hạn token đọc được từ JWT không, tốc độ phản hồi.

Kết quả 1 quyết định nhánh TTS ở mục 5.2.

**Cập nhật 2026-11-30:** người dùng không chạy script thử mà cho triển khai luôn. Tool thử nhánh 1 (async) trước,
và **tự chuyển sang nhánh 2** (sync, 5 giọng) nếu Vbee từ chối webhook giả. Giao diện báo rõ khi đang ở chế độ
sync.

## 4. Các cách đã cân nhắc

- **A. Provider chung toàn tool, TTS và STT chọn riêng.** Đổi provider thì backend thay engine ngay, không cần
  khởi động lại. VoicePicker giữ nguyên, chỉ đổi nguồn danh sách giọng. Ít sửa nhất.
- **B. Mỗi bộ audio tự chọn và nhớ provider.** Chặn trộn tuyệt đối, nhưng phải sửa luồng tạo/sinh và giao diện
  từng bộ. Khối lượng gần gấp đôi A.
- **C. A cộng chốt chặn của B.** Bộ audio ghi lại provider TTS ở lần sinh đầu tiên. Sinh lại bằng provider khác
  thì bị chặn kèm thông báo.

**Đã chọn: A + C** (người dùng chọn). Lý do: thao tác đơn giản như hiện tại, vẫn bảo đảm không trộn.

## 5. Thiết kế

### 5.1 Cài đặt và lưu trữ

Thêm vào `Settings` ([config.py](../../../backend/tts_stt_tool/config.py)):

- `tts_provider: "vieneu" | "vbee"` (mặc định `vieneu`) và `stt_provider: "wyoming" | "vbee"` (mặc định `wyoming`).
- `vbee_app_id: str`, `vbee_token: str`.
- Giọng Vbee để **riêng** cho từng miền: `vbee_voice`, `vbee_voice_trung`, `vbee_voice_nam` (giá trị là mã giọng).
  Đổi qua lại giữa VieNeu và Vbee không làm mất lựa chọn của bên kia. *(builder quyết cách lưu cụ thể, miễn giữ
  được tính chất này)*
- Giọng Vbee để trống nghĩa là **"Mặc định (tool tự chọn)"**: lúc sinh, tool lấy một giọng trong danh sách Vbee cho mỗi miền còn trống (ưu tiên giọng phổ biến, nếu không thì lấy giọng đầu tiên của miền). Không lấy được giọng Bắc thì dừng với "Không lấy được giọng mặc định của Vbee — hãy chọn giọng miền Bắc". Giọng thực tế được ghi vào bộ audio để báo cáo hiện đúng tên.
- Token lưu trong `data/settings.json` trên máy. Đây là tool cục bộ một người dùng, nên không dùng Credential
  Manager *(quyết định của Claude)*.
- `GET /api/settings` **không bao giờ** trả token, chỉ trả `vbee_token_set: bool` và `vbee_token_exp` (đọc từ
  claim `exp` của JWT nếu có). `PUT` mà bỏ trống token thì giữ token cũ.
- Token và App-Id không được ghi vào log, không vào export, không vào zip phiên.

### 5.2 Engine TTS Vbee (`tts/vbee_engine.py`, theo `TtsEngine` ở [tts/base.py](../../../backend/tts_stt_tool/tts/base.py))

- `version = "vbee-v1"`. Cache tự tách khỏi VieNeu vì khóa cache đã có engine version.
- `voices()` trả về giọng VBEE vi-VN (lấy hết các trang), `id = code`, `label = name`. Thêm thông tin miền từ
  tiền tố code (`bac`/`trung`/`nam`), kèm `demo` và `credit_factor` để giao diện dùng.
- `synthesize(text, voice, attempt)`:
  - **Nhánh 1 (nếu script thử xác nhận webhook giả được chấp nhận):** luôn dùng async với `webhookUrl` giả cố
    định. Hỏi `GET /v1/tts/requests/{id}` mỗi ~1 giây, chờ tối đa 120 giây. Có `audioLink` thì tải ngay (link chỉ
    sống 3 phút). Dùng được mọi giọng.
  - **Nhánh 2 (nếu webhook giả bị từ chối):** dùng sync. Danh sách giọng chỉ còn 5 giọng sync, không có giọng
    miền Trung; ô Trung để trống, dòng miền Trung dùng giọng Bắc như luật hiện tại. Câu dài hơn 300 ký tự báo lỗi
    cho câu đó. Giao diện ghi rõ giới hạn này. API giọng không có cờ "hỗ trợ sync", nên **hard-code 5 code** theo
    tài liệu: `hn_female_ngochuyen_full_48k-fhg`, `hn_female_maiphuong_vdts_48k-fhg`,
    `sg_female_tuongvy_call_44k-fhg`, `sg_female_lantrinh_vdts_48k-fhg`, `sg_female_thaotrinh_full_48k-fhg`, rồi
    giao với danh sách API trả về *(quyết định của Claude)*.
  - Xin `outputFormat: "wav"`, `sampleRate: 22050`. Đọc WAV thành float32 mono như VieNeu đang trả.
    *(builder chọn sample rate khác nếu script thử cho thấy tốt hơn)*
- **Tốc độ:** khi provider là Vbee thì truyền `voice_speed` vào tham số `speed` của Vbee (giới hạn hiện tại của
  tool đã nằm trong 0.25–1.9), không dùng bước kéo giãn thời gian ở `tts/speed.py`. Khóa cache vẫn chứa speed như
  bây giờ.
- **Sinh lại (`attempt > 0`) phải ra audio khác:** VieNeu đổi seed; Vbee thì đổi ngắt nghỉ `clientPause`
  (ví dụ tăng dần `sentenceBreak`, `mediumBreak`) và lệch tốc độ ±0.05 xen kẽ theo attempt.
  *(builder chọn bảng giá trị cụ thể)* Nếu script thử cho thấy Vbee đã tự cho audio khác nhau mỗi lần thì giữ
  nguyên tham số.
- **Lỗi:** 401 → "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn". 400 kèm message → hiện nguyên message của
  Vbee (để thấy lỗi hết credit). 429 → chờ rồi thử lại (backoff, tối đa 3 lần). Lỗi mạng → thử lại 1 lần.
  Lỗi xác thực phải dừng cả tác vụ, không lặp qua hết các câu. Lỗi 400 lặp lại **cùng message ở 3 câu liên
  tiếp** (thường là hết credit) cũng dừng tác vụ. Các câu chưa chạy giữ trạng thái chưa sinh, không bị đánh lỗi
  *(quyết định của Claude, giống cơ chế dừng khi STT lỗi liên tiếp trong `run_verify`)*.
- Gọi lần lượt từng câu như VieNeu hiện tại. Không chạy song song *(quyết định của Claude, tránh lỗi 429)*.

### 5.3 Engine STT Vbee (`stt/vbee_stt.py`, theo `SttEngine`)

- `transcribe(audio, sr)`: mã hóa WAV PCM16 (có thể dùng `to_pcm16`). Sample rate phải thuộc danh sách Vbee nhận,
  nếu không thì resample về 16000.
- Audio dưới 9,5 giây gửi `mode=sync`. Dài hơn gửi `mode=async` không kèm webhook, rồi hỏi
  `/v1/stt/transcripts/{id}` mỗi 2 giây, chờ tối đa `stt_timeout_s`. Script thử (bước 4b) kiểm tra việc này. Nếu
  async bắt buộc webhook thì gửi kèm webhook giả như TTS. Nếu async không dùng được thì câu dài hơn 9,5 giây báo
  lỗi STT "audio quá 10 giây" *(quyết định của Claude: câu lệnh giọng nói trên xe hiếm khi dài vậy, cắt rồi ghép
  transcript dễ làm sai WER)*.
- Lỗi ném `SttError` như wyoming, để logic "nhiều lỗi STT liên tiếp thì dừng" ở `run_verify` vẫn chạy đúng.
- Khi STT là Vbee thì **không khởi động** wyoming server, đổi lại Wyoming mới bật. Tiết kiệm RAM.

### 5.4 Đổi provider lúc đang chạy

- Endpoint mới `PUT /api/providers {tts, stt}` dựng engine tương ứng, gán vào `ctx.tts` / `ctx.stt` và xóa cache
  danh sách giọng `ctx.voices`. Bị chặn (409) khi đang có tác vụ chạy, giống `PUT /api/tts/device`.
- Chọn Vbee mà chưa có App-Id/Token hợp lệ thì vẫn lưu lựa chọn. Lúc bấm sinh/kiểm mới báo "Chưa kết nối Vbee".
- Khối CPU/GPU (TestbenchPanel) chỉ áp dụng cho VieNeu: khi TTS là Vbee thì ẩn hoặc làm mờ.
- Khởi động: VieNeu vốn đã nạp model lười (lần sinh đầu mới nạp), nên khi provider đã lưu là Vbee thì vẫn tạo
  `VieneuEngine` nhưng không nạp model. Đổi về VieNeu thì trả về ngay, model nạp ở lần sinh đầu như hiện nay
  *(quyết định của Claude)*.
- `AudioCache.get_or_synthesize` đang luôn kéo giãn tốc độ (`change_speed`). Cần cờ để engine Vbee bỏ qua bước
  này, vì Vbee tự áp dụng speed.

### 5.5 Kiểm tra kết nối

- `POST /api/vbee/test {app_id?, token?}`: dùng giá trị gửi lên (chưa lưu), không có thì dùng giá trị đã lưu.
  Gọi `GET /voices?limit=1`.
- Trả `{ok, message, token_exp}`. Thành công thì lưu App-Id/Token và nạp danh sách giọng.

### 5.6 Nghe thử

- Giọng Vbee ở tốc độ 1.0: phát thẳng link `demo` của Vbee, không tốn credit.
- Tốc độ khác 1.0: gọi `synthesize` với `VOICE_PREVIEW_TEXT` qua `voice_preview_cache` (cache theo giọng và tốc độ,
  không gọi lặp).
- Endpoint `/api/voices/preview` giữ nguyên. Danh sách giọng trả thêm `demo` để frontend chọn cách phát.

### 5.7 Chốt chặn không trộn (cách C)

- Bảng `audio_sets` thêm cột `tts_provider TEXT` (migration như các cột `voice_trung`/`voice_nam` đã làm).
  Lần sinh đầu tiên của bộ thì ghi provider đang chọn.
- Khóa có nghĩa là "provider của audio đang có trong bộ". Khi bộ không còn câu nào có audio (reset tiến độ, sửa
  hết các dòng) thì xóa `tts_provider` về NULL, bộ lại sinh được bằng provider bất kỳ *(quyết định của Claude)*.
- Sinh hoặc sinh lại câu trong bộ đã có `tts_provider` khác provider hiện tại thì trả 409: "Bộ này sinh bằng
  VieNeu — chuyển TTS về VieNeu để sinh tiếp, hoặc tạo bộ mới". Không cho ép.
- Bộ cũ (cột NULL) mà đã có audio được coi là `vieneu`.
- Zip export/import bộ audio mang theo `tts_provider`. Thông tin này không xuất hiện trong báo cáo Excel/CSV.
- Giọng của bộ (`voice`, `voice_trung`, `voice_nam`) lưu mã Vbee khi provider là Vbee.
- Báo cáo Excel và zip phiên in giọng qua `voices_label`. Với Vbee phải in **tên hiển thị** ("HN - Ngọc Huyền"),
  không in code. Lưu kèm tên vào bộ lúc sinh (ví dụ thêm cột JSON `voice_names`) để báo cáo không phải gọi API
  *(quyết định của Claude; builder chọn cách lưu cụ thể)*.

### 5.8 Giao diện

Ô chọn provider đặt ngay mục "Giọng đọc" trong [RunSettings.tsx](../../../frontend/src/components/RunSettings.tsx),
không tách thành trang cài đặt riêng:

```
Giọng đọc   [ VieNeu | ●Vbee ]   ● Đã kết nối · hết hạn 28/02/2027   (Kết nối…)
  Bắc   [ HN - Ngọc Huyền      ▾ ] ▶
  Trung [ Huế - Hương Giang    ▾ ] ▶
  Nam   [ SG - Thảo Trinh      ▾ ] ▶
  Tốc độ [ 1.0 ]
STT kiểm audio  [ Wyoming | ●Vbee ]
```

- "Kết nối…" mở hộp thoại nhỏ gồm ô App-Id, ô Token (kiểu password, để trống nghĩa là giữ token cũ), nút
  "Kiểm tra kết nối" và dòng kết quả. Có link hướng dẫn tới studio.vbee.vn/apps.
- Chưa kết nối thì các ô giọng mờ, nhãn "Chưa kết nối Vbee".
- Ô giọng Vbee mỗi miền chỉ liệt kê giọng có tiền tố miền đó, kèm giới tính. Giọng có `credit_factor` khác 1
  thì ghi "×2 credit".
- Token sắp hết hạn (dưới 7 ngày) hoặc đã hết hạn: nhãn vàng/đỏ.
- Thanh chạy (RunBar) và tiêu đề bộ audio hiện badge "TTS: Vbee · STT: Vbee" lúc sinh và kiểm.
- Bộ audio có `tts_provider` khác provider đang chọn: nút sinh lại bị mờ, tooltip giải thích lý do.

### 5.9 Chức năng đang hiển thị mà Vbee không dùng được: làm mờ, không cho bấm

Quy tắc (người dùng yêu cầu): chức năng chỉ dành cho VieNeu hoặc Wyoming thì **vẫn hiện nhưng mờ đi và không bấm
được** khi đang chọn Vbee, kèm tooltip giải thích. Không ẩn hẳn. Backend cũng chặn tương ứng (409), phòng khi gọi
API trực tiếp.

| Chỗ trên giao diện | Khi nào mờ | Tooltip / hiển thị thay thế |
|---|---|---|
| TestbenchPanel › "Sinh audio (TTS)": nút **CPU / GPU** | TTS = Vbee | "Vbee sinh audio trên máy chủ Vbee, không dùng CPU/GPU của máy này". Dòng phụ hiện "Vbee (đám mây)" thay cho "CPU"/"GPU · …". `PUT /api/tts/device` trả 409. |
| TestbenchPanel › **cài PyTorch CUDA** (hỏi cài khi bấm GPU, nút "Thử lại" khi cài lỗi) | TTS = Vbee | Không mở hộp hỏi cài. Nút "Thử lại" mờ. Nếu đang cài dở thì vẫn hiện tiến độ đến khi xong. `POST /api/tts/install-cuda` trả 409. |
| TestbenchPanel › cảnh báo "Không nạp được GPU, đang dùng CPU" | TTS = Vbee | Không hiện (không áp dụng). |
| TestbenchPanel › "STT tham chiếu" (trạng thái Wyoming) | STT = Vbee | Đây là dòng trạng thái, không phải nút: đổi thành trạng thái kết nối Vbee ("Vbee · Đã kết nối" / "Chưa kết nối" / "Token hết hạn"). |
| Badge "Sẵn sàng test" và gợi ý `readiness()` | STT = Vbee | Điều kiện là Vbee đã kết nối thay cho Wyoming đang chạy. Gợi ý thành "Chưa kết nối Vbee — Verify sẽ không dùng được". |
| VoicePicker › tiêu đề "Giọng VieNeu theo vùng miền" | TTS = Vbee | Đổi thành "Giọng Vbee theo vùng miền". |
| VoicePicker › ô **Trung** | Chỉ ở nhánh 2 (sync, không có giọng Huế) | Mờ, tooltip "Vbee chưa có giọng miền Trung ở chế độ này — dòng miền Trung dùng giọng Bắc". |
| RunBar › tooltip nút sinh lại "Sinh audio mới (seed khác)" | TTS = Vbee | Đổi chữ thành "Sinh audio mới (đổi nhẹ ngắt nghỉ/tốc độ)". Nút vẫn bấm được. |

Vẫn dùng được với Vbee nên **không** làm mờ: tốc độ giọng (0.7–1.3 nằm trong giới hạn của Vbee), ngưỡng MER,
timeout STT, tỉ lệ cảnh báo loại bỏ, nghe thử, toàn bộ khối 2.

Khi builder thêm hay phát hiện chức năng nào khác chỉ dành cho VieNeu/Wyoming thì áp dụng cùng quy tắc.

## 6. Kiểm thử

- Unit test engine Vbee với HTTP giả lập (không gọi Vbee thật): luồng async có hỏi trạng thái, link hết hạn,
  401/400/429, phân trang giọng, lọc theo tiền tố miền, STT sync/async theo độ dài audio.
- Test API: settings không lộ token; đổi provider bị chặn khi đang chạy; chốt chặn 409 của cách C; bộ cũ coi là
  vieneu; `PUT /api/tts/device` và `POST /api/tts/install-cuda` trả 409 khi TTS là Vbee.
- Test giao diện: với từng dòng trong bảng 5.9, chọn Vbee thì nút mờ hoặc nội dung đổi đúng, chọn lại
  VieNeu/Wyoming thì trở về như cũ.
- Kiểm tay một lần với tài khoản thật: sinh khoảng 5 câu đủ ba miền, kiểm bằng Vbee STT, rồi bằng Wyoming.

## 7. Để lại cho builder

- Thư viện HTTP: dùng thứ project đã có (httpx nếu đã có trong dependency), không thêm mới nếu tránh được.
- Bảng biến thể `clientPause`/speed cho các lần sinh lại.
- Chi tiết hiển thị (màu badge, câu chữ thông báo) theo style hiện tại của app.
- Cách đọc mp3 nếu phải dùng mp3 thay vì wav (chỉ cần khi script thử cho thấy wav có vấn đề).
