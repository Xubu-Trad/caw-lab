"""Read-only timing check. Run with an input directory with NumPy and Pillow."""
from pathlib import Path
import sys
import itertools
import json
import numpy as np
from PIL import Image
from pcm import decode

d = Path(sys.argv[1])
audio = decode(d / "QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV.ape")
s = np.asarray(Image.open(d / "fc4.png"))[0]
strip = (s[((np.arange(800)+.5)*len(s)/800).astype(int)] > 127).astype(float)
rate = 48000
def frames(x,n,hop):
    return np.lib.stride_tricks.sliding_window_view(x,n)[::hop]

def stable(x):
    # Frames of length 40 ms, stepped by 5 ms. Power concentration across
    # three adjacent bins, relative to all bins from 200 Hz to 8 kHz.
    p = abs(np.fft.rfft(frames(x,1920,240)*np.hanning(1920)))**2
    band = p[:,8:321]
    ix = np.argmax(band[:,1:-1],axis=1)+1
    i = np.arange(len(p))
    share = (band[i,ix-1]+band[i,ix]+band[i,ix+1])/np.maximum(1e-20,band.sum(axis=1))
    active = (share >= .80) & (band.sum(axis=1) > 1e-12)
    events = []
    i = 0
    while i < len(p):
        j = i+1
        if active[i]:
            while j < len(p) and active[j] and abs(ix[i]-ix[j]) <= 1:
                j += 1
            if j-i >= 8:
                events.append([round(.02+i*.005,3),round(.02+j*.005,3),int(25*(8+np.median(ix[i:j])))])
        i=j
    return events

def stereo_features(t):
    # 8 ms spectral windows at 2 ms steps. Coordinates in this array start at t.
    clip = audio[int(t*rate)-192:int((t+32)*rate)+192].astype(float)/32768
    bands=[(200,500),(500,1000),(1000,2000),(2000,4000),(4000,8000),(8000,16000)]
    channels=[]
    for x in (clip.mean(axis=1),(clip[:,0]-clip[:,1])/2):
        p=abs(np.fft.rfft(frames(x,384,96)*np.hanning(384)))**2
        channels.extend([np.log1p(p[:,lo//125:hi//125].sum(axis=1)*1e5) for lo,hi in bands])
    return np.array(channels)

def observations(center):
    features=stereo_features(center-16)
    # Add a second 32 s buffer for templates STARTING at the anchor.
    forward=stereo_features(center)
    cases=[]
    for width in (4,8,16,32):
        for anchor,f,start in [('center',features,16-width/2),('start',forward,0)]:
            indices=((start+(np.arange(800)+.5)*width/800)/.002).round().astype(int)
            z=f[:,indices]
            z-=z.mean(axis=1,keepdims=True)
            cases.append((width,anchor,z/np.maximum(1e-20,np.linalg.norm(z,axis=1,keepdims=True))))
    return cases

def norm(v):
    return (v-v.mean())/np.linalg.norm(v-v.mean())
rng=np.random.default_rng(43)
runs=[len(list(g)) for _,g in itertools.groupby(strip)]
def shuffled():
    lengths=np.empty(len(runs),int)
    for i in (0,1):
        lengths[i::2]=rng.permutation(runs[i::2])
    return np.repeat(np.arange(len(runs))%2,lengths)
templates=np.array([norm(strip)]+[norm(shuffled()) for _ in range(399)])
def strip_test(cases):
    z=np.vstack([case[2] for case in cases])
    scores=np.abs(templates@z.T).max(axis=1)
    return {'best_absolute_correlation':round(float(scores[0]),4),
            'shuffled_at_least_as_high':int((scores[1:]>=scores[0]).sum()),'shuffled_total':399}
def events(t):
    x=audio[(t-4)*rate:(t+4)*rate].astype(float)/32768
    return [[(round(a+t-4,3),round(b+t-4,3),f) for a,b,f in stable(channel)]
            for channel in (x[:,0],x[:,1],x.mean(axis=1),(x[:,0]-x[:,1])/2)]

# Direct Morse hypothesis: DEHEU keyed at a single carrier frequency.
# Fit on/off log-power templates at each FFT bin; compare against other real passages.
def morse_test(t, compare_orders=False):
    symbols=['-..','.','....','.','..-']
    def keying(words):
        return '000'.join('0'.join('111' if c=='-' else '1' for c in word) for word in words)
    pattern=keying(symbols)
    orders=[pattern]
    if compare_orders:
        orders+=sorted({keying(seq) for seq in itertools.permutations(symbols)}-{pattern})
    models=np.array([norm(np.array(list(word),float)) for word in orders])
    peaks=np.zeros(len(orders))
    clip=audio[(t-6)*rate:(t+10)*rate].astype(float).mean(axis=1)/32768
    p=abs(np.fft.rfft(frames(clip,960,240)*np.hanning(960)))**2
    db=np.log1p(p[:,4:161]*1e5)
    best=(0,None)
    for unit in (.025,.04,.06,.08,.1,.125,.16,.2):
        ix=np.array([round((j+.5)*unit/.005) for j in range(len(pattern))])
        for start in np.arange(-1,1.01,.05):
            obs=db[round((6+start-.01)/.005)+ix]
            obs-=obs.mean(axis=0)
            scores=models@(obs/np.maximum(1e-20,np.linalg.norm(obs,axis=0)))
            peaks=np.maximum(peaks,scores.max(axis=1))
            vals=scores[0]
            k=int(np.argmax(vals))
            if vals[k]>best[0]:
                best=(float(vals[k]),[round(t+start,2),unit,(4+k)*50])
    return {'highest_correlation':round(best[0],4),'start_unit_seconds_and_hz':best[1],
            'other_orders_tested':len(orders)-1,'other_orders_matching_or_exceeding':int((peaks[1:]>=peaks[0]).sum())}

case=observations(43)
tone=np.zeros(rate)
for start in (.15,.4,.7):
    sl=slice(int(start*rate),int(start*rate)+4800)
    tone[sl]=.1*np.sin(2*np.pi*1000*np.arange(4800)/rate)
assert len(stable(tone))==3
control=strip_test([(4,'synthetic',norm(strip)[None,:])])
assert control['best_absolute_correlation']==1 and control['shuffled_at_least_as_high']==0
print(json.dumps({'tone_control':stable(tone),'strip_control':control,
   'channel_order':['left','right','mid','side'],
   'stable_events':{t:events(t) for t in (27,43,59)},
   'strip':{t:strip_test(case if t==43 else observations(t)) for t in (27,43,59)},
   'deheu_morse':{t:morse_test(t,t==43) for t in (19,27,35,43,51,59,67)}},indent=2))
