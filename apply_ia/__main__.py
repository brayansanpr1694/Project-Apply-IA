import argparse
import csv
import sys
from pathlib import Path

from .report import build_report
from .reviews import assess, load_assessments, load_reviews, output_file, save_assessments


def main() -> int:
    parser = argparse.ArgumentParser(description="Analiza reseñas de clientes y genera un informe.")
    commands = parser.add_subparsers(dest="command", required=True)

    analyze = commands.add_parser("analizar", help="Limpia y clasifica las reseñas de un CSV.")
    analyze.add_argument("csv", type=Path, help="CSV de reseñas en UTF-8.")
    analyze.add_argument("--columna", default="resena", help="Columna que contiene el texto.")
    analyze.add_argument("-o", "--salida", type=Path, default=Path("salidas/resenas_revisables.csv"))

    summarize = commands.add_parser("resumir", help="Genera un informe a partir del CSV revisable.")
    summarize.add_argument("csv", type=Path, help="CSV producido por el comando analizar.")
    summarize.add_argument("-o", "--salida", type=Path, default=Path("salidas/informe.md"))

    interface = commands.add_parser("interfaz", help="Abre el panel local en el navegador.")
    interface.add_argument("--puerto", type=int, default=8765, help="Puerto HTTP local.")
    interface.add_argument("--sin-abrir", action="store_true", help="Muestra la URL sin abrir el navegador.")

    args = parser.parse_args()
    try:
        if args.command == "interfaz":
            from .web import serve

            serve(args.puerto, open_browser=not args.sin_abrir)
            return 0
        if args.csv.resolve() == args.salida.resolve():
            raise ValueError("Elige una ruta de salida distinta del CSV de entrada.")
        if args.command == "analizar":
            from .sentiment import predict

            batch = load_reviews(args.csv, args.columna)
            print("Clasificando reseñas. La primera ejecución descarga el modelo.", flush=True)
            try:
                predictions = predict([review.text for review in batch.reviews])
            except ModuleNotFoundError as error:
                raise ValueError("Instala las dependencias con python -m pip install -r requirements.txt.") from error
            except Exception as error:
                raise ValueError(f"No se pudo ejecutar el modelo: {error}") from error
            save_assessments(args.salida, assess(batch.reviews, predictions))
            print(f"Reseñas analizadas  {len(batch.reviews)}")
            print(f"Duplicados omitidos  {batch.duplicates}")
            print(f"Filas sin texto omitidas  {batch.blanks}")
        else:
            report = build_report(load_assessments(args.csv))
            with output_file(args.salida, "utf-8") as stream:
                stream.write(report)
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"Archivo generado: {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
