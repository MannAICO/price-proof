"""Ready examples made from invented shops, so anyone can try the app without a key.

Only the AI reading was prepared by hand. The proof check and the maths are done by the real code."""
import json
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import ocr, pipeline
from .models import RawReading, Result

FOLDER = Path(__file__).parent / "example_data"


@lru_cache
def _index() -> dict:
    return json.loads((FOLDER / "examples.json").read_text())


def names() -> list[dict]:
    return [{"name": k, "title": v["title"], "images": v["images"]} for k, v in _index().items()]


@lru_cache(maxsize=8)
def load(name: str) -> Result:
    e, ready = _index()[name], FOLDER / f"{name}.result.json"
    if ready.exists():
        return Result.model_validate_json(ready.read_text())
    imgs = [Image.open(FOLDER / f).convert("RGB") for f in e["images"]]
    raw = RawReading.model_validate({"shots": e["shots"]})
    return pipeline.result(pipeline.check_all(imgs, [ocr.read(i) for i in imgs], raw), reader="Example")


if __name__ == "__main__":              # run while the Docker image is built, so examples open at once on a small server
    for n in _index():
        (FOLDER / f"{n}.result.json").write_text(load(n).model_dump_json())
        print("ready:", n)
