"""Compare the faint high band of R1 to native CD audio and a dated excerpt.

Run with Python 3, numpy and soundfile. Arguments are the preserved R1 WAV, the
comparison FLAC, and the March 2019 MP3. No audio is written or resampled.
"""
import argparse
import hashlib
import json
from pathlib import Path
import wave

import numpy as np
import soundfile as sf


BANDS = [(500, 3000), (15000, 18000), (18000, 19000), (19000, 19500),
         (19500, 19600), (19600, 19700), (19700, 20000), (20000, 21000)]


def digest(b):
    return hashlib.sha256(b).hexdigest()


def checked_audio(path, expected):
    if digest(path.read_bytes()) != expected:
        raise ValueError(f"Unexpected source file {path.name}")
    data, rate = sf.read(path, dtype="int16", always_2d=True)
    assert data.shape[1] == 2
    return data, rate


def spectrum(samples, rate, t, channel):
    # Each 100-ms frame gives exactly 10 Hz per bin at both sampling rates.
    length = rate // 10
    start = round(t * rate)
    x = samples[start:start + length].astype(float)
    if len(x) != length:
        raise ValueError("Window extends past recording")
    lanes = (x[:, 0] + channel * x[:, 1]) / 65536
    w = np.hanning(length)
    return np.fft.rfft(lanes * w) * 2 / w.sum()


def db(value):
    return float(10 * np.log10(np.maximum(value, 1e-30)))


def measure(a, ar, b, br, offset, duration, channel):
    # Fixed offset from the earlier full-band comparison. Exclude track edges
    # and the known DeepSound data at the beginning of R1.
    times = np.arange(1., duration - 1., .1)
    limit = 2100
    ax = np.array([spectrum(a, ar, t + offset, channel)[:limit] for t in times])
    bx = np.array([spectrum(b, br, t, channel)[:limit] for t in times])
    n = (len(times) // 5) * 5
    ax, bx = ax[:n], bx[:n]
    ap, bp = abs(ax)**2, abs(bx)**2
    def coherence(first, other):
        per_bin = abs((first * other.conjugate()).mean(axis=0))**2
        norm = (abs(first)**2).mean(axis=0) * (abs(other)**2).mean(axis=0)
        return np.divide(per_bin, norm, out=np.zeros_like(per_bin), where=norm > 0)
    sync = coherence(ax, bx)
    shifted = coherence(ax, np.roll(bx, 100, axis=0))
    results = {}
    for lo, hi in BANDS:
        sl = slice(lo//10, hi//10)
        ea = ap[:, sl].sum(axis=1).reshape(-1, 5).mean(axis=1)
        eb = bp[:, sl].sum(axis=1).reshape(-1, 5).mean(axis=1)
        da, de = 10*np.log10(np.maximum(ea, 1e-30)), 10*np.log10(np.maximum(eb, 1e-30))
        results[f"{lo}-{hi}"] = {
            "r1_median_db_per_bin": round(db(np.median(ea)/(hi//10-lo//10)), 2),
            "reference_median_db_per_bin": round(db(np.median(eb)/(hi//10-lo//10)), 2),
            "half_second_db_envelope_r": round(float(np.corrcoef(da, de)[0, 1]), 4),
            "reversed_envelope_r": round(float(np.corrcoef(da, de[::-1])[0, 1]), 4),
            "median_bin_coherence": round(float(np.median(sync[sl])), 4),
            "ten_second_shift_control_coherence": round(float(np.median(shifted[sl])), 4)}
    return {"aligned_windows": n, "r1_minus_reference_seconds": offset, "bands": results}


def run(args):
    with wave.open(str(args.r1), "rb") as handle:
        pcm = handle.readframes(handle.getnframes())
        ar = handle.getframerate()
    assert digest(pcm) == "9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d"
    assert ar == 48000
    r1 = np.frombuffer(pcm, "<i2").reshape(-1, 2)
    cd, cd_rate = checked_audio(args.flac, "a1224d602a8ba4a3fa9f89acf6dc0d8420eb2fb90951492dbfebdb588fca2125")
    assert digest(cd.astype("<i2").tobytes()) == "7a5595b42acadb68ce3cdc947bad75cf682486a5981de4456c2d1a832fda1e63"
    old, old_rate = checked_audio(args.mp3, "7d7fd2de24366d3a425515b417e47e97f9caf8775360f6b496143f6ef222e209")
    # Independent same-recording/time-shift controls using a three-second
    # crop, including a quiet high band. Spectral phase is retained.
    identity = measure(cd[:3*cd_rate], cd_rate, cd[:3*cd_rate], cd_rate, 0, 3, 1)
    assert all(x["median_bin_coherence"] == 1 for x in identity["bands"].values())
    return {name: {lane:measure(r1, ar, ref, rr, offset, duration, sign)
                   for lane,sign in [("mid",1),("side",-1)]}
            for name, ref, rr, offset, duration in [
                ("cd_reference", cd, cd_rate, .012, min(len(cd)/cd_rate,len(r1)/ar-.012)),
                ("festival_2019", old, old_rate, 18.511, min(len(old)/old_rate,len(r1)/ar-18.511))]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["r1", "flac", "mp3"]:
        parser.add_argument(name, type=Path)
    print(json.dumps(run(parser.parse_args()), indent=2))
