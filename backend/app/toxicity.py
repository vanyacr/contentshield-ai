"""Run quantized Toxic-BERT locally using the ONNX CPU provider."""

import json
import math
from pathlib import Path

import numpy as np

MODEL_NAME = "Toxic-BERT (INT8)"
THRESHOLD = 0.5


class ToxicityModel:
    def __init__(self, directory: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
        self.labels = [name for _, name in sorted(config["id2label"].items(), key=lambda pair: int(pair[0]))]
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(directory / "model_int8.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.input_names = [item.name for item in self.session.get_inputs()]

    def __call__(self, text: str) -> dict:
        encoded = self.tokenizer.encode(text)
        inputs = {
            "input_ids": encoded.ids,
            "attention_mask": encoded.attention_mask,
            "token_type_ids": encoded.type_ids,
        }
        feed = {name: np.array([inputs[name]], dtype=np.int64) for name in self.input_names}
        logits = self.session.run(None, feed)[0][0]
        scores = {
            label: round(1 / (1 + math.exp(-max(-80.0, min(80.0, float(logit))))), 6)
            for label, logit in zip(self.labels, logits, strict=True)
        }
        return {
            "model": MODEL_NAME,
            "threshold": THRESHOLD,
            "flagged": max(scores.values()) >= THRESHOLD,
            "scores": scores,
            "truncated": bool(encoded.overflowing),
        }
