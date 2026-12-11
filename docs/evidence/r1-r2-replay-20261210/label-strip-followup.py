"""Run with Python, Pillow and NumPy. Optional argument: Telegram Desktop folder."""
from pathlib import Path
from math import gcd
import hashlib
import json
import re
import sys

import numpy as np
from PIL import Image

folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Downloads/Telegram Desktop"
tablet_name = "Proposalforadecentralizedcoupfortehpplbytehppl.png"
tablet = np.asarray(Image.open(folder / tablet_name))
raw = np.packbits((tablet[:, :, :3] & 1).ravel()).tobytes().split(b"\0", 1)[0]
assert len(raw) == 290 and len(raw.splitlines()) == 46
# Generate the red samples from the coordinate text alone. Unused samples have even parity.
bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8))
red = np.zeros(1280, dtype=np.uint8)
red[:len(bits[::3])] = bits[::3]
strip = np.asarray(Image.open(folder / "fc4.png"))
assert np.all(strip == strip[0]) and set(np.unique(strip)) == {0, 255}
cells = strip[0, ((np.arange(800) + .5) * strip.shape[1] / 800).astype(int)] // 255
def gap_model(split, first):
    return np.r_[red[:split], np.ones(first), red[split:781], np.ones(19-first)]
fits = [(split, first) for split in range(782) for first in range(20)
        if np.array_equal(cells, gap_model(split, first))]
pixels = np.asarray(Image.open(folder / "pixelalpha.png").convert("L"))
columns = (7 + (np.arange(640) + .5) * 4.902).astype(int)
rows = (pixels[[3, 8]][:, columns] > 127).ravel()
assert np.array_equal(rows, red)
raster = cells[((np.arange(strip.shape[1]) + .5) * 800 / strip.shape[1]).astype(int)]

def affine(s, a, b):
    return "".join(chr(97 + (a*(ord(c)-97)+b) % 26) if c.isalpha() else c for c in s)

genre = "hoof dovoi"
book = (folder / "The Epic Of Gilgamesh.txt").read_text(encoding="utf-8-sig").lower()
encoded = (folder / "enkidu.txt").read_bytes().translate(bytes.maketrans(b"UVWXYZ", b"FEDCBA"))
manifesto = bytes.fromhex(encoded.decode()).decode().lower()
corpora = [set(zip(tokens, tokens[1:])) for tokens in
           [re.findall("[a-z]+", source) for source in (book, manifesto)]]
variants = [affine(genre, a, b) for a in range(26) if gcd(a, 26) == 1 for b in range(26)]
letters = [ord(c)-97 for c in "ryoos"]
def keyed(sign):
    text = "".join(chr(97 + (ord(c)-97 + sign*letters[i % 5]) % 26)
                   for i,c in enumerate(genre.replace(" ", "")))
    return text[:4]+" "+text[4:]
combos = {key: [affine(genre,a,b) for a,b in pairs] for key,pairs in {
    "gap widths used as affine coefficients (7 is invertible)": [(7,12)],
    "version digits used as affine coefficients (3 is invertible)": [(3,4)],
    "displacement of plus or minus 43": [(1,43),(1,-43)]}.items()}
combos["repeating RYOOS key, subtract or add"] = [keyed(-1),keyed(1)]
print(json.dumps({
    "input_sha256": {n: hashlib.sha256((folder/n).read_bytes()).hexdigest() for n in
                     (tablet_name,"pixelalpha.png","fc4.png","enkidu.txt","The Epic Of Gilgamesh.txt")},
    "coordinate_bytes":len(raw), "coordinate_red_samples":len(bits[::3]),
    "pixelalpha_thresholded_center_samples_matched":int((rows==red).sum()),
    "exhaustive_split_and_first_gap_fits": fits,
    "nearest_neighbor_mismatching_native_columns_zero_based":np.flatnonzero(raster != strip[0]//255).tolist(),
    "affine_keys":len(variants), "beep_outputs":[v for v in variants if v.startswith("beep ")],
    "full_affine_phrases_in_book_and_manifesto_respectively":[
        [v for v in variants if tuple(v.split()) in pairs] for pairs in corpora],
    "label_and_gap_key_tests":combos,
    "tested_keyed_phrases_found_in_either_source":[v for values in combos.values() for v in values
        if any(tuple(v.split()) in pairs for pairs in corpora)]
},indent=2))
