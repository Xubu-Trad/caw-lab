"""Audit the archived audio, Enkidu and R2 offline. Requires Python and cryptography.

Run: python audio-r2-replay.py "<Telegram Desktop directory>" > audio-r2-results.json
FFmpeg must be on PATH. --pcm accepts a separately decoded raw 48 kHz stereo
signed-16-bit little-endian stream, which is checked against its full SHA-256.
"""
import argparse
from collections import Counter
from hashlib import md5, sha1, sha256
import json
from pathlib import Path
import struct
import subprocess

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


CID = "QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV"


def digest(data):
    return sha256(data).hexdigest()


def require(value, detail):
    if not value:
        raise ValueError(detail)


def varint(n):
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def blob(number, data):
    return varint(number * 8 + 2) + varint(len(data)) + data


def uint(number, value):
    return varint(number * 8) + varint(value)


def legacy_cid(audio):
    chunks = [audio[i:i+262144] for i in range(0, len(audio), 262144)]
    links = []
    for chunk in chunks:
        node = blob(1, uint(1, 2) + blob(2, chunk) + uint(3, len(chunk)))
        link = blob(1, b"\x12\x20" + sha256(node).digest()) + blob(2, b"") + uint(3, len(node))
        links.append(blob(2, link))
    data = uint(1, 2) + uint(3, len(audio)) + b"".join(uint(4, len(c)) for c in chunks)
    root = b"".join(links) + blob(1, data)
    number = int.from_bytes(b"\x12\x20" + sha256(root).digest(), "big")
    result = ""
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    while number:
        number, digit = divmod(number, 58)
        result = alphabet[digit] + result
    return result


def audio_checks(folder, audio, pcm):
    require(digest(pcm) == "9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d", "PCM mismatch")
    desc = struct.unpack("<4sHHIIIIIII16s", audio[:52])
    header = struct.unpack("<HHIIIHHI", audio[52:76])
    _, version, _, dsize, hsize, seek, wav_header, frame_low, frame_high, wav_tail, md5_stored = desc
    _, flags, blocks, final_blocks, frames, bits, channels, rate = header
    start = dsize + hsize + seek + wav_header
    frame_length = frame_low + (frame_high << 32)
    require(start + frame_length == len(audio) and wav_header == wav_tail == 0, "APE section bounds")
    require(md5(audio[start:] + audio[dsize:start]).digest() == md5_stored, "APE descriptor MD5")
    frame_count = (frames - 1) * blocks + final_blocks
    require(frame_count * bits // 8 * channels == len(pcm), "PCM byte count")
    formatted = audio.replace(b"\r\n", b"\n").replace(b"\r\n", b"\n")
    formatted = formatted.translate(bytes.maketrans(bytes([0, 7, 11, 13]), bytes([32, 32, 10, 10])))
    cid = legacy_cid(audio)
    require(cid == CID, "CID mismatch")
    audio_names = [CID, CID + " (2)", CID + ".ape", CID + ".ape.stripped"]
    equals_audio = [name for name in audio_names if (folder / name).read_bytes() == audio]
    text_names = [CID + ".txt", CID + ".ape.txt"]
    equals_text = [name for name in text_names if (folder / name).read_bytes() == formatted]
    require(len(equals_audio) == len(audio_names) and len(equals_text) == len(text_names), "File copy differs")
    tail = pcm[-500:]
    require(tail[:4] == b"LIST" and tail[8:12] == b"INFO" and tail[244:248] == b"id3 ", "Missing RIFF chunks")
    riff = {}
    pos = 12
    while pos < 244:
        tag, n = struct.unpack_from("<4sI", tail, pos)
        riff[tag.decode()] = tail[pos+8:pos+8+n].rstrip(b"\x00").decode()
        pos += 8 + n + n % 2
    id3 = {}
    require(tail[252:258] == b"ID3\x03\x00\x00", "ID3 version")
    pos = 262
    while pos < 490:
        tag, n = struct.unpack_from(">4sI", tail, pos)
        body = tail[pos+10:pos+10+n]
        # In this file all frames have Latin-1 text. COMM also has an
        # empty language field and a terminated empty short description.
        id3[tag.decode()] = body[5 if tag == b"COMM" else 1:].decode("latin-1")
        pos += 10 + n
    report = {
        "exact_audio_copies": equals_audio, "bytes": len(audio), "sha256": digest(audio),
        "unixfs_dag_pb_cidv0_35_chunks": cid,
        "control_last_bit_changed_cid": legacy_cid(audio[:-1] + bytes([audio[-1] ^ 1])),
        "version": version, "flags": flags, "frames": frames, "encoded_frames_start_byte": start,
        "encoded_frame_bytes": frame_length, "separate_wav_header_bytes": wav_header,
        "separate_wav_tail_bytes": wav_tail, "descriptor_md5_recomputed": md5_stored.hex(),
        "pcm": {"bytes": len(pcm), "sha256": digest(pcm), "samples_per_channel": frame_count,
                "channels": channels, "sample_rate": rate, "bits": bits},
        "pcm_tail": {"offset": len(pcm) - 500, "sha256": digest(tail), "riff_info": riff, "id3v23": id3},
        "text_derivatives": {"exactly_recreated": equals_text, "bytes": len(formatted), "sha256": digest(formatted),
                             "recipe": "Collapse CRLF to LF twice (including one CRCRLF). Then NUL and BEL become space; VT and CR become LF."},
    }
    return report


def manifesto_checks(folder, pcm):
    def nibble_bytes(carrier):
        return bytes((a & 15) << 4 | (b & 15) for a, b in zip(carrier[0::4], carrier[2::4]))

    # Public riddle password shown in the community walkthrough.
    key = b"enkidu".ljust(32, b"\x00")
    header = nibble_bytes(pcm[:104])
    require(header == b"DSCF\x04\x01" + sha1(key).digest(), "DeepSound header")
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    def decrypt(data):
        decoder = cipher.decryptor()
        return decoder.update(data) + decoder.finalize()
    first = decrypt(nibble_bytes(pcm[104:104+32*4]))
    require(first[:4] == b"DSSF" and first[4:24].rstrip(b"\0") == b"enkidu.txt", "Embedded filename")
    size = int.from_bytes(first[24:28], "big")
    n = (32 + size + 8 + 15) // 16 * 16
    recovered = decrypt(nibble_bytes(pcm[104:104+4*n]))
    payload = recovered[32:32+size]
    require(recovered[32+size:40+size] == b"\0\0\0\0DSSF", "Embedded file footer")
    require(payload == (folder/"enkidu.txt").read_bytes() == (folder/"enkidu (2).txt").read_bytes(), "Enkidu copies")
    truehex = payload.translate(bytes.maketrans(b"UVWXYZ", b"FEDCBA"))
    require(truehex == (folder/"maniifesto encoded hex string.txt").read_bytes(), "Alternate hex file")
    raw = bytes.fromhex(truehex.decode())
    normalized = raw.replace(b"\t", b" ")
    return {
        "public_password_matches_embedded_verifier": True, "decrypted_file": "enkidu.txt",
        "declared_bytes": size, "sha256": digest(payload), "equals_both_loose_files": True,
        "unmasked_hex_equals": "maniifesto encoded hex string.txt",
        "unmasked_hex_sha256": digest(truehex), "plaintext_bytes": len(raw),
        "preserved_plaintext_sha256": digest(raw), "single_space_for_each_tab_sha256": digest(normalized),
        "tabs": raw.count(b"\t"), "lines_with_tabs": sum(b"\t" in line for line in raw.splitlines()),
        "all_tabs_at_start_of_lines": all(b"\t" not in line.lstrip(b"\t") for line in raw.splitlines()),
        "lines_lf": raw.count(b"\n"), "decoded_first_line": raw.splitlines()[0].decode(),
        "contains_exact_audio_comment": b"CAW Is a decentralized social clearing house of trustless interaction " in raw,
        "mooning_offset": raw.find(b"mooning"), "moonning_offset": raw.find(b"moonning"),
    }


def r2_checks(folder):
    raw = (folder/"zrUfKaKV.txt").read_bytes()
    require(raw == (folder/"zrUfKaKV (2).txt").read_bytes(), "R2 copies")
    c = bytes.fromhex(raw.decode())
    n = len(c)
    intermediate = bytes((v & 240) | (c[(i+320) % n] & 15) for i, v in enumerate(c))
    result = bytes(intermediate[((i-2)*641) % n] for i in range(n))
    alternate = bytes.fromhex(bytes(raw[(320+641*i) % len(raw)] for i in range(len(raw))).decode())
    reconstructed = bytes(result.hex().encode()[(4 + 9*i) % len(raw)] for i in range(len(raw)))
    require(result == alternate and reconstructed == raw, "Independent forward or inverse mismatch")
    counts = {key:sum(32 <= (b ^ key) <= 126 for b in c) for key in range(256)}
    def score(indices):
        selected = [i for i in indices if c[i] >> 4 == 2]
        return [sum((c[(i+320) % n] & 15) == 0 for i in selected),len(selected)]
    return {"source_sha256": digest(raw), "hex_digits": len(raw), "binary_input_sha256": digest(c),
            "plaintext_bytes": len(result), "plaintext_sha256": digest(result), "whitespace_delimited_words": len(result.split()),
            "starts_with": result[:20].decode(), "ends_with": result.splitlines()[-1].decode(),
            "matches_byte_and_nibble_formulas": True, "inverse_roundtrip_all_hex_digits": True,
            "offset_320_space_matches_linear_and_eligible": score(range(n-320)),
            "offset_320_space_matches_circular_and_eligible": score(range(n)),
            "single_byte_xor_best_printable_ascii_count": max(counts.values()),
            "one_maximizing_xor_value_decimal": next(k for k,v in counts.items() if v==max(counts.values())),
            "unmodified_cipher_printable_ascii_count": counts[0],
            "high_nibble_frequency": dict(sorted(Counter(b>>4 for b in c).items()))}


def audit(folder, pcm):
    audio = (folder/(CID + ".ape")).read_bytes()
    midi = (folder/"teh song.midi").read_bytes()
    require(b"Sequenced by www.melobytes.com" in midi, "MIDI evidence")
    return {"audio": audio_checks(folder,audio,pcm), "r1_manifesto": manifesto_checks(folder,pcm), "r2": r2_checks(folder),
            "community_midi": {"file":"teh song.midi", "sha256": digest(midi), "bytes": len(midi),
                               "format_tracks_division": list(struct.unpack(">HHH", midi[8:14])),
                               "sequencer_text": "Sequenced by www.melobytes.com"}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--pcm", type=Path)
    args = parser.parse_args()
    if args.pcm:
        pcm = args.pcm.read_bytes()
    else:
        ffmpeg = ["ffmpeg", "-v", "error", "-i", str(args.archive/(CID + ".ape")),
                  "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"]
        pcm = subprocess.run(ffmpeg, check=True, stdout=subprocess.PIPE).stdout
    print(json.dumps(audit(args.archive, pcm), indent=2))
