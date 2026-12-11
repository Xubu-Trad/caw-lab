"""Whole-track, run-shuffled strip test. Python + NumPy/Pillow; pass the pinned commercial FLAC."""
from pathlib import Path
import hashlib, itertools, json, sys
import numpy as np
from PIL import Image
from pcm import decode

R=48000
folder=Path(sys.argv[2])
flac=Path(sys.argv[1])
assert hashlib.sha256(flac.read_bytes()).hexdigest()=='a1224d602a8ba4a3fa9f89acf6dc0d8420eb2fb90951492dbfebdb588fca2125'
y=decode(folder/'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV.ape')
cd=decode(flac,'7a5595b42acadb68ce3cdc947bad75cf682486a5981de4456c2d1a832fda1e63')
# Fourier resampling with a 100 ms tapered guard on both sides. Outside the CD use silence.
pad=np.pad(cd,((4410,44100+4410),(0,0)))
ref=np.zeros((len(y),2),np.float32)
shift=576
for sec in range(136):
    v=pad[sec*44100:sec*44100+52920].astype(float)
    if len(v)<52920: v=np.pad(v,((0,52920-len(v)),(0,0)))
    ramp=np.sin(np.linspace(0,np.pi/2,4410))**2
    v[:4410]*=ramp[:,None]
    v[-4410:]*=ramp[::-1,None]
    f=np.fft.rfft(v,axis=0)
    f[-1]*=.5
    chunk=np.fft.irfft(f,n=57600,axis=0)[4800:-4800]*(160/147)
    start=sec*R+shift
    count=min(R,len(y)-start,len(cd)*160//147-sec*R)
    if count>0: ref[start:start+count]=chunk[:count]
rng=np.random.default_rng(43)
train=np.r_[rng.integers(14*R,23*R,45000),rng.integers(66*R,80*R,45000)]
lags=np.arange(-32,33)
x=ref[train[:,None]+lags].reshape(len(train),-1).astype(float)
g=x.T@x
w=np.linalg.solve(g+np.eye(len(g))*np.trace(g)/len(g)*1e-8,x.T@y[train]).reshape(65,2,2)
del x,g
res=y.astype(np.float32)
for ch in range(2):
    for dest in range(2):
        res[:,dest]-=np.convolve(ref[:,ch],w[::-1,ch,dest].astype('f4'),'same')
s=np.asarray(Image.open(folder/'fc4.png'))[0]
bits=(s[((np.arange(800)+.5)*len(s)/800).astype(int)]>127).astype(float)
runs=np.array([len(list(group)) for _,group in itertools.groupby(bits)])
def shuffle():
    n=runs.copy()
    for i in (0,1): n[i::2]=rng.permutation(n[i::2])
    return np.repeat(np.arange(len(n))%2,n)
models=np.array([bits]+[shuffle() for _ in range(199)])
models-=models.mean(axis=1,keepdims=True)
models/=np.linalg.norm(models,axis=1,keepdims=True)
N=2048
model_fft=np.fft.rfft(models[:,::-1],n=N).astype('complex64')
bands=[(150,500),(500,1000),(1000,2000),(2000,4000),(4000,8000),(8000,16000)]
def features(samples,cell):
    # Return all cell powers for this phase, indexed by cell and band.
    frames=samples[:len(samples)//cell*cell].reshape(-1,cell)
    mask=np.fft.rfftfreq(cell,1/R)
    blocks=[]
    for start in range(0,len(frames),1024):
        ps=abs(np.fft.rfft(frames[start:start+1024]*np.hanning(cell)))**2
        blocks.append(np.stack([np.log(np.maximum(1e-12,ps[:,(mask>=lo)&(mask<hi)].sum(axis=1))) for lo,hi in bands],axis=1))
    return np.concatenate(blocks)
def scan(audio,widths):
    maxima=np.zeros(len(models))
    best={}
    for width in widths:
        peak=0
        cell=width*R//800
        for ch,channel in [('mid',(audio[:,0]+audio[:,1])/2),('side',(audio[:,0]-audio[:,1])/2)]:
            # Include the exact final placement in addition to half-cell grid.
            for phase in sorted({0,cell//2,len(audio)%cell}):
                energies=features(channel[phase:],cell)
                for k,band in enumerate(bands):
                    a=energies[:,k]
                    a=a-a.mean()
                    cs=np.r_[0.,a.cumsum()]
                    ss=np.r_[0.,(a*a).cumsum()]
                    var=(ss[800:]-ss[:-800])-(cs[800:]-cs[:-800])**2/800
                    scale=np.sqrt(np.maximum(var,1e-10))
                    for start in range(0,len(scale),N-799):
                        valid=min(N-799,len(scale)-start)
                        spectrum=np.fft.rfft(a[start:start+valid+799],n=N).astype('complex64')
                        scores=np.fft.irfft(model_fft*spectrum,n=N)[:,799:799+valid]/scale[start:start+valid]
                        maxima=np.maximum(maxima,np.abs(scores).max(axis=1))
                        i=int(np.abs(scores[0]).argmax())
                        score=float(scores[0,i])
                        if abs(score)>peak:
                            peak=abs(score)
                            best[width]={'start_s':round((phase+(start+i)*cell)/R,6),'channel':ch,'band_hz':band,'signed_r':round(score,6)}
    return dict(best=best,shuffles_equal_or_better=int(sum(maxima[1:]>=maxima[0])),shuffles=len(models)-1,
                peak=float(maxima[0]),null_median=float(np.median(maxima[1:])),null_95=float(np.quantile(maxima[1:],.95)))
results=scan(res,(4,8,16,32))
# End-to-end sensitivity control with a strip-keyed 3.8 kHz tone placed away from 43 s.
tone_start=87.315
t=np.arange(8*R)
carrier=32768*10**(-70/20)*np.sin(2*np.pi*3800*t/R)*np.repeat(bits,len(t)//800)
ix=round(tone_start*R)
res[ix:ix+len(t)]+=carrier[:,None]
control=scan(res,(4,8,16,32))
print(json.dumps({'duration_s':len(y)/R,'aligned_cd_interval_s':[shift/R,(shift+len(cd)*160//147)/R],
                  'observed':results,'injection_start_s':tone_start,'injected_peak_dbfs':-70,'control':control},indent=2))
