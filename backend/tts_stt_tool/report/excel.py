"""Block 1 Excel / CSV reports."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from tts_stt_tool.compare.rules import load_rules
from tts_stt_tool.tts.regions import voices_label
from tts_stt_tool.config import Settings
from tts_stt_tool.report.device_label import device_name, platform_label
from tts_stt_tool.store.db import (
    HUMAN_CHECK_APP_STATUSES,
    HUMAN_CHECK_ITEM_STATUSES,
    AppStatus,
    ItemStatus,
    Store,
)

SHEET_OVERVIEW = "Tổng quan"
SHEET_VERIFY = "Khối 1 – Verify"
SHEET_FAILED = "Audio không đạt"
SHEET_REVIEW = "Cần nghe lại"
SHEET_SKIPPED = "Không áp dụng"
SHEET_ERRORS = "Lỗi"
SHEET_APP = "Khối 2 – App"
SHEET_OP_ERRORS = "Lỗi thao tác"

DETAIL_HEADERS = [
    "Sheet", "TC_ID", "Lượt", "Cụm tính năng", "Ưu tiên", "Câu gốc", "Câu đọc",
    "Text STT tham chiếu", "MER", "CER", "Từ sai", "Số lần sinh", "Trạng thái Round 1", "MER Round 2",
    "Trạng thái Round 2", "Human check",
]
_DETAIL_PCT = ("MER", "CER", "MER Round 2")
APP_HEADERS = [
    "Sheet", "TC_ID", "Lượt", "Cụm tính năng", "Ưu tiên", "Câu gốc", "Câu đọc",
    "Text app", "MER", "CER", "Từ sai", "Kết quả", "Human check",
]
OP_ERROR_HEADERS = ["Sheet", "TC_ID", "Lượt", "Câu đọc", "Lỗi", "Nhật ký thao tác"]
SKIPPED_HEADERS = ["Sheet", "TC_ID", "Lượt", "Người nói", "Câu gốc", "Lý do"]
ERROR_HEADERS = ["Sheet", "TC_ID", "Lượt", "Câu đọc", "Lỗi"]

RED_FILL = PatternFill("solid", fgColor="FFFFC7CE")
HEADER_FILL = PatternFill("solid", fgColor="FFDDEBF7")
BOLD = Font(bold=True)
PCT = "0.0%"
_VERIFIED = (ItemStatus.PASSED.value, ItemStatus.AUDIO_FAILED.value, ItemStatus.NEEDS_REVIEW.value)
_WIDTHS = {"Câu gốc": 45, "Câu đọc": 45, "Text STT tham chiếu": 45, "Từ sai": 30, "Lỗi": 50,
           "Lý do": 25, "Sheet": 30, "Trạng thái": 16, "Cụm tính năng": 18, "Human check": 14,
           "Trạng thái Round 1": 18, "Trạng thái Round 2": 18}


def format_ops(ops: list[dict[str, Any]]) -> str:
    parts = []
    for o in ops:
        if o["op"] == "sub":
            parts.append(f"{o['ref']}→{o['hyp']}")
        elif o["op"] == "del":
            parts.append(f"-{o['ref']}")
        elif o["op"] == "ins":
            parts.append(f"+{o['hyp']}")
    return "; ".join(parts)


def _detail_row(i: dict[str, Any]) -> list[Any]:
    return [
        i["sheet"], i["tc_id"], i["turn"], i["feature"], i["priority"], i["text_raw"], i["text_tts"],
        i["ref_text"], i["wer"], i["cer"], format_ops(i["ops"]), i["attempts"], i["status"],
        i.get("r2_wer"), i.get("r2_status"), i.get("human_check"),
    ]


def human_check_summary(rows: list[dict[str, Any]], statuses: tuple[str, ...], key: str = "status") -> str:
    """"x Đúng / y Sai / z chưa chấm" over the rows a person may check (``key`` in ``statuses``)."""
    checkable = [r for r in rows if r.get(key) in statuses]
    ok = sum(1 for r in checkable if r.get("human_check") == "Đúng")
    bad = sum(1 for r in checkable if r.get("human_check") == "Sai")
    return f"{ok} Đúng / {bad} Sai / {len(checkable) - ok - bad} chưa chấm"


def pass_ratio(statuses: list[str | None]) -> float:
    """Đạt share of the rows a round scored (0 before anything was scored)."""
    scored = [s for s in statuses if s in _VERIFIED]
    return sum(s == ItemStatus.PASSED.value for s in scored) / len(scored) if scored else 0.0


def reject_ratio(summary: dict[str, int]) -> float:
    """Rejected share of the verified rows; "Cần nghe lại" counts as verified but not rejected."""
    failed = summary.get(ItemStatus.AUDIO_FAILED.value, 0)
    verified = sum(summary.get(st, 0) for st in _VERIFIED)
    return failed / verified if verified else 0.0


def _table(ws: Any, headers: list[str], rows: list[list[Any]], pct_cols: tuple[str, ...] = ()) -> None:
    ws.append(headers)
    for c in ws[1]:
        c.font = BOLD
        c.fill = HEADER_FILL
    for r in rows:
        ws.append(r)
    for idx, h in enumerate(headers, start=1):
        letter = get_column_letter(idx)
        ws.column_dimensions[letter].width = _WIDTHS.get(h, 12)
        if h in pct_cols:
            for cell in ws[letter][1:]:
                cell.number_format = PCT
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions


def _overview(ws: Any, store: Store, audio_set_id: int, settings: Settings, items: list[dict]) -> None:
    s = store.get_audio_set(audio_set_id) or {}
    summary = store.summary(audio_set_id)
    verified = [i for i in items if i["status"] in _VERIFIED]
    ratio = reject_ratio(summary)

    ws["A1"] = "BÁO CÁO KHỐI 1 – VERIFY AUDIO"
    ws["A1"].font = Font(bold=True, size=14)
    pairs: list[tuple[str, Any, str | None]] = [
        ("Bộ audio", s.get("name"), None),
        ("File input", s.get("source_file"), None),
        ("Sheet", ", ".join(s.get("sheets", [])), None),
        ("Giọng", voices_label(s), None),
        ("Tạo lúc", s.get("created_at"), None),
        ("Xuất lúc", datetime.now().isoformat(timespec="seconds"), None),
        ("Tổng số dòng", len(items), None),
    ]
    pairs += [(st.value, summary.get(st.value, 0), None) for st in ItemStatus]
    avg = lambda key: sum(i[key] or 0 for i in verified) / len(verified) if verified else 0  # noqa: E731
    pairs += [
        ("MER trung bình", avg("wer"), PCT),
        ("CER trung bình", avg("cer"), PCT),
        ("Tỉ lệ audio bị loại (Round 1)", ratio, PCT),
        # a person checks the rows the set's round failed (the round that sends rows to Block 2)
        (f"Human check (Bước 1, Round {s.get('step2_round', 2)})",
         human_check_summary(items, HUMAN_CHECK_ITEM_STATUSES, "r2_status" if s.get("step2_round", 2) == 2 else "status"),
         None),
    ]
    rules = load_rules(settings.data_dir)
    pairs += [
        ("Round sang Bước 2", f"Round {s.get('step2_round', 2)}", None),
        ("Tỉ lệ Đạt Round 1", pass_ratio([i["status"] for i in items]), PCT),
        ("Tỉ lệ Đạt Round 2", pass_ratio([i.get("r2_status") for i in items]), PCT),
        ("Rules Round 2", f"{len(rules.equivalents)} tương đương, {len(rules.ignore)} bỏ qua", None),
    ]
    row = 3
    for label, value, fmt in pairs:
        ws.cell(row=row, column=1, value=label).font = BOLD
        cell = ws.cell(row=row, column=2, value=value)
        if fmt:
            cell.number_format = fmt
        if label == "Tỉ lệ audio bị loại (Round 1)" and ratio > settings.reject_warn_ratio:
            cell.fill = RED_FILL
            warn = ws.cell(row=row + 1, column=1, value=(
                f"⚠ Tỉ lệ audio bị loại vượt ngưỡng {settings.reject_warn_ratio:.0%} — "
                "kết quả có thể không đại diện cho toàn bộ file input."))
            warn.font = Font(bold=True, color="FF9C0006")
            warn.fill = RED_FILL
            row += 1
        row += 1

    row += 1
    headers = ["Theo sheet", "Số câu", "Đạt", "Audio không đạt", "Cần nghe lại", "Không áp dụng", "Lỗi",
               "Tỉ lệ loại"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=col, value=h)
        c.font = BOLD
        c.fill = HEADER_FILL
    per: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for i in items:
        per[i["sheet"]][i["status"]] += 1
        per[i["sheet"]]["_n"] += 1
    for sheet, counts in per.items():
        row += 1
        ws.cell(row=row, column=1, value=sheet)
        ws.cell(row=row, column=2, value=counts["_n"])
        ws.cell(row=row, column=3, value=counts[ItemStatus.PASSED.value])
        ws.cell(row=row, column=4, value=counts[ItemStatus.AUDIO_FAILED.value])
        ws.cell(row=row, column=5, value=counts[ItemStatus.NEEDS_REVIEW.value])
        ws.cell(row=row, column=6, value=counts[ItemStatus.SKIPPED.value])
        ws.cell(row=row, column=7, value=counts[ItemStatus.ERROR.value])
        c = ws.cell(row=row, column=8, value=reject_ratio(counts))
        c.number_format = PCT
    ws.column_dimensions["A"].width = 36
    ws.column_dimensions["B"].width = 40
    for letter in "CDEFGH":
        ws.column_dimensions[letter].width = 16


def app_correct_ratio(summary: dict[str, int]) -> float:
    ok = summary.get(AppStatus.PASSED.value, 0)
    tested = ok + summary.get(AppStatus.FAILED.value, 0)
    return ok / tested if tested else 0.0


def _app_overview(ws: Any, store: Store, run_id: int, results: list[dict]) -> None:
    run = store.get_app_run(run_id) or {}
    summary = store.app_summary(run_id)
    tested = [r for r in results if r["status"] in (AppStatus.PASSED.value, AppStatus.FAILED.value)]
    avg = lambda key: sum(r[key] or 0 for r in tested) / len(tested) if tested else 0  # noqa: E731
    row = ws.max_row + 2
    ws.cell(row=row, column=1, value="KHỐI 2 – APP").font = Font(bold=True, size=13)
    device = f"{run['device_model']} ({run.get('serial')})" if run.get("device_model") else run.get("serial")
    pairs: list[tuple[str, Any, str | None]] = [
        ("Lần test", run_id, None), ("Thiết bị", device, None), ("Nền tảng", platform_label(run), None)]
    partner = store.get_app_run(run["pair_run_id"]) if run.get("pair_run_id") else None
    if partner is not None:
        pairs.append(("Chạy cùng", f"lần test #{partner['id']} ({platform_label(partner)} · {device_name(partner)})",
                      None))
    pairs += [
        ("Hồ sơ app", run.get("profile_name"), None),
        ("Phiên bản app", run.get("app_version") or "—", None), ("Thời gian", run.get("created_at"), None),
        ("Số câu test", len(results), None),
    ]
    pairs += [(st.value, summary.get(st.value, 0), None) for st in AppStatus]
    pairs += [("Tỉ lệ đúng của app", app_correct_ratio(summary), PCT),
              ("MER app trung bình", avg("wer"), PCT), ("CER app trung bình", avg("cer"), PCT),
              ("Human check (app)", human_check_summary(results, HUMAN_CHECK_APP_STATUSES), None)]
    for label, value, fmt in pairs:
        row += 1
        ws.cell(row=row, column=1, value=label).font = BOLD
        cell = ws.cell(row=row, column=2, value=value)
        if fmt:
            cell.number_format = fmt
    row += 2
    headers = ["Theo sheet (app)", "Số câu", "Đúng", "Sai", "Lỗi thao tác", "Tỉ lệ đúng"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=col, value=h)
        c.font = BOLD
        c.fill = HEADER_FILL
    per: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in results:
        per[r["sheet"]][r["status"]] += 1
        per[r["sheet"]]["_n"] += 1
    for sheet, counts in per.items():
        row += 1
        values = [sheet, counts["_n"], counts[AppStatus.PASSED.value], counts[AppStatus.FAILED.value],
                  counts[AppStatus.OP_ERROR.value], app_correct_ratio(counts)]
        for col, v in enumerate(values, start=1):
            c = ws.cell(row=row, column=col, value=v)
            if col == 6:
                c.number_format = PCT


def _app_row(r: dict[str, Any]) -> list[Any]:
    return [r["sheet"], r["tc_id"], r["turn"], r["feature"], r["priority"], r["text_raw"], r["text_tts"],
            r["app_text"], r["wer"], r["cer"], format_ops(r["ops"]), r["status"], r.get("human_check")]


def build_block1_report(
    store: Store, audio_set_id: int, settings: Settings, out_path: Path, app_run_id: int | None = None
) -> Path:
    """Write the workbook; with ``app_run_id`` it also contains that Block 2 run."""
    items = store.get_items(audio_set_id)
    wb = Workbook()
    _overview(wb.active, store, audio_set_id, settings, items)
    wb.active.title = SHEET_OVERVIEW

    active = [i for i in items if i["status"] != ItemStatus.SKIPPED.value]
    _table(wb.create_sheet(SHEET_VERIFY), DETAIL_HEADERS, [_detail_row(i) for i in active], _DETAIL_PCT)
    failed = [i for i in items if i["status"] == ItemStatus.AUDIO_FAILED.value]
    _table(wb.create_sheet(SHEET_FAILED), DETAIL_HEADERS, [_detail_row(i) for i in failed], _DETAIL_PCT)
    review = [i for i in items if i["status"] == ItemStatus.NEEDS_REVIEW.value]
    _table(wb.create_sheet(SHEET_REVIEW), DETAIL_HEADERS, [_detail_row(i) for i in review], _DETAIL_PCT)
    skipped = [i for i in items if i["status"] == ItemStatus.SKIPPED.value]
    _table(wb.create_sheet(SHEET_SKIPPED), SKIPPED_HEADERS,
           [[i["sheet"], i["tc_id"], i["turn"], i["speaker"], i["text_raw"], i["skip_reason"]] for i in skipped])
    errors = [i for i in items if i["status"] == ItemStatus.ERROR.value]
    _table(wb.create_sheet(SHEET_ERRORS), ERROR_HEADERS,
           [[i["sheet"], i["tc_id"], i["turn"], i["text_tts"], i["error"]] for i in errors])
    if app_run_id is not None:
        results = store.app_results(app_run_id)
        _app_overview(wb[SHEET_OVERVIEW], store, app_run_id, results)
        tested = [r for r in results if r["status"] != AppStatus.OP_ERROR.value]
        _table(wb.create_sheet(SHEET_APP), APP_HEADERS, [_app_row(r) for r in tested], ("MER", "CER"))
        ops = [r for r in results if r["status"] == AppStatus.OP_ERROR.value]
        _table(wb.create_sheet(SHEET_OP_ERRORS), OP_ERROR_HEADERS,
               [[r["sheet"], r["tc_id"], r["turn"], r["text_tts"], r["error"], r["log"]] for r in ops])
    for ws in wb.worksheets[1:]:
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=False)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


def export_block1_csv(store: Store, audio_set_id: int, out_path: Path) -> Path:
    items = [i for i in store.get_items(audio_set_id) if i["status"] != ItemStatus.SKIPPED.value]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(DETAIL_HEADERS)
        w.writerows(_detail_row(i) for i in items)
    return out_path
