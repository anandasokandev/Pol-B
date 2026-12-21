"""Local offline OCR and PDF text extraction for Indian PUC certificates."""

from __future__ import annotations

import io
import re
from datetime import datetime

import numpy as np
from PIL import Image
from pypdf import PdfReader

_OCR_ENGINE = None


def _get_ocr_engine():
    """Lazy-load RapidOCR ONNX engine once per worker process."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _ocr_image_bytes(image_bytes: bytes) -> str:
    """Run local RapidOCR on raw image bytes and return joined text lines."""
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img_array = np.array(image)
    engine = _get_ocr_engine()
    result, _ = engine(img_array)
    if not result:
        return ""
    lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
    return "\n".join(lines)


def extract_text_from_certificate(filename: str, content: bytes) -> str:
    """Extract text from an uploaded PUC certificate image or PDF."""
    lower_name = (filename or "").lower()
    is_pdf = lower_name.endswith(".pdf") or content[:5] == b"%PDF-"

    if is_pdf:
        reader = PdfReader(io.BytesIO(content))
        text_parts: list[str] = []
        for page in reader.pages:
            page_text = (page.extract_text() or "").strip()
            if page_text:
                text_parts.append(page_text)

        if text_parts:
            return "\n".join(text_parts)

        # Fallback for scanned PDFs containing embedded images
        ocr_parts: list[str] = []
        for page in reader.pages:
            for image_file in page.images:
                ocr_text = _ocr_image_bytes(image_file.data)
                if ocr_text:
                    ocr_parts.append(ocr_text)
        return "\n".join(ocr_parts)

    return _ocr_image_bytes(content)


def _normalize_date(raw_date: str) -> str | None:
    """Convert common Indian date formats to YYYY-MM-DD."""
    cleaned = re.sub(r"[\s./]+", "-", raw_date.strip()).strip("-")
    for fmt in ("%d-%m-%Y", "%d-%m-%y", "%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def parse_puc_certificate_text(text: str) -> dict:
    """Parse structured PUC fields from extracted certificate text."""
    upper = text.upper()

    # 1. RC Number (Indian registration plate e.g. KL 07 AB 1234 or KL07AB1234)
    rc_number: str | None = None
    rc_match = re.search(
        r"\b([A-Z]{2})\s*[-\s]?\s*(\d{1,2})\s*[-\s]?\s*([A-Z]{1,3})\s*[-\s]?\s*(\d{1,4})\b",
        upper,
    )
    if rc_match:
        p1, p2, p3, p4 = rc_match.groups()
        rc_number = f"{p1} {p2.zfill(2)} {p3} {p4}"

    # 2. BS Norm
    bs_norm: str | None = None
    if re.search(r"\b(?:BS|BHARAT\s*STAGE)[\s:-]*(?:VI|6)\b", upper):
        bs_norm = "BS VI"
    elif re.search(r"\b(?:BS|BHARAT\s*STAGE)[\s:-]*(?:IV|4)\b", upper):
        bs_norm = "BS IV"
    elif re.search(r"\b(?:BS|BHARAT\s*STAGE)[\s:-]*(?:III|3)\b", upper):
        bs_norm = "BS III"
    elif re.search(r"\b(?:BS|BHARAT\s*STAGE)[\s:-]*(?:II|2)\b", upper):
        bs_norm = "BS II"

    # 3. Vehicle Type
    vehicle_type: str | None = None
    if re.search(r"\b(TWO\s*WHEELER|2\s*WHEELER|2W|MOTOR\s*CYCLE|SCOOTER|MOPED)\b", upper):
        vehicle_type = "Two Wheeler"
    elif re.search(r"\b(THREE\s*WHEELER|3\s*WHEELER|3W|AUTO\s*RICKSHAW)\b", upper):
        vehicle_type = "Three Wheeler"
    elif re.search(r"\b(HEAVY\s*VEHICLE|HGV|HTV|TRUCK|BUS)\b", upper):
        vehicle_type = "Heavy Vehicle"
    elif re.search(r"\b(LIGHT\s*COMMERCIAL|LCV)\b", upper):
        vehicle_type = "Light Commercial Vehicle"
    elif re.search(r"\b(CAR|LMV|4\s*WHEELER|4W|MOTOR\s*CAR)\b", upper):
        vehicle_type = "Car / LMV"

    # 4. Fuel Type
    fuel_type: str | None = None
    if re.search(r"\b(PETROL|GASOLINE)\b", upper):
        fuel_type = "Petrol"
    elif re.search(r"\bDIESEL\b", upper):
        fuel_type = "Diesel"
    elif re.search(r"\bCNG\b", upper):
        fuel_type = "CNG"
    elif re.search(r"\bLPG\b", upper):
        fuel_type = "LPG"
    elif re.search(r"\bELECTRIC\b", upper):
        fuel_type = "Electric"

    # 5. Customer Name
    customer_name: str | None = None
    name_pattern = (
        r"(?:OWNER\s*NAME|CUSTOMER\s*NAME|NAME\s*OF\s*OWNER|NAME)"
        r"\s*[:\-]\s*([A-Za-z][A-Za-z. ]{1,50})"
    )
    name_match = re.search(name_pattern, text, flags=re.IGNORECASE)
    if name_match:
        candidate = " ".join(name_match.group(1).strip().split())
        if len(candidate) >= 2:
            customer_name = candidate.title()

    # 6. Phone Number (10-digit Indian mobile)
    customer_phone: str | None = None
    phone_match = re.search(r"(?<![A-Z0-9])(?:\+91[\s-]?)?([6-9]\d{9})\b", text)
    if phone_match:
        customer_phone = phone_match.group(1)

    # 7. Certificate Number (e.g. Certificate SL. No., PUCC No., Sl. No.)
    certificate_number: str | None = None
    cert_pattern = (
        r"(?:CERTIFICATE\s*(?:SL\.?|SERIAL)?\s*NO\.?|CERT\.?\s*(?:SL\.?)?\s*NO\.?"
        r"|PUCC\s*NO\.?|PUC\s*NO\.?|SL\.?\s*NO\.?)"
        r"[\s:;\-\n]*([A-Z0-9][A-Z0-9\-/]{3,35})"
    )
    cert_match = re.search(cert_pattern, upper)
    if cert_match:
        candidate = cert_match.group(1).strip("-/:")
        if candidate not in {"DATE", "TIME", "VEHICLE", "VALID", "STATUS", "FUEL"}:
            certificate_number = candidate

    # 8. Test Fee
    test_fee: float | None = None
    fee_match = re.search(
        r"(?:TEST\s*FEE|FEE|AMOUNT|TOTAL|RS\.?|₹)\s*[:\-]?\s*(\d{2,4}(?:\.\d{1,2})?)",
        upper,
    )
    if fee_match:
        try:
            test_fee = float(fee_match.group(1))
        except ValueError:
            test_fee = None

    # 9. Valid Until (e.g. Valid Upto, Valid Till, Valid Until, Validity)
    valid_until: str | None = None
    date_part = (
        r"(\d{1,2}[-/.\s]+(?:[A-Za-z]{3,9}|\d{1,2})[-/.\s]+\d{2,4}"
        r"|\d{4}[-/.\s]+\d{1,2}[-/.\s]+\d{1,2})"
    )
    valid_pattern = (
        r"(?:VALID\s*(?:UP\s*TO|UPTO|TILL|UNTIL)|VALIDITY(?:\s*(?:UP\s*TO|UPTO|TILL|UNTIL))?"
        r"|EXPIRY\s*DATE|NEXT\s*PUC\s*DUE)[\s:;\-\n]*" + date_part
    )
    valid_match = re.search(valid_pattern, text, flags=re.IGNORECASE)
    if valid_match:
        valid_until = _normalize_date(valid_match.group(1))

    # 10. Status
    status: str | None = None
    if re.search(r"\b(FAIL|FAILED|NON[\s-]*COMPLIANT)\b", upper):
        status = "Failed"
    elif re.search(r"\b(PASS|PASSED|COMPLIANT)\b", upper):
        status = "Passed"

    return {
        "rc_number": rc_number,
        "customer_name": customer_name,
        "customer_phone": customer_phone,
        "bs_norm": bs_norm,
        "vehicle_type": vehicle_type,
        "fuel_type": fuel_type,
        "certificate_number": certificate_number,
        "test_fee": test_fee,
        "valid_until": valid_until,
        "status": status,
        "raw_text": text[:1500],
    }
