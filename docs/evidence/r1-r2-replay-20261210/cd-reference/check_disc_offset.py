"""Look for a CD-read offset that reconciles track 14 with published disc checksums."""
import ctypes
import ctypes.util
import hashlib
import json
import subprocess
import sys
import zlib
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np

from compare_full import ITEM, TRACK, decode


def get(meta):
    url = f"https://archive.org/download/{ITEM}/{quote(meta['name'])}"
    with urlopen(url, timeout=60) as response:
        compressed = response.read(int(meta["size"]) + 1)
    assert len(compressed) == int(meta["size"]) and hashlib.sha1(compressed).hexdigest() == meta["sha1"]
    return subprocess.run(["ffmpeg","-v","error","-f","flac","-i","pipe:0","-map","0:a:0","-c:a","pcm_s16le","-f","s16le","-"],
                          input=compressed,capture_output=True,check=True).stdout


def main(out, ref_result):
    if out.exists():
        raise ValueError("Pass a new output path.")
    with urlopen(f"https://archive.org/metadata/{ITEM}/files", timeout=60) as response:
        entries = json.load(response)["result"]
    root, _ = TRACK.rsplit("/", 1)
    files = {int(item["name"].rsplit("/",1)[-1][:2]): item for item in entries
             if item["name"].startswith(root+"/") and item["name"].endswith(".flac")}
    assert len(files) == 27
    radius = 2940
    audio = get(files[14])
    assert hashlib.sha256(audio).hexdigest() == ref_result["lossless_decoded_pcm_sha256"]
    prefix = get(files[13])[-radius*4:]
    suffix = get(files[15])[:radius*4]
    extended = prefix + audio + suffix
    frames = np.frombuffer(extended, dtype="<u4")
    width = len(audio)//4
    mask = (1<<32)-1
    size = radius*4
    common = extended[2*size:len(audio)]
    common_crc = zlib.crc32(common)
    lib = ctypes.CDLL(ctypes.util.find_library("z"))
    combine = lib.crc32_combine64
    combine.argtypes = [ctypes.c_ulong,ctypes.c_ulong,ctypes.c_int64]
    combine.restype = ctypes.c_ulong
    first = frames[:width].astype(np.uint64)
    total = int(first.sum()) & mask
    weight = int((first*np.arange(1,width+1,dtype=np.uint64)).sum()) & mask
    expected_crc = 0x495BCCAC
    expected_ar = 0x64505DC5
    matches = []
    zero = None
    for start in range(2*radius+1):
        left = extended[4*start:2*size]
        right = extended[len(audio):len(audio)+4*start]
        crc = combine(combine(zlib.crc32(left), common_crc, len(common)), zlib.crc32(right),len(right))
        offset = start-radius
        if offset in (-radius,0,radius) or crc == expected_crc:
            assert crc == zlib.crc32(extended[4*start:4*start+len(audio)])
        if crc == expected_crc or weight == expected_ar or offset == 0:
            products = frames[start:start+width].astype(np.uint64) * np.arange(1,width+1,dtype=np.uint64)
            ar2 = (int(np.sum(products>>32,dtype=np.uint64))+weight)&mask
            values = {"offset_frames": offset,"crc32": f"{crc:08x}","accuraterip_v1": f"{weight:08x}","accuraterip_v2": f"{ar2:08x}"}
            if offset == 0:
                zero = values
            if crc == expected_crc or weight == expected_ar or ar2 == expected_ar:
                matches.append(values)
        if start < 2*radius:
            incoming = int(frames[start+width])
            weight = (weight-total+width*incoming)&mask
            total = (total-int(frames[start])+incoming)&mask
    assert zero["crc32"] == ref_result["native_pcm_crc32"] and zero["accuraterip_v1"] == ref_result["accuraterip_v1_internal_track"]
    report={"track": TRACK, "decoded_sample_frames": width, "radius_frames": radius,"offsets_tested":2*radius+1,
            "offset_definition":"Positive shifts the beginning and end of the track later into the contiguous 13/14/15 files.",
            "cd_database_crc32":"495bccac","accuraterip_expected":"64505dc5","zero_offset":zero,"matches":matches,
            "scope":"Full internal track raw IEEE CRC32 and AccurateRip v1 at every offset. ARv2 at offset zero and any qualifying CRC/v1 hits only.",
            "adjacent_compressed_sha1":{str(i):files[i]["sha1"] for i in (13,14,15)}}
    out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))

if __name__=="__main__":
    main(Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_text()))
