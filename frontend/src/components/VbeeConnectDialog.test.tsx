import { fireEvent, render, screen } from "@testing-library/react";
import { api } from "../api";
import { VbeeConnectDialog } from "./VbeeConnectDialog";

describe("VbeeConnectDialog", () => {
  afterEach(() => vi.restoreAllMocks());

  it("tests App-Id + Token, shows Vbee's answer and reports the connection", async () => {
    const test = vi.spyOn(api, "testVbee").mockResolvedValue({ ok: true, message: "Đã kết nối Vbee", token_exp: null });
    const onConnected = vi.fn();
    render(<VbeeConnectDialog appId="" tokenSet={false} onClose={() => {}} onConnected={onConnected} />);
    fireEvent.change(screen.getByLabelText("App-Id"), { target: { value: " app-1 " } });
    fireEvent.change(screen.getByLabelText("Token"), { target: { value: "a.b.c" } });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra kết nối" }));
    expect(await screen.findByText("Đã kết nối Vbee")).toBeTruthy();
    expect(test).toHaveBeenCalledWith("app-1", "a.b.c");
    expect(onConnected).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Lấy App-Id và Token" }).getAttribute("href")).toBe("https://studio.vbee.vn/apps");
  });

  it("a blank token keeps the saved one; a refusal is shown and not reported", async () => {
    const test = vi.spyOn(api, "testVbee").mockResolvedValue({
      ok: false, message: "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn", token_exp: null });
    const onConnected = vi.fn();
    render(<VbeeConnectDialog appId="app-1" tokenSet onClose={() => {}} onConnected={onConnected} />);
    const token = screen.getByLabelText("Token") as HTMLInputElement;
    expect(token.type).toBe("password");
    expect(token.placeholder).toBe("Để trống = giữ token đã lưu");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra kết nối" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Token/App-Id Vbee không hợp lệ hoặc đã hết hạn");
    expect(test).toHaveBeenCalledWith("app-1", "");
    expect(onConnected).not.toHaveBeenCalled();
  });

  it("opened inside another form, it is not nested in it and only its own submit runs", async () => {
    const test = vi.spyOn(api, "testVbee").mockResolvedValue({ ok: true, message: "Đã kết nối Vbee", token_exp: null });
    const outer = vi.fn((e: { preventDefault: () => void }) => e.preventDefault());
    const { container } = render(
      <form onSubmit={outer}>
        <VbeeConnectDialog appId="app-1" tokenSet={false} onClose={() => {}} onConnected={() => {}} />
      </form>);
    const dialog = screen.getByRole("dialog", { name: "Kết nối Vbee" });
    expect(container.contains(dialog)).toBe(false); // a nested <form> is submitted natively: the page reloads
    fireEvent.change(screen.getByLabelText("Token"), { target: { value: "a.b.c" } });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra kết nối" }));
    expect(await screen.findByText("Đã kết nối Vbee")).toBeTruthy();
    expect(test).toHaveBeenCalledWith("app-1", "a.b.c");
    expect(outer).not.toHaveBeenCalled();
  });
});
