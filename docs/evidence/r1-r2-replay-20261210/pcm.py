"""Decode native-rate stereo audio with FFmpeg and verify the exact PCM bytes."""
import hashlib
import subprocess
import numpy as np

def decode(path, expected_pcm_sha256="9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d"):
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0",
        "-c:a", "pcm_s16le", "-f", "s16le", "-"
    ])
    if hashlib.sha256(raw).hexdigest() != expected_pcm_sha256:
        raise ValueError("Decoded PCM checksum differs")
    return np.frombuffer(raw, dtype="<i2").reshape(-1, 2)
