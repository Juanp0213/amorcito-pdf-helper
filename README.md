# amorcito-pdf-helper

Converts bank statement PDFs (or page images: PNG, JPG, TIFF) into Excel (`.xlsx`) and CSV, **100% offline**.
Built for statements whose pages are images (text you cannot select), such as
Bancolombia savings-account statements. Pages that do contain text are read directly, without OCR.

- Nothing leaves your computer. The program blocks all network access when it starts.
- Statement contents are never printed, logged or saved anywhere except the output files you ask for.
- Values are never "fixed". If a number does not add up, the row is highlighted for you to check.

## What you get

Two files next to the PDF, with the same name (`extracto.xlsx`, `extracto.csv`). Existing files are
never overwritten: a new run creates `extracto (1).xlsx`, and so on.

**Sheet `Movimientos`:** Fecha · Descripción · Sucursal · Dcto. · Valor · Débito · Crédito · Saldo · Página · Revisar

- Amounts are real numbers, so you can sum, filter and use VLOOKUP. *Fecha* is kept exactly as printed (`1/08`), as text.
- **Yellow row** = check this row. **Orange cell** = the value that was probably misread.
- The *Revisar* column says why:

| Revisar | Meaning |
|---|---|
| `saldo` | The **Saldo** of this row was probably misread (the amounts around it add up). |
| `signo` | The **Valor** probably lost or gained its minus sign. |
| `valor o fila faltante` | The **Valor** was misread, **or** a row above it was missed. Compare with the PDF. |
| `ilegible` | A value could not be read at all. The cell shows the raw text that was read. |

How the check works: each row must satisfy *saldo of the row above + valor = saldo*. Each row is
compared with the **printed** balance above it, so one misread never affects the rows after it.

**Sheet `Resumen`:** the values from the RESUMEN box and the result of each check
(saldo anterior + abonos − cargos = saldo actual, sum of credits = total abonos, sum of debits =
total cargos, last balance = saldo actual).

Not checked automatically: descriptions (nothing to compare them against). OCR gets them right
in the vast majority of rows, but a letter can occasionally be wrong. Misreads that keep coming
back (for example `PAGO OR` instead of `PAGO QR`, because Q and O look alike in the bank's font)
are corrected by a list in the bank profile (`description_fixes`). You can add your own.

> **CSV note:** the CSV uses `;` and comma decimals so Spanish-language Excel opens it correctly.
> Excel may turn `1/08` into a date when opening a CSV. Use the `.xlsx` as the main file.

## Install on Windows (one time)

1. **Python 3.12**: download it from <https://www.python.org/downloads/windows/>.
   In the installer, tick **"Add python.exe to PATH"**. Keep the default options (they include *tcl/tk*,
   which is needed for the file picker).
2. **Tesseract OCR** (the open-source OCR engine, Apache-2.0):
   download the Windows installer from <https://github.com/UB-Mannheim/tesseract/wiki>.
   During installation, open **"Additional language data"** and tick **Spanish**.
   Keep the default install folder (`C:\Program Files\Tesseract-OCR`).
3. **This program**: download it. While the work is on its branch:
   ```bash
   git clone -b claude/hopeful-goodall-wmkzm3 https://github.com/juanp0213/amorcito-pdf-helper.git
   ```
   (or download the ZIP of that branch from GitHub and unzip it).
4. Open PowerShell **in that folder** and run:
   ```bash
   py -3.12 -m venv .venv
   ```
   ```bash
   .venv\Scripts\pip install -e .
   ```

These downloads happen once, during installation. The program itself never uses the internet.

## Use

- **Double-click `amorcito.bat`**. A window asks for the PDF. Choose it and wait (about 1 minute for 60 pages).
- Or **drag the PDF onto `amorcito.bat`**.
- Images work too (PNG, JPG, TIFF; a multi-page TIFF is read as several pages). Use them when you
  only have an image: a screenshot is not more accurate than the PDF it came from. Capture the full
  page width; the image is scaled as if it were a whole page.
- Or from PowerShell:
  ```bash
  .venv\Scripts\python -m amorcito "C:\ruta\extracto.pdf"
  ```
  Options: `--out-dir CARPETA` (where to save), `--profile bancolombia_ahorros` (force a bank profile).

The console shows progress, the number of rows, how many need checking, and whether each check passed.

## Reporting a problem (without sharing the statement)

Describe *where* and *what*, not the values. For example: "page 12, 3rd row: Saldo is wrong but Revisar is empty", or
"page 40 says *no se reconocieron los encabezados*". That is usually enough to fix it.

## Adding another bank

Copy `src/amorcito/profiles/bancolombia_ahorros.yaml`, rename it, and edit the header words
(`columns`), the summary labels (`summary`), known description misreads (`description_fixes`) and,
if needed, `decimal_separator`. The program
picks the profile whose column headers match the statement. No code changes are needed, as long as the statement has a ruled table (lines between
columns).

## Linux (notes)

The same code runs on Linux:
```bash
sudo apt install tesseract-ocr tesseract-ocr-spa python3-tk
```
Then create the virtual environment and install as above (`python3 -m venv .venv`, `.venv/bin/pip install -e .`)
and run `.venv/bin/python -m amorcito`.

## For developers

```bash
pip install -e ".[dev]"
```
```bash
pytest
```
Tests use only synthetic statements (`tests/fake_statement.py`), generated on the fly. The OCR
tests are skipped if Tesseract is not installed. Every test runs with the network blocked and fails
if anything tries to connect.

Design: [`docs/DESIGN.md`](docs/DESIGN.md).

## Licenses

All dependencies are permissive: pdfplumber and pdfminer.six (MIT), pypdfium2 (Apache-2.0/BSD-3),
numpy (BSD-3), Pillow (MIT-CMU), pytesseract (Apache-2.0), openpyxl (MIT), PyYAML (MIT), and
Tesseract (Apache-2.0). No GPL, AGPL or LGPL code.
