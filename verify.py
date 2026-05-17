"""Verify the badge app end-to-end (qrcode is stubbed since pip is blocked)."""
import sys
import types
from pathlib import Path
from PIL import Image, ImageDraw

# ---- Stub the qrcode module so app.py can import without it ----
class _StubQR:
    def __init__(self, *args, **kwargs):
        self._data = []
    def add_data(self, data): self._data.append(data)
    def make(self, fit=True): pass
    def make_image(self, fill_color="black", back_color="white"):
        # Return a 100x100 black-and-white placeholder so layout can be checked
        img = Image.new("RGB", (200, 200), back_color)
        d = ImageDraw.Draw(img)
        # Draw a simple QR-like grid for visual sanity
        for x in range(0, 200, 10):
            for y in range(0, 200, 10):
                if (x // 10 + y // 10) % 2 == 0:
                    d.rectangle([x, y, x + 9, y + 9], fill=fill_color)
        return img

stub = types.ModuleType("qrcode")
stub.QRCode = _StubQR
stub.constants = types.SimpleNamespace(ERROR_CORRECT_M=0)
sys.modules["qrcode"] = stub

# ---- Now import the app ----
sys.path.insert(0, str(Path(__file__).parent))
import app

# ---- 1. Pure-function checks ----
assert app.slugify("Ion Meitoiu") == "ion_meitoiu"
assert app.slugify("Maria  Elena De La Cruz") == "maria_elena_de_la_cruz"
assert app.slugify("José Ángel") == "jose_angel", app.slugify("José Ángel")
assert app.slugify("") == "unknown"
assert app.split_name("Ion Meitoiu") == ("Ion", "Meitoiu")
assert app.split_name("Madonna") == ("Madonna", "")
assert app.split_name("Maria Elena De La Cruz") == ("Maria", "Elena De La Cruz")

vcard = app.build_vcard("Ion Meitoiu", "ion@example.com")
assert "BEGIN:VCARD" in vcard
assert "VERSION:3.0" in vcard
assert "N:Meitoiu;Ion;;;" in vcard
assert "FN:Ion Meitoiu" in vcard
assert "EMAIL;TYPE=INTERNET:ion@example.com" in vcard
assert "END:VCARD" in vcard
print("✓ pure-function checks pass")


# ---- 2. PDF rendering ----
out_dir = Path(app.OUTPUT_DIR)
for p in out_dir.glob("*.pdf"): p.unlink()  # clean slate

pdf_path = out_dir / "test_badge.pdf"
app.create_badge_pdf(
    str(pdf_path),
    "Ion Meitoiu",
    "Software Engineer",  # role
    "Acme Corp.",
    "ion@example.com",
)
assert pdf_path.exists() and pdf_path.stat().st_size > 500
print(f"✓ PDF rendered ({pdf_path.stat().st_size} bytes)")

# Verify page dimensions via pypdfium2
import pypdfium2 as pdfium
doc = pdfium.PdfDocument(str(pdf_path))
page = doc[0]
w_pt, h_pt = page.get_width(), page.get_height()

# 62mm = 175.748 pt, 100mm = 283.464 pt
assert abs(w_pt - 62 * 72 / 25.4) < 0.5, f"width was {w_pt}"
assert abs(h_pt - 100 * 72 / 25.4) < 0.5, f"height was {h_pt}"
print(f"✓ page size correct: {w_pt:.2f} x {h_pt:.2f} pt (62 x 100 mm)")

pdf_path.unlink()

# ---- 3. Next-id logic across multiple files ----
for name in ["0001_alice.pdf", "0002_bob.pdf", "0017_zed.pdf", "ignore.pdf"]:
    (out_dir / name).write_bytes(b"%PDF-1.4\n")
assert app.get_next_id() == 18, app.get_next_id()
for p in out_dir.glob("*.pdf"): p.unlink()
assert app.get_next_id() == 1
print("✓ incremental id logic works")

# ---- 4. Flask end-to-end ----
client = app.app.test_client()

r = client.get("/")
assert r.status_code == 200 and b"Conference Badge Generator" in r.data
print("✓ GET / serves the form")

r = client.post("/api/generate", json={
    "first_name": "Ion", "last_name": "Meitoiu",
    "email": "ion@example.com",
    "role": "Software Engineer",
    "company": "Acme Corp.",
})
assert r.status_code == 200, r.data
data = r.get_json()
assert data["filename"] == "0001_ion_meitoiu.pdf", data
assert (out_dir / data["filename"]).exists()
print(f"✓ POST /api/generate → {data['filename']}")

# First-name-only participant
r = client.post("/api/generate", json={
    "first_name": "Madonna", "last_name": "",
    "email": "m@example.com", "role": "", "company": "",
})
data = r.get_json()
assert data["filename"] == "0002_madonna.pdf", data
print(f"✓ first-name-only participant → {data['filename']}")

# Accented name
r = client.post("/api/generate", json={
    "first_name": "José Ángel", "last_name": "Pérez",
    "email": "jose@example.com",
    "role": "Designer", "company": "Studio",
})
data = r.get_json()
assert data["filename"] == "0003_jose_angel_perez.pdf", data
print(f"✓ accented name → {data['filename']}")

# Missing required field
r = client.post("/api/generate", json={"first_name": "", "last_name": "", "email": "x@y.com"})
assert r.status_code == 400
print("✓ missing name returns 400")

# Serve a generated badge
r = client.get("/badges/0001_ion_meitoiu.pdf")
assert r.status_code == 200 and r.data.startswith(b"%PDF")
print("✓ GET /badges/<file> serves the PDF")

# Cleanup
for p in out_dir.glob("*.pdf"): p.unlink()

print("\nAll checks passed ✓")
