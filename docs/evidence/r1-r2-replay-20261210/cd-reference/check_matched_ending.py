"""Examine the specific sample interval selected by the CD database checksum."""
import hashlib
import json
import sys
import zlib
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from scipy.signal import resample_poly

from compare_full import ITEM, TRACK, decode, ending, scan
from check_disc_offset import get

def main(reference, report, offset_report, out):
    if out.exists():
        raise ValueError("Use a fresh output path.")
    candidates = offset_report["matches"]
    assert len(candidates) == 1 and candidates[0]["crc32"] == "495bccac"
    shift = candidates[0]["offset_frames"]
    assert shift == 1304
    with urlopen(f"https://archive.org/metadata/{ITEM}/files", timeout=60) as response:
        entries = json.load(response)["result"]
    current = next(x for x in entries if x["name"] == TRACK)
    adjacent = next(x for x in entries if x["name"].startswith(TRACK.rsplit("/",1)[0]+"/15.") and x["name"].endswith(".flac"))
    source = get(current)
    assert hashlib.sha256(source).hexdigest() == report["lossless_decoded_pcm_sha256"]
    corrected = source[4*shift:] + get(adjacent)[:4*shift]
    assert zlib.crc32(corrected) == 0x495bccac
    r1 = decode(reference)
    assert hashlib.sha256(r1).hexdigest() == "9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d"
    offset = report["median_r1_minus_source_seconds"] + shift/44100
    start_sec = report["r1_payload_start_seconds"]
    start = round((start_sec-offset)*44100)
    end = round((len(r1)/4/48000-offset)*44100)
    pcm = np.frombuffer(corrected, "<i2").reshape(-1, 2)
    assert 0 < start < end < len(pcm)
    measured = pcm[start:end].astype("int32")
    assert all(not offsets for fields in scan(corrected).values() for offsets in fields.values())
    # Measure late waveform alignment at each original rate before projecting the label position.
    # Rank subsecond offsets around the independently measured alignment in several late windows.
    cd_mono = pcm.astype(float).mean(axis=1)
    cd_48k = resample_poly(cd_mono, 160, 147)
    r1_mono = np.frombuffer(r1, "<i2").reshape(-1,2).astype(float).mean(axis=1)
    late = []
    for sec in (125, 129, 131, 133, 134):
        width = 12000
        begin = sec*48000
        window = cd_48k[begin:begin+width]
        window = window-window.mean()
        predicted = begin+round(offset*48000)
        scores = []
        for n in range(predicted-48,predicted+49):
            sample = r1_mono[n:n+width]
            sample = sample-sample.mean()
            scores.append(float(np.dot(window,sample)/(np.linalg.norm(window)*np.linalg.norm(sample))))
        best = int(np.argmax(scores))
        late.append({"cd_seconds":sec,"r1_minus_cd_seconds":(predicted-48+best-begin)/48000,"correlation":scores[best]})
    obj={"source_track_crc32": report["native_pcm_crc32"], "matched_cd_crc32":"495bccac",
         "shift_stereo_frames":shift, "ms_shift":shift/44.1, "total_frames":len(pcm),
         "disc_aligned_pcm_sha256":hashlib.sha256(corrected).hexdigest(), "disc_aligned_label_offsets":scan(corrected),
         "disc_ending":ending(corrected,44100),"r1_ending":ending(r1,48000), "median_r1_minus_cd_seconds":offset,
         "projected_cd_interval_0based_frames":[start,end], "projected_cd_interval_peak_abs_s16":int(np.abs(measured).max()),
         "projected_offset_uncertainty":"Projection uses the ten musical windows; near-silent windows may not uniquely align.",
         "projected_last_cd_frame_time_on_r1":len(pcm)/44100+offset, "reference_payload_start":start_sec,
         "late_window_matches":late,"limits":"Track verification is a 32-bit error-detection match across full native samples. It authenticates no file tags or individual copy date."}
    out.write_text(json.dumps(obj,indent=2)+"\n")
    print(json.dumps(obj))

if __name__=="__main__":
    reference, source, offsets, out = map(Path,sys.argv[1:])
    main(reference, json.loads(source.read_text()), json.loads(offsets.read_text()), out)
