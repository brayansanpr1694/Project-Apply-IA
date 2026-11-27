import csv
import tempfile
import unittest
from io import StringIO
from pathlib import Path

from apply_ia.report import build_report
from apply_ia.reviews import (
    Assessment, Review, assess, inspect_csv, load_assessments, load_reviews, read_reviews,
    save_assessments,
)


class ReviewPipelineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_cleans_bom_semicolon_and_duplicates(self):
        source = self.directory / "entrada.csv"
        source.write_text(
            'Reseña;canal\n"Envío lento; llegó tarde";web\n'
            '"  ENVÍO lento;  llegó tarde ";app\n" ";web\nBuen precio;web\n',
            encoding="utf-8-sig",
        )
        batch = load_reviews(source)

        self.assertEqual(batch.reviews, [
            Review("R001", "Envío lento; llegó tarde"), Review("R004", "Buen precio"),
        ])
        self.assertEqual((batch.blanks, batch.duplicates), (1, 1))

    def test_preserves_review_on_export_and_accepts_human_edits(self):
        text = "=1+1 y el envío fue malo"
        suggested = assess([Review("R001", text)], [("positivo", 0.55)])
        destination = self.directory / "revision.csv"
        save_assessments(destination, suggested)
        with destination.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";")
            fields = reader.fieldnames
            rows = list(reader)
        self.assertTrue(rows[0]["resena"].startswith("'="))
        self.assertEqual(rows[0]["motivo_revision"], "Sentimiento por verificar")
        rows[0].update(temas="envio | embalaje", sentimiento="negativo", estado="validada")
        with destination.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
            writer.writeheader()
            writer.writerows(rows)

        edited = load_assessments(destination)
        self.assertEqual(edited[0].review.text, text)
        self.assertEqual(edited[0].topics, ("Envío", "Embalaje"))
        self.assertEqual(edited[0].sentiment, "negativo")
        self.assertEqual(edited[0].model_sentiment, "positivo")
        self.assertEqual(edited[0].state, "validada")

    def test_report_counts_groups_once_and_skips_excluded_rows(self):
        report = build_report([
            Assessment(Review("R001", "El envío y la caja llegaron dañados."),
                       ("Envío", "Embalaje"), "negativo", state="validada"),
            Assessment(Review("R002", "Buen servicio al cliente."),
                       ("Atención",), "positivo"),
            Assessment(Review("R003", "Datos ajenos al análisis."),
                       (), "", state="excluir"),
        ])

        self.assertIn("| Logística | 1 | 1 | 0 | 0 |", report)
        self.assertIn("| Envío | 1 | 1 | 0 | 0 |", report)
        self.assertIn("| Embalaje | 1 | 1 | 0 | 0 |", report)
        self.assertIn("**2** reseñas incluidas y **1** excluidas.", report)
        self.assertIn("**1** marcadas como validadas y **1** pendientes.", report)
        self.assertNotIn("Datos ajenos", report)

    def test_empty_or_malformed_inputs_fail_before_prediction(self):
        source = self.directory / "entrada.csv"
        source.write_text("resena\n\"  \"\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "no contiene reseñas"):
            load_reviews(source)
        source.write_text("resena,canal\ntexto,web,sobra\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "cantidad de columnas"):
            load_reviews(source)

    def test_form_question_can_be_selected_as_the_review_column(self):
        data = 'Marca temporal,"¿Qué opinas,\nen general?"\n2026-11-27,"Buen precio"\n'
        columns, reviewed, default = inspect_csv(StringIO(data))
        self.assertEqual(columns, ["Marca temporal", "¿Qué opinas,\nen general?"])
        self.assertFalse(reviewed)
        self.assertIsNone(default)
        batch = read_reviews(StringIO(data), columns[1])
        self.assertEqual(batch.reviews, [Review("R001", "Buen precio")])

    def test_excluded_reviews_keep_original_labels_when_reopened(self):
        destination = self.directory / "revision.csv"
        item = Assessment(
            Review("R001", "Buena calidad"), ("Calidad",), "intermedio", "94%",
            state="excluir", model_sentiment="positivo",
        )
        save_assessments(destination, [item])
        self.assertEqual(load_assessments(destination), [item])
