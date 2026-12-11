"""Verify the saved BDI 103 database records offline with Python 3."""

import base64
import hashlib
import json
import struct
import xml.etree.ElementTree as ET
from decimal import Decimal
from itertools import accumulate
from pathlib import Path


root = Path(__file__).resolve().parent
row = json.loads((root / "ctdb-entry.json").read_bytes())
xml = ET.parse(root / "ctdb-lookup.xml").getroot().find("{*}entry")
archive = json.loads((root / "archive-catalog-extract.json").read_bytes())
durations = archive["albumFlacDurations"]
assert [int(track["track"]) for track in durations] == list(range(1, 28))
sectors = [round(Decimal(track["length"]) * 75) for track in durations]
offsets = [0, *accumulate(sectors)]
assert offsets == list(map(int, row["track_offsets"].split()))
assert offsets == list(map(int, xml.attrib["toc"].split(":")))
assert row["id"] == int(xml.attrib["id"]) == 9499012
assert row["sub_count"] == int(xml.attrib["confidence"]) == 2
assert f"{row['track_crcs'][13] & 0xffffffff:08x}" == xml.attrib["trackcrcs"].split()[13] == "495bccac"
assert f"{row['crc32']:08x}" == xml.attrib["crc32"] == "04d09dcf"

parity = base64.b64decode((root / "ctdb-parity-9499012.bin.b64").read_bytes())
parity_headers = (root / "ctdb-parity-9499012.bin.headers.txt").read_text()
stride_bytes = int(xml.attrib["stride"]) * 2 * 2
words = int(xml.attrib["npar"])
assert len(parity) == stride_bytes * words == 188160
syndrome = b"".join(parity[i * stride_bytes:i * stride_bytes + 2] for i in range(words))
assert base64.b64encode(syndrome).decode() == xml.attrib["syndrome"]
assert ('ETag: "' + hashlib.md5(parity).hexdigest() + '"') in parity_headers
assert "Last-Modified: Sun, 18 Apr 2021 21:20:04 GMT" in parity_headers
assert hashlib.sha256(parity).hexdigest() == "60e0fb18259cddf639fb7e53403df5a895b1503d313c4c1bc8ef29dcdc6211b2"

ar = base64.b64decode((root / "accuraterip.bin.b64").read_bytes())
count, id1, id2, cddb = struct.unpack_from("<BIII", ar)
digit_sum = sum(sum(int(d) for d in str((x + 150) // 75)) for x in offsets[:-1])
assert count == 27 and len(ar) == 13 + count * 9
assert id1 == sum(offsets)
assert id2 == sum((i + 1) * max(1, val) for i, val in enumerate(offsets))
assert cddb == ((digit_sum % 255) << 24) | ((offsets[-1] // 75) << 8) | count
conf, crc, crc450 = struct.unpack_from("<BII", ar, 13 + 13 * 9)
assert (conf, crc, crc450) == (1, 0x64505DC5, 0x6C0F48F9)

print(json.dumps({
    "ctdbEntry": row["id"], "ctdbTOCID": row["tocid"], "ctdbConfidence": row["sub_count"],
    "track": 14, "startSector": offsets[13], "nextTrackSector": offsets[14],
    "sectors": sectors[13], "stereoFrames": sectors[13] * 588,
    "ctdbTrackCRC32": xml.attrib["trackcrcs"].split()[13],
    "ctdbDiscCRC32": xml.attrib["crc32"], "syndromeBase64": xml.attrib["syndrome"],
    "paritySha256": hashlib.sha256(parity).hexdigest(),
    "accurateRipConfidence": conf, "accurateRipCRC": f"{crc:08x}",
    "accurateRipFrame450CRC": f"{crc450:08x}",
}, indent=2))
