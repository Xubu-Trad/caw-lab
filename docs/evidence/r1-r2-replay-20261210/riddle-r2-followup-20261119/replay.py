"""Run with Python 3 and the path to a caw-lab canon checkout."""
import argparse
import hashlib
import itertools
import json
import math
import re
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("lab", type=Path)
lab = parser.parse_args().lab
proof = lab / "layers/R2-020_hex_transposition/EVIDENCE"
tx = json.loads((lab / "docs/evidence/endpoint_2026-09-05/chain/r2_rpc_response.json").read_bytes())["result"]
source = (proof / "zrUfKaKV.hex").read_bytes()
expected = "2a77d034354b3ee698dd0266f93dfd5627e033cb8f79ec891498b80b7eab0e52"
digest = lambda b: hashlib.sha256(b).hexdigest()
assert digest(source) == "18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76"
assert re.fullmatch(b"[0-9a-f]{2884}", source)
assert tx["hash"] == "0xcae4b15350b3ccc2b37fec5caa718560241ec181bc49741d5d1199d1d32412d4"
assert tx["from"] == tx["to"] and bytes.fromhex(tx["input"][2:]) == b"zrUfKaKV"
wei = int(tx["value"], 16)
assert wei == 999 * 10**15
digits = f"{wei:018d}".rstrip("0")
assert digits == "999"

def distribute(step, offset):
    placed = bytearray(len(source))
    for i, digit in enumerate(source):
        placed[(offset + i * step) % len(source)] = digit
    return bytes.fromhex(placed.decode("ascii"))

def measure(b):
    return {"sha256": digest(b), "printable_or_lf": sum(c == 10 or 32 <= c <= 126 for c in b),
            "equals_published_plaintext": digest(b) == expected}

tested = []
# Try the announced repeated digit, the first two digits, the full group,
# and the other single decimal digits. An even or non-coprime step fails
# to cover all positions at any offset. Use the same offset policy throughout.
for step in sorted(set(range(1, 10)) | {int(digits[:n]) for n in range(1, 4)}):
    d = math.gcd(step, len(source))
    entry = {"step": step, "positions_covered": len(source) // d}
    if d == 1:
        entry["start_zero"] = measure(distribute(step, 0))
        entry["start_at_remainder"] = measure(distribute(step, len(source) % step))
        if step in (9, 99, 999):
            entry["backwards_from_remainder"] = measure(distribute(-step, len(source) % step))
    tested.append(entry)

step = int(digits[0])
quotient, remainder = divmod(len(source), step)
plain = distribute(step, remainder)
assert digest(plain) == expected
text = plain.decode("ascii")
zero = distribute(step, 0)
rows = text.splitlines()
tokens = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)*", text.lower())
runs = []
for token, group in itertools.groupby(tokens):
    count = sum(1 for _ in group)
    if count > 1:
        runs.append({"token": token, "length": count})

print(json.dumps({
    "announcing_id": bytes.fromhex(tx["input"][2:]).decode("ascii"),
    "announcing_value_wei": str(wei),
    "ciphertext_hex_characters": len(source),
    "nine_column_quotient": quotient,
    "nine_column_remainder": remainder,
    "zero_offset_9": {"first": zero[:18].decode(), "last": zero[-12:].decode(),
                     "rotate_final_two_bytes_to_front_matches": zero[-2:] + zero[:-2] == plain},
    "source_driven_controls": tested,
    "printed_rows": len(rows),
    "empty_rows": sum(not r.strip() for r in rows),
    "nonempty_rows": sum(bool(r.strip()) for r in rows),
    "only_consecutive_repetitions": runs,
    "total_very_occurrences": tokens.count("very"),
    "line_endings": {"lf": plain.count(b"\n"), "cr": plain.count(b"\r"),
                     "trailing_newline": plain.endswith(b"\n")},
}, indent=2))
