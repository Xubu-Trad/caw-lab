"""Offline CD subtraction and strip comparison. Give the checksum-matched FLAC as argument."""
from pathlib import Path
import hashlib, itertools, json, sys
import numpy as np
from PIL import Image
from pcm import decode

folder=Path(sys.argv[2])
flac=Path(sys.argv[1])
assert hashlib.sha256(flac.read_bytes()).hexdigest()=='a1224d602a8ba4a3fa9f89acf6dc0d8420eb2fb90951492dbfebdb588fca2125'
ape=folder/'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV.ape'
y=decode(ape)
cd=decode(flac,'7a5595b42acadb68ce3cdc947bad75cf682486a5981de4456c2d1a832fda1e63')
R=48000
# Resample each second with 100 ms of tapered guard at either end, discarding the guards.
def reference(sec):
    v=cd[sec*44100-4410:(sec+1)*44100+4410].astype(float)
    ramp=np.sin(np.linspace(0,np.pi/2,4410))**2
    v[:4410]*=ramp[:,None]
    v[-4410:]*=ramp[::-1,None]
    f=np.fft.rfft(v,axis=0)
    f[-1]*=.5
    return np.fft.irfft(f,n=57600,axis=0)[4800:-4800]*(160/147)
base=10
ref=np.concatenate([reference(i) for i in range(base,83)]).astype('f4')
def delay(sec):
    core=ref[(sec-base)*R:(sec-base)*R+12000,0].astype(float)
    search=y[sec*R:sec*R+12000+1200,0].astype(float)
    c=np.fft.irfft(np.fft.rfft(search,32768)*np.fft.rfft(core,32768).conj())
    return int(np.argmax(c[:1201]))
delays={s:delay(s) for s in (18,26,34,42,50,58,66,74)}
shift=int(np.median(list(delays.values())))
def source(indices):
    return ref[indices-base*R-shift]
def rms(x):
    return np.sqrt(np.mean(np.square(x,dtype=float),axis=0))
def db(r):
    return np.round(20*np.log10(np.maximum(r,1e-15)),2).tolist()
# Fit constant stereo transfer filters away from the entire 27..59 second target.
rng=np.random.default_rng(43)
train=np.r_[rng.integers(14*R,23*R,45000),rng.integers(66*R,80*R,45000)]
lags=np.arange(-32,33)
def design(indices):
    return source(indices[:,None]+lags).reshape(len(indices),-1)
x=design(train).astype(float)
gram=x.T@x
weights=np.linalg.solve(gram+np.eye(len(gram))*np.trace(gram)/len(gram)*1e-8,x.T@y[train])
simple=np.linalg.lstsq(source(train),y[train].astype(float),rcond=None)[0]
def residual(start,stop):
    pieces=[]
    for begin in range(start*R,stop*R,12000):
        ix=np.arange(begin,min(begin+12000,stop*R))
        pieces.append((y[ix]-design(ix)@weights).astype('f4'))
    return np.concatenate(pieces)
first=24
e=residual(first,62)
def segment(t):
    v=e[(t-first)*R:(t-first+4)*R]
    ix=np.arange(t*R,(t+4)*R)
    return {'residual_relative_db_LR':db(rms(v)/rms(y[ix])),
            'residual_dbfs_LR':db(rms(v)/32768),
            'gain_only_relative_db_LR':db(rms(y[ix]-source(ix)@simple)/rms(y[ix]))}
# Test energy gates for the strip and measure stable narrowband events near the timestamp.
s=np.asarray(Image.open(folder/'fc4.png'))[0]
bits=(s[((np.arange(800)+.5)*len(s)/800).astype(int)]>127).astype(float)
runs=[len(list(v)) for _,v in itertools.groupby(bits)]
def shuffled():
    n=np.array(runs)
    for j in (0,1):
        n[j::2]=rng.permutation(n[j::2])
    return np.repeat(np.arange(len(n))%2,n)
def normalize(x):
    z=x-x.mean(axis=-1,keepdims=True)
    return z/np.maximum(1e-20,np.linalg.norm(z,axis=-1,keepdims=True))
models=normalize(np.array([bits]+[shuffled() for _ in range(399)]))
def test_strip(audio,origin,t,widths):
    cases=[]
    for width in widths:
        for start in (t-width/2,t):
            a=round((start-origin)*R)
            seq=audio[a:a+round(width*R)]
            assert len(seq)==round(width*R)
            for channel in (seq.mean(axis=1),(seq[:,0]-seq[:,1])/2):
                cells=channel.reshape(800,-1)
                f=abs(np.fft.rfft(cells*np.hanning(cells.shape[1])))**2
                hz=np.fft.rfftfreq(cells.shape[1],1/R)
                for lo,hi in [(150,500),(500,1000),(1000,2000),(2000,4000),(4000,8000),(8000,16000)]:
                    band=(hz>=lo)&(hz<hi)
                    cases.append(np.log(np.maximum(1e-12,f[:,band].sum(axis=1))))
    vals=np.abs(models@normalize(np.array(cases)).T).max(axis=1)
    return [round(float(vals[0]),4),int(sum(vals[1:]>=vals[0])),399]
def tones(audio,t):
    v=audio[(t-first-2)*R:(t-first+2)*R]
    hits=[]
    for channel in (v[:,0],v[:,1],v.mean(axis=1),(v[:,0]-v[:,1])/2):
        frames=np.lib.stride_tricks.sliding_window_view(channel,1920)[::240]
        p=abs(np.fft.rfft(frames*np.hanning(1920)))**2
        b=p[:,8:321]
        k=b[:,1:-1].argmax(axis=1)+1
        rows=np.arange(len(k))
        active=(b[rows,k-1]+b[rows,k]+b[rows,k+1])>.8*b.sum(axis=1)
        events=[]
        i=0
        while i<len(k):
            j=i+1
            if active[i]:
                while j<len(k) and active[j] and abs(k[i]-k[j])<=1:
                    j+=1
                if j-i>=8:
                    events.append([round(t-2+.02+i*.005,3),round(t-2+.02+j*.005,3),float(25*(8+np.median(k[i:j])))])
            i=j
        hits.append(events)
    return hits
report={'alignment_samples':delays,'model_delay':shift,'subtractions':{t:segment(t) for t in (27,35,41,43,51,57)},
        'tones_L_R_mid_side':{t:tones(e,t) for t in (30,43,54)},
        'strip_4_8_s':{t:test_strip(e,first,t,(4,8)) for t in (30,43,53)},
        'strip_4_8_16_s_target':test_strip(e,first,43,(4,8,16))}
# Place a quiet strip-keyed 3.8 kHz carrier into the held-out mixture after fixed linear subtraction.
# Injecting it into the residual is algebraically identical to adding it to the puzzle input.
for level in (-70,-80,-90):
    fixture=e.copy()
    times=np.arange(8*R)
    wave=(32768*10**(level/20)*np.sin(2*np.pi*3800*times/R)*np.repeat(bits,480))
    fixture[(43-first)*R:(51-first)*R]+=wave[:,None]
    report['injected_strip_peak_dbfs_'+str(level)]=test_strip(fixture,first,43,(4,8,16))
print(json.dumps(report,indent=2))
