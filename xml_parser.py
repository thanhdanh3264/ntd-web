import re
import xml.etree.ElementTree as ET
from typing import Dict, Optional


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _find_text(root: ET.Element, path_parts: tuple) -> str:
    current = root
    for part in path_parts:
        found = None
        for child in current:
            if _strip_ns(child.tag) == part:
                found = child
                break
        if found is None:
            return ""
        current = found
    return (current.text or "").strip()


def parse_invoice_xml(xml_path: str) -> Dict[str, Optional[str]]:
    """Đọc tệp XML hoá đơn điện tử (chuẩn TT78) để kiểm tra chữ ký số và trích xuất link/mã tra cứu."""
    tree = ET.parse(xml_path)
    root = tree.getroot()

    has_signature = any(_strip_ns(el.tag) in ("Signature", "DSCKS") for el in root.iter())
    lookup_url: Optional[str] = None
    lookup_code: Optional[str] = None
    url_pattern = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)

    for elem in root.iter():
        if _strip_ns(elem.tag) == "TTin":
            field_name = ""
            field_val = ""
            for child in elem:
                tag = _strip_ns(child.tag)
                if tag == "TTruong":
                    field_name = (child.text or "").strip().lower()
                elif tag == "DLieu":
                    field_val = (child.text or "").strip()

            if not field_val:
                continue

            norm_name = field_name.replace(" ", "")

            if not lookup_url and (
                "link" in field_name
                or "url" in field_name
                or "portal" in field_name
                or "tracuu" in norm_name
                or "tracứu" in norm_name
            ):
                m = url_pattern.search(field_val)
                if m:
                    lookup_url = m.group(0)

            if not lookup_code and not url_pattern.search(field_val) and (
                "matracuu" in norm_name
                or "mãtracứu" in norm_name
                or "manhan" in norm_name
                or "mãnhận" in norm_name
                or "mabimat" in norm_name
                or "mãbímật" in norm_name
                or "secret" in norm_name
                or ("ma" in field_name.split() and "tra" in field_name.split())
                or ("mã" in field_name.split() and "tra" in field_name.split())
            ):
                lookup_code = field_val

    if not lookup_url:
        for elem in root.iter():
            text = (elem.text or "").strip()
            if "http" in text and "w3.org" not in text and "gdt.gov.vn" not in text:
                m = url_pattern.search(text)
                if m:
                    lookup_url = m.group(0)
                    break

    return {
        "nbmst": _find_text(root, ("DLHDon", "NDHDon", "NBan", "MST")),
        "nbten": _find_text(root, ("DLHDon", "NDHDon", "NBan", "Ten")),
        "khhdon": _find_text(root, ("DLHDon", "TTChung", "KHHDon")),
        "shdon": _find_text(root, ("DLHDon", "TTChung", "SHDon")),
        "has_signature": has_signature,
        "lookup_url": lookup_url,
        "lookup_code": lookup_code,
    }
