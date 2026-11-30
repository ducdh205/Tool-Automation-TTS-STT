import { useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";

/**
 * App-Id + Token for Vbee, checked against Vbee before they are saved.
 * Rendered into <body>: it is opened from the run-settings <form>, and a <form> nested in another one is
 * submitted natively by the browser (the page reloads) instead of reaching `submit`.
 */
export function VbeeConnectDialog({ appId, tokenSet, onClose, onConnected }: {
  appId: string;
  /** A token is saved already: a blank field keeps it. */
  tokenSet: boolean;
  onClose: () => void;
  onConnected: () => void;
}) {
  const [app, setApp] = useState(appId);
  const [token, setToken] = useState("");
  const [state, setState] = useState<"idle" | "testing" | "ok" | "error">("idle");
  const [message, setMessage] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    event.stopPropagation(); // React bubbles submit through the portal to the run-settings form
    setState("testing");
    setMessage(null);
    try {
      const r = await api.testVbee(app.trim(), token.trim());
      setMessage(r.message);
      setState(r.ok ? "ok" : "error");
      if (r.ok) {
        setToken("");
        onConnected();
      }
    } catch (e) {
      setMessage((e as Error).message);
      setState("error");
    }
  };

  return createPortal(
    <div className="modal-backdrop" onClick={state === "testing" ? undefined : onClose}>
      <form className="modal vbee-connect" role="dialog" aria-label="Kết nối Vbee" onSubmit={submit}
        onClick={(e) => e.stopPropagation()}>
        <header><h2>Kết nối Vbee</h2></header>
        <div className="field">
          <label htmlFor="vbee-app-id">App-Id</label>
          <input id="vbee-app-id" value={app} autoComplete="off" spellCheck={false}
            onChange={(e) => setApp(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="vbee-token">Token</label>
          <input id="vbee-token" type="password" value={token} autoComplete="off" spellCheck={false}
            placeholder={tokenSet ? "Để trống = giữ token đã lưu" : ""} onChange={(e) => setToken(e.target.value)} />
        </div>
        <small className="muted">
          Tạo ứng dụng ở Vbee Studio (Tích hợp API → Tạo ứng dụng) rồi dán App-Id và Token vào đây.{" "}
          <a href="https://studio.vbee.vn/apps" target="_blank" rel="noreferrer">Lấy App-Id và Token</a>
        </small>
        {state === "ok" && message && <div className="ok small" role="status">{message}</div>}
        {state === "error" && message && <div className="error" role="alert">{message}</div>}
        <footer>
          <button className="btn" type="button" disabled={state === "testing"} onClick={onClose}>
            {state === "ok" ? "Xong" : "Đóng"}
          </button>
          <button className="btn primary" type="submit" disabled={state === "testing" || !app.trim() || (!tokenSet && !token.trim())}>
            {state === "testing" ? "Đang kiểm tra…" : "Kiểm tra kết nối"}
          </button>
        </footer>
      </form>
    </div>,
    document.body,
  );
}
