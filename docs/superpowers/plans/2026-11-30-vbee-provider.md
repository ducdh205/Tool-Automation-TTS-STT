# Vbee provider (TTS + STT) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thêm Vbee làm provider TTS (sinh audio khối 1) và STT (kiểm audio khối 1), chọn riêng từng loại trên web. Kèm kết nối App-Id/Token, chọn và nghe thử giọng theo miền, khóa không trộn provider trong một bộ, làm mờ chức năng chỉ dành cho VieNeu/Wyoming.

**Architecture:** Thêm gói `vbee/` gồm một HTTP client đồng bộ (httpx) có transport tiêm được để test. Thêm hai engine theo interface có sẵn: `VbeeTts` (`TtsEngine`) và `VbeeStt` (`SttEngine`). `providers.py` dựng engine theo `Settings`. Đổi provider lúc chạy thì thay `ctx.tts` / `ctx.stt`. Mỗi bộ audio ghi `tts_provider` và `voice_names`. Frontend đọc `tts_provider` / `stt_provider` từ settings và `/api/health` để quyết định cái gì hiện và cái gì mờ.

**Tech Stack:** Python 3.12, FastAPI, httpx (đã có), soundfile/soxr (đã có), SQLite. React + TypeScript, vitest.

**Spec:** [docs/superpowers/specs/2026-11-30-vbee-provider-design.md](../specs/2026-11-30-vbee-provider-design.md)

## Global Constraints

- Không thêm dependency mới. HTTP dùng `httpx`, test dùng `httpx.MockTransport` (không dùng respx).
- Chạy test backend bằng `uv run python -m pytest` (không gọi `pytest.exe`, vì Smart App Control chặn). Frontend dùng `cd frontend && npm test`.
- Giữ nguyên line ending của file đang sửa (repo có lẫn LF/CRLF). So diff bằng `git diff --stat --ignore-cr-at-eol`.
- Host API: `https://api.vbee.vn` (TTS/STT). Danh sách giọng ở `https://vbee.vn/api/public/v1/voices`.
- Header: `Authorization: Bearer <token>`, `App-Id: <app_id>`.
- Token **không bao giờ** xuất hiện trong response API, log, file export hay zip phiên.
- Khóa provider: `"vieneu" | "vbee"` cho TTS, `"wyoming" | "vbee"` cho STT.
- Webhook giả cố định: `https://example.com/vbee-webhook`.
- STT: audio dưới 9.5 giây dùng `mode=sync`, từ 9.5 giây trở lên dùng `mode=async`. Sample rate phải thuộc {8000, 16000, 22050, 32000, 44100, 48000}, ngoài tập này thì resample về 16000.
- TTS xin `outputFormat:"wav"`, `sampleRate:22050`. `speed` của Vbee lấy từ `voice_speed` (0.7–1.3).
- Câu chữ giao diện bằng tiếng Việt, copy đúng như bảng 5.9 của spec.

## Review Focus

1. **Token hết hạn hoặc bị thu hồi giữa lúc đang sinh**: tác vụ phải dừng ở câu đang chạy, báo một thông báo rõ ràng, không đánh lỗi hàng trăm câu → test ở Task 6.
2. **`audioLink` hết hạn (403/404) trước khi tải xong**: hỏi lại `/v1/tts/requests/{id}` để lấy link mới (tối đa 2 lần), không coi là lỗi câu ngay → test ở Task 2.
3. **Trang settings cũ của frontend (đã tải trước khi nâng cấp) gửi PUT không có trường Vbee**: không bị 422, không xóa token/App-Id đã lưu → test ở Task 1.
4. **Giọng Vbee đã chọn không còn trong danh sách API** (Vbee gỡ giọng): ô chọn vẫn hiện code cũ như hiện nay với VieNeu, sinh audio báo lỗi của Vbee cho từng câu chứ không crash → test ở Task 3 (engine ném `VbeeError`, không ném `KeyError`).
5. **Đổi provider khi một bộ đã có audio của provider kia rồi bấm "Sinh" các câu còn thiếu**: phải trả 409, không sinh lẫn → test ở Task 7.

---

## File Structure

| File | Trách nhiệm |
|---|---|
| `backend/tts_stt_tool/vbee/__init__.py` | Re-export `VbeeClient`, `VbeeError`, `VbeeAuthError`, `jwt_exp`. |
| `backend/tts_stt_tool/vbee/client.py` | Gọi HTTP Vbee: giọng, TTS async/sync, STT, chuyển lỗi thành exception. Không biết gì về Settings. |
| `backend/tts_stt_tool/tts/vbee_engine.py` | `VbeeTts`: map giọng sang `VoiceInfo` có miền, sinh audio thành numpy, biến thể theo attempt. |
| `backend/tts_stt_tool/stt/vbee_stt.py` | `VbeeStt`: numpy thành WAV, chọn sync/async, ném `SttError`. |
| `backend/tts_stt_tool/providers.py` | `build_tts(settings)`, `build_stt(settings)`, `apply_providers(ctx, tts, stt)`. |
| `backend/tts_stt_tool/config.py` | Trường Settings mới, `active_voices(settings)`, `public_settings(settings)`. |
| `backend/tts_stt_tool/tts/base.py`, `tts/cache.py` | Thêm trường cho `VoiceInfo`, cờ `native_speed`. |
| `backend/tts_stt_tool/store/db.py` | Cột `tts_provider`, `voice_names` của `audio_sets`. Đặt/xóa khóa. |
| `backend/tts_stt_tool/pipeline/block1.py` | Dùng `active_voices`, quy tắc dừng sớm với lỗi Vbee, ghi provider và tên giọng. |
| `backend/tts_stt_tool/api/routes.py`, `api/app.py` | Endpoint `/api/providers`, `/api/vbee/test`, health, 409 cho CPU/GPU, kiểm tra khóa. |
| `backend/tts_stt_tool/tts/regions.py`, `report/*` | `voices_label` in tên hiển thị. Zip mang theo provider. |
| `frontend/src/api.ts` | Kiểu dữ liệu và hàm gọi API mới. |
| `frontend/src/components/VbeeConnectDialog.tsx` | Hộp thoại App-Id/Token và kiểm tra kết nối. |
| `frontend/src/components/ProviderSwitch.tsx` | Nút chọn 2 lựa chọn (VieNeu\|Vbee, Wyoming\|Vbee) kèm trạng thái kết nối. |
| `frontend/src/components/RunSettings.tsx`, `VoicePicker.tsx` | Chọn provider, giọng theo provider, nghe thử bằng demo. |
| `frontend/src/components/TestbenchPanel.tsx`, `RunBar.tsx`, `App.tsx` | Làm mờ, readiness, badge provider. |

---

### Task 0: ĐÃ THAY — không chạy script thử

Người dùng chọn triển khai luôn, nhập App-Id/Token trên giao diện sau. Quyết định: **thử async trước, tự chuyển
sang sync** khi Vbee từ chối webhook giả (lỗi 400 mà message nhắc tới `webhookUrl`/`webhook`). Engine nhớ chế độ
`sync` trong phiên chạy, health trả `vbee.has_central = False`, giao diện làm mờ ô Trung. Task 3b vì thế luôn
được làm (là đường dự phòng). API giọng gửi cả hai kiểu tên tham số (`voiceOwnership` + `voice_ownership`,
`languageCode` + `language_code`). Biến thể khi sinh lại luôn bật. Các bước dưới đây giữ lại để tham khảo.

### (cũ) Task 0: Chạy script thử và chốt nhánh (người dùng làm)

**Files:**
- Modify: `docs/superpowers/specs/2026-11-30-vbee-provider-design.md` (thêm mục "Kết quả script thử" dưới mục 3)

- [ ] **Step 1:** Người dùng chạy `vbee_spike.py` (ở scratchpad của phiên brainstorm) và gửi lại `vbee_spike.log`.
- [ ] **Step 2:** Ghi vào spec 5 kết quả: (a) webhook giả được chấp nhận và hỏi trạng thái lấy được audio: có/không → **nhánh 1/2**; (b) hai lần sinh giống hệt nhau: có/không; (c) TTS sync với giọng Huế: chấp nhận/từ chối; (d) STT sync/async không webhook: chạy/không; (e) tên tham số đúng của API giọng (`voiceOwnership` hay `voice_ownership`), header chữ hoa/thường, hình dạng JSON thật nếu khác tài liệu.
- [ ] **Step 3:** Nếu (e) khác tài liệu thì sửa các hằng số và fixture JSON trong Task 2 cho đúng log trước khi làm Task 2.
- [ ] **Step 4:** Commit spec cùng plan.

```bash
git add docs/superpowers/specs/2026-11-30-vbee-provider-design.md docs/superpowers/plans/2026-11-30-vbee-provider.md
git commit -m "docs: Vbee provider design, plan and spike results"
```

---

### Task 1: Settings Vbee và che token

**Files:**
- Modify: `backend/tts_stt_tool/config.py`
- Modify: `backend/tts_stt_tool/api/routes.py` (GET/PUT `/settings`, `SettingsIn`, `create_audio_set` dùng `active_voices`)
- Test: `backend/tests/test_config.py`, `backend/tests/api/test_routes.py`

**Interfaces:**
- Produces:
  - `Settings` thêm các trường: `tts_provider: str = "vieneu"`, `stt_provider: str = "wyoming"`, `vbee_app_id: str = ""`, `vbee_token: str = ""`, `vbee_voice: str | None = None`, `vbee_voice_trung: str | None = None`, `vbee_voice_nam: str | None = None`.
  - `active_voices(s: Settings) -> dict[str, str | None]`: các khóa `voice`, `voice_trung`, `voice_nam`. Lấy giá trị `vbee_*` khi `tts_provider == "vbee"`, còn lại lấy trường VieNeu.
  - `public_settings(s: Settings) -> dict`: giống `to_json()` nhưng bỏ `vbee_token`, thêm `vbee_token_set: bool` và `vbee_token_exp: int | None` (gọi `jwt_exp` của Task 2; tạm định nghĩa `jwt_exp` trong `vbee/client.py` ngay ở task này nếu Task 2 chưa có).
  - `SettingsIn` nhận thêm `vbee_voice`, `vbee_voice_trung`, `vbee_voice_nam` (mặc định None, **bỏ trống thì giữ giá trị cũ**), `vbee_app_id: str | None = None`, `vbee_token: str | None = None` (None hoặc "" thì giữ giá trị cũ), và chấp nhận rồi bỏ qua các trường chỉ đọc khi frontend gửi lại nguyên form: `tts_provider`, `stt_provider`, `vbee_token_set`, `vbee_token_exp`. Provider chỉ đổi qua `PUT /api/providers` (Task 5).

- [ ] **Step 1: Viết test thất bại**

```python
# backend/tests/test_config.py
def test_active_voices_follow_provider(tmp_path):
    s = Settings(data_dir=tmp_path, voice="A", vbee_voice="hn_x", vbee_voice_nam="sg_y")
    assert active_voices(s) == {"voice": "A", "voice_trung": "Quang Sơn", "voice_nam": "Thùy Dung"}
    s.tts_provider = "vbee"
    assert active_voices(s) == {"voice": "hn_x", "voice_trung": None, "voice_nam": "sg_y"}

def test_public_settings_hides_token(tmp_path):
    s = Settings(data_dir=tmp_path, vbee_token=make_jwt(exp=1800000000))
    pub = public_settings(s)
    assert "vbee_token" not in pub and pub["vbee_token_set"] is True and pub["vbee_token_exp"] == 1800000000
    assert public_settings(Settings(data_dir=tmp_path))["vbee_token_set"] is False

# backend/tests/api/test_routes.py
def test_settings_never_return_token_and_blank_keeps_it(client):  # dùng fixture client có sẵn trong file
    client.app.state.ctx.settings.vbee_token = "a.b.c"   # hoặc set qua PUT
    body = client.get("/api/settings").json()
    assert "vbee_token" not in body
    r = client.put("/api/settings", json={**body, "vbee_token": ""})
    assert r.status_code == 200 and client.app.state.ctx.settings.vbee_token == "a.b.c"

def test_old_page_put_without_vbee_fields_keeps_them(client):  # Review Focus 3
    ...set vbee_app_id="app1", vbee_voice="hn_x"...
    legacy = {k: v for k, v in client.get("/api/settings").json().items() if not k.startswith("vbee_")}
    assert client.put("/api/settings", json=legacy).status_code == 200
    assert ctx.settings.vbee_app_id == "app1" and ctx.settings.vbee_voice == "hn_x"
```

`make_jwt(exp)` là helper trong `backend/tests/helpers.py`: `header.payload.sig`, payload là base64url của `{"exp": exp}`. Dùng cách lấy `ctx` giống các test route hiện có.

- [ ] **Step 2:** `uv run python -m pytest backend/tests/test_config.py backend/tests/api/test_routes.py -k "active_voices or public_settings or token or vbee_fields" -v` → FAIL.
- [ ] **Step 3:** Cài đặt các trường, `active_voices`, `public_settings`. GET/PUT `/settings` trả `public_settings`. `put_settings` bỏ qua giá trị None/"" của các trường `vbee_*` và bỏ qua các trường chỉ đọc. `create_audio_set` (routes.py ~dòng 145) lấy giọng từ `active_voices(ctx.settings)`.
- [ ] **Step 4:** Chạy lại → PASS, chạy toàn bộ `uv run python -m pytest backend/tests` → PASS.
- [ ] **Step 5:** Commit `feat(settings): Vbee credentials and per-provider voices; token never returned`.

---

### Task 2: Vbee HTTP client

**Files:**
- Create: `backend/tts_stt_tool/vbee/__init__.py`, `backend/tts_stt_tool/vbee/client.py`
- Test: `backend/tests/vbee/__init__.py`, `backend/tests/vbee/test_client.py`

**Interfaces:**
- Produces:
  - `class VbeeError(Exception)` có thuộc tính `code: str`, `status: int`, `message: str`; `str(e) == message`.
  - `class VbeeAuthError(VbeeError)`: HTTP 401 hoặc `code == "UNAUTHORIZED"`.
  - `def jwt_exp(token: str) -> int | None`: claim `exp`, không giải mã được thì None.
  - `@dataclass class VbeeVoice: code: str; name: str; gender: str | None; demo: str | None; credit_factor: float`
  - `class VbeeClient(app_id: str, token: str, *, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep, timeout_s: float = 60.0)`
    - `voices() -> list[VbeeVoice]`: lấy hết các trang (`limit=100`, theo `next_cursor` khi `has_next_page`), lọc `voiceOwnership=VBEE&languageCode=vi-VN`. Tên tham số theo Task 0 (e).
    - `ping() -> None`: `GET voices?limit=1`, lỗi thì ném exception.
    - `tts(text: str, voice_code: str, *, speed: float, client_pause: dict | None = None) -> bytes`: nhánh 1. POST async kèm webhook giả, hỏi `/v1/tts/requests/{id}` mỗi 1 giây (tối đa 120 lần, quá thì ném `VbeeError("TIMEOUT", ...)`), tải `audioLink`. Nếu tải trả 403/404 thì hỏi lại để lấy link mới, tối đa 2 lần. Trả về bytes WAV.
    - `stt(wav: bytes, *, duration_s: float, timeout_s: float) -> str`: multipart `audioContent`. Sync khi `duration_s < 9.5`. Nếu không thì async, hỏi `/v1/stt/transcripts/{id}` mỗi 2 giây cho đến `COMPLETED` hoặc `FAILED` hoặc hết `timeout_s`. Trả `transcript`. `FAILED` thì ném `VbeeError` kèm `errorMessage`. Nếu Task 0 (d) cho thấy async bắt buộc webhook thì gửi kèm webhook giả.
  - Chuyển lỗi: body `{"error":{"code","message"}}` → `VbeeError(code, status, message)`. 401 → `VbeeAuthError`. 429 → chờ 2, 4, 8 giây (qua `sleep`) rồi thử lại, hết 3 lần thì ném. `httpx.TransportError` → thử lại 1 lần rồi ném `VbeeError("NETWORK", 0, "Không kết nối được Vbee: …")`.
  - Message lỗi và log không chứa token (test bắt buộc).

- [ ] **Step 1: Viết test thất bại** bằng `httpx.MockTransport(handler)`, ghi lại các request. Truyền `sleep=lambda s: None`.

```python
def test_sends_auth_headers_and_pages_voices(): # 2 trang, trả về đủ voices của cả 2 trang
    assert [v.code for v in c.voices()] == ["hn_female_ngochuyen_full_48k-fhg", "hue_female_huonggiang_full_48k-fhg"]
    assert reqs[0].headers["authorization"] == "Bearer tok" and reqs[0].headers["app-id"] == "app"
    assert "cursor=CUR2" in str(reqs[1].url)

def test_401_raises_auth_error_without_token_in_message():
    with pytest.raises(VbeeAuthError) as e: c.ping()
    assert "tok" not in str(e.value)

def test_tts_async_polls_then_downloads():  # PROCESSING, PROCESSING, COMPLETED+audioLink
    assert c.tts("xin chào", "hue_x", speed=1.0) == b"RIFF...."
    body = json.loads(post.content)
    assert body["mode"] == "async" and body["webhookUrl"] == "https://example.com/vbee-webhook"
    assert body["outputFormat"] == "wav" and body["sampleRate"] == 22050 and body["voiceCode"] == "hue_x"

def test_tts_expired_link_is_refreshed():   # Review Focus 2: lần tải đầu 403, hỏi lại, link mới 200
def test_429_retries_then_succeeds():
def test_400_raises_vbee_error_with_vbee_message():  # message == "Không đủ ký tự" (giữ nguyên chuỗi)
def test_stt_short_audio_uses_sync():   # duration_s=3.0 → form mode=sync, trả transcript
def test_stt_long_audio_uses_async_and_polls():  # duration_s=12 → mode=async, PENDING → COMPLETED
def test_stt_failed_raises_with_error_message():
def test_jwt_exp(): assert jwt_exp(make_jwt(exp=123)) == 123 and jwt_exp("garbage") is None
```

- [ ] **Step 2:** `uv run python -m pytest backend/tests/vbee -v` → FAIL (import error).
- [ ] **Step 3:** Cài đặt `client.py` theo Interfaces.
- [ ] **Step 4:** Chạy lại → PASS.
- [ ] **Step 5:** Commit `feat(vbee): HTTP client for voices, TTS (async+poll) and STT`.

---

### Task 3: Engine TTS Vbee và speed gốc trong cache

**Files:**
- Create: `backend/tts_stt_tool/tts/vbee_engine.py`
- Modify: `backend/tts_stt_tool/tts/base.py`, `backend/tts_stt_tool/tts/cache.py`
- Test: `backend/tests/tts/test_vbee_engine.py`, `backend/tests/tts/test_cache.py`

**Interfaces:**
- Consumes: `VbeeClient`, `VbeeVoice`, `VbeeError` (Task 2).
- Produces:
  - `VoiceInfo` thêm `region: str | None = None` (`"Bắc" | "Trung" | "Nam"`), `demo: str | None = None`, `credit_factor: float | None = None`. Với VieNeu thì các trường này giữ None.
  - `TtsEngine` thêm thuộc tính tùy chọn `native_speed: bool` (đọc bằng `getattr(tts, "native_speed", False)`). Khi True, `AudioCache.get_or_synthesize` gọi `tts.synthesize(text, voice, attempt, speed=speed)` và **không** gọi `change_speed`. Khóa cache giữ nguyên.
  - `class VbeeTts(client_factory: Callable[[], VbeeClient])`: `version = "vbee-v1"`, `native_speed = True`.
    - `voices() -> list[VoiceInfo]`: `id=code`, `label=name`, `region` lấy từ tiền tố code (`hn_` → Bắc, `hue_` → Trung, `sg_` → Nam, tiền tố khác → None). Lưu danh sách lại để dùng cho `label_for`.
    - `label_for(voice_id: str) -> str | None`.
    - `synthesize(text, voice, attempt, speed: float = 1.0) -> tuple[np.ndarray, int]`: đọc WAV bằng `soundfile` thành float32 mono.
    - Biến thể theo attempt (bỏ qua nếu Task 0 (b) cho thấy Vbee vốn đã sinh khác nhau mỗi lần): `attempt == 0` → không gửi `clientPause`, speed giữ nguyên. `attempt >= 1` → `speed + (0.05 if attempt % 2 else -0.05)`, kẹp trong [0.7, 1.3], và `clientPause = {"sentenceBreak": 0.45 + 0.1*attempt, "mediumBreak": 0.25 + 0.05*attempt}`, mỗi giá trị tối đa 1.0.

- [ ] **Step 1: Viết test thất bại** với `FakeVbeeClient` (ghi lại các lời gọi, trả về WAV 22050 Hz tạo bằng soundfile).

```python
def test_voices_carry_region_from_code_prefix():
    assert [(v.id, v.region) for v in eng.voices()] == [("hn_a", "Bắc"), ("hue_b", "Trung"), ("sg_c", "Nam"), ("en_d", None)]
def test_synthesize_returns_float_mono_and_sr(): assert audio.dtype == np.float32 and sr == 22050
def test_attempts_vary_speed_and_pause():
    eng.synthesize("x", "hn_a", 0, speed=1.0); eng.synthesize("x", "hn_a", 1, speed=1.0); eng.synthesize("x", "hn_a", 2, speed=1.3)
    assert fake.calls == [(1.0, None), (1.05, {"sentenceBreak": 0.55, "mediumBreak": 0.3}),
                          (1.25, {"sentenceBreak": 0.65, "mediumBreak": 0.35})]
def test_unknown_voice_surfaces_vbee_error():  # Review Focus 4: fake ném VbeeError → engine ném lại VbeeError, không KeyError
# test_cache.py
def test_native_speed_engine_skips_time_stretch(monkeypatch):  # change_speed không được gọi; engine nhận speed=1.2
```

- [ ] **Step 2:** `uv run python -m pytest backend/tests/tts -v` → FAIL.
- [ ] **Step 3:** Cài đặt.
- [ ] **Step 4:** Chạy lại → PASS (gồm cả `test_cache.py`, `test_vieneu_engine.py` hiện có).
- [ ] **Step 5:** Commit `feat(tts): Vbee engine with region-tagged voices and native speed`.

### Task 3b (CHỈ làm khi Task 0 chốt nhánh 2: webhook giả bị từ chối)

**Files:** `vbee/client.py`, `tts/vbee_engine.py`, các test tương ứng.

- [ ] Thêm `VbeeClient.tts_sync(text, voice_code, *, speed) -> bytes`: POST `mode:"sync"`, trả bytes. Text dài hơn 300 ký tự thì ném `VbeeError("TEXT_TOO_LONG", 400, "Câu dài quá 300 ký tự — Vbee chế độ sync không sinh được")` mà không gọi mạng.
- [ ] `VbeeTts` dùng `tts_sync`. `voices()` chỉ trả các code trong `SYNC_VOICES = ("hn_female_ngochuyen_full_48k-fhg", "hn_female_maiphuong_vdts_48k-fhg", "sg_female_tuongvy_call_44k-fhg", "sg_female_lantrinh_vdts_48k-fhg", "sg_female_thaotrinh_full_48k-fhg")` và có mặt trong danh sách API. Thêm thuộc tính `has_central = False`. Nhánh 1 thì `has_central = True`.
- [ ] Test: `test_sync_mode_filters_to_five_voices`, `test_sync_rejects_long_text_without_network`. TDD như trên. Commit `feat(tts): Vbee sync mode (5 voices)`.

---

### Task 4: Engine STT Vbee

**Files:**
- Create: `backend/tts_stt_tool/stt/vbee_stt.py`
- Test: `backend/tests/stt/test_vbee_stt.py`

**Interfaces:**
- Consumes: `VbeeClient.stt` (Task 2), `to_pcm16` và `SttError` (`stt/wyoming_client.py`).
- Produces: `class VbeeStt(client_factory: Callable[[], VbeeClient], timeout_s: float = 30.0)`, `async def transcribe(audio: np.ndarray, sr: int) -> str`. Chạy client qua `asyncio.to_thread`. `sr` ngoài tập cho phép thì resample về 16000 bằng `soxr`. Mọi `VbeeError` chuyển thành `SttError(str(e))`, riêng `VbeeAuthError` thành `SttError` có cờ `auth=True`.

- [ ] **Step 1: Test thất bại:** `test_sends_wav_with_duration` (3 giây ở 16000 Hz → `duration_s == 3.0`, bytes bắt đầu bằng `RIFF`), `test_resamples_unsupported_rate` (24000 → WAV 16000), `test_errors_become_stt_error`.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Cài đặt. **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat(stt): Vbee STT engine`.

---

### Task 5: Đổi provider, kiểm tra kết nối, health, chặn CPU/GPU

**Files:**
- Create: `backend/tts_stt_tool/providers.py`
- Modify: `backend/tts_stt_tool/api/app.py`, `backend/tts_stt_tool/api/routes.py`
- Test: `backend/tests/api/test_vbee_routes.py`, `backend/tests/api/test_tts_device_routes.py`

**Interfaces:**
- Consumes: `VbeeTts`, `VbeeStt`, `VbeeClient`, `jwt_exp`, `public_settings`.
- Produces:
  - `build_tts(settings) -> TtsEngine` và `build_stt(settings) -> SttEngine`. Client factory đọc `settings.vbee_app_id` / `vbee_token` **mỗi lần gọi**, nên đổi token không cần dựng lại engine.
  - `create_app(..., tts_factory: Callable[[Settings], TtsEngine] | None = None, stt_factory: Callable[[Settings], SttEngine] | None = None)`. Factory mặc định là `build_tts` / `build_stt`. Tham số `tts=` / `stt=` hiện có vẫn ưu tiên khi khởi tạo (giữ các test cũ chạy được). `VieneuEngine` tạo một lần duy nhất và giữ lại trong `ctx.vieneu`, để đổi qua lại không phải nạp lại model.
  - `AppContext` thêm `vbee_status: dict` với dạng `{"ok": bool | None, "message": str | None}`.
  - `PUT /api/providers` nhận body `{tts: "vieneu"|"vbee", stt: "wyoming"|"vbee"}`, trả `public_settings`. Khi `runner.busy()` thì trả 409 `"Đang có tác vụ chạy, đợi xong rồi đổi"`. Thành công thì lưu settings, thay `ctx.tts` / `ctx.stt`, đặt `ctx.voices = None`. Đổi STT sang `wyoming` thì khởi động wyoming ở nền (giống lifespan).
  - `POST /api/vbee/test` nhận body `{app_id?: str, token?: str}`, trả `{ok: bool, message: str, token_exp: int | None}`. Gọi `VbeeClient(...).ping()`. Thành công thì lưu App-Id/Token và đặt `ctx.voices = None`. Thất bại thì **không** lưu. Thông báo: thành công `"Đã kết nối Vbee"`; 401 `"Token/App-Id Vbee không hợp lệ hoặc đã hết hạn"`; lỗi khác dùng `str(e)`.
  - `/api/health` thêm `tts_provider`, `stt_provider`, `vbee: {ok, message, token_exp}`.
  - Lifespan: chỉ khởi động wyoming khi `stt_provider == "wyoming"`. Nếu đã có token thì chạy `ping` một lần ở nền để điền `vbee_status`. Route verify chỉ gọi `ctx.wyoming.ensure_running()` khi STT là wyoming.
  - Khi `tts_provider == "vbee"`: `PUT /api/tts/device` và `POST /api/tts/install-cuda` trả 409 `"Vbee sinh audio trên máy chủ Vbee, không dùng CPU/GPU của máy này"`.
  - `GET /api/voices` trả thêm các trường `region`, `demo`, `credit_factor`. Chưa kết nối Vbee mà `tts_provider == "vbee"` thì trả 409 `"Chưa kết nối Vbee"`. Thông báo 404 của `/api/voices/preview` đổi thành `"Giọng này không có sẵn"`.

- [ ] **Step 1: Test thất bại** (factory giả trả `FakeTts` / `EchoStt` có gắn nhãn provider; không gọi mạng):

```python
def test_switch_providers_swaps_engines_and_clears_voices(client): ...  # ctx.tts là engine vbee giả, ctx.voices is None
def test_switch_blocked_while_job_runs(client): ... status_code == 409
def test_vbee_test_saves_only_on_success(client, monkeypatch): ...  # ping lỗi → settings không đổi; ping ok → lưu, token_exp trả về
def test_health_reports_providers_and_vbee_status(client): ...
def test_tts_device_and_cuda_install_409_when_vbee(client): ...
def test_verify_does_not_start_wyoming_when_stt_is_vbee(client): ...
```

- [ ] **Step 2:** Chạy `uv run python -m pytest backend/tests/api -v` → các test mới FAIL.
- [ ] **Step 3:** Cài đặt.
- [ ] **Step 4:** Chạy toàn bộ backend tests → PASS.
- [ ] **Step 5:** Commit `feat(api): switch TTS/STT provider, Vbee connection test, health fields`.

---

### Task 6: Dừng sớm khi Vbee lỗi lặp lại, ghi tên giọng

**Files:**
- Modify: `backend/tts_stt_tool/pipeline/block1.py`, `backend/tts_stt_tool/store/db.py` (`set_voices` thêm `voice_names`)
- Test: `backend/tests/pipeline/test_block1.py`

**Interfaces:**
- Consumes: `active_voices`, `VbeeAuthError`, `VbeeError`, `SttError.auth`.
- Produces:
  - `run_generate` lấy giọng từ `active_voices(settings)`. Gọi `store.set_voices(set_id, voice=…, voice_trung=…, voice_nam=…, voice_names=json | None)`, trong đó `voice_names` là `{code: tts.label_for(code)}` khi engine có `label_for`.
  - Quy tắc dừng trong `run_generate`: gặp `VbeeAuthError` thì ghi lỗi cho câu đang chạy, emit `error` với message `"Dừng: Token/App-Id Vbee không hợp lệ hoặc đã hết hạn"` rồi return. Gặp `VbeeError` có cùng `(code, message)` ở 3 câu liên tiếp thì emit `error` với message `"Dừng sau 3 lỗi Vbee liên tiếp: <message>"` rồi return. Các câu chưa chạy giữ nguyên trạng thái.
  - `run_verify`: gặp `SttError` có `auth=True` thì dừng ngay, không đợi đủ 3 lần.

- [ ] **Step 1: Test thất bại:** `test_generate_stops_on_vbee_auth_error` (5 câu, câu 2 ném lỗi → câu 3–5 vẫn `Chờ`, có đúng 1 event `error`). `test_generate_stops_after_three_same_vbee_errors`. `test_different_vbee_errors_do_not_stop`. `test_verify_stops_on_auth_stt_error`. `test_generate_records_voice_names`.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Cài đặt. **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat(block1): stop on Vbee auth or repeated errors; record voice names`.

---

### Task 7: Khóa provider theo bộ audio, zip và báo cáo

**Files:**
- Modify: `backend/tts_stt_tool/store/db.py`, `backend/tts_stt_tool/pipeline/block1.py`, `backend/tts_stt_tool/api/routes.py`, `backend/tts_stt_tool/report/audio_set_zip.py`, `backend/tts_stt_tool/tts/regions.py`
- Test: `backend/tests/store/test_db.py`, `backend/tests/api/test_vbee_routes.py`, `backend/tests/tts/test_regions.py`, test zip hiện có trong `backend/tests/report/`

**Interfaces:**
- Produces:
  - Migration: thêm cột `audio_sets.tts_provider TEXT` và `audio_sets.voice_names TEXT` (JSON), thêm vào tuple migration ở `db.py:157-159`.
  - `Store.set_provider_lock(set_id: int, provider: str) -> None`: chỉ ghi khi cột đang NULL.
  - `Store.provider_of(set_id: int) -> str | None`: cột NULL mà bộ có câu mang `audio_path` thì trả `"vieneu"`. Không có audio thì trả None.
  - `Store.clear_lock_if_empty(set_id: int | None = None) -> None`: xóa `tts_provider` của các bộ không còn câu nào có `audio_path`. Gọi cuối `reset_progress`, cuối `update_item` (khi sửa câu làm mất audio) và sau xóa hàng loạt.
  - `run_generate` gọi `set_provider_lock` sau câu sinh thành công đầu tiên.
  - Route `generate` / `regenerate`: nếu `provider_of(set_id)` khác None và khác `settings.tts_provider` thì trả 409 với message `f"Bộ này sinh bằng {NAMES[p]} — chuyển TTS về {NAMES[p]} để sinh tiếp, hoặc tạo bộ mới"` (`NAMES = {"vieneu": "VieNeu", "vbee": "Vbee"}`).
  - `list_audio_sets` trả thêm `tts_provider` (đã gán `"vieneu"` cho bộ cũ có audio) để frontend dùng.
  - Zip: `_SET_TEXT` và `export_audio_set` keys thêm `tts_provider`, `voice_names`. `import_audio_set` ghi lại hai cột này. Manifest cũ không có hai khóa này vẫn import được.
  - `voices_label(source)`: nếu `source` có `voice_names` (dict hoặc chuỗi JSON) thì thay code bằng tên tương ứng.

- [ ] **Step 1: Test thất bại:** `test_lock_set_on_first_generate_and_409_on_other_provider` (Review Focus 5: bộ có 3/5 câu sinh bằng vieneu, đổi sang vbee, bấm generate → 409 đúng message). `test_old_set_with_audio_counts_as_vieneu`. `test_reset_progress_clears_lock`. `test_zip_roundtrip_keeps_provider_and_names`. `test_import_old_manifest_without_provider`. `test_voices_label_uses_names`.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Cài đặt. **Step 4:** Chạy toàn bộ backend → PASS.
- [ ] **Step 5:** Commit `feat(store): lock each audio set to its TTS provider; carry it in zips`.

---

### Task 8: Frontend chọn provider, kết nối Vbee, giọng Vbee

**Files:**
- Modify: `frontend/src/api.ts`, `frontend/src/components/RunSettings.tsx`, `frontend/src/components/VoicePicker.tsx`, `frontend/src/App.tsx`
- Create: `frontend/src/components/ProviderSwitch.tsx`, `frontend/src/components/VbeeConnectDialog.tsx`
- Test: `frontend/src/components/RunSettings.test.tsx`, `frontend/src/components/VbeeConnectDialog.test.tsx`, `frontend/src/components/VoicePicker.test.tsx` (mới)

**Interfaces:**
- Consumes: các endpoint của Task 5. Settings có thêm `tts_provider`, `stt_provider`, `vbee_app_id`, `vbee_token_set`, `vbee_token_exp`, `vbee_voice*`. Health có thêm `tts_provider`, `stt_provider`, `vbee`.
- Produces:
  - `api.ts`: `type TtsProvider = "vieneu" | "vbee"`, `type SttProvider = "wyoming" | "vbee"`. `Voice` thêm `region?: string | null; demo?: string | null; credit_factor?: number | null`. `api.setProviders(tts, stt)`, `api.testVbee(appId?, token?)`. `Health` thêm các trường mới. `AudioSet` thêm `tts_provider?: TtsProvider | null`.
  - `<ProviderSwitch label options value onChange disabled status? />`: segmented control dùng lại class `tb-switch`.
  - `<VbeeConnectDialog open appId tokenSet onClose onConnected />`: ô Token là `type="password"`, placeholder `"Để trống = giữ token đã lưu"` khi `tokenSet`. Nút "Kiểm tra kết nối" gọi `api.testVbee`, hiện message trả về. Có link `https://studio.vbee.vn/apps` với chữ "Lấy App-Id và Token".
  - RunSettings: hàng `Giọng đọc [VieNeu|Vbee] ● trạng thái (Kết nối…)` và hàng `STT kiểm audio [Wyoming|Vbee]`. Khi đang có tác vụ thì khóa (dùng `locked` hiện có). Trạng thái: `"Đã kết nối · hết hạn dd/mm/yyyy"` (exp null thì không có phần hạn), `"Chưa kết nối Vbee"`, `"Token hết hạn"`. Màu vàng khi còn dưới 7 ngày, đỏ khi đã hết hạn. Khi provider là Vbee, ba ô giọng đọc/ghi `vbee_voice`, `vbee_voice_trung`, `vbee_voice_nam`. Chưa kết nối thì ô giọng bị mờ.
  - VoicePicker nhận thêm `provider: TtsProvider` và `hasCentral?: boolean` (mặc định true). Legend là `"Giọng VieNeu theo vùng miền"` hoặc `"Giọng Vbee theo vùng miền"`. Miền lấy từ `v.region ?? (phần sau "·" của label)`. Option có `credit_factor > 1` thêm ` · ×{n} credit`. Đổi provider thì nạp lại danh sách giọng. Nghe thử: Vbee ở speed 1 có `demo` thì phát URL demo, còn lại dùng `api.voicePreviewUrl`. `hasCentral === false` thì ô Trung mờ, title `"Vbee chưa có giọng miền Trung ở chế độ này — dòng miền Trung dùng giọng Bắc"` (chỉ dùng với nhánh 2; `hasCentral` lấy từ health `vbee.has_central`, Task 5 thêm trường này nếu làm Task 3b).

- [ ] **Step 1: Test thất bại:** `VbeeConnectDialog`: gửi app_id/token, hiện "Đã kết nối Vbee", gọi `onConnected`; token trống thì không gửi `token`. `RunSettings`: chọn Vbee gọi `api.setProviders("vbee","wyoming")`; ô giọng đọc `vbee_voice`; chưa kết nối thì ô giọng `disabled`. `VoicePicker`: legend theo provider; nghe thử Vbee ở 1x dùng URL demo (`FakeAudio.urls` như test hiện có); option hiện "×2 credit"; `hasCentral=false` thì ô Trung disabled.
- [ ] **Step 2:** `cd frontend && npm test` → FAIL.
- [ ] **Step 3:** Cài đặt.
- [ ] **Step 4:** `npm test` → PASS. `npm run build` → thành công, không lỗi TypeScript.
- [ ] **Step 5:** Commit `feat(ui): choose TTS/STT provider, connect Vbee, Vbee voice picker`.

---

### Task 9: Frontend làm mờ chức năng không áp dụng, readiness, badge, khóa bộ

**Files:**
- Modify: `frontend/src/components/TestbenchPanel.tsx`, `frontend/src/components/RunBar.tsx`, `frontend/src/App.tsx`
- Test: `frontend/src/components/TestbenchPanel.test.tsx`, `frontend/src/components/RunBar.test.tsx`

**Interfaces:**
- Consumes: `Health.tts_provider`, `Health.stt_provider`, `Health.vbee`, `AudioSet.tts_provider`.
- Produces (copy đúng theo spec mục 5.9):
  - `readiness(health, device)`: khi `stt_provider === "vbee"` thì điều kiện là `health.vbee.ok === true` thay cho `health.wyoming`. Gợi ý `"Chưa kết nối Vbee — Verify sẽ không dùng được"`.
  - TestbenchPanel: khi TTS là Vbee, hai nút CPU/GPU có `disabled` và title `"Vbee sinh audio trên máy chủ Vbee, không dùng CPU/GPU của máy này"`. Dòng phụ là `"Vbee (đám mây)"`. Cảnh báo "Không nạp được GPU" không hiện. Nút "Thử lại" (cài lỗi) mờ. Tiến độ cài đang chạy vẫn hiện. Khi STT là Vbee, hàng "STT tham chiếu" hiện `Vbee · Đã kết nối` / `Chưa kết nối` / `Token hết hạn` thay cho trạng thái Wyoming.
  - RunBar nhận `ttsProvider`, `sttProvider`, `setProvider`. Tooltip nút sinh lại: VieNeu giữ chữ cũ, Vbee dùng `"Sinh audio mới (đổi nhẹ ngắt nghỉ/tốc độ) — sau đó bấm Verify lại"`. Badge cạnh các nút ghi `TTS: Vbee · STT: Vbee` (tên theo provider). Khi `setProvider` khác null và khác `ttsProvider`, nút Sinh và Sinh lại bị mờ, title đúng message 409 của Task 7.

- [ ] **Step 1: Test thất bại:** `readiness` với STT Vbee (ok và chưa ok). TestbenchPanel với TTS Vbee: CPU/GPU `disabled` và đúng title, hiện "Vbee (đám mây)". Chọn lại VieNeu thì bấm được như cũ. RunBar: badge, tooltip, khóa theo bộ.
- [ ] **Step 2:** `npm test` → FAIL. **Step 3:** Cài đặt. **Step 4:** `npm test` và `npm run build` → PASS.
- [ ] **Step 5:** Commit `feat(ui): grey out VieNeu/Wyoming-only controls under Vbee; provider badges`.

---

### Task 10: Kiểm tay với tài khoản thật

- [ ] Build frontend, chạy tool. Kết nối Vbee bằng App-Id/Token thật và xác nhận thấy hạn token.
- [ ] Chọn giọng Bắc, Trung, Nam, nghe thử ở 1x (demo) và 1.2x (sinh thật).
- [ ] Nạp bộ 5 câu đủ ba miền, sinh bằng Vbee, kiểm bằng Vbee STT. Sau đó đổi STT sang Wyoming và kiểm lại.
- [ ] Đổi TTS về VieNeu rồi bấm Sinh lại trên bộ Vbee → bị chặn đúng message. Xác nhận CPU/GPU bị mờ khi chọn Vbee.
- [ ] Mở `data/settings.json`, log và một file export: token không xuất hiện ngoài `settings.json`.
- [ ] Ghi kết quả vào spec (mục "Kết quả kiểm tay") và commit.
