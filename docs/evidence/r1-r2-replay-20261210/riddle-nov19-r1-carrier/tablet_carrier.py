"""Test whether the original R1 PNG uses extra compression bytes or row-filter choices."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image


def decompress(payload):
    decoder = zlib.decompressobj()
    result = decoder.decompress(payload) + decoder.flush()
    assert decoder.eof
    return result, decoder.unused_data


def recompressions(raw, original):
    found = []
    for level in range(1, 10):
        for name, strategy in [('default', zlib.Z_DEFAULT_STRATEGY), ('filtered', zlib.Z_FILTERED)]:
            enc = zlib.compressobj(level, zlib.DEFLATED, 15, 8, strategy)
            if enc.compress(raw) + enc.flush() == original:
                found.append([level, name])
    return found


def score_rows(pixels, raw):
    actual = np.frombuffer(raw, dtype=np.uint8).reshape(len(pixels), -1)
    prev = np.zeros_like(pixels[0])
    deviations, ties, hist = [], [], Counter()
    for y, row in enumerate(pixels):
        left = np.zeros_like(row)
        left[1:] = row[:-1]
        corner = np.zeros_like(row)
        corner[1:] = prev[:-1]
        p = left + prev - corner
        a, b, c = (np.abs(p - v) for v in (left, prev, corner))
        paeth = np.where((a <= b) & (a <= c), left, np.where(b <= c, prev, corner))
        residuals = [((row - pred) % 256).astype(np.uint8) for pred in
                     (0, left, prev, (left + prev) // 2, paeth)]
        method = int(actual[y, 0])
        assert np.array_equal(residuals[method].ravel(), actual[y, 1:])
        costs = [int(np.abs(v.view(np.int8).astype(np.int16)).sum()) for v in residuals]
        winners = [i for i, cost in enumerate(costs) if cost == min(costs)]
        if method != winners[0]:
            deviations.append(y)
        if len(winners) > 1:
            ties.append(y)
        hist[method] += 1
        prev = row
    return dict(counts=dict(hist), first_minimum_deviations=deviations, ties=ties)


def run(path):
    data = path.read_bytes()
    sha = lambda val: hashlib.sha256(val).hexdigest()
    assert sha(data) == '889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41'
    chunks, compressed, streams, sizes = Counter(), bytearray(), [], []
    xmp = {}
    pos = 8
    while True:
        n, kind = struct.unpack_from('>I4s', data, pos)
        chunks[kind.decode()] += 1
        if kind == b'IEND':
            break
        payload = data[pos+8:pos+8+n]
        assert int.from_bytes(data[pos+8+n:pos+12+n], 'big') == zlib.crc32(kind+payload)
        if kind == b'IDAT':
            compressed.extend(payload)
            sizes.append(n)
        if kind in (b'zTXt', b'iCCP'):
            key, encoded = payload.split(b'\x00', 1)
            assert encoded[0] == 0
            streams.append((key.decode(), encoded[1:]))
        if kind == b'iTXt':
            key, data_utf8 = payload.split(b'\0\0\0\0\0', 1)
            assert key == b'XML:com.adobe.xmp'
            pad = data_utf8.split(b'</x:xmpmeta>',1)[1].split(b'<?xpacket end=',1)[0]
            xmp = dict(keyword=key.decode(), compressed=False, interpacket_padding_size=len(pad),
                       padding_byte_counts=dict(Counter(pad)), padding_line_lengths=list(map(len,pad.splitlines())))
        pos += 12 + n
    streams.append(('IDAT', bytes(compressed)))
    results = {}
    for name, packed in streams:
        raw, extra = decompress(packed)
        results[name] = dict(compressed_size=len(packed), uncompressed_size=len(raw), extra_bytes=len(extra),
                             sha256=sha(packed), exact_reencodes=recompressions(raw, packed))
        assert decompress(packed+b'CONTROL')[1] == extra+b'CONTROL'
    raw, _ = decompress(compressed)
    px = np.asarray(Image.open(path), dtype=np.int16)
    filter_result = score_rows(px, raw)
    # Alternate valid filter for the first row; bytes represent the exact same
    # pixels. The residual-choice test must detect the changed encoding.
    assert raw[0] != 0
    alt = bytes([0]) + px[0].astype(np.uint8).tobytes() + raw[1 + px.shape[1]*4:]
    alternative = score_rows(px, alt)['first_minimum_deviations']
    assert 0 in alternative
    return dict(tablet_sha256=sha(data), chunks=chunks, idat_sizes=dict(Counter(sizes)),
                streams=results, rows=filter_result, xmp=xmp, deliberately_refiltered_rows_detected=alternative,
                sentinel_checks=len(streams), zlib=zlib.ZLIB_RUNTIME_VERSION)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    print(json.dumps(run(parser.parse_args().image), indent=2))
