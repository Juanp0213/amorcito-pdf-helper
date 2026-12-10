# Design

Offline tool that turns a bank statement PDF into an Excel (`.xlsx`) and CSV file.
Built first for Bancolombia savings-account statements whose pages are images
(no selectable text).

## Hard rules

- 100% local. No network at runtime: `netguard.py` blocks sockets and DNS at startup,
  and tests fail if anything even tries to connect.
- Only permissively licensed dependencies (MIT / BSD / Apache-2.0 / MIT-CMU).
- Statement contents are never logged, printed or committed. Temp files go to a private
  folder that is deleted in a `finally` block.

## Pipeline

```
PDF -> render each page (pypdfium2, 300 DPI, grayscale)
    -> find table grid lines (grid.py, numpy) -> columns + header band + body + summary area
    -> identify columns from header words (profile keywords)
    -> read each column:
         page has embedded text?  yes -> words from the PDF text layer (pdfplumber)
                                  no  -> OCR the column strip (Tesseract), with a
                                         character whitelist for number/date columns
    -> line up cells into rows by vertical position
    -> parse numbers (decimal separator auto-detected per document) and dates   (statement.py)
    -> balance checks (row by row + RESUMEN totals)                              (balance.py)
    -> .xlsx + .csv next to the PDF                                              (export.py)
```

Pages are processed in parallel (one process per CPU core).

### Columns

Column boundaries come from the printed vertical grid lines. Each column strip is cropped
*inside* the lines, so lines never reach the OCR (a line next to a number could be read as `1`).
Header words (from the bank profile) tell which strip is which column.

### OCR engine

`ocr/base.py` defines a small interface (`OcrEngine.read_lines(image, kind)`).
`ocr/tesseract.py` implements it. A PaddleOCR engine can be added later with the same
interface. Number columns are read with only `0123456789,.-` allowed, dates with `0123456789/`.

### Numbers

- Accepts `1.234.567,89` and `1,234,567.89`, `.00`, `$`, `COP`, `USD`, leading or trailing
  minus, parentheses, stray spaces, and the OCR mix-ups O/0, l/I/1, S/5.
- A decimal mark misread as a thousands mark (`1,792,724,44`) is read as the decimal part: a final
  group of exactly 2 digits can never be a thousands group.
- Decimal separator: `auto` (vote over every amount in the document) or fixed in the profile.
- Anything that is not a valid number is kept as raw text and flagged `ilegible`. Never guessed.
- `Decimal` is used everywhere (no float rounding).

### Descriptions

Not verifiable. In the Bancolombia font Q and O differ only by a small tail, and no Tesseract setting
fixed it (tested on the sample: 200/240/300/450 DPI, grayscale vs. black/white, spa/eng/spa+eng,
user words, page modes; 300 DPI black/white was best and keeps numbers error-free). Recurring
misreads are fixed by an explicit per-profile list, `description_fixes` (whole phrases, case-sensitive),
e.g. `PAGO OR` -> `PAGO QR`. With it, the sample read 27/27.

### Image input

PNG, JPG and TIFF (multi-page TIFF = several pages). Images are scaled to the width of a letter page
at the profile DPI, so OCR sees text at the same size as with PDFs.

### Dates

Kept exactly as printed (e.g. `1/08`). No year is added. Only checked to be a valid day/month.
Stored as text in the `.xlsx` so Excel does not convert it.

### Checks (values are never changed, only flagged)

Row by row: `previous printed balance + amount = printed balance`.
Each row is compared with the balance printed on the row above, so one misread never cascades.

| Pattern | `Revisar` says | Suspect cell |
|---|---|---|
| Only this row fails, amount with the opposite sign would fit | `signo` | Valor |
| Row *i* fails, the next failure is row *j*, and `balance[i-1] + amount[i] + … + amount[j] = balance[j]` | `saldo` | Saldo of rows *i … j-1* (covers the same digit misread in several consecutive balances) |
| Only this row fails | `valor o fila faltante` | Valor |
| A number could not be read | `ilegible` | that cell |

RESUMEN (page 1): `saldo anterior + total abonos - total cargos = saldo actual`,
sum of positive amounts = total abonos, sum of negative amounts = total cargos,
first row checked against saldo anterior, last balance = saldo actual.

### Output

Sheet `Movimientos`: Fecha · Descripción · Sucursal · Dcto. · Valor · Débito · Crédito · Saldo · Página · Revisar.
Real numbers (`#,##0.00`), Fecha as text, frozen header, filters, rows to check in yellow and the
suspect cell in orange. Sheet `Resumen`: RESUMEN values and the result of each check.

CSV: same columns, `;` separator, comma decimal, UTF-8 with BOM (opens correctly in Spanish-locale Excel).
Existing files are never overwritten (`name (1).xlsx`).

### Bank profiles

YAML files in `src/amorcito/profiles/`. A profile lists header keywords per column, summary labels,
decimal separator and OCR languages. The profile whose columns best match the page-1 header is chosen
automatically, or one can be forced with `--profile`.

## Dependencies

| Package | License |
|---|---|
| pdfplumber, pdfminer.six | MIT |
| pypdfium2 | Apache-2.0 / BSD-3 |
| numpy | BSD-3 |
| Pillow | MIT-CMU |
| pytesseract | Apache-2.0 |
| Tesseract (binary) | Apache-2.0 |
| openpyxl, et_xmlfile | MIT |
| PyYAML | MIT |
| pytest (dev) | MIT |

### Change from the first design: no OpenCV

The `opencv-python(-headless)` wheels bundle FFmpeg libraries, which are LGPL. Everything this tool
needs from OpenCV (grayscale, thresholding, finding straight grid lines) is a few lines of numpy, so
OpenCV was dropped. Deskewing and denoising are not implemented: the target PDFs are clean, straight
page images. Crops are binarized (Otsu threshold) before OCR.

## Validation so far

- Synthetic 65-page image-only statement (3,889 rows): about 75 s on 4 cores. In test runs, every
  number misread by OCR was flagged; no wrong number went unflagged.
- The user's sample page: header and RESUMEN recognized, all 33 rows extracted and balanced.

## Not done yet

- Pages without grid lines (other banks): currently reported as "no table found". A header-keyword
  fallback can be added when a bank needs it.
- Windows `.exe` (cx_Freeze, bundled Tesseract): at the end, after testing on real files.
- GUI: not planned unless needed.

## Linux notes

The code is cross-platform. On Linux: `apt install tesseract-ocr tesseract-ocr-spa python3-tk`.
The `.exe` is Windows-only; a Linux bundle would need its own cx_Freeze build on Linux.
