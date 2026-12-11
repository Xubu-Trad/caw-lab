"""Search R1 for the conventional slow-scan television (SSTV) VIS header."""
import hashlib
import json
import sys
import wave

import numpy as np


RATE = 48000
N = 480
HOP = 240
FREQUENCIES = (1100, 1200, 1300, 1900)


def decode(signal):
    windows = np.lib.stride_tricks.sliding_window_view(signal, N)[::HOP]
    matches = []
    # Only the five-millisecond grid is examined. The 10-ms rectangular window
    # gives bins precisely on the nominal 100-Hz signalling frequencies.
    for j in range(0, len(windows), 512):
        frames = windows[j:j+512]
        power = abs(np.fft.rfft(frames, axis=1))**2
        local = power[:, 9:22].sum(axis=1)
        tones = power[:, [f//100 for f in FREQUENCIES]]
        matches.append((tones > .52*local[:, None]) & (tones > 1e-8))
    tone = np.concatenate(matches)
    leader = np.r_[0, np.cumsum(tone[:, 3])]
    start = np.arange(max(0,len(tone)-182))
    mask = ((leader[start+59]-leader[start+1] >= 46) &
            (leader[start+121]-leader[start+63] >= 46))
    lead_starts = start[mask]
    hits=[]
    for s in lead_starts:
        if not tone[s+60, 1] or not tone[s+123:s+127, 1].any() or not tone[s+177:s+181, 1].any():
            continue
        bits=[]
        for j in range(8):
            votes = tone[s+129+6*j:s+133+6*j].sum(axis=0)
            if max(votes[0],votes[2]) < 3:
                break
            bits.append(int(votes[0] > votes[2]))
        if len(bits)==8 and sum(bits)%2==0:
            hits.append({"seconds": float(s)*HOP/RATE,
                         "code": sum(b<<i for i,b in enumerate(bits[:7]))})
    return {"plausible_leader_grid_positions": len(lead_starts), "headers": hits}


def header(code, break_parity=False):
    bits=[(code>>i)&1 for i in range(7)]
    bits.append((sum(bits)%2) ^ int(break_parity))
    tones=[(1900,300),(1200,10),(1900,300),(1200,30)]
    tones += [(1100 if b else 1300,30) for b in bits]
    tones.append((1200,30))
    return np.concatenate([.04*np.sin(2*np.pi*f*np.arange(RATE*ms//1000)/RATE) for f,ms in tones])


def main(file):
    with wave.open(file, 'rb') as handle:
        assert (handle.getframerate(),handle.getnchannels(),handle.getsampwidth()) == (RATE,2,2)
        data=handle.readframes(handle.getnframes())
    assert hashlib.sha256(data).hexdigest() == "9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d"
    stereo=np.frombuffer(data,"<i2").reshape(-1,2)
    reference=stereo[2*RATE:4*RATE,0].astype(float)/32768
    controls={}
    for offset,bad in [(0,False),(111,False),(77,True)]:
        clip=reference.copy()
        signal=header(44,bad)
        clip[12000+offset:12000+offset+len(signal)] += signal
        result=decode(clip)
        expected=any(item["code"] == 44 and abs(item["seconds"]-(12000+offset)/RATE)<.01 for item in result["headers"])
        assert expected == (not bad)
        controls[f"offset_{offset}_parity_{'bad' if bad else 'good'}"]=result
    out={}
    for name,mix in {"left":(1,0),"right":(0,1),"mid":(.5,.5),"side":(.5,-.5)}.items():
        x=(mix[0]*stereo[:,0]+mix[1]*stereo[:,1])/32768.
        out[name]={tag:decode(lane) for tag,lane in [("forward",x),("backward",x[::-1])]}
    return {"controls":controls,"r1":out}


if __name__=="__main__":
    print(json.dumps(main(sys.argv[1]),indent=2))
