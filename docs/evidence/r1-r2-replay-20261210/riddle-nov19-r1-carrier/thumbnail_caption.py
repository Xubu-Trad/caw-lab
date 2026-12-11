"""Compare the embedded thumbnail with competing caption arrangements."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import zlib

import numpy as np
from PIL import Image, JpegImagePlugin


def check(tablet, plate):
    src, clean = tablet.read_bytes(), plate.read_bytes()
    assert hashlib.sha256(src).hexdigest() == '889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41'
    assert hashlib.sha256(clean).hexdigest() == 'cb832039260309924a5dcbf039c4b5143607cdfa3f5d657c328372484a90137c'
    exif = bytes.fromhex(''.join(zlib.decompress(src[64:]).decode('ascii').splitlines()[3:]))
    thumb = exif[334:]
    digest = hashlib.sha256(thumb).hexdigest()
    assert digest == 'd01b9f33ccbfbee1851c3c771df07536238340841a8d31feb913cfcadfac88d1'
    jpeg = Image.open(io.BytesIO(thumb))
    target = np.asarray(jpeg, dtype=np.int16)[:, :, 0]
    background = np.asarray(Image.open(plate).convert('L'), dtype=np.int16)
    actual = np.asarray(Image.open(tablet), dtype=np.int16)[:, :, 0]
    area = np.s_[668:737,300:416]
    ink = np.minimum(actual[area] - background[area], 0)
    ink[ink >= -1] = 0  # exclude the grayscale parity change outside the ink
    candidates = {'no_overlay': np.zeros_like(ink), 'actual': ink, 'horizontal_flip': ink[:,::-1],
                  'vertical_flip': ink[::-1], 'cyclic_right_12': np.roll(ink,12,axis=1),
                  'cyclic_down_10': np.roll(ink,10,axis=0)}
    # Whole JPEG blocks surrounding the caption; background-algorithm selection
    # excludes these blocks as well as all blocks near the detached word.
    test = np.zeros_like(target, dtype=bool)
    test[216:248,96:144] = True
    train = ~test
    train[24:40,56:72] = False
    scores = {}
    for method in ['NEAREST','BOX','BILINEAR','HAMMING','BICUBIC','LANCZOS']:
        records = {}
        for name, mask in candidates.items():
            value = background.copy()
            value[area] = np.clip(value[area] + mask, 0, 255)
            candidate = Image.fromarray(value.astype(np.uint8)).convert('RGB').resize(jpeg.size,Image.Resampling[method])
            buf = io.BytesIO()
            candidate.save(buf,format='JPEG',qtables=jpeg.quantization,subsampling=JpegImagePlugin.get_sampling(jpeg))
            diff = np.abs(np.asarray(Image.open(buf),dtype=np.int16)[:,:,0] - target)
            records[name] = int(diff[test].sum())
            if name == 'no_overlay':
                records['background_error'] = int(diff[train].sum())
        scores[method] = records
    selected = min(scores,key=lambda mode:scores[mode]['background_error'])
    return dict(thumbnail_sha256=digest, target_pixels=int(test.sum()), calibration_pixels=int(train.sum()),
                caption_nonzero_ink_pixels=int(np.count_nonzero(ink)), selected_on_background=selected,
                caption_absolute_errors=scores)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tablet',type=Path)
    parser.add_argument('plate',type=Path)
    args=parser.parse_args()
    print(json.dumps(check(args.tablet,args.plate),indent=2))
