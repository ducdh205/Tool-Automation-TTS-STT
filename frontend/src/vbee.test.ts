import { vbeeState } from "./vbee";

const NOW = Date.UTC(2026, 10, 30) / 1000; // 30/11/2026
const day = 86400;

describe("vbeeState", () => {
  it("is not connected without a saved token", () => {
    expect(vbeeState({ vbee_token_set: false }, undefined, NOW)).toMatchObject({
      connected: false, level: "bad", label: "Chưa kết nối Vbee" });
  });

  it("shows the expiry date once Vbee accepted the token", () => {
    const exp = NOW + 90 * day;
    expect(vbeeState({ vbee_token_set: true, vbee_token_exp: exp },
      { ok: true, message: "Đã kết nối Vbee", token_exp: exp, has_central: true }, NOW))
      .toMatchObject({ connected: true, level: "ok", label: "Đã kết nối · hết hạn 28/02/2027" });
  });

  it("warns in the last week and fails once expired", () => {
    const soon = NOW + 3 * day;
    expect(vbeeState({ vbee_token_set: true, vbee_token_exp: soon },
      { ok: true, message: null, token_exp: soon, has_central: true }, NOW).level).toBe("warn");
    expect(vbeeState({ vbee_token_set: true, vbee_token_exp: NOW - day },
      { ok: true, message: null, token_exp: NOW - day, has_central: true }, NOW))
      .toMatchObject({ connected: false, level: "bad", label: "Token hết hạn" });
  });

  it("a permanent token has no date, a rejected one shows Vbee's message", () => {
    expect(vbeeState({ vbee_token_set: true, vbee_token_exp: null },
      { ok: true, message: null, token_exp: null, has_central: true }, NOW).label).toBe("Đã kết nối");
    expect(vbeeState({ vbee_token_set: true },
      { ok: false, message: "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn", token_exp: null, has_central: true }, NOW))
      .toMatchObject({ connected: false, level: "bad", label: "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn" });
  });

  it("is usable while the startup check is still running", () => {
    expect(vbeeState({ vbee_token_set: true }, { ok: null, message: null, token_exp: null, has_central: true }, NOW))
      .toMatchObject({ connected: true, level: "off", label: "Đang kiểm tra kết nối…" });
  });
});
