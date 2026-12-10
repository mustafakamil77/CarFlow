import io
from datetime import datetime
from typing import Dict, List
from django.db import transaction
from fleet.models import Car
from .models import FuelLog

REQUIRED_COLUMNS = ["plate_number", "liters", "price", "odometer"]


def _parse_row(row) -> Dict:
    errors: List[str] = []
    plate_val = row.get("plate_number")
    if isinstance(plate_val, float) and plate_val.is_integer():
        plate_val = int(plate_val)
    plate = "" if plate_val is None else str(plate_val).strip()
    try:
        car = Car.objects.get(plate_number=plate)
    except Car.DoesNotExist:
        errors.append(f"Unknown plate_number: {plate}")
        car = None
    # FuelLog لا يحتوي حقلاً للتاريخ؛ نستخدم created_at تلقائياً
    try:
        liters = float(row.get("liters"))
    except Exception:
        errors.append(f"Invalid liters: {row.get('liters')}")
        liters = None
    # قبول price أو cost كاسم عمود للسعر
    price_val = row.get("price")
    if price_val is None:
        price_val = row.get("cost")
    try:
        price = float(price_val)
    except Exception:
        errors.append(f"Invalid price: {price_val}")
        price = None
    try:
        odometer = int(row.get("odometer"))
    except Exception:
        errors.append(f"Invalid odometer: {row.get('odometer')}")
        odometer = None
    return {
        "car": car,
        "liters": liters,
        "price": price,
        "odometer": odometer,
        "station": "" if row.get("station") is None else str(row.get("station")).strip(),
        "errors": errors,
    }


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _read_sheet(uploaded_file):
    """Return (header, [(row_number, {column: value}), ...]) for the first
    sheet. Fully blank rows are skipped; row_number counts data rows from 1."""
    content = uploaded_file.read()
    name = (getattr(uploaded_file, "name", "") or "").lower()
    if name.endswith(".xls"):
        import xlrd

        sheet = xlrd.open_workbook(file_contents=content).sheet_by_index(0)
        rows = [sheet.row_values(i) for i in range(sheet.nrows)]
    else:
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            rows = [list(r) for r in workbook.worksheets[0].iter_rows(values_only=True)]
        finally:
            workbook.close()
    if not rows:
        return [], []
    header = ["" if h is None else str(h).strip() for h in rows[0]]
    records = []
    for number, values in enumerate(rows[1:], start=1):
        if all(_is_blank(v) for v in values):
            continue
        row = {col: (None if _is_blank(v) else v) for col, v in zip(header, values) if col}
        records.append((number, row))
    return header, records


def process_excel(uploaded_file) -> Dict:
    summary = {"created": 0, "errors": []}
    try:
        columns, records = _read_sheet(uploaded_file)
    except Exception as e:
        summary["errors"].append(f"Failed to read Excel: {e}")
        return summary
    # دعم أعمدة قديمة: إذا كان 'cost' موجوداً ولم توجد 'price' نسمح بالمتابعة
    present = set(columns)
    missing = [c for c in REQUIRED_COLUMNS if c not in present and not (c == "price" and "cost" in present)]
    if missing:
        summary["errors"].append(f"Missing columns: {', '.join(missing)}")
        return summary
    to_create = []
    for number, row in records:
        parsed = _parse_row(row)
        if parsed["errors"] or not all([parsed["car"], parsed["liters"], parsed["price"], parsed["odometer"]]):
            summary["errors"].append(f"Row {number}: " + "; ".join(parsed["errors"]))
            continue
        record = FuelLog(
            car=parsed["car"],
            liters=parsed["liters"],
            price=parsed["price"],
            odometer=parsed["odometer"],
            station=parsed["station"],
        )
        to_create.append(record)
    if not to_create:
        return summary
    try:
        with transaction.atomic():
            FuelLog.objects.bulk_create(to_create, ignore_conflicts=True)
        summary["created"] = len(to_create)
    except Exception as e:
        summary["errors"].append(f"Bulk insert failed: {e}")
    return summary
