from decimal import Decimal
from io import BytesIO

import xlwt
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook

from fleet.models import Car

from .models import FuelLog
from .services import process_excel


def xlsx(rows, name="fuel.xlsx"):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    buf = BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(name, buf.getvalue())


def xls(rows, name="fuel.xls"):
    wb = xlwt.Workbook()
    sheet = wb.add_sheet("Sheet1")
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            sheet.write(r, c, value)
    buf = BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(name, buf.getvalue())


HEADER = ["plate_number", "liters", "price", "odometer", "station"]


class FuelExcelImportTests(TestCase):
    def setUp(self):
        self.car = Car.objects.create(plate_number="ABC-1", brand="Toyota", vehicle_type="Sedan", year=2024, status="available")
        self.numeric_plate_car = Car.objects.create(plate_number="1234", brand="Toyota", vehicle_type="Sedan", year=2024, status="available")

    def test_imports_valid_rows_and_reports_bad_ones(self):
        summary = process_excel(xlsx([
            HEADER,
            ["ABC-1", 40.5, 85.25, 12000, "Station A"],
            [None, None, None, None, None],  # blank row is skipped
            ["NOPE-9", 10, 20, 100, None],
            [1234, 30, 60, 5000, None],      # numeric plate from Excel
        ]))
        self.assertEqual(summary["created"], 2)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("Row 3", summary["errors"][0])
        self.assertIn("NOPE-9", summary["errors"][0])

        log = FuelLog.objects.get(car=self.car)
        self.assertEqual(log.liters, Decimal("40.50"))
        self.assertEqual(log.price, Decimal("85.25"))
        self.assertEqual(log.odometer, 12000)
        self.assertEqual(log.station, "Station A")
        self.assertEqual(FuelLog.objects.get(car=self.numeric_plate_car).station, "")

    def test_accepts_cost_column_instead_of_price(self):
        summary = process_excel(xlsx([["plate_number", "liters", "cost", "odometer"], ["ABC-1", 10, 20, 300]]))
        self.assertEqual(summary, {"created": 1, "errors": []})
        self.assertEqual(FuelLog.objects.get().price, Decimal("20.00"))

    def test_missing_columns(self):
        summary = process_excel(xlsx([["plate_number", "liters"], ["ABC-1", 10]]))
        self.assertEqual(summary["created"], 0)
        self.assertIn("Missing columns: price, odometer", summary["errors"][0])

    def test_empty_cells_are_errors_not_zero(self):
        summary = process_excel(xlsx([HEADER, ["ABC-1", None, 20, 300, None]]))
        self.assertEqual(summary["created"], 0)
        self.assertIn("Invalid liters", summary["errors"][0])

    def test_legacy_xls_file(self):
        summary = process_excel(xls([HEADER, ["ABC-1", 12, 24, 700, "Old"]]))
        self.assertEqual(summary, {"created": 1, "errors": []})

    def test_unreadable_file(self):
        summary = process_excel(SimpleUploadedFile("fuel.xlsx", b"not excel"))
        self.assertEqual(summary["created"], 0)
        self.assertIn("Failed to read Excel", summary["errors"][0])
