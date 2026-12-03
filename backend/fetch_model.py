"""Fetch the pinned public model artifacts for offline CPU inference."""

import argparse
import hashlib
import shutil
from pathlib import Path
from urllib.request import urlopen

REVISION = "65cbc2607cb7fad64f98d1e8a5a3d1f8577895fd"
BASE_URL = f"https://huggingface.co/Xenova/toxic-bert/resolve/{REVISION}"
ARTIFACTS = (
    ("config.json", "e2c6937717530ce48ea753182c5558c8b285a0e1dd7824759d63a81adce28447"),
    (
        "tokenizer.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
    ("onnx/model_int8.onnx", "6cb1e5e2208afa58e461f070e016bc2cdfe7278327a6df495c92e47bb563d302"),
)


def download(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for source, expected_digest in ARTIFACTS:
        destination = path / Path(source).name
        temporary = destination.with_suffix(".part")
        print(f"Downloading {destination.name}", flush=True)
        with urlopen(f"{BASE_URL}/{source}", timeout=120) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output)
        with temporary.open("rb") as output:
            actual_digest = hashlib.file_digest(output, "sha256").hexdigest()
        if actual_digest != expected_digest:
            temporary.unlink()
            raise RuntimeError(f"Checksum mismatch for {destination.name}.")
        temporary.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    download(parser.parse_args().directory)
