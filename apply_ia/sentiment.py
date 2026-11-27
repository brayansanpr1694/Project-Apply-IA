from collections.abc import Sequence
from functools import cache

from .reviews import SENTIMENTS


MODEL = "Xenova/bert-base-multilingual-uncased-sentiment"
REVISION = "fad9b372f770c208d2efaf00d02f2cb3b61ec450"


@cache
def _load_model():
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError
    from tokenizers import Tokenizer

    def model_file(name: str) -> str:
        try:
            return hf_hub_download(
                MODEL, name, revision=REVISION, token=False, local_files_only=True,
            )
        except LocalEntryNotFoundError:
            return hf_hub_download(MODEL, name, revision=REVISION, token=False)

    tokenizer = Tokenizer.from_file(model_file("tokenizer.json"))
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]"))
    tokenizer.enable_truncation(max_length=512)
    session = ort.InferenceSession(
        model_file("onnx/model_quantized.onnx"), providers=["CPUExecutionProvider"],
    )
    return tokenizer, session


def predict(reviews: Sequence[str]) -> list[tuple[str, float]]:
    import numpy as np

    tokenizer, session = _load_model()
    inputs = {
        "input_ids": "ids",
        "attention_mask": "attention_mask",
        "token_type_ids": "type_ids",
    }
    predictions = []
    for start in range(0, len(reviews), 16):
        encodings = tokenizer.encode_batch(list(reviews[start:start + 16]))
        feed = {
            node.name: np.asarray([getattr(item, inputs[node.name]) for item in encodings], dtype=np.int64)
            for node in session.get_inputs()
        }
        logits = session.run(["logits"], feed)[0]
        weights = np.exp(logits - logits.max(axis=1, keepdims=True))
        probabilities = weights / weights.sum(axis=1, keepdims=True)
        for stars in probabilities:
            scores = (stars[0] + stars[1], stars[2], stars[3] + stars[4])
            best = max(range(len(scores)), key=scores.__getitem__)
            predictions.append((SENTIMENTS[best], float(scores[best])))
    return predictions
