"""Apply the R1 tablet bit-packing rule to signed stereo samples.

Run: python tablet_rule_audio.py fresh.wav r1-tablet.png zrUfKaKV.hex
Requires NumPy. Input WAV must decode to the canonical sample hash.
"""
import argparse
import collections
import hashlib
import json
import re
import wave
from pathlib import Path

import numpy as np

PCM = '9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d'
POEM = 'c1dfa2443b0a167034ae06ea67bcac44f1c3714d54a8c671d971b9613f5de19a'
R2 = '2a77d034354b3ee698dd0266f93dfd5627e033cb8f79ec891498b80b7eab0e52'
B58 = b'123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
CID = re.compile(rb'Qm[1-9A-HJ-NP-Za-km-z]{44}')
PAIRS = re.compile(rb'(?<![0-9])[1-9][0-9]{0,3}:[1-9][0-9]{0,2}(?:,[ \r\n]*[1-9][0-9]{0,3}:[1-9][0-9]{0,2}){2,}')
WORDS = re.compile(rb'(?<![A-Za-z])[A-Za-z]{2,18}(?:[ \r\n\t]+[A-Za-z]{2,18}){3,}(?![A-Za-z])')


def check_hash(b, digest):
    assert hashlib.sha256(b).hexdigest() == digest
    return b


def vocabulary(png, hexfile):
    raw = check_hash(png.read_bytes(),'889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41')
    marker=b'IEND\xae\x42\x60'
    assert raw.count(marker)==1 and raw.endswith(b'\x82\r\n\r\n')
    poem=check_hash(bytes.fromhex(raw.split(marker)[1][:-5].decode()),POEM)
    digits=check_hash(hexfile.read_bytes(),'18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76')
    plaintext=check_hash(bytes.fromhex(bytes(digits[(320+641*i)%len(digits)] for i in range(len(digits))).decode()),R2)
    return set(re.findall(rb'[a-z]{2,18}',(poem+b' '+plaintext).lower()))


def locate(b, vocab):
    hits = {'cid': [], 'coordinates': [], 'prose': []}
    for m in CID.finditer(b):
        val = 0
        for x in m[0]:
            val = 58 * val + B58.index(x)
        raw = val.to_bytes((val.bit_length()+7)//8, 'big')
        if len(raw) == 34 and raw[:2] == b'\x12\x20':
            hits['cid'].append([m.start(), m[0].decode()])
    for m in PAIRS.finditer(b):
        hits['coordinates'].append([m.start(), m[0][:120].decode()])
    for m in WORDS.finditer(b):
        tokens = m[0].lower().split()
        if any(sum(w in vocab for w in tokens[i:i+4]) >= 3 for i in range(len(tokens)-3)):
            hits['prose'].append([m.start(), m[0][:160].decode()])
    return hits


def lanes(frames):
    left, right = frames[:,0], frames[:,1]
    yield 'L', left
    yield 'R', right
    yield 'LR', frames.reshape(-1)
    yield 'RL', frames[:,::-1].reshape(-1)
    yield 'different_bit', left ^ right
    # In distinct pairs (01, 10), retain the bit giving their orientation.
    yield 'left_bit_in_unequal_pairs', left[left!=right]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('wav','tablet','r2hex'):
        parser.add_argument(arg, type=Path)
    args=parser.parse_args()
    with wave.open(str(args.wav), 'rb') as w:
        assert (w.getsampwidth(), w.getnchannels(), w.getframerate()) == (2,2,48000)
        raw = check_hash(w.readframes(w.getnframes()), PCM)
    vocab=vocabulary(args.tablet,args.r2hex)
    bits=(np.frombuffer(raw, dtype='<u2').reshape(-1,2) & 1).astype(np.uint8)
    # Plant positive controls in clean synthetic samples before low-bit extraction.
    test_cid=b'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV'
    fixture=b'\x00the song and the river\x00'+test_cid+b'\x00173:21,55:4,144:20\x00'
    payload=np.unpackbits(np.frombuffer(fixture,dtype=np.uint8),bitorder='big')
    control_checks=0
    for reverse in (False,True):
        for start in range(8):
            padded=np.pad(payload,(start,8-start)).reshape(-1,2)
            samples=(np.full(padded.shape,4390,dtype=np.uint16) | padded)
            if reverse:
                samples=samples[::-1]
            test_bits=(samples&1).astype(np.uint8)
            if reverse:
                test_bits=test_bits[::-1]
            extracted=np.packbits(test_bits.flatten()[start:],bitorder='big').tobytes()
            found=locate(extracted,vocab)
            assert all(len(group)==1 for group in found.values()), found
            control_checks+=1
    results=[]
    for direction,samples in [('forward',bits),('backward',bits[::-1])]:
        for name,lane in lanes(samples):
            totals=collections.Counter()
            probes=[]
            for phase in range(8):
                n=(len(lane)-phase)//8*8
                b=np.packbits(lane[phase:phase+n],bitorder='big').tobytes()
                hits=locate(b,vocab)
                totals.update({k:len(v) for k,v in hits.items()})
                for k,v in hits.items():
                    if v:
                        probes.append({'phase':phase,'kind':k,'examples':v[:4]})
            results.append({'direction':direction,'lane':name,'bits':len(lane),'hits':dict(totals),'examples':probes})
    print(json.dumps({'sample_sha256':PCM,'r2_sha256':R2,'poem_sha256':POEM,'language_vocabulary_size':len(vocab),
                      'fixture_controls_passed':control_checks,'phases_per_lane':8,'results':results},indent=2))


if __name__=='__main__':
    main()
