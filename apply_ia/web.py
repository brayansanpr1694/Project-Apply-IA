import csv
import io
import json
import re
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from .report import build_report
from .reviews import (
    SENTIMENTS, STATES, TOPICS, Assessment, Review, assess, inspect_csv,
    read_assessments, read_reviews, write_assessments,
)


ASSETS = Path(__file__).with_name("web")
EXAMPLE = Path(__file__).resolve().parent.parent / "ejemplos" / "resenas.csv"
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_EXPORT_BYTES = 16 * 1024 * 1024
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}
MODEL_LOCK = Lock()


def _packet(assessments: list[Assessment], blanks: int = 0, duplicates: int = 0) -> dict:
    return {
        "items": [asdict(item) for item in assessments],
        "topics": list(TOPICS),
        "blanks": blanks,
        "duplicates": duplicates,
    }


def _export_items(data: object) -> list[Assessment]:
    if not isinstance(data, list) or not data:
        raise ValueError("Carga al menos una reseña antes de exportar.")
    assessments = []
    ids = set()
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("review"), dict):
            raise ValueError("La revisión enviada tiene un formato inválido.")
        review = item["review"]
        key, text = review.get("id"), review.get("text")
        topics, sentiment, state = item.get("topics"), item.get("sentiment"), item.get("state")
        score, reason, model = item.get("score"), item.get("reason"), item.get("model_sentiment")
        if (
            not all(isinstance(value, str) for value in (key, text, sentiment, state, score, reason, model))
            or not re.fullmatch(r"R[0-9]+", key) or key in ids or state not in STATES
            or not isinstance(topics, list) or not all(isinstance(topic, str) and topic in TOPICS for topic in topics)
        ):
            raise ValueError("La revisión enviada contiene etiquetas inválidas.")
        unique_topics = tuple(dict.fromkeys(topics))
        if state != "excluir" and (
            not text.strip() or not unique_topics or sentiment not in SENTIMENTS
            or (len(unique_topics) > 1 and "Sin tema" in unique_topics)
        ):
            raise ValueError(f"Completa el tema y el sentimiento de la reseña {key}.")
        ids.add(key)
        assessments.append(Assessment(Review(key, text), unique_topics, sentiment, score, reason, state, model))
    return assessments


class LocalHandler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        pass

    def _send(self, status: int, body: bytes, content_type: str, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value: dict, status: int = 200) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json")

    def _body(self, limit: int) -> bytes:
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0:
            raise ValueError("El archivo o la solicitud está vacío.")
        if size > limit:
            raise ValueError("El archivo supera el tamaño máximo de esta operación.")
        return self.rfile.read(size)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in STATIC:
            filename, content_type = STATIC[path]
            self._send(200, (ASSETS / filename).read_bytes(), content_type)
        elif path == "/api/ejemplo":
            self._send(200, EXAMPLE.read_bytes(), "text/csv", "resenas-ejemplo.csv")
        else:
            self._json({"error": "Esa página no existe."}, 404)

    def do_POST(self) -> None:
        port = self.server.server_port
        hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts or (origin and origin not in {f"http://{host}" for host in hosts}):
            self._json({"error": "Abre el panel desde su dirección local."}, 403)
            return

        target = urlsplit(self.path)
        try:
            if target.path in ("/api/columnas", "/api/analizar", "/api/reabrir"):
                limit = MAX_CSV_BYTES if target.path == "/api/analizar" else MAX_EXPORT_BYTES
                source = io.StringIO(self._body(limit).decode("utf-8-sig"), newline="")
                if target.path == "/api/columnas":
                    columns, reviewed, default = inspect_csv(source)
                    self._json({"columns": columns, "reviewed": reviewed, "default": default})
                elif target.path == "/api/reabrir":
                    self._json(_packet(read_assessments(source)))
                else:
                    column = parse_qs(target.query).get("columna", ["resena"])[0]
                    batch = read_reviews(source, column)
                    from .sentiment import predict

                    try:
                        with MODEL_LOCK:
                            predictions = predict([review.text for review in batch.reviews])
                    except ModuleNotFoundError as error:
                        raise ValueError("Instala las dependencias de Python con pip install -r requirements.txt.") from error
                    except Exception as error:
                        raise ValueError("El modelo no pudo ejecutarse. Revisa la conexión en el primer análisis y vuelve a intentar.") from error
                    self._json(_packet(assess(batch.reviews, predictions), batch.blanks, batch.duplicates))
            elif target.path in ("/api/exportar/csv", "/api/exportar/informe"):
                assessments = _export_items(json.loads(self._body(MAX_EXPORT_BYTES)))
                if target.path.endswith("/csv"):
                    output = io.StringIO(newline="")
                    write_assessments(output, assessments)
                    self._send(200, output.getvalue().encode("utf-8-sig"), "text/csv", "resenas-revisadas.csv")
                else:
                    self._send(200, build_report(assessments).encode("utf-8"), "text/markdown", "informe.md")
            else:
                self._json({"error": "Esa operación no existe."}, 404)
        except UnicodeDecodeError:
            self._json({"error": "Guarda el archivo como CSV UTF-8 y vuelve a cargarlo."}, 400)
        except (ValueError, csv.Error) as error:
            self._json({"error": str(error)}, 400)
        except OSError:
            self._json({"error": "No se pudo completar la solicitud."}, 500)


def serve(port: int, *, open_browser: bool) -> None:
    if not 0 <= port <= 65535:
        raise ValueError("El puerto debe estar entre 0 y 65535.")
    with ThreadingHTTPServer(("127.0.0.1", port), LocalHandler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Panel de reseñas en {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nPanel cerrado.")
