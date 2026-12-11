"""Rebuild the strip from the public tablet and compare two archived renderings."""
import base64
import hashlib
import io
from pathlib import Path
import numpy as np
from PIL import Image

here = Path(__file__).resolve().parent

def bitmap(name, digest):
    raw = base64.b64decode(b"".join((here / (name + ".b64")).read_bytes().split()), validate=True)
    assert hashlib.sha256(raw).hexdigest() == digest
    return np.asarray(Image.open(io.BytesIO(raw)).convert("L"))

tablet = here.parents[1] / "assets/r1-tablet.png"
assert hashlib.sha256(tablet.read_bytes()).hexdigest() == "889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41"
rgb = np.asarray(Image.open(tablet))[:, :, :3]
coordinates = np.packbits((rgb & 1).ravel()).tobytes().split(b"\0", 1)[0]
assert hashlib.sha256(coordinates).hexdigest() == "cd8b7360f4363064f6c0719d1658e859b546dc5d95a10aa026a68b268ed53998"
red = np.zeros(1280, np.uint8)
encoded = np.unpackbits(np.frombuffer(coordinates, np.uint8))[::3]
red[:len(encoded)] = encoded
assert len(encoded) == 774 and np.array_equal(red, (rgb[:2, :, 0] & 1).ravel())
strip = bitmap("fc4.png", "e9312f290714d1f436a0d32749bc31ac9aea2a9c3aad6f32cd2c376a6f41701e")
assert strip.shape == (8, 5555) and np.all(strip == strip[0])
cells = strip[0, ((np.arange(800) + .5) * 5555 / 800).astype(int)] // 255
fits = [(cut, gap) for cut in range(782) for gap in range(20)
        if np.array_equal(cells, np.r_[red[:cut], np.ones(gap), red[cut:781], np.ones(19-gap)])]
assert fits == [(640, 12)]
comparison = bitmap("pixelalpha.png", "79cfa89da7715ddde52ce4dd72e2f091357b861b87703c204520fd12bfaca6ee")
columns = (7 + (np.arange(640) + .5) * 4.902).astype(int)
assert np.array_equal((comparison[[3, 8]][:, columns] > 127).ravel(), red)
print("800/800 cell centers; 774 coordinate samples + 7 padding samples + 12 and 7 white cells. 1280/1280 comparison samples.")
