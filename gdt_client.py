import io
import os
import time
import zipfile
from datetime import datetime, timedelta
from typing import Any, Dict, Generator, List, Optional, Tuple

import requests


class GdtAuthError(Exception):
    pass


class GdtClient:
    """Client kết nối cổng Hoá đơn điện tử Tổng cục Thuế (hoadondientu.gdt.gov.vn)."""

    CANDIDATE_BASE_URLS = [
        "https://hoadondientu.gdt.gov.vn/api",
        "https://hoadondientu.gdt.gov.vn:30000",
        "https://hoadondientu.gdt.gov.vn/sfe",
    ]

    def __init__(self, timeout: int = 30) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
                "Origin": "https://hoadondientu.gdt.gov.vn",
                "Referer": "https://hoadondientu.gdt.gov.vn/",
            }
        )
        self.timeout = timeout
        self.base_url = self.CANDIDATE_BASE_URLS[0]
        self.token: Optional[str] = None

    def _request(self, method: str, path: str, max_retries: int = 3, **kwargs: Any) -> requests.Response:
        url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        headers = kwargs.pop("headers", {})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        for attempt in range(max_retries):
            try:
                resp = self.session.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
                if resp.status_code == 401:
                    raise GdtAuthError("Phiên đăng nhập đã hết hạn hoặc sai thông tin (401).")
                if resp.status_code == 403:
                    detail = resp.text.strip()[:250]
                    raise GdtAuthError(f"Bị từ chối truy cập (403) tại {url}: {detail}")
                if resp.status_code in (429, 500, 502, 503, 504):
                    time.sleep(1.5 * (2 ** attempt))
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"Lỗi {resp.status_code}: {resp.text.strip()[:250]}")
                return resp
            except GdtAuthError:
                raise
            except requests.RequestException:
                if attempt == max_retries - 1:
                    raise
                time.sleep(1.5 * (2 ** attempt))

        raise RuntimeError(f"Không thể kết nối tới {url}")

    def fetch_captcha(self) -> Tuple[str, str]:
        """Khởi tạo cookie trang chủ và lấy CAPTCHA từ endpoint hợp lệ."""
        try:
            self.session.get("https://hoadondientu.gdt.gov.vn/", timeout=10)
        except Exception:
            pass

        last_err: Optional[Exception] = None
        for candidate in self.CANDIDATE_BASE_URLS:
            try:
                url = f"{candidate.rstrip('/')}/captcha"
                resp = self.session.get(url, timeout=15)
                if resp.status_code == 200:
                    data = resp.json()
                    if "key" in data and "content" in data:
                        self.base_url = candidate
                        return data["key"], data["content"]
            except Exception as exc:
                last_err = exc
                continue
        raise RuntimeError(f"Không lấy được CAPTCHA từ cổng thuế: {last_err}")

    def login(self, username: str, password: str, ckey: str, cvalue: str) -> str:
        payload = {
            "ckey": ckey,
            "cvalue": cvalue.strip(),
            "username": username.strip(),
            "password": password,
        }
        resp = self._request("POST", "security-taxpayer/authenticate", json=payload)
        data = resp.json()
        token = data.get("token")
        if not token:
            raise GdtAuthError(f"Đăng nhập thất bại: {data}")
        self.token = token
        return token

    @staticmethod
    def iter_date_chunks(
        start_date: datetime, end_date: datetime, chunk_days: int = 30
    ) -> Generator[Tuple[datetime, datetime], None, None]:
        current = start_date
        while current <= end_date:
            chunk_end = min(current + timedelta(days=chunk_days - 1), end_date)
            yield current, chunk_end
            current = chunk_end + timedelta(days=1)

    def query_invoices(
        self,
        invoice_type: str,
        start_date: datetime,
        end_date: datetime,
        ttxly_list: Optional[List[int]] = None,
        page_size: int = 50,
    ) -> List[Dict[str, Any]]:
        if invoice_type not in ("purchase", "sold"):
            raise ValueError("invoice_type phải là 'purchase' hoặc 'sold'")

        if ttxly_list is None:
            ttxly_list = [5, 6, 8]

        endpoint = f"query/invoices/{invoice_type}"
        all_items: List[Dict[str, Any]] = []

        for d_from, d_to in self.iter_date_chunks(start_date, end_date, chunk_days=30):
            from_str = d_from.strftime("%d/%m/%Y") + "T00:00:00"
            to_str = d_to.strftime("%d/%m/%Y") + "T23:59:59"

            for ttxly in ttxly_list:
                state: Optional[str] = None
                while True:
                    search_query = f"tdlap=ge={from_str};tdlap=le={to_str};ttxly=={ttxly}"
                    params: Dict[str, Any] = {
                        "sort": "tdlap:desc,khhdon:asc,shdon:desc",
                        "size": page_size,
                        "search": search_query,
                    }
                    if state:
                        params["state"] = state

                    resp = self._request("GET", endpoint, params=params)
                    payload = resp.json()
                    datas = payload.get("datas") or []
                    all_items.extend(datas)

                    state = payload.get("state")
                    if not state or len(datas) < page_size:
                        break
                    time.sleep(0.4)
                time.sleep(0.4)

        return all_items

    def download_xml_to_dir(
        self,
        nbmst: str,
        khmshdon: str,
        khhdon: str,
        shdon: str,
        output_dir: str,
        filename_prefix: Optional[str] = None,
    ) -> Optional[str]:
        params = {
            "nbmst": nbmst,
            "khhdon": khhdon,
            "shdon": shdon,
            "khmshdon": khmshdon,
        }
        resp = self._request("GET", "query/invoices/export-xml", params=params)
        os.makedirs(output_dir, exist_ok=True)

        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            xml_names = [n for n in zf.namelist() if n.lower().endswith(".xml")]
            if not xml_names:
                return None
            target_name = f"{filename_prefix}.xml" if filename_prefix else os.path.basename(xml_names[0])
            dest_path = os.path.join(output_dir, target_name)
            with zf.open(xml_names[0]) as src, open(dest_path, "wb") as dst:
                dst.write(src.read())
            return dest_path
