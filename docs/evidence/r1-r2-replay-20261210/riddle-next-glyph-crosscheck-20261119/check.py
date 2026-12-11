"""Independently test two isolated caption marks. No whole-line fitting."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def grey(path, expected):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
    return np.asarray(Image.open(path).convert('L'), dtype=float)


def read_marks(tablet, plate, fontpath):
    assert hashlib.sha256(fontpath.read_bytes()).hexdigest() == "7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954"
    base = grey(plate, "cb832039260309924a5dcbf039c4b5143607cdfa3f5d657c328372484a90137c")
    edited = grey(tablet, "889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41")
    font = ImageFont.truetype(str(fontpath), 8, layout_engine=ImageFont.Layout.BASIC)
    rows = []
    for label, x, y in [('after_Forest',360,688), ('after_Red',338,708)]:
        bg = base[y:y+7,x:x+3]
        altered = edited[y:y+7,x:x+3]
        d = np.where(bg-altered > 1, bg-altered, 0)
        frac = d / np.maximum(1,bg)
        rank_subsets = {}
        for subset, chooser in [('all', np.ones(d.shape, dtype=bool)), ('even_rows', (np.indices(d.shape)[0] % 2) == 0),
                                ('odd_rows', (np.indices(d.shape)[0] % 2) == 1), ('brighter_base', bg >= np.median(bg))]:
            ranked = []
            for char in '()[]{}!,.:;|/\\<>ilI':
                candidates = []
                for dy in range(-1,2):
                    for dx in range(-1,2):
                        # Fixed cap height of surrounding row: baseline 6 px below its start.
                        im = Image.new('L', (12,14))
                        ImageDraw.Draw(im).text((4+dx,6+dy),char,font=font,fill=255,anchor='ls')
                        template = np.asarray(im, dtype=float)[:7,4:7]/255
                        p = template[chooser]
                        observed = frac[chooser]
                        denom = np.linalg.norm(p) * np.linalg.norm(observed)
                        score = float(np.dot(observed, p)/denom) if denom else 0.
                        candidates.append((score, dx, dy))
                best, dx, dy = max(candidates)
                ranked.append(dict(char=char, cosine=round(best,5), shift=[dx,dy]))
            rank_subsets[subset] = sorted(ranked, key=lambda r:-r['cosine'])
        centroids=[]
        for r in frac:
            centroids.append(round(float(np.dot(r,[0,1,2])/r.sum()),3) if r.sum() else None)
        rows.append(dict(label=label,x=x,y=y,base=bg.astype(int).tolist(),pixel_darkening=d.astype(int).tolist(),
                         centroids=centroids, ranking=rank_subsets))
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('tablet', 'plate', 'font'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(read_marks(args.tablet, args.plate, args.font), indent=2))
