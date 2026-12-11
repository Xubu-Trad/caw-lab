"""Use AccurateRip's published sector-450 checksum to find possible second-reader offsets."""
import hashlib
import json
import sys
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from compare_full import ITEM, TRACK, ending, scan
from check_disc_offset import get

out = Path(sys.argv[1])
if out.exists():
    raise ValueError("Use a fresh result path.")
with urlopen(f"https://archive.org/metadata/{ITEM}/files",timeout=60) as response:
    entries=json.load(response)["result"]
root=TRACK.rsplit("/",1)[0]+"/"
tracks={int(e["name"][len(root):len(root)+2]):e for e in entries if e["name"].startswith(root) and e["name"].endswith(".flac")}
main=np.frombuffer(get(tracks[14]),dtype="<u4")
assert len(main)==5962320
target=0x6c0f48f9
center=450*588
width=588
radius=5*5880
limits=range(-radius,radius+1)
start=center-radius
weights=np.arange(1,width+1,dtype=np.uint64)
sector=main[start:start+width].astype(np.uint64)
value=int((sector*weights).sum(dtype=np.uint64))&0xffffffff
total=int(sector.sum(dtype=np.uint64))
selected=[]
for offset in limits:
    pos=center+offset
    if value==target:
        assert int((main[pos:pos+width].astype(np.uint64)*weights).sum(dtype=np.uint64))&0xffffffff==target
        selected.append(offset)
    incoming=int(main[pos+width])
    value=(value-total+width*incoming)&0xffffffff
    total+=incoming-int(main[pos])
results=[]
if selected:
    head=np.frombuffer(get(tracks[13]),dtype="<u4")[-radius:]
    tail=np.frombuffer(get(tracks[15]),dtype="<u4")[:radius]
    allframes=np.concatenate([head,main,tail])
    weights=np.arange(1,len(main)+1,dtype=np.uint64)
    for offset in selected:
        window=allframes[radius+offset:radius+offset+len(main)]
        prod=weights*window.astype(np.uint64)
        v1=int(prod.sum(dtype=np.uint64))&0xffffffff
        v2=(v1+int((prod>>32).sum(dtype=np.uint64)))&0xffffffff
        data=window.astype("<u4",copy=False).tobytes()
        results.append({"offset_frames":offset,"v1":f"{v1:08x}","v2":f"{v2:08x}","full_ar_match":0x64505dc5 in (v1,v2),
                        "pcm_sha256":hashlib.sha256(data).hexdigest(),"label_offsets":scan(data),"ending":ending(data,44100)})
report={"target_sector450":"6c0f48f9","target_full":"64505dc5","radius_frames":radius,"window_candidates":selected,"full_checks":results}
out.write_text(json.dumps(report,indent=2)+"\n")
print(report)
