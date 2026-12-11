"""Measure the complete public comparison file and the pinned R1 carrier, preserving sample rate and untrimmed endings."""
import hashlib
import json
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np
from scipy.signal import correlate

ITEM = "reservierte-musik-2004"
TRACK = "La musica a Milano al tempo di Leonardo da Vinci -  La figurazione delle cose invisibili (1452 - 1519)/14. Leonardo da Vinci  -  Tre rebus musicali.flac"
URL = f"https://archive.org/download/{ITEM}/{quote(TRACK)}"
LABELS = ("hoof dovoi", "RYO OS 0.43")
RATE = 8000


def inspect_flac(file):
    assert file[:4] == b"fLaC"
    blocks = []
    pos = 4
    while True:
        flag = file[pos]
        size = int.from_bytes(file[pos + 1:pos + 4], "big")
        payload = file[pos + 4:pos + 4 + size]
        assert len(payload) == size
        entry = {"type": flag & 127, "bytes": size}
        if entry["type"] == 0:
            assert size == 34
            packed = int.from_bytes(payload[10:18], "big")
            entry.update(rate=packed >> 44, channels=1 + ((packed >> 41) & 7),
                         bits=1 + ((packed >> 36) & 31), frames=packed & ((1 << 36) - 1),
                         pcm_md5=payload[18:34].hex())
        blocks.append(entry)
        pos += 4 + size
        if flag & 128:
            return blocks, pos


def run(args):
    return subprocess.check_output(args)


def decode(path, mono=False):
    target = ["-ac", "1", "-ar", str(RATE), "-f", "f32le"] if mono else ["-c:a", "pcm_s16le", "-f", "s16le"]
    data = run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0", *target, "-"])
    return np.frombuffer(data, "<f4").astype(float) if mono else data


def positions(data, token):
    offsets = []
    start = 0
    while (pos := data.find(token, start)) != -1:
        offsets.append(pos)
        start = pos + len(token)
    return offsets


def scan(data):
    return {label: {enc: positions(data.lower(), label.lower().encode(enc))
                    for enc in ("ascii", "utf-16le", "utf-16be")} for label in LABELS}


def compare(reference, source):
    width = 4 * RATE
    cumulative = np.r_[0., np.cumsum(reference)]
    squares = np.r_[0., np.cumsum(reference ** 2)]
    variance = squares[width:] - squares[:-width] - (cumulative[width:] - cumulative[:-width]) ** 2 / width
    denom = np.sqrt(np.maximum(1e-12, variance))
    def best(window):
        centered = window - window.mean()
        score = correlate(reference, centered, mode="valid", method="fft") / (np.linalg.norm(centered) * denom)
        idx = int(np.argmax(np.abs(score)))
        return idx, round(float(score[idx]), 7)
    assert best(reference[17*RATE:21*RATE]) == (17*RATE, 1.)
    rows = []
    for sec in (2, 14, 28, 42, 56, 70, 84, 98, 112, 123):
        window = source[sec * RATE:sec * RATE + width]
        idx, score = best(window)
        _, backward = best(window[::-1])
        rows.append({"source_seconds": sec, "r1_minus_source_seconds": idx/RATE - sec,
                     "correlation": score, "reversed_control": backward})
    return rows


def ending(data, sample_rate):
    stereo = np.frombuffer(data, "<i2").reshape(-1, 2).astype(np.int32)
    nonzero = np.flatnonzero(np.any(stereo != 0, axis=1))
    return {"frames": len(stereo), "duration_seconds": len(stereo)/sample_rate,
            "final_500_bytes_sha256": hashlib.sha256(data[-500:]).hexdigest(),
            "final_500_bytes_nonzero": sum(b != 0 for b in data[-500:]),
            "peak_abs_native_s16_last_125_frames": int(np.max(np.abs(stereo[-125:]))),
            "trailing_fully_zero_frames": len(stereo) - int(nonzero[-1]) - 1 if len(nonzero) else len(stereo)}


def main(reference, output):
    if output.exists():
        raise ValueError("Choose a fresh output file.")
    ref_hash = hashlib.sha256(reference.read_bytes()).hexdigest()
    assert ref_hash == "57674107710cdac58fe68b30cb3c05e3334ece55bc0d71deba84ccd2a8fb3575"
    r1 = decode(reference)
    assert hashlib.sha256(r1).hexdigest() == "9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d"
    with urlopen(URL, timeout=60) as response:
        file = response.read(9272291)
    assert len(file) == 9272290 and hashlib.sha1(file).hexdigest() == "b7846780490a9014c44afce49776366e154d02d8"
    blocks, boundary = inspect_flac(file)
    info = blocks[0]
    assert (info["rate"], info["bits"], info["channels"]) == (44100,16,2)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "candidate.flac"
        path.write_bytes(file)
        source = decode(path)
        native_md5 = hashlib.md5(source).hexdigest()
        print("Streaminfo:", info, "decoded frames:", len(source)//4, "MD5:", native_md5, flush=True)
        assert info["frames"] in (0, len(source)//4) and info["pcm_md5"] in ("0"*32, native_md5)
        import ctypes
        import ctypes.util
        class SoundInfo(ctypes.Structure):
            _fields_ = [("frames",ctypes.c_int64),("samplerate",ctypes.c_int),("channels",ctypes.c_int),
                        ("format",ctypes.c_int),("sections",ctypes.c_int),("seekable",ctypes.c_int)]
        lib = ctypes.CDLL(ctypes.util.find_library("sndfile"))
        lib.sf_open.argtypes = [ctypes.c_char_p,ctypes.c_int,ctypes.POINTER(SoundInfo)]
        lib.sf_open.restype = ctypes.c_void_p
        lib.sf_readf_short.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_short),ctypes.c_int64]
        lib.sf_readf_short.restype = ctypes.c_int64
        lib.sf_close.argtypes = [ctypes.c_void_p]
        sf = SoundInfo()
        handle = lib.sf_open(bytes(path), 0x10, ctypes.byref(sf))
        assert handle and (sf.samplerate,sf.channels)==(44100,2) and sys.byteorder == "little"
        buf = (ctypes.c_short * (2 * 4096))()
        other = hashlib.sha256()
        count = 0
        while n := lib.sf_readf_short(handle,buf,4096):
            assert n > 0
            other.update(ctypes.string_at(buf,n*4))
            count += n
        assert lib.sf_close(handle)==0 and count*4==len(source) and other.hexdigest()==hashlib.sha256(source).hexdigest()
        tags = json.loads(run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", str(path)]))
        rows = compare(decode(reference, True), decode(path, True))
    r1_start = (len(r1) - 500) / (4*48000)
    offsets = [r["r1_minus_source_seconds"] for r in rows]
    offset = float(np.median(offsets))
    report = {"source_url": URL, "source_deposit_utc": "2026-08-25 (post-R1)", "flac_sha256": hashlib.sha256(file).hexdigest(),
              "flac_md5": hashlib.md5(file).hexdigest(), "flac_blocks": blocks, "ordinary_tags": tags,
              "native_pcm_md5": native_md5, "native_pcm_crc32": f"{zlib.crc32(source):08x}",
              "accuraterip_v1_internal_track": f"{int((np.frombuffer(source,dtype='<u4').astype(np.uint64) * np.arange(1,len(source)//4+1,dtype=np.uint64)).sum(dtype=np.uint64)) & 0xffffffff:08x}",
              "alternate_libsndfile_frames": count, "alternate_libsndfile_s16le_sha256": other.hexdigest(),
              "r1_sha256": ref_hash, "lossless_decoded_pcm_sha256": hashlib.sha256(source).hexdigest(),
              "file_label_offsets": scan(file), "metadata_block_label_offsets": scan(file[:boundary]),
              "native_pcm_label_offsets": scan(source), "r1_tail_control_label_offsets": scan(r1[-500:]),
              "source_ending": ending(source, 44100), "r1_ending": ending(r1, 48000), "waveform_alignment": rows,
              "r1_payload_start_seconds": r1_start, "median_r1_minus_source_seconds": offset,
              "source_endpoint_mapped_to_r1_seconds": len(source)/4/44100 + offset}
    print(json.dumps({k: report[k] for k in ("source_ending","r1_ending","median_r1_minus_source_seconds","source_endpoint_mapped_to_r1_seconds","ordinary_tags","waveform_alignment")},ensure_ascii=False))
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")

if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
