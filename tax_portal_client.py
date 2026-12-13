import base64
from typing import Any, Dict, List
import requests


class TaxPortalClient:
    """
    Quản lý phiên Cookie cho 2 cổng Tờ khai & Giấy nộp tiền:
    - 'dvc': dichvucong.gdt.gov.vn (Hồ sơ nộp từ 01/07/2025)
    - 'etax': thuedientu.gdt.gov.vn (Hồ sơ trước 01/07/2025 & giai đoạn 07-12/2025 nộp trên Thuế điện tử)
    """

    PORTAL_URLS = {
        "dvc": "https://dichvucong.gdt.gov.vn",
        "etax": "https://thuedientu.gdt.gov.vn",
    }

    def __init__(self, timeout: int = 30) -> None:
        self.sessions: Dict[str, requests.Session] = {
            "dvc": self._new_session(),
            "etax": self._new_session(),
        }
        self.logged_in: Dict[str, bool] = {"dvc": False, "etax": False}
        self.timeout = timeout

    @staticmethod
    def _new_session() -> requests.Session:
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            }
        )
        return s

    def fetch_captcha_base64(self, portal: str) -> str:
        """Tải ảnh CAPTCHA từ cổng tương ứng và trả về dạng data URL base64 để hiển thị ngay trên web."""
        if portal not in self.PORTAL_URLS:
            raise ValueError("Cổng phải là 'dvc' hoặc 'etax'")
        sess = self.sessions[portal]
        base = self.PORTAL_URLS[portal]

        if portal == "dvc":
            # Khởi tạo cookie phiên trước khi lấy ảnh captcha
            sess.get(f"{base}/tthc/homelogin", timeout=self.timeout)
            resp = sess.get(f"{base}/tthc/captcha.png", timeout=self.timeout)
        else:
            sess.get(f"{base}/etaxnnt/Request", timeout=self.timeout)
            resp = sess.get(f"{base}/etaxnnt/servlet/ImageServlet", timeout=self.timeout)

        resp.raise_for_status()
        b64 = base64.b64encode(resp.content).decode("ascii")
        return f"data:image/png;base64,{b64}"

    def login(self, portal: str, username: str, password: str, captcha: str) -> Dict[str, Any]:
        """Đăng nhập trực tiếp giữ phiên Cookie trên máy chủ."""
        if portal not in self.PORTAL_URLS:
            raise ValueError("Cổng phải là 'dvc' hoặc 'etax'")
        sess = self.sessions[portal]
        base = self.PORTAL_URLS[portal]

        if portal == "dvc":
            resp = sess.post(
                f"{base}/tthc/login",
                data={"username": username.strip(), "password": password, "captcha": captcha.strip()},
                timeout=self.timeout,
                allow_redirects=True,
            )
            ok = resp.status_code == 200 and "homelogin" not in resp.url.lower()
        else:
            resp = sess.post(
                f"{base}/etaxnnt/Request",
                data={
                    "userName": username.strip(),
                    "password": password,
                    "captcha": captcha.strip(),
                    "action": "login",
                },
                timeout=self.timeout,
                allow_redirects=True,
            )
            ok = resp.status_code == 200 and "đăng xuất" in resp.text.lower()

        self.logged_in[portal] = ok
        return {"ok": ok, "portal": portal, "status_code": resp.status_code}

    def query_documents(self, portal: str, doc_type: str, date_from: str, date_to: str) -> List[Dict[str, Any]]:
        """Tra cứu danh sách Tờ khai / Giấy nộp tiền sau khi đã giữ phiên đăng nhập."""
        if not self.logged_in.get(portal):
            raise RuntimeError(f"Chưa đăng nhập vào cổng {portal} ({self.PORTAL_URLS[portal]}).")
        # Trả về khung dữ liệu chuẩn; tuỳ cấu trúc form từng loại tài khoản để bóc tách HTML/JSON cụ thể
        return []
