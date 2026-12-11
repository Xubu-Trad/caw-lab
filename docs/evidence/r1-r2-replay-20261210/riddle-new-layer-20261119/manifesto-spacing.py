"""Usage: python manifesto-spacing.py R1-Ten-Reproduction-20261111-v3.zip zrUfKaKV.hex"""
import hashlib
import itertools
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile


def verified(data, expected):
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise ValueError(f"Unexpected input digest {digest}")
    return data


zip_path = Path(sys.argv[1])
verified(zip_path.read_bytes(), "748de57f61df4a6c8c7749dc091dd9305a703fd6c6182785a49f85a427f41fbf")
with ZipFile(zip_path) as bundle:
    png = verified(bundle.read("caption/r1-tablet.png"), "889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41")
    pseudohex = verified(bundle.read("enkidu.txt"), "4f4edfdece802b300aeab48932b115d83eb04575753bfd128a3cc47c5cc25b19")
    marker = b"\x00\x00\x00\x00IEND\xae\x42\x60"
    assert png.count(marker) == 1 and png.endswith(b"\x82\r\n\r\n")
    poem = verified(bytes.fromhex(png.split(marker)[1][:-5].decode("ascii")), "c1dfa2443b0a167034ae06ea67bcac44f1c3714d54a8c671d971b9613f5de19a")
    decoded_hex = pseudohex.translate(bytes.maketrans(b"UVWXYZ", b"FEDCBA"))
    manifesto = verified(bytes.fromhex(decoded_hex.decode("ascii")), "03fa37cfe06c7d06d590020e9fcf8c67b4131671c10d48a6f1ef0283df8cfb22")
    assert manifesto == bundle.read("comparison/manifesto.decoded-tabs-lf.txt")

r2_raw = verified(b"".join(Path(sys.argv[2]).read_bytes().split()), "18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76")
permuted = bytes(r2_raw[(320 + 641 * n) % 2884] for n in range(2884))
r2 = verified(bytes.fromhex(permuted.decode("ascii")), "2a77d034354b3ee698dd0266f93dfd5627e033cb8f79ec891498b80b7eab0e52")
rows = manifesto.splitlines()
depths = [len(s) - len(s.lstrip(b"\t")) for s in rows if s.startswith(b"\t")]
assert sum(depths) == manifesto.count(b"\t") == 60


def letters(depth, assignment):
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ "
    assert len(depth) % 3 == 0
    return "".join(alphabet[9 * assignment[a-1] + 3 * assignment[b-1] + assignment[c-1]]
                   for a, b, c in zip(depth[::3], depth[1::3], depth[2::3]))


def alphabet32(bits):
    assert len(bits) % 5 == 0
    symbols = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    return "".join(symbols[int("".join(map(str, bits[i:i+5])), 2)] for i in range(0, len(bits), 5))


bits = [int(s.endswith(b" ")) for s in rows]
found = {}
for label, text in (("tablet_verse", poem), ("audio_manifesto", manifesto), ("R2_text", r2)):
    found[label] = [{"offset_zero_based": m.start(), "line_one_based": text[:m.start()].count(b"\n")+1}
                    for m in re.finditer(rb"\borginal\b", text, re.I)]
print(json.dumps({
    "orginal": found,
    "first_verse_line_tokens": poem.decode("ascii").splitlines()[0].split(),
    "manifesto_line_count": len(rows),
    "indent_depth_counts": {i: depths.count(i) for i in (1, 2, 3)},
    "tab_only_lines": [i for i, s in enumerate(rows, 1) if s.startswith(b"\t") and not s.strip()],
    "ternary_paired_forward_reverse": {"".join(map(str, p)): [letters(depths, p), letters(depths[::-1], p)]
                                      for p in itertools.permutations(range(3))},
    "trailing_space_count": sum(bits),
    "trailing_space_forward_reverse_inverted_reverse_inverted":
        [alphabet32(a) for a in (bits, bits[::-1], [1-b for b in bits], [1-b for b in bits[::-1]])],
}, indent=2))
