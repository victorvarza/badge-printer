"""
Conference Badge Generator
--------------------------
Flask app that produces 96 x 62 mm landscape PDF badges for a Brother QL-800 label printer.
Each badge contains the participant's name, role, company and a QR code
that encodes a vCard with name + email.

Files are saved as `NNNN_firstname_lastname.pdf` with an auto-incrementing id.

Environment variables (all optional):
  BADGE_PRINTER_MODEL   Brother printer model, default "QL-800"
  BADGE_PRINTER_ID      Printer URI, e.g. "usb://0x04f9:0x209b"; auto-detected if empty
  BADGE_LABEL           Label identifier, default "62" (continuous 62mm tape)
                        Use "62x100" if you have die-cut DK-11241 labels
"""

import base64
import io
import os
import re
import sys

# On Apple Silicon, Homebrew installs libusb to /opt/homebrew/lib but PyUSB's
# find_library('usb-1.0') only checks /usr/local/lib and returns None.
# Patch ctypes.util.find_library before PyUSB is first imported so it finds it.
if sys.platform == "darwin":
    import ctypes.util as _cu
    _orig_find = _cu.find_library
    def _patched_find(name):
        if name in ("usb-1.0", "usb"):
            for _p in ("/opt/homebrew/lib/libusb-1.0.dylib",
                       "/usr/local/lib/libusb-1.0.dylib"):
                if os.path.exists(_p):
                    return _p
        return _orig_find(name)
    _cu.find_library = _patched_find

# brother_ql uses PIL.Image.ANTIALIAS which was removed in Pillow 10+
import PIL.Image
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

import qrcode
from flask import Flask, jsonify, render_template, request, send_from_directory
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "badges")
FONTS_DIR = os.path.join(BASE_DIR, "fonts")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Font registration
# ---------------------------------------------------------------------------

def _register_font(name: str, filename: str, fallback: str) -> str:
    """Register a TTF font and return the name to use; falls back if file missing."""
    path = os.path.join(FONTS_DIR, filename)
    if os.path.exists(path):
        pdfmetrics.registerFont(TTFont(name, path))
        return name
    return fallback

FONT_DISPLAY = _register_font("BebasNeue", "BebasNeue-Regular.ttf", "Helvetica-Bold")
FONT_BODY    = _register_font("ClarityCity", "ClarityCity-Regular.ttf", "Helvetica")
FONT_BODY_BD = _register_font("ClarityCity-Bold", "ClarityCity-Bold.ttf", "Helvetica-Bold")

PRINTER_MODEL = os.environ.get("BADGE_PRINTER_MODEL", "QL-800")
PRINTER_IDENTIFIER = os.environ.get("BADGE_PRINTER_ID", "")
LABEL_TYPE = os.environ.get("BADGE_LABEL", "62")

PAGE_WIDTH = 96 * mm
PAGE_HEIGHT = 62 * mm

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slugify(text: str) -> str:
    import unicodedata
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[-\s]+", "_", text)
    return text or "unknown"


def split_name(full_name: str):
    parts = full_name.strip().split(maxsplit=1)
    first = parts[0] if parts else ""
    rest = parts[1] if len(parts) > 1 else ""
    return first, rest


def get_next_id() -> int:
    max_id = 0
    pattern = re.compile(r"^(\d{4})_")
    for filename in os.listdir(OUTPUT_DIR):
        match = pattern.match(filename)
        if match:
            max_id = max(max_id, int(match.group(1)))
    return max_id + 1


def build_vcard(name: str, email: str) -> str:
    first, last = split_name(name)
    return (
        "BEGIN:VCARD\r\n"
        "VERSION:3.0\r\n"
        f"N:{last};{first};;;\r\n"
        f"FN:{name}\r\n"
        f"EMAIL;TYPE=INTERNET:{email}\r\n"
        "END:VCARD\r\n"
    )


def make_qr_image(data: str):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def fit_font_size(c, text: str, font_name: str,
                  max_width: float, max_size: float, min_size: float = 6) -> float:
    size = max_size
    while size >= min_size:
        if c.stringWidth(text, font_name, size) <= max_width:
            return size
        size -= 0.5
    return min_size


# ---------------------------------------------------------------------------
# Badge rendering
# ---------------------------------------------------------------------------

def _draw_badge(c, name: str, role: str, company: str, email: str) -> None:
    """Draw one badge page onto an already-open canvas (landscape 96x62 mm)."""
    margin = 4 * mm
    inner_width = PAGE_WIDTH - 2 * margin
    cx = PAGE_WIDTH / 2

    # ---- Name — top 1/3 of badge (~21 mm), Bebas Neue, adaptive size ----
    sep_y = PAGE_HEIGHT - (PAGE_HEIGHT / 3)    # 41.3 mm from bottom
    name_size = fit_font_size(c, name, FONT_DISPLAY, inner_width, 32)
    c.setFont(FONT_DISPLAY, name_size)
    c.setFillGray(0)
    c.drawCentredString(cx, sep_y + (PAGE_HEIGHT - sep_y) / 2 - 1 * mm, name)


    # ---- Bottom 2/3: QR left | role + company right ----
    v_div_x = 42 * mm
    right_start = 44 * mm
    qr_size = 30 * mm
    left_cx = (margin + v_div_x) / 2                               # 23 mm
    right_cx = (right_start + PAGE_WIDTH - margin) / 2             # 70 mm
    inner_right = PAGE_WIDTH - margin - right_start                 # 52 mm
    bottom_cx_y = (margin + sep_y) / 2                             # centre of bottom section

    # QR code (vertically centred in bottom section)
    vcard = build_vcard(name, email)
    qr_img = make_qr_image(vcard)
    qr_x = left_cx - qr_size / 2
    qr_y = (margin + sep_y - qr_size) / 2
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    buf.seek(0)
    c.drawImage(
        ImageReader(buf), qr_x, qr_y, width=qr_size, height=qr_size,
        preserveAspectRatio=True, mask="auto",
    )
    c.setFont(FONT_BODY, 6)
    c.setFillGray(0.4)
    c.drawCentredString(left_cx, margin, "Scan to save contact")


    # Role (Clarity City Regular)
    if role:
        role_size = fit_font_size(c, role, FONT_BODY, inner_right, 17)
        c.setFont(FONT_BODY, role_size)
        c.setFillGray(0.2)
        c.drawCentredString(right_cx, bottom_cx_y + 5 * mm, role)

    # Company (Clarity City Bold)
    if company:
        comp_size = fit_font_size(c, company, FONT_BODY_BD, inner_right, 19)
        c.setFont(FONT_BODY_BD, comp_size)
        c.setFillGray(0)
        c.drawCentredString(right_cx, bottom_cx_y - 5 * mm, company)


def create_badge_pdf(dest, name: str, role: str, company: str, email: str) -> None:
    """Render a single badge to `dest` (file path or file-like object)."""
    c = canvas.Canvas(dest, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    c.setTitle(f"Badge - {name}")
    _draw_badge(c, name, role, company, email)
    c.showPage()
    c.save()


def create_badge_pdf_bytes(name: str, role: str, company: str, email: str) -> bytes:
    buf = io.BytesIO()
    create_badge_pdf(buf, name, role, company, email)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Print support
# ---------------------------------------------------------------------------

def pdf_bytes_to_pil(pdf_bytes: bytes, dpi: int = 300):
    """Convert the first PDF page to a PIL Image via pypdfium2."""
    import pypdfium2 as pdfium  # lazy import — optional dependency
    doc = pdfium.PdfDocument(pdf_bytes)
    page = doc[0]
    bitmap = page.render(scale=dpi / 72.0)
    return bitmap.to_pil()


def _clean_usb_id(identifier: str) -> str:
    """Strip serial-number suffix from a USB identifier.

    brother_ql sometimes returns 'usb://0x04f9:0x209b_<serial>' but then
    fails to parse the serial back as hex. Keep only vid:pid.
    """
    m = re.match(r"(usb://0x[0-9a-fA-F]+:0x[0-9a-fA-F]+)", identifier)
    return m.group(1) if m else identifier


def discover_printers():
    """Return list of detected Brother QL printer identifiers (strings)."""
    try:
        from brother_ql.backends.helpers import discover
        raw = discover(backend_identifier="pyusb")
        result = []
        for item in raw:
            identifier = item.get("identifier") if isinstance(item, dict) else str(item)
            result.append(_clean_usb_id(identifier))
        return result
    except Exception:
        return []


def print_badge(pil_img, printer_id: str = None) -> None:
    """Send a PIL image to the configured Brother QL printer."""
    from brother_ql.raster import BrotherQLRaster
    from brother_ql.conversion import convert
    from brother_ql.backends.helpers import send

    pid = printer_id or PRINTER_IDENTIFIER
    if not pid:
        printers = discover_printers()
        if not printers:
            raise RuntimeError(
                "No Brother QL printer detected. Check USB connection and permissions."
            )
        pid = printers[0]

    qlr = BrotherQLRaster(PRINTER_MODEL)
    convert(
        qlr=qlr, images=[pil_img], label=LABEL_TYPE,
        rotate="90", threshold=70.0, dither=False, compress=False,
        red=False, dpi_600=False, hq=True, cut=True,
    )
    send(
        instructions=qlr.data, printer_identifier=pid,
        backend_identifier="pyusb", blocking=True,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/preview-qr", methods=["POST"])
def api_preview_qr():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    if not name and not email:
        return jsonify({"qr": None})
    vcard = build_vcard(name or "Unknown", email or "unknown@example.com")
    img = make_qr_image(vcard)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return jsonify({"qr": f"data:image/png;base64,{b64}"})


def _parse_badge_data(data: dict):
    """Extract and validate badge fields from a request payload dict."""
    name = (data.get("name") or "").strip()
    return {
        "name": name,
        "email": (data.get("email") or "").strip(),
        "role": (data.get("role") or "").strip(),
        "company": (data.get("company") or "").strip(),
    }


@app.route("/api/generate", methods=["POST"])
def api_generate():
    fields = _parse_badge_data(request.get_json(silent=True) or {})

    if not fields["name"]:
        return jsonify({"error": "Name is required."}), 400
    if not fields["email"]:
        return jsonify({"error": "Email is required."}), 400

    badge_id = get_next_id()
    filename = f"{badge_id:04d}_{slugify(fields['name'])}.pdf"
    path = os.path.join(OUTPUT_DIR, filename)

    create_badge_pdf(path, fields["name"], fields["role"], fields["company"], fields["email"])

    return jsonify({"filename": filename, "url": f"/badges/{filename}", "id": badge_id})


@app.route("/api/print", methods=["POST"])
def api_print():
    fields = _parse_badge_data(request.get_json(silent=True) or {})

    if not fields["name"]:
        return jsonify({"error": "Name is required."}), 400

    try:
        pdf_bytes = create_badge_pdf_bytes(
            fields["name"], fields["role"], fields["company"], fields["email"]
        )
        pil_img = pdf_bytes_to_pil(pdf_bytes)
        print_badge(pil_img)
        return jsonify({"status": "printed", "name": fields["name"]})
    except ImportError as exc:
        return jsonify({
            "error": f"Printing support not installed: {exc}. "
                     "Run: pip install pypdfium2 brother_ql pyusb"
        }), 503
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        return jsonify({"error": f"Print failed: {exc}"}), 500


@app.route("/api/printers", methods=["GET"])
def api_printers():
    try:
        printers = discover_printers()
        return jsonify({"printers": printers})
    except ImportError:
        return jsonify({"printers": [], "note": "brother_ql not installed"})


@app.route("/badges/<path:filename>")
def serve_badge(filename):
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=False)


@app.route("/api/badges", methods=["GET"])
def list_badges():
    files = sorted(
        (fn for fn in os.listdir(OUTPUT_DIR) if fn.lower().endswith(".pdf")),
        reverse=True,
    )
    return jsonify({"badges": files})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=True)