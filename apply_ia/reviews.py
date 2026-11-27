import csv
import re
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Topic:
    theme: str
    keywords: str
    recommendation: str


TOPICS = {
    "Envío": Topic(
        "Logística", "envio|envios|entrega|entregas|domicilio|transportadora|repartidor",
        "Revisar los plazos de entrega y avisar al cliente cuando haya retrasos.",
    ),
    "Embalaje": Topic(
        "Logística", "caja|empaque|embalaje|envoltura|proteccion del paquete",
        "Comprobar la protección del empaque y registrar daños por tipo de producto.",
    ),
    "Calidad": Topic(
        "Producto", "calidad|material|materiales|defecto|defectuoso|defectuosa|roto|rota|durabilidad",
        "Inspeccionar los defectos más repetidos y contrastarlos con el control de calidad.",
    ),
    "Precio": Topic(
        "Producto", "precio|precios|costo|costos|costoso|caro|cara|barato|barata|descuento",
        "Revisar el precio frente a productos equivalentes y aclarar qué incluye la compra.",
    ),
    "Atención": Topic(
        "Servicio", "atencion|soporte|asesor|asesora|servicio al cliente|chat|trato",
        "Revisar los tiempos de respuesta y los casos sin solución en atención al cliente.",
    ),
    "Devoluciones": Topic(
        "Servicio", "devolucion|devoluciones|devolver|reembolso|reembolsos|garantia",
        "Medir los tiempos de devolución y aclarar los pasos y condiciones del reembolso.",
    ),
    "Sin tema": Topic("Por clasificar", "", ""),
}
SENTIMENTS = ("negativo", "intermedio", "positivo")
STATES = ("pendiente", "validada", "excluir")
FIELDS = (
    "id", "resena", "temas", "sentimiento", "sentimiento_modelo", "puntuacion_modelo",
    "motivo_revision", "estado",
)


@dataclass(frozen=True)
class Review:
    id: str
    text: str


@dataclass(frozen=True)
class ReviewBatch:
    reviews: list[Review]
    blanks: int
    duplicates: int


@dataclass(frozen=True)
class Assessment:
    review: Review
    topics: tuple[str, ...]
    sentiment: str
    score: str = ""
    reason: str = ""
    state: str = "pendiente"
    model_sentiment: str = ""


def _fold_accents(text: str) -> str:
    return "".join(
        character for character in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(character)
    )


def detect_topics(text: str) -> tuple[str, ...]:
    words = " " + " ".join(re.findall(r"[^\W_]+", _fold_accents(text))) + " "
    return tuple(
        name for name, topic in TOPICS.items()
        if topic.keywords and any(f" {keyword} " in words for keyword in topic.keywords.split("|"))
    ) or ("Sin tema",)


def assess(reviews: list[Review], predictions: list[tuple[str, float]]) -> list[Assessment]:
    assessments = []
    for review, (sentiment, score) in zip(reviews, predictions, strict=True):
        topics = detect_topics(review.text)
        reasons = []
        if topics == ("Sin tema",):
            reasons.append("Tema sin identificar")
        if len(topics) > 1:
            reasons.append("Varios temas")
        if sentiment == "intermedio" or score < 0.70:
            reasons.append("Sentimiento por verificar")
        assessments.append(Assessment(
            review, topics, sentiment, f"{score:.0%}", " / ".join(reasons),
            model_sentiment=sentiment,
        ))
    return assessments


def _read_rows(path: Path, required: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = stream.readline()
        options = []
        for delimiter in (",", ";"):
            columns = next(csv.reader([header], delimiter=delimiter), [])
            options.append((delimiter, [_fold_accents(column.strip()) for column in columns]))

        matches = [option for option in options if set(required).issubset(option[1])]
        if not matches:
            raise ValueError(f"{path.name} debe incluir estas columnas: {', '.join(required)}.")
        delimiter, columns = max(matches, key=lambda option: len(option[1]))
        if len(set(columns)) != len(columns):
            raise ValueError(f"{path.name} tiene columnas duplicadas.")

        rows = []
        reader = csv.reader(stream, delimiter=delimiter, strict=True)
        for values in reader:
            line = reader.line_num + 1
            if not values:
                continue
            if len(values) != len(columns):
                raise ValueError(f"Fila terminada en la línea {line}: cantidad de columnas inesperada.")
            rows.append((line, dict(zip(columns, values, strict=True))))
        return rows


def load_reviews(path: Path, column: str = "resena") -> ReviewBatch:
    column = _fold_accents(column.strip())
    reviews = []
    seen = set()
    blanks = duplicates = 0
    for index, (_, row) in enumerate(_read_rows(path, (column,)), start=1):
        text = row[column].strip()
        key = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
        if not key:
            blanks += 1
        elif key in seen:
            duplicates += 1
        else:
            seen.add(key)
            reviews.append(Review(f"R{index:03d}", text))
    if not reviews:
        raise ValueError("El CSV no contiene reseñas para analizar.")
    return ReviewBatch(reviews, blanks, duplicates)


def _protect_cell(text: str) -> str:
    if text.lstrip().startswith(("=", "+", "-", "@", "'")):
        return "'" + text
    return text


def _restore_cell(text: str) -> str:
    if text.startswith("'") and text == _protect_cell(text[1:]):
        return text[1:]
    return text


@contextmanager
def output_file(path: Path, encoding: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(
        mode="w", encoding=encoding, newline="", dir=path.parent, delete=False,
    )
    temporary = Path(stream.name)
    try:
        with stream:
            yield stream
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_assessments(path: Path, assessments: list[Assessment]) -> None:
    with output_file(path, "utf-8-sig") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(FIELDS)
        for item in assessments:
            writer.writerow((
                item.review.id, _protect_cell(item.review.text), " | ".join(item.topics),
                item.sentiment, item.model_sentiment, item.score, item.reason, item.state,
            ))


def load_assessments(path: Path) -> list[Assessment]:
    assessments = []
    ids = set()
    topic_names = {_fold_accents(name): name for name in TOPICS}
    for line, row in _read_rows(path, FIELDS):
        identity = row["id"].strip()
        text = _restore_cell(row["resena"]).strip()
        state = _fold_accents(row["estado"].strip())
        sentiment = _fold_accents(row["sentimiento"].strip())
        if not re.fullmatch(r"R[0-9]+", identity) or identity in ids:
            raise ValueError(f"Línea {line}: el id debe ser único y mantener el formato R001.")
        ids.add(identity)
        if state not in STATES:
            raise ValueError(f"{identity}: estado inválido. Usa {', '.join(STATES)}.")
        if state == "excluir":
            assessments.append(Assessment(Review(identity, text), (), "", state=state))
            continue
        raw_topics = tuple(dict.fromkeys(
            _fold_accents(topic.strip()) for topic in row["temas"].split("|")
        ))
        if not all(topic in topic_names for topic in raw_topics):
            raise ValueError(f"{identity}: usa temas del README y sepáralos con |.")
        topics = tuple(topic_names[topic] for topic in raw_topics)
        if len(topics) > 1 and "Sin tema" in topics:
            raise ValueError(f"{identity}: el tema Sin tema debe aparecer solo.")
        if sentiment not in SENTIMENTS or not text:
            raise ValueError(f"{identity}: se requiere texto y sentimiento válido.")
        assessments.append(Assessment(
            Review(identity, text), topics, sentiment, row["puntuacion_modelo"],
            row["motivo_revision"], state, row["sentimiento_modelo"],
        ))
    if not assessments:
        raise ValueError("El CSV no contiene clasificaciones.")
    return assessments
