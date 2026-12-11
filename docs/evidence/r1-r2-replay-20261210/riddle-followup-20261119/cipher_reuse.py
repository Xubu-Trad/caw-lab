"""Check repeat applications of the R2 rule and its two literal transfers to R1."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile


def sha(value):
    return hashlib.sha256(value).hexdigest()


def require_hash(value, expected):
    if sha(value) != expected:
        raise ValueError(f"Wrong input: {sha(value)}")
    return value


def take(hex_digits, start, stride):
    length = len(hex_digits)
    if math.gcd(stride, length) != 1:
        raise ValueError("This stride would omit part of the input")
    return bytes(hex_digits[(start + stride * i) % length] for i in range(length))


def describe(hex_digits):
    plain = bytes.fromhex(hex_digits.decode("ascii"))
    allowed = sum(byte in (9, 10, 13) or 32 <= byte <= 126 for byte in plain)
    return {"byte_count": len(plain), "ascii_text_bytes": allowed,
            "sha256": sha(plain), "preview_repr": repr(plain[:80])}


def complete_orbit(cipher):
    current = cipher
    records = []
    while True:
        row = describe(current)
        records.append({"power": len(records), **row})
        current = take(current, 320, 641)
        if current == cipher:
            break
        if len(records) > len(cipher):
            raise AssertionError("Expected a finite orbit within this input bound")
    assert records[1]["sha256"] == "2a77d034354b3ee698dd0266f93dfd5627e033cb8f79ec891498b80b7eab0e52"
    clear_hex = take(cipher, 320, 641)
    assert take(clear_hex, 4, 9) == cipher
    return records


def reuse(name, hex_digits):
    divisor = math.gcd(9, len(hex_digits))
    return {"source": name, "hex_characters": len(hex_digits), "original": describe(hex_digits),
            "fixed_320_641_readout": describe(take(hex_digits, 320, 641)),
            "fixed_4_9_writeout_positions_covered": len(hex_digits) // divisor,
            "fixed_4_9_writeout_invertible": divisor == 1}


def read_grid(cipher, column_order):
    width = len(column_order)
    assert sorted(column_order) == list(range(width))
    short, extra = divmod(len(cipher), width)
    columns = [None] * width
    lengths = []
    offset = 0
    for index in column_order:
        length = short + int(index < extra)
        columns[index] = cipher[offset:offset + length]
        offset += length
        lengths.append(length)
    assert offset == len(cipher)
    readout = bytes(col[row] for row in range(short + bool(extra)) for col in columns if row < len(col))
    return {"column_order_one_based": [i + 1 for i in column_order], "incoming_lengths": lengths,
            "readout": describe(readout)}


def check(lab):
    layers = lab / "layers"
    r2 = require_hash((layers / "R2-020_hex_transposition/EVIDENCE/zrUfKaKV.hex").read_bytes(),
                      "18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76")
    bundle = lab / "docs/evidence/r1-reproduction-20261111/R1-Ten-Reproduction-20261111-v3.zip"
    require_hash(bundle.read_bytes(), "748de57f61df4a6c8c7749dc091dd9305a703fd6c6182785a49f85a427f41fbf")
    with ZipFile(bundle) as archive:
        tablet = archive.read("caption/r1-tablet.png")
        encoded_manifesto = archive.read("enkidu.txt")
    marker = b"\x00\x00\x00\x00IEND\xae\x42\x60"
    assert tablet.count(marker) == 1 and tablet.endswith(b"\x82\r\n\r\n")
    verse_hex = b"".join(tablet.split(marker)[1][:-5].split())
    manifesto_hex = encoded_manifesto.translate(bytes.maketrans(b"UVWXYZ", b"FEDCBA"))
    assert describe(verse_hex)["sha256"] == "c1dfa2443b0a167034ae06ea67bcac44f1c3714d54a8c671d971b9613f5de19a"
    assert describe(manifesto_hex)["sha256"] == "03fa37cfe06c7d06d590020e9fcf8c67b4131671c10d48a6f1ef0283df8cfb22"
    rows = complete_orbit(r2)
    grid = read_grid(r2, [4, 0, 5, 1, 6, 2, 7, 3, 8])
    assert grid["readout"]["sha256"] == rows[1]["sha256"]
    return {"r2": {"orbit_length": len(rows), "all_text_powers": [
        row["power"] for row in rows if row["ascii_text_bytes"] == row["byte_count"]],
        "other_highest_text_count": max(row["ascii_text_bytes"] for row in rows if row["power"] != 1),
        "grid": grid, "straight_columns_control": read_grid(r2, range(9)),
        "opposite_half_first_control": read_grid(r2, [0, 4, 1, 5, 2, 6, 3, 7, 8]),
        "rounds": rows}, "r1": [reuse("tablet verse", verse_hex), reuse("audio manifesto", manifesto_hex)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.lab), indent=2))
