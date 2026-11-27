# Project Apply IA

Analiza reseñas de una tienda en línea para descubrir qué mencionan los clientes y qué problemas conviene investigar primero. Es un proyecto de portafolio inspirado en el curso [Apply AI: Analyze Customer Reviews](https://www.netacad.az/en/apply-ai-analyze-customer-reviews/) de Cisco Networking Academy.

El flujo limpia el CSV, asigna temas y estima el sentimiento con un modelo BERT ejecutado en el equipo. Después, puedes corregir las etiquetas en Excel o en un editor de texto y generar un informe con recuentos, citas y acciones sugeridas.

**[Ver el informe de ejemplo](ejemplos/informe.md)** · [Descargar el CSV de reseñas ficticias](ejemplos/resenas.csv)

## Abrir la interfaz

Usa Python 3.11 a 3.13 de 64 bits. En PowerShell, abre la carpeta del repositorio y ejecuta:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m apply_ia interfaz
```

En macOS o Linux, sustituye `.\.venv\Scripts\python.exe` por `.venv/bin/python`. El panel se abre en el navegador y funciona en tu equipo. La primera clasificación descarga unos 170 MB de Hugging Face. Las siguientes usan la copia local.

1. Arrastra un CSV UTF-8 de hasta 5 MB o pulsa **Analizar archivo de ejemplo**. Si vienes de Google Forms, elige la columna con la pregunta abierta.
2. Explora los gráficos y filtra las reseñas por tema, sentimiento o estado. Usa **Revisar** para corregir etiquetas o excluir un comentario.
3. Descarga el informe en Markdown o el CSV con tus correcciones. Puedes volver a cargar ese CSV para continuar donde quedaste, con la predicción original y las correcciones visibles.

## Ejecutar desde la terminal

Con el entorno y las dependencias instalados, prueba las reseñas de ejemplo:

```powershell
.\.venv\Scripts\python.exe -m apply_ia analizar ejemplos/resenas.csv
.\.venv\Scripts\python.exe -m apply_ia resumir salidas/resenas_revisables.csv
```

El comando `analizar` crea `salidas/resenas_revisables.csv`. El comando `resumir` crea `salidas/informe.md`.

## Usar tus datos y revisar el resultado

1. Prepara un CSV UTF-8 separado por comas o punto y coma. La columna `resena` contiene un comentario por fila. Si se llama de otro modo, pasa `--columna` seguido de su nombre al ejecutar `analizar`. Se conserva la primera aparición de cada reseña repetida.
2. Abre el CSV generado y revisa primero las filas con `motivo_revision`. Puedes corregir el sentimiento a `negativo`, `intermedio` o `positivo`, y editar los temas separándolos con `|`.
3. Marca las filas revisadas como `validada`, los registros que quieras omitir como `excluir` y deja el resto en `pendiente`. Guarda en CSV UTF-8 y vuelve a ejecutar `resumir`. El informe muestra cuántas reseñas siguen pendientes. Las columnas `sentimiento_modelo` y `puntuacion_modelo` conservan la predicción inicial.

| Grupo | Temas |
| --- | --- |
| Logística | Envío, Embalaje |
| Producto | Calidad, Precio |
| Servicio | Atención, Devoluciones |
| Por clasificar | Sin tema |

Las dos operaciones aceptan `--salida` para elegir el archivo que se genera. Guarda una copia de las revisiones antes de volver a ejecutar `analizar` sobre la misma ruta de salida.

## Cómo se calculan los resultados

- El análisis temático usa un vocabulario en español. Una reseña puede mencionar varios temas. Dentro de cada grupo se cuenta una sola vez.
- El [modelo de NLP Town](https://huggingface.co/nlptown/bert-base-multilingual-uncased-sentiment), en su [versión ONNX de Xenova](https://huggingface.co/Xenova/bert-base-multilingual-uncased-sentiment), estima cinco niveles de valoración. Se agrupan 1–2 estrellas como negativo, 3 como intermedio y 4–5 como positivo. La puntuación es la masa de probabilidad de la categoría elegida. Los textos que superan 512 tokens se truncan para el modelo.
- El sentimiento describe la reseña completa. Las acciones sugeridas salen de reglas por tema y se ordenan por cuántas reseñas negativas lo mencionan. Las citas ayudan a comprobar si la recomendación encaja.
- La demo contiene datos ficticios y simula la revisión de tres reseñas. Una devolución resuelta pasó de negativo a positivo y un comentario sobre el funcionamiento se ajustó de positivo a intermedio.

## Pruebas

`python -m unittest discover -s tests` verifica la limpieza de entradas, la edición del CSV y los recuentos del informe sin descargar el modelo.
