# Conference Badge Generator

A Flask app that generates and prints **100 × 62 mm landscape** PDF badges for
conference participants on a **Brother QL-800** label printer.

Each badge contains:

- **Name** — full-width at the top in **Bebas Neue**, adaptive font size
- **Role** and **Company** — right column in **Clarity City**, adaptive font size
- **QR code** (left column) encoding a vCard (name + email) for one-tap contact saving

Generated files are saved to `badges/` as `NNNN_firstname_lastname.pdf`
with a 4-digit auto-incrementing id, e.g. `0001_ion_meitoiu.pdf`.

---

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### macOS (Apple Silicon) — libusb

PyUSB needs `libusb` to talk to the printer over USB:

```bash
brew install libusb
```

On Apple Silicon (M1/M2/M3) Homebrew installs to `/opt/homebrew`. The app
patches `ctypes.util.find_library` at startup so PyUSB finds libusb there
automatically — no manual symlinks needed.

### Fonts

The badge uses two custom fonts. Place their TTF files in the `fonts/` directory:

| File | Font | Used for |
|------|------|----------|
| `fonts/BebasNeue-Regular.ttf` | Bebas Neue | Name (downloaded automatically) |
| `fonts/ClarityCity-Regular.ttf` | Clarity City | Role |
| `fonts/ClarityCity-Bold.ttf` | Clarity City Bold | Company |

**Bebas Neue** is fetched from Google Fonts on first setup (already included).
**Clarity City** is Adobe's corporate typeface — obtain it from Creative Cloud
or your internal font repository and drop the TTF files into `fonts/`.

If a font file is missing the app falls back to Helvetica gracefully.

---

## Run

```bash
python app.py
```

Open <http://127.0.0.1:5001> in your browser.

Fill in the participant's details. The live preview updates as you type — including
an adaptive QR code rendered by the server. Click **Generate PDF** to save the
badge, or **Print** to send it directly to the connected Brother QL-800.

---

## Badge layout

```
┌──────────────────────────────────────────┐
│         NAME  (Bebas Neue, 1/3 height)   │
│ ──────────────────────────────────────── │
│  [QR code]  │   Role  (Clarity City)     │
│  scan text  │   Company  (Clarity City)  │
└──────────────────────────────────────────┘
         100 × 62 mm landscape
```

- **Name** occupies the top third; font shrinks automatically for long names
- **QR code** (left, bottom two-thirds) encodes a vCard 3.0 for instant contact saving
- **Role / Company** (right column) also shrink to fit on one line each

---

## Printing

The app talks directly to the printer via USB using `brother_ql` + `pyusb`:

- Printer model: `QL-800` (override with env var `BADGE_PRINTER_MODEL`)
- Label type: `62` continuous roll (override with `BADGE_LABEL`, e.g. `62x100` for die-cut)
- Resolution: 300 dpi (`hq=True`; set `dpi_600=True` in code for 600 dpi black-only mode)
- Printer URI: auto-detected; override with `BADGE_PRINTER_ID` (e.g. `usb://0x04f9:0x209b`)

---

## Output naming

- 4-digit incremental id scanned from existing files in `badges/`
- Followed by slugified first + last name
- Example: `0007_maria_de_la_cruz.pdf`

---

## vCard format

```
BEGIN:VCARD
VERSION:3.0
N:Meitoiu;Ion;;;
FN:Ion Meitoiu
EMAIL;TYPE=INTERNET:ion@example.com
END:VCARD
```

Scanning with any modern phone camera (iOS / Android) opens the Add Contact sheet.

---

## Project layout

```
Badge printers/
├── app.py                  # Flask routes, PDF rendering, print support
├── requirements.txt
├── fonts/
│   ├── BebasNeue-Regular.ttf
│   ├── ClarityCity-Regular.ttf   # add manually
│   └── ClarityCity-Bold.ttf      # add manually
├── templates/
│   └── index.html          # Form + live badge preview
└── badges/                 # Generated PDFs (created on first run)
```
