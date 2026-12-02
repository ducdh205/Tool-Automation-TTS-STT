from pathlib import Path

import openpyxl

from tts_stt_tool.compare.score import compare
from tts_stt_tool.report.result_export import (
    HISTORY_HEADER,
    HISTORY_HEADERS,
    HISTORY_SHEET,
    OVERVIEW_SHEET,
    RESULT_HEADERS,
    attempts,
    build_result_report,
    result_suffix,
    result_values,
)
from tts_stt_tool.store.db import AppStatus, Store

from .conftest import HEADER_FILL, SHEET, input_item, make_session, write_source


def build(session, tmp_path):
    out = build_result_report(session.store, session.run_id, tmp_path / "out" / "kq.xlsx")
    return openpyxl.load_workbook(out)


def test_result_values(session):
    ok, wrong, broken = (session.by_tc[t] for t in ("TC1", "TC2", "TC3"))
    assert result_values(ok) == ("bật ionizer", "Pass", "MER 0% · CER 0%")
    text, verdict, note = result_values(wrong)
    assert (text, verdict) == ("mở cửa số", "Fail")
    assert note.startswith("MER ") and " · CER " in note and "sai: sổ→số" in note
    assert result_values(broken) == ("", "Lỗi thao tác: Mic không bật", "")
    assert result_values({**ok, "status": AppStatus.PENDING.value}) == ("", "", "")
    assert result_values({**ok, "app_text": None})[0] == "(app không trả câu)"


def test_note_names_the_spoken_text_when_it_differs(session):
    r = {**session.by_tc["TC1"], "text_raw": "Hey Vita, bật ionizer", "text_tts": "bật ionizer"}
    assert result_values(r)[2].endswith(" · câu đã đọc: bật ionizer")


def test_keeps_source_format(tmp_path, session):
    wb = build(session, tmp_path)
    assert wb.sheetnames == [OVERVIEW_SHEET, SHEET]
    ws = wb[SHEET]
    assert "A1:C1" in {str(r) for r in ws.merged_cells.ranges}
    assert ws.column_dimensions["C"].width == 33
    assert [ws[f"{c}4"].value for c in "DEFGH"] == RESULT_HEADERS
    assert ws["D4"].font.bold and ws["D4"].fill.fgColor.rgb == HEADER_FILL
    assert ws["D5"].value == "bật ionizer" and ws["E5"].value == "Pass"
    assert ws["E6"].value == "Fail"
    assert ws["E7"].value.startswith("Lỗi thao tác")
    assert [[ws.cell(r, c).value for c in (1, 2, 3)] for r in (5, 6)] == [
        ["TC1", 1, "Bật ionizer"], ["TC2", 1, "Hey Vita, mở cửa sổ"]]
    assert ws.auto_filter.ref == "A4:H8"
    assert ws.column_dimensions["D"].width == 40 and ws.column_dimensions["G"].width == 50


def test_untested_rows_blank(tmp_path, session):
    ws = build(session, tmp_path)[SHEET]
    assert ws["A8"].value == "TC4"
    assert [ws[f"{c}8"].value for c in "DEFGH"] == [None] * 5


def test_overview_first(tmp_path, session):
    ws = build(session, tmp_path)[OVERVIEW_SHEET]
    labels = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
    assert labels[0] == "Bộ audio" and "Tỉ lệ đúng của app" in labels


def test_overview_name_clash(tmp_path):
    store = Store(tmp_path / "t.db")
    item = input_item("TC1", "1", "Bật ionizer", 5)
    item.sheet = OVERVIEW_SHEET
    set_id = store.create_audio_set("b", "b.xlsx", [OVERVIEW_SHEET], "v", [item])
    store.set_source(set_id, str(write_source(tmp_path / "s.xlsx", (OVERVIEW_SHEET,))), 4)
    run_id = store.create_app_run(set_id, "S", "Pixel", "p", None)
    wb = openpyxl.load_workbook(build_result_report(store, run_id, tmp_path / "kq.xlsx"))
    assert wb.sheetnames == [f"{OVERVIEW_SHEET} (2)", OVERVIEW_SHEET]
    assert wb[OVERVIEW_SHEET]["A5"].value == "TC1"


def _check_fallback(wb):
    assert wb.sheetnames == [OVERVIEW_SHEET, SHEET]
    ws = wb[SHEET]
    assert [c.value for c in ws[1]] == ["TC_ID", "Lượt", "Vùng miền", "Câu gốc", "Kết quả mong đợi", *RESULT_HEADERS]
    assert [ws.cell(r, 1).value for r in range(2, ws.max_row + 1)] == ["TC1", "TC2", "TC3"]
    assert ws["G3"].value == "Fail"


def test_fallback_without_source(tmp_path):
    s = make_session(tmp_path, source=False)
    _check_fallback(build(s, tmp_path))


def test_fallback_when_file_missing(tmp_path, session):
    Path(session.store.get_audio_set(session.set_id)["source_path"]).unlink()
    _check_fallback(build(session, tmp_path))


def test_result_suffix(tmp_path):
    xlsm = tmp_path / "a.xlsm"
    xlsm.write_bytes(b"x")
    assert result_suffix({"source_path": str(xlsm)}) == ".xlsm"
    assert result_suffix({"source_path": str(tmp_path / "gone.xlsm")}) == ".xlsx"
    assert result_suffix({"source_path": None}) == ".xlsx"


def test_unheaded_columns_are_not_overwritten(tmp_path, session):
    src = Path(session.store.get_audio_set(session.set_id)["source_path"])
    wb = openpyxl.load_workbook(src)
    ws = wb[SHEET]
    ws["D6"] = "ghi chú tay"
    ws["E7"] = "=A7"
    ws.auto_filter.ref = "A4:E8"
    wb.save(src)
    out = build(session, tmp_path)[SHEET]
    assert out["D6"].value == "ghi chú tay" and out["E7"].value == "=A7"
    assert [out[f"{c}4"].value for c in "FGHIJ"] == RESULT_HEADERS
    assert out["G6"].value == "Fail"
    assert out.auto_filter.ref == "A4:J8"


def test_only_overview_tab_selected(tmp_path, session):
    wb = build(session, tmp_path)
    assert [bool(ws.sheet_view.tabSelected) for ws in wb.worksheets] == [True, False]


def _source_with_lookups(session):
    """Kept sheet uses: a formula on 'Danh mục', a dropdown via the name ListTT on 'Tra cứu'; 'Rác' is unused."""
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation

    src = Path(session.store.get_audio_set(session.set_id)["source_path"])
    wb = openpyxl.load_workbook(src)
    wb.create_sheet("Danh mục")["A1"] = "x"
    wb.create_sheet("Tra cứu")["A1"] = "Pass"
    wb.create_sheet("Rác")["A1"] = "y"
    wb.defined_names["ListTT"] = DefinedName("ListTT", attr_text="'Tra cứu'!$A$1:$A$2")
    ws = wb[SHEET]
    ws["C9"] = "='Danh mục'!A1"
    dv = DataValidation(type="list", formula1="=ListTT")
    dv.add("B5:B8")
    ws.add_data_validation(dv)
    wb.save(src)


def test_referenced_unselected_sheets_kept_hidden(tmp_path, session):
    _source_with_lookups(session)
    wb = build(session, tmp_path)
    assert wb.sheetnames == [OVERVIEW_SHEET, SHEET, "Danh mục", "Tra cứu"]
    assert [wb[s].sheet_state for s in wb.sheetnames] == ["visible", "visible", "hidden", "hidden"]
    assert wb[SHEET]["C9"].value == "='Danh mục'!A1"


def _real_png(path, size=(1080, 2400)):
    from PIL import Image

    Image.new("RGB", size, (200, 30, 30)).save(path)


def _images_by_cell(ws):
    return {f"{chr(65 + img.anchor._from.col)}{img.anchor._from.row + 1}": img for img in ws._images}


def test_screenshot_embedded_for_fail_and_op_error(tmp_path, session):
    for tc in ("TC2", "TC3"):
        _real_png(session.by_tc[tc]["screenshot_path"])
    ws = build(session, tmp_path)[SHEET]
    assert ws["H4"].value == "Ảnh màn hình"
    images = _images_by_cell(ws)
    assert set(images) == {"H6", "H7"}
    img = images["H6"]
    assert (img.width, img.height) == (720, 1600)  # embedded sharp: 1080x2400 scaled to 1600 tall
    assert (img.anchor.ext.width, img.anchor.ext.height) == (216 * 9525, 480 * 9525)  # shown 480 px tall
    assert ws.row_dimensions[6].height >= 360
    assert ws.row_dimensions[5].height is None  # Pass row keeps its height
    assert ws.column_dimensions["H"].width == 34


def test_screenshot_missing_or_unreadable(tmp_path, session):
    Path(session.by_tc["TC3"]["screenshot_path"]).unlink()  # TC2's file is not a real PNG
    ws = build(session, tmp_path)[SHEET]
    assert not ws._images
    assert ws["H6"].value == ws["H7"].value == "(không tìm thấy ảnh)"
    assert ws["H5"].value is None


def test_screenshot_in_plain_sheet(tmp_path):
    s = make_session(tmp_path, source=False)
    _real_png(s.by_tc["TC2"]["screenshot_path"])
    ws = build(s, tmp_path)[SHEET]
    assert set(_images_by_cell(ws)) == {"J3"}


def _rerun(session):
    """TC2 (Fail) is run again and passes; TC3 (Lỗi thao tác) is run again and fails."""
    store, run_id = session.store, session.run_id
    ids = {session.by_tc[t]["item_id"]: t for t in ("TC2", "TC3")}
    assert store.rerun_app_results(run_id, list(ids)) == 2
    for r in store.app_results(run_id):
        if ids.get(r["item_id"]) == "TC2":
            store.record_app_result(r["id"], AppStatus.PASSED, "mở cửa sổ", compare("mở cửa sổ", "mở cửa sổ"), None, "")
        elif ids.get(r["item_id"]) == "TC3":
            store.record_app_result(r["id"], AppStatus.FAILED, "tắt điện", compare("tắt đèn", "tắt điện"), None, "")


def test_attempts_oldest_first(session):
    _rerun(session)
    r = {x["tc_id"]: x for x in session.store.app_results(session.run_id)}["TC2"]
    a = attempts(r)
    assert [x["status"] for x in a] == ["Sai", "Đúng"]
    assert a[0]["app_text"] == "mở cửa số" and a[0]["tc_id"] == "TC2"
    assert attempts(session.by_tc["TC1"]) == [session.by_tc["TC1"]]


def test_history_column_lists_earlier_runs(tmp_path, session):
    _rerun(session)
    ws = build(session, tmp_path)[SHEET]
    assert [ws[f"{c}4"].value for c in "DEFGHI"] == [*RESULT_HEADERS, HISTORY_HEADER]
    assert ws["E6"].value == "Pass" and ws["E7"].value == "Fail"
    assert ws["I5"].value is None
    assert ws["I6"].value.startswith('Lần 1: Fail — "mở cửa số" (MER ')
    assert ws["I7"].value == "Lần 1: Lỗi thao tác: Mic không bật"
    assert ws.auto_filter.ref == "A4:I8"


def test_no_history_column_or_sheet_without_reruns(tmp_path, session):
    wb = build(session, tmp_path)
    assert HISTORY_SHEET not in wb.sheetnames
    assert wb[SHEET]["I4"].value is None


def test_history_sheet_has_every_attempt(tmp_path, session):
    _rerun(session)
    wb = build(session, tmp_path)
    assert wb.sheetnames == [OVERVIEW_SHEET, HISTORY_SHEET, SHEET]
    ws = wb[HISTORY_SHEET]
    assert [c.value for c in ws[1]] == HISTORY_HEADERS
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    col = {h: i for i, h in enumerate(HISTORY_HEADERS)}
    assert [(r[col["TC_ID"]], r[col["Lần"]], r[col["Kết quả"]]) for r in rows] == [
        ("TC2", "1", "Fail"), ("TC2", "2 (hiện tại)", "Pass"),
        ("TC3", "1", "Lỗi thao tác: Mic không bật"), ("TC3", "2 (hiện tại)", "Fail"),
    ]
    assert rows[0][col["Text app nghe được"]] == "mở cửa số"


def test_history_in_plain_sheet(tmp_path):
    s = make_session(tmp_path, source=False)
    _rerun(s)
    ws = build(s, tmp_path)[SHEET]
    assert ws.cell(1, 11).value == HISTORY_HEADER
    assert ws.cell(3, 11).value.startswith("Lần 1: Fail")


def test_overview_counts_reruns(tmp_path, session):
    _rerun(session)
    ws = build(session, tmp_path)[OVERVIEW_SHEET]
    values = {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, ws.max_row + 1)}
    assert values["Số câu đã chạy lại"] == 2
    assert values["Đúng sau khi chạy lại"] == 1


def test_human_check_column(tmp_path, session):
    assert RESULT_HEADERS == ["Text app nghe được", "Kết quả", "Human check", "Ghi chú", "Ảnh màn hình"]
    assert session.store.set_app_human_check(session.by_tc["TC2"]["id"], "Đúng")
    wb = build(session, tmp_path)
    ws = wb[SHEET]
    assert [ws[f"F{r}"].value for r in (5, 6, 7)] == [None, "Đúng", None]
    assert ws["E6"].value == "Fail" and ws["G6"].value.startswith("MER ")
    ov = wb[OVERVIEW_SHEET]
    got = {ov.cell(r, 1).value: ov.cell(r, 2).value for r in range(1, ov.max_row + 1)}
    assert got["Human check (app)"] == "1 Đúng / 0 Sai / 0 chưa chấm"
