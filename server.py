import io
import os
import zipfile
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel

from gdt_client import GdtAuthError, GdtClient
from storage import AppDatabase
from tax_portal_client import TaxPortalClient
from xml_parser import parse_invoice_xml

app = FastAPI(title="Cổng Tiện Ích Thuế & Hoá Đơn Điện Tử (Web Động)")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

db = AppDatabase(os.path.join(DATA_DIR, "quan_ly_hoa_don.db"))
gdt_client = GdtClient()
tax_client = TaxPortalClient()


class CompanyIn(BaseModel):
    mst: str
    name: str
    gdt_password: str


class GdtLoginIn(BaseModel):
    username: str
    password: str
    ckey: str
    cvalue: str


class SyncInvoicesIn(BaseModel):
    company_mst: str
    invoice_type: str
    date_from: str
    date_to: str


class BatchDownloadIn(BaseModel):
    invoice_ids: List[str]


class TaxLoginIn(BaseModel):
    portal: str
    username: str
    password: str
    captcha: str


class TaxSyncIn(BaseModel):
    portal: str
    doc_type: str
    date_from: str
    date_to: str


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(os.path.join(BASE_DIR, "static", "index.html"))


# --- Doanh nghiệp ---
@app.get("/api/companies")
def list_companies() -> List[Dict]:
    return db.list_companies()


@app.post("/api/companies")
def save_company(body: CompanyIn) -> Dict:
    db.upsert_company(body.mst, body.name, body.gdt_password)
    return {"ok": True}


@app.delete("/api/companies/{mst}")
def delete_company(mst: str) -> Dict:
    db.delete_company(mst)
    return {"ok": True}


# --- Cổng Hoá đơn điện tử (hoadondientu.gdt.gov.vn) ---
@app.get("/api/gdt/captcha")
def get_gdt_captcha() -> Dict:
    try:
        key, svg = gdt_client.fetch_captcha()
        return {"key": key, "svg": svg}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/gdt/login")
def login_gdt(body: GdtLoginIn) -> Dict:
    try:
        gdt_client.login(body.username, body.password, body.ckey, body.cvalue)
        return {"ok": True, "username": body.username}
    except GdtAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/gdt/sync")
def sync_gdt_invoices(body: SyncInvoicesIn) -> Dict:
    if not gdt_client.token:
        raise HTTPException(status_code=401, detail="Chưa đăng nhập hoadondientu.gdt.gov.vn")
    try:
        start_dt = datetime.strptime(body.date_from, "%Y-%m-%d")
        end_dt = datetime.strptime(body.date_to, "%Y-%m-%d")
        items = gdt_client.query_invoices(body.invoice_type, start_dt, end_dt)
        for item in items:
            nbmst = str(item.get("nbmst") or "")
            khhdon = str(item.get("khhdon") or "")
            shdon = str(item.get("shdon") or "")
            inv_id = db.build_invoice_id(body.company_mst, nbmst, khhdon, shdon)
            db.upsert_invoice(
                {
                    "id": inv_id,
                    "company_mst": body.company_mst,
                    "invoice_type": body.invoice_type,
                    "nbmst": nbmst,
                    "nbten": item.get("nbten", ""),
                    "nmmst": item.get("nmmst", ""),
                    "nmten": item.get("nmten", ""),
                    "khmshdon": item.get("khmshdon", ""),
                    "khhdon": khhdon,
                    "shdon": shdon,
                    "tdlap": item.get("tdlap", ""),
                    "tgtcthue": item.get("tgtcthue", 0),
                    "tgtthue": item.get("tgtthue", 0),
                    "tgtttbso": item.get("tgtttbso", 0),
                    "tthai": item.get("tthai"),
                    "ttxly": item.get("ttxly"),
                }
            )
        db.log_sync(body.company_mst, body.invoice_type, body.date_from, body.date_to, len(items))
        return {"ok": True, "total": len(items)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/gdt/invoices")
def get_local_invoices(
    company_mst: str,
    invoice_type: str = "purchase",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    keyword: str = "",
) -> List[Dict]:
    return db.query_local_invoices(company_mst, invoice_type, date_from, date_to, keyword)


@app.post("/api/gdt/download-xml-zip")
def download_xml_zip(body: BatchDownloadIn) -> StreamingResponse:
    if not gdt_client.token:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập lại cổng Hoá đơn điện tử.")

    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, "w", zipfile.ZIP_DEFLATED) as out_zf:
        for inv_id in body.invoice_ids:
            # Tra cứu nhanh từ SQLite
            rows = [r for r in db.query_local_invoices(inv_id.split("_")[0], "purchase") + db.query_local_invoices(inv_id.split("_")[0], "sold") if r["id"] == inv_id]
            if not rows:
                continue
            r = rows[0]
            target_dir = os.path.join(DATA_DIR, "xml_cache", r["company_mst"])
            xml_path = gdt_client.download_xml_to_dir(
                nbmst=r["nbmst"],
                khmshdon=r["khmshdon"],
                khhdon=r["khhdon"],
                shdon=r["shdon"],
                output_dir=target_dir,
                filename_prefix=f"{r['nbmst']}_{r['khhdon']}_{r['shdon']}",
            )
            if xml_path and os.path.exists(xml_path):
                parsed = parse_invoice_xml(xml_path)
                db.mark_xml_downloaded(
                    inv_id=inv_id,
                    xml_path=xml_path,
                    lookup_url=parsed.get("lookup_url"),
                    lookup_code=parsed.get("lookup_code"),
                    has_signature=bool(parsed.get("has_signature")),
                )
                out_zf.write(xml_path, os.path.basename(xml_path))

    mem_zip.seek(0)
    return StreamingResponse(
        mem_zip,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=HoaDonGoc_XML.zip"},
    )


@app.get("/api/gdt/export-excel")
def export_excel(company_mst: str, invoice_type: str = "purchase") -> FileResponse:
    rows = db.query_local_invoices(company_mst, invoice_type)
    xlsx_path = os.path.join(DATA_DIR, f"BangKe_{company_mst}_{invoice_type}.xlsx")
    db.export_excel(rows, xlsx_path)
    return FileResponse(
        xlsx_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=os.path.basename(xlsx_path),
    )


# --- Cổng Tờ khai & Giấy nộp tiền (dichvucong & thuedientu) ---
@app.get("/api/tax/captcha")
def get_tax_captcha(portal: str) -> Dict:
    try:
        img_data_url = tax_client.fetch_captcha_base64(portal)
        return {"portal": portal, "image": img_data_url}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/tax/login")
def login_tax(body: TaxLoginIn) -> Dict:
    try:
        res = tax_client.login(body.portal, body.username, body.password, body.captcha)
        if not res["ok"]:
            raise HTTPException(status_code=401, detail="Đăng nhập không thành công, vui lòng kiểm tra lại MST-ql, mật khẩu hoặc CAPTCHA.")
        return res
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/tax/sync")
def sync_tax(body: TaxSyncIn) -> Dict:
    try:
        items = tax_client.query_documents(body.portal, body.doc_type, body.date_from, body.date_to)
        return {"ok": True, "items": items}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
