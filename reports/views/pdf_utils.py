import os
import logging
from django.conf import settings
from django.utils.html import escape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import Paragraph
import arabic_reshaper
from bidi.algorithm import get_display
logger = logging.getLogger(__name__)


class ArabicPdfFontConfigurationError(RuntimeError):
    pass


def ar(text):
    text = "" if text is None else str(text)
    if not text:
        return ""
    if arabic_reshaper and get_display:
        try:
            return get_display(arabic_reshaper.reshape(text))
        except Exception:
            logger.exception("Failed to reshape Arabic text for PDF rendering")
            return text
    return text


def _rtl_text(value):
    text = "" if value is None else str(value)
    if not text:
        return ""
    return ar(text)


def _canvas_rtl_text(value):
    return ar(value)


def _wrap_rtl_text_lines(value, style, max_width):
    raw = "" if value is None else str(value)
    normalized = raw.replace("<br/>", "\n").replace("<br />", "\n")
    if not normalized:
        return []

    wrapped_lines = []
    for block in normalized.splitlines():
        stripped = block.strip()
        if not stripped:
            wrapped_lines.append("")
            continue

        words = stripped.split()
        current_words = []
        for word in words:
            candidate = " ".join(current_words + [word]) if current_words else word
            candidate_width = pdfmetrics.stringWidth(ar(candidate), style.fontName, style.fontSize)
            if current_words and candidate_width > max_width:
                wrapped_lines.append(ar(" ".join(current_words)))
                current_words = [word]
            else:
                current_words.append(word)

        if current_words:
            wrapped_lines.append(ar(" ".join(current_words)))

    return wrapped_lines


def _rtl_paragraph(value, style, max_width=None):
    raw = "" if value is None else str(value)
    if not raw:
        return Paragraph("", style)
    if max_width:
        shaped_lines = _wrap_rtl_text_lines(raw, style, max_width)
    else:
        normalized = raw.replace("<br/>", "\n").replace("<br />", "\n")
        shaped_lines = [ar(line) if line else "" for line in normalized.splitlines()]
    return Paragraph("<br/>".join(escape(line) for line in shaped_lines), style)


def _rtl_table_matrix(rows):
    return [list(reversed(row)) for row in rows]


def _rtl_col_widths(widths):
    return list(reversed(widths))


def _get_pdf_font_family():
    project_fonts_dir = os.path.join(settings.BASE_DIR, "fonts")
    candidates = [
        {
            "family": "noto_naskh_arabic_project",
            "regular": os.path.join(project_fonts_dir, "NotoNaskhArabic-Regular.ttf"),
            "bold": os.path.join(project_fonts_dir, "NotoNaskhArabic-Bold.ttf"),
            "italic": os.path.join(project_fonts_dir, "NotoNaskhArabic-Regular.ttf"),
            "boldItalic": os.path.join(project_fonts_dir, "NotoNaskhArabic-Bold.ttf"),
        },
        {
            "family": "tahoma",
            "regular": r"C:\Windows\Fonts\tahoma.ttf",
            "bold": r"C:\Windows\Fonts\tahomabd.ttf",
            "italic": r"C:\Windows\Fonts\tahoma.ttf",
            "boldItalic": r"C:\Windows\Fonts\tahomabd.ttf",
        },
        {
            "family": "arial",
            "regular": r"C:\Windows\Fonts\arial.ttf",
            "bold": r"C:\Windows\Fonts\arialbd.ttf",
            "italic": r"C:\Windows\Fonts\ariali.ttf",
            "boldItalic": r"C:\Windows\Fonts\arialbi.ttf",
        },
        {
            "family": "dejavu",
            "regular": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "bold": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "italic": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
            "boldItalic": "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
        },
        {
            "family": "liberation",
            "regular": "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "bold": "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            "italic": "/usr/share/fonts/truetype/liberation2/LiberationSans-Italic.ttf",
            "boldItalic": "/usr/share/fonts/truetype/liberation2/LiberationSans-BoldItalic.ttf",
        },
    ]

    for family in candidates:
        try:
            regular_path = family["regular"]
            bold_path = family["bold"]
            italic_path = family["italic"]
            bold_italic_path = family["boldItalic"]
            if not all(os.path.exists(p) for p in [regular_path, bold_path, italic_path, bold_italic_path]):
                continue

            family_name = f"carflow_pdf_{family['family']}"
            regular_name = f"{family_name}_regular"
            bold_name = f"{family_name}_bold"
            italic_name = f"{family_name}_italic"
            bold_italic_name = f"{family_name}_bold_italic"

            registrations = [
                (regular_name, regular_path),
                (bold_name, bold_path),
                (italic_name, italic_path),
                (bold_italic_name, bold_italic_path),
            ]
            for font_name, path in registrations:
                if font_name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(font_name, path))

            registerFontFamily(
                family_name,
                normal=regular_name,
                bold=bold_name,
                italic=italic_name,
                boldItalic=bold_italic_name,
            )

            return {
                "family": family_name,
                "regular": regular_name,
                "bold": bold_name,
                "italic": italic_name,
                "boldItalic": bold_italic_name,
            }
        except Exception:
            logger.exception("Failed to register Arabic PDF font family", extra={"font_family": family.get("family")})
            continue

    logger.error("Arabic PDF fonts are not configured on this server; PDF generation was aborted.")
    raise ArabicPdfFontConfigurationError(
        "Arabic PDF fonts are not configured. Install an Arabic-capable font family with regular, bold, italic, and bold-italic variants."
    )
