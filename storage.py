import os
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


class AppDatabase:
    """Quản lý đa doanh nghiệp, danh sách hoá đơn, lịch sử đồng bộ và xuất Excel."""

    def __init__(self, db_path: str = "data/quan_ly_hoa_don.db") -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    mst TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    gdt_password TEXT NOT NULL,
                    updated_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS invoices (
                    id TEXT PRIMARY KEY,
                    company_mst TEXT NOT NULL,
                    invoice_type TEXT NOT NULL,
                    nbmst TEXT,
                    nbten TEXT,
                    nmmst TEXT,
                    nmten TEXT,
                    khmshdon TEXT,
                    khhdon TEXT,
                    shdon TEXT,
                    tdlap TEXT,
                    tgtcthue REAL DEFAULT 0,
                    tgtthue REAL DEFAULT 0,
                    tgtttbso REAL DEFAULT 0,
                    tthai INTEGER,
                    ttxly INTEGER,
                    xml_path TEXT,
                    pdf_path TEXT,
                    lookup_url TEXT,
                    lookup_code TEXT,
                    has_signature INTEGER DEFAULT 0,
                    warning TEXT DEFAULT '',
                    downloaded_xml INTEGER DEFAULT 0,
                    downloaded_pdf INTEGER DEFAULT 0,
                    synced_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company_mst TEXT NOT NULL,
                    invoice_type TEXT NOT NULL,
                    date_from TEXT,
                    date_to TEXT,
                    total_found INTEGER DEFAULT 0,
                    synced_at TEXT
                )
                """
            )
            conn.commit()

    # --- Quản lý Doanh nghiệp ---
    def list_companies(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM companies ORDER BY name ASC").fetchall()
            return [dict(r) for r in rows]

    def upsert_company(self, mst: str, name: str, gdt_password: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO companies (mst, name, gdt_password, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(mst) DO UPDATE SET
                    name = excluded.name,
                    gdt_password = excluded.gdt_password,
                    updated_at = excluded.updated_at
                """,
                (mst.strip(), name.strip(), gdt_password, now),
            )
            conn.commit()

    def delete_company(self, mst: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM companies WHERE mst = ?", (mst.strip(),))
            conn.commit()

    # --- Quản lý Hoá đơn ---
    @staticmethod
    def build_invoice_id(company_mst: str, nbmst: str, khhdon: str, shdon: str) -> str:
        return f"{company_mst}_{nbmst}_{khhdon}_{shdon}".strip()

    def upsert_invoice(self, data: Dict[str, Any]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO invoices (
                    id, company_mst, invoice_type, nbmst, nbten, nmmst, nmten,
                    khmshdon, khhdon, shdon, tdlap, tgtcthue, tgtthue, tgtttbso,
                    tthai, ttxly, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    nbten = excluded.nbten,
                    nmten = excluded.nmten,
                    tdlap = excluded.tdlap,
                    tgtcthue = excluded.tgtcthue,
                    tgtthue = excluded.tgtthue,
                    tgtttbso = excluded.tgtttbso,
                    tthai = excluded.tthai,
                    ttxly = excluded.ttxly,
                    synced_at = excluded.synced_at
                """,
                (
                    data["id"],
                    data["company_mst"],
                    data["invoice_type"],
                    data.get("nbmst", ""),
                    data.get("nbten", ""),
                    data.get("nmmst", ""),
                    data.get("nmten", ""),
                    str(data.get("khmshdon", "")),
                    data.get("khhdon", ""),
                    str(data.get("shdon", "")),
                    data.get("tdlap", ""),
                    float(data.get("tgtcthue") or 0),
                    float(data.get("tgtthue") or 0),
                    float(data.get("tgtttbso") or 0),
                    data.get("tthai"),
                    data.get("ttxly"),
                    now,
                ),
            )
            conn.commit()

    def mark_xml_downloaded(
        self,
        inv_id: str,
        xml_path: str,
        lookup_url: Optional[str] = None,
        lookup_code: Optional[str] = None,
        has_signature: bool = False,
        warning: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE invoices
                SET xml_path = ?,
                    lookup_url = COALESCE(?, lookup_url),
                    lookup_code = COALESCE(?, lookup_code),
                    has_signature = ?,
                    warning = ?,
                    downloaded_xml = 1
                WHERE id = ?
                """,
                (xml_path, lookup_url, lookup_code, int(has_signature), warning, inv_id),
            )
            conn.commit()

    def mark_pdf_downloaded(self, inv_id: str, pdf_path: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE invoices SET pdf_path = ?, downloaded_pdf = 1 WHERE id = ?",
                (pdf_path, inv_id),
            )
            conn.commit()

    def update_warning(self, inv_id: str, warning: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE invoices SET warning = ? WHERE id = ?", (warning, inv_id))
            conn.commit()

    def query_local_invoices(
        self,
        company_mst: str,
        invoice_type: str,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        keyword: str = "",
        filter_mode: str = "all",
    ) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM invoices WHERE company_mst = ? AND invoice_type = ?"
        params: List[Any] = [company_mst, invoice_type]

        if date_from:
            sql += " AND substr(tdlap, 1, 10) >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND substr(tdlap, 1, 10) <= ?"
            params.append(date_to)
        if keyword.strip():
            kw = f"%{keyword.strip()}%"
            sql += " AND (shdon LIKE ? OR khhdon LIKE ? OR nbmst LIKE ? OR nbten LIKE ? OR nmmst LIKE ? OR nmten LIKE ?)"
            params.extend([kw, kw, kw, kw, kw, kw])

        if filter_mode == "has_xml":
            sql += " AND downloaded_xml = 1"
        elif filter_mode == "no_xml":
            sql += " AND downloaded_xml = 0"
        elif filter_mode == "has_warning":
            sql += " AND warning != ''"

        sql += " ORDER BY tdlap DESC, shdon DESC"
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def log_sync(self, company_mst: str, invoice_type: str, date_from: str, date_to: str, total: int) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sync_logs (company_mst, invoice_type, date_from, date_to, total_found, synced_at) VALUES (?, ?, ?, ?, ?, ?)",
                (company_mst, invoice_type, date_from, date_to, total, now),
            )
            conn.commit()

    def get_sync_logs(self, company_mst: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM sync_logs WHERE company_mst = ? ORDER BY id DESC LIMIT 50",
                    (company_mst,),
                ).fetchall()
            ]

    def export_excel(self, rows: List[Dict[str, Any]], output_path: str) -> str:
        wb = Workbook()
        ws = wb.active
        ws.title = "BangKeHoaDon"

        headers = [
            "STT",
            "Trạng thái XML",
            "Trạng thái PDF",
            "Ký hiệu",
            "Số hoá đơn",
            "Ngày lập",
            "MST người bán",
            "Tên người bán",
            "MST người mua",
            "Tên người mua",
            "Tiền chưa thuế",
            "Tiền thuế GTGT",
            "Tổng thanh toán",
            "Cảnh báo",
            "Link tra cứu",
            "Mã tra cứu",
            "Đường dẫn XML",
        ]

        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)

        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for idx, r in enumerate(rows, start=1):
            ws.append(
                [
                    idx,
                    "Đã tải" if r.get("downloaded_xml") else "Chưa tải",
                    "Đã tải" if r.get("downloaded_pdf") else "Chưa tải",
                    r.get("khhdon", ""),
                    r.get("shdon", ""),
                    (r.get("tdlap") or "")[:10],
                    r.get("nbmst", ""),
                    r.get("nbten", ""),
                    r.get("nmmst", ""),
                    r.get("nmten", ""),
                    r.get("tgtcthue", 0),
                    r.get("tgtthue", 0),
                    r.get("tgtttbso", 0),
                    r.get("warning", ""),
                    r.get("lookup_url", ""),
                    r.get("lookup_code", ""),
                    r.get("xml_path", ""),
                ]
            )

        for row_idx in range(2, len(rows) + 2):
            for money_col in (11, 12, 13):
                cell = ws.cell(row=row_idx, column=money_col)
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right")

        for col_idx, col_cells in enumerate(ws.columns, start=1):
            max_len = max((len(str(c.value or "")) for c in col_cells), default=10)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 10), 45)

        ws.freeze_panes = "A2"
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        wb.save(output_path)
        return output_path
