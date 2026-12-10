"""Console app: convert bank statement PDFs (or images: PNG, JPG, TIFF) to Excel/CSV.

Usage:
  - Double-click (or run with no arguments): a window asks for the PDF file(s).
  - Drop PDF files onto the program, or pass them on the command line:
      python -m amorcito extracto.pdf [--profile bancolombia_ahorros] [--out-dir carpeta]

Only counts, page numbers and file names are printed; never statement contents.
"""

import argparse
import multiprocessing
import sys
import time
from pathlib import Path

from amorcito import netguard
from amorcito.pages import SUPPORTED_SUFFIXES


def pick_files() -> list[str]:
    """Native 'open file' dialog; falls back to typing/pasting a path in the console."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        files = filedialog.askopenfilenames(title="Seleccione el extracto (PDF o imagen)",
                                            filetypes=[("PDF o imagen", "*.pdf *.png *.jpg *.jpeg *.tif *.tiff"),
                                                       ("Todos", "*.*")])
        root.destroy()
        return list(files)
    except Exception:  # no tkinter or no display
        text = input("Arrastre aquí el PDF (o escriba la ruta) y presione Enter: ").strip()
        text = text.removeprefix("& ").strip().strip("'\"")   # PowerShell / Explorer drag-and-drop quoting
        return [text] if text else []


def process(pdf: Path, args) -> bool:
    from amorcito.export import output_paths, write_csv, write_xlsx
    from amorcito.pipeline import extract
    from amorcito.profiles import load_profile
    from amorcito.statement import build_statement

    print(f"\nProcesando: {pdf.name}")
    started = time.time()

    def progress(done, total):
        print(f"\r  Página {done} de {total}", end="", flush=True)

    profile = load_profile(args.profile) if args.profile else None
    extraction = extract(pdf, profile=profile, workers=args.workers, progress=progress)
    st = build_statement(extraction)
    xlsx, csv_path = output_paths(pdf, args.out_dir)
    write_xlsx(st, xlsx)
    write_csv(st, csv_path)

    print(f"\n  Perfil: {st.profile}   Tiempo: {time.time() - started:.0f} s")
    print(f"  Movimientos: {len(st.rows)}   Filas para revisar (amarillo): {len(st.flagged)}")
    for c in st.checks:
        result = "OK" if c.ok else ("NO COINCIDE" if c.ok is False else "no verificable")
        print(f"  [{result}] {c.name}")
    for note in st.notes:
        print(f"  Nota: {note}")
    print(f"  Guardado: {xlsx}")
    print(f"  Guardado: {csv_path}")
    return True


def main(argv=None) -> int:
    multiprocessing.freeze_support()   # required for the packaged .exe on Windows
    netguard.install()                 # no network access from here on

    parser = argparse.ArgumentParser(prog="amorcito", description="Convierte extractos bancarios PDF a Excel/CSV, sin internet.")
    parser.add_argument("files", nargs="*", help="archivos PDF")
    parser.add_argument("--profile", help="perfil del banco (por defecto se detecta solo)")
    parser.add_argument("--out-dir", type=Path, help="carpeta de salida (por defecto, la del PDF)")
    parser.add_argument("--workers", type=int, help="procesos en paralelo (por defecto, uno por núcleo)")
    parser.add_argument("--no-pause", action="store_true", help="no esperar Enter al terminar")
    args = parser.parse_args(argv)

    interactive = not args.files
    files = args.files or pick_files()
    if not files:
        print("No se seleccionó ningún archivo.")
    failures = 0
    for name in files:
        pdf = Path(name)
        if not pdf.is_file() or pdf.suffix.lower() not in SUPPORTED_SUFFIXES:
            print(f"\nNo es un PDF ni una imagen (PNG, JPG, TIFF): {pdf.name}")
            failures += 1
            continue
        try:
            process(pdf, args)
        except Exception as e:  # message only from our own errors; never statement data
            from amorcito.pipeline import ExtractionError
            msg = str(e) if isinstance(e, (ExtractionError, RuntimeError)) else type(e).__name__
            if type(e).__name__ == "PdfiumError":
                msg = "No se pudo abrir el PDF (¿está dañado o protegido con contraseña?)"
            elif type(e).__name__ == "UnidentifiedImageError":
                msg = "No se pudo abrir la imagen (¿está dañada?)"
            print(f"\n  Error con {pdf.name}: {msg}")
            failures += 1

    if (interactive or getattr(sys, "frozen", False)) and not args.no_pause:
        input("\nPresione Enter para salir...")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
