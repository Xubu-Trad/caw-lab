"""Replay the CAW tablet comparisons. Run from any directory with Python, Pillow and NumPy.

python tablet-replay.py --telegram "path/to/Telegram Desktop"
The default control is the complete historical frontispiece embedded in the supplied (4).psd.
Use --plate for a separately acquired copy of the pinned JPEG.
The command prints JSON. --image-out optionally writes the measured, nearest-neighbor overlay.
"""
import argparse
import hashlib
import io
import itertools
import json
import re
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, JpegImagePlugin

TABLET = 'Proposalforadecentralizedcoupfortehpplbytehppl'
TABLET_HASH = '889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41'
PLATE_HASH = 'cb832039260309924a5dcbf039c4b5143607cdfa3f5d657c328372484a90137c'
CID = 'QmddMfUi8AgsRyqa8MdsWqoCLYmV6kVJ4PYm6uo3iQ7WCV'
NUMBERS = dict(zip('zero one two three four five six seven eight nine'.split(), '0123456789'))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def groups(files):
    hashes = {}
    for p in sorted(files, key=lambda path: path.name):
        hashes.setdefault(digest(p.read_bytes()), []).append(p.name)
    return hashes

def reader_selection(lines, coords, shift):
    words = []
    for line, word in coords:
        n = line - 1 + shift
        if not 0 <= n < len(lines):
            words.append('')
            continue
        tokens = [re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$', '', w) for w in lines[n].split()]
        tokens = [s for s in tokens if s]
        words.append(tokens[word-1] if 0 < word <= len(tokens) else '')
    out = ''.join(NUMBERS.get(w.lower(), w[:1] or '?') for w in words)
    return {'output': out, 'matching_positions': sum(a==b for a,b in zip(out,CID)),
            'in_range': sum(bool(w) for w in words), 'number_word_selections': [
                [i, w] for i,w in enumerate(words, 1) if w.lower() in NUMBERS]}

def layer_headers(path):
    raw = path.read_bytes()
    read = lambda fmt, offset: struct.unpack_from('>'+fmt, raw, offset)[0]
    assert raw[:4] == b'8BPS' and read('H',4) == 1
    off = 26
    for _ in range(2):
        off += 4 + read('I', off)
    assert read('I',off) and read('I',off+4)
    off += 8
    count = abs(read('h',off))
    off += 2
    layers = []
    for _ in range(count):
        bounds = struct.unpack_from('>4i', raw, off)
        channels = read('H',off+16)
        off += 18 + 6*channels
        blend = raw[off+4:off+8].decode('ascii')
        hidden = bool(raw[off+10] & 2)
        extra_size = read('I',off+12)
        off += 16
        end = off + extra_size
        for _ in range(2):
            off += read('I',off)+4
        name = raw[off+1:off+1+raw[off]].decode('mac_roman')
        off += ((raw[off]+4)//4)*4
        tags = []
        while off+12 <= end and raw[off:off+4] == b'8BIM':
            tag, size = raw[off+4:off+8], read('I',off+8)
            if tag == b'luni':
                name = raw[off+16:off+16+2*read('I',off+12)].decode('utf-16-be').rstrip('\0')
            tags.append(tag.decode('ascii'))
            off += 12 + size
        layers.append(dict(name=name,blend=blend,hidden=hidden,top_left_bottom_right=bounds,
                           editable_text_tag='TySh' in tags,additional_info_tags=tags))
        off = end
    return layers

def png_contents(source):
    off = 8
    chunks = {}
    while off < len(source):
        size, tag = struct.unpack_from('>I4s',source,off)
        end = off+8+size
        payload = source[off+8:end]
        chunks.setdefault(tag,[]).append(payload)
        if tag == b'IEND':
            break
        assert int.from_bytes(source[end:end+4],'big') == zlib.crc32(tag+payload)
        off = end+4
    expected = zlib.crc32(b'IEND').to_bytes(4,'big')
    assert source[end:end+3] == expected[:3]
    start = end+3
    stop = source.index(expected[3:], start)
    encoded = source[start:stop]
    assert re.fullmatch(rb'[0-9A-Fa-f]{2}( [0-9A-Fa-f]{2})*', encoded)
    poem = bytes.fromhex(encoded.decode('ascii'))
    exif_text = zlib.decompress(chunks[b'zTXt'][0].split(b'\0\0',1)[1])
    exif = bytes.fromhex(''.join(exif_text.decode('ascii').splitlines()[3:]))
    thumb = exif[exif.index(b'\xff\xd8\xff'):]
    return {'validated_preceding_chunks':sum(map(len,chunks.values()))-1,
            'chunks':{k.decode():len(v) for k,v in chunks.items()},
            'iend_chunk_offset':off,'observed_crc':source[end:end+4].hex(),'correct_crc':expected.hex(),
            'hex_insert_offset':start,'hex_text_bytes':len(encoded),'restored_crc_byte_offset':stop,
            'bytes_after_displaced_crc':source[stop+1:].hex(),'poem_sha256':digest(poem),
            'poem_bytes':len(poem),'poem_exact':poem.decode('ascii')},thumb

def thumbnail_test(data, photo, tablet):
    jpg = Image.open(io.BytesIO(data))
    observed = np.asarray(jpg, dtype=np.int16)[:,:,0]
    area = np.s_[668:737,300:416]
    delta = tablet[area] - photo[area]
    ink = np.where(delta < -1, delta, 0)
    cases = dict(actual=ink, blank=np.zeros_like(ink), horizontal_flip=ink[:,::-1],
                 vertical_flip=ink[::-1], right_12=np.roll(ink,12,axis=1), down_10=np.roll(ink,10,axis=0))
    test = np.zeros_like(observed, dtype=bool)
    test[216:248,96:144] = True
    train = ~test
    train[24:40,56:72] = False
    scores = {}
    for mode in ('NEAREST','BOX','BILINEAR','HAMMING','BICUBIC','LANCZOS'):
        record = {}
        for name,overlay in cases.items():
            trial = photo.copy()
            trial[area] = np.clip(trial[area] + overlay, 0, 255)
            resized = Image.fromarray(trial.astype('uint8')).convert('RGB').resize(jpg.size,Image.Resampling[mode])
            buffer = io.BytesIO()
            resized.save(buffer,format='JPEG',qtables=jpg.quantization,subsampling=JpegImagePlugin.get_sampling(jpg))
            error = np.abs(observed-np.asarray(Image.open(buffer),dtype=np.int16)[:,:,0])
            record[name] = int(error[test].sum())
            if name=='blank':
                record['calibration_error'] = int(error[train].sum())
        scores[mode] = record
    return {'sha256':digest(data),'dimensions':jpg.size,'bytes':len(data),
            'selection':'minimum absolute error outside caption and detached mark',
            'selected':min(scores,key=lambda m:scores[m]['calibration_error']),
            'caption_test_pixels':int(test.sum()),'errors':scores}

def strip_comparison(path, tablet):
    strip = np.asarray(Image.open(path).convert('L'))
    assert np.all(strip == strip[:1]) and set(np.unique(strip)) == {0,255}
    width = strip.shape[1]
    runs = [(v,len(list(g))) for v,g in itertools.groupby((strip[0]//255).tolist())]
    # The narrow runs are 6 or 7 raster columns. Rounding at this pitch yields 800 cells.
    pitch_seed = 7
    cell_count = sum(round(n/pitch_seed) for _,n in runs)
    pitch = width/cell_count
    cells = np.array([v for v,n in runs for _ in range(round(n/pitch))],dtype='uint8')
    red = (tablet[:,:,0].ravel()&1)
    expected = np.concatenate([red[:640],np.ones(12,dtype='uint8'),red[640:781],np.ones(7,dtype='uint8')])
    assert len(cells)==800 and np.array_equal(expected,cells)
    position = 0
    max_edge_error = 0
    for i,(_,n) in enumerate(runs):
        position += n
        max_edge_error = max(max_edge_error,abs(position/pitch-round(position/pitch)))
    return {'dimensions':[width,strip.shape[0]],'equal_rows':strip.shape[0],'run_count':len(runs),
            'cell_count':len(cells),'pitch_pixels':pitch,'max_edge_error_in_cells':max_edge_error,
            'cell_sha256_as_packed_bits':digest(np.packbits(cells).tobytes()),
            'sequence_segments':['original R parity pixels [0,640)','12 white','original R parity pixels [640,781)','7 white'],
            'disagreements':int(np.count_nonzero(expected!=cells)),
            'first_640_disagreements_RGB':[int(np.count_nonzero((tablet[0,:,i]&1)!=cells[:640])) for i in range(3)]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--telegram',type=Path,required=True)
    parser.add_argument('--plate',type=Path)
    parser.add_argument('--image-out',type=Path)
    args=parser.parse_args()
    d=args.telegram
    png_file=d/(TABLET+'.png')
    source=png_file.read_bytes()
    control_psd = d/(TABLET+' (4).psd')
    control_offset, control_length = 3015774, 153378
    embedded_control = control_psd.read_bytes()[control_offset:control_offset+control_length]
    plate_data = args.plate.read_bytes() if args.plate else embedded_control
    assert digest(source)==TABLET_HASH and digest(plate_data)==PLATE_HASH and plate_data==embedded_control
    tablet=np.asarray(Image.open(png_file))
    photo=np.asarray(Image.open(io.BytesIO(plate_data)).convert('RGB'))
    assert tablet.shape==(776,640,4) and photo.shape==(776,640,3)
    png,thumb=png_contents(source)
    bitstream=np.packbits((tablet[:,:,:3]&1).ravel()).tobytes()
    raw=bitstream.partition(b'\0')[0]
    assert re.fullmatch(rb'[0-9]+:[0-9]+(?:\n[0-9]+:[0-9]+){45}', raw)
    coords=[tuple(map(int,x.split(b':'))) for x in raw.splitlines()]
    corpus={}
    normal_lines={}
    for f in sorted(d.glob('The Epic*txt')):
        data=f.read_bytes()
        lines=[s.strip() for s in data.decode('utf-8-sig').splitlines() if s.strip()]
        normal_lines[f.name]=lines
        corpus[f.name]={'sha256':digest(data),'bytes':len(data),'nonblank_lines':len(lines),
                        'unshifted':reader_selection(lines,coords,0)}
    short='The Epic Of Gilgamesh kacho 3.txt'
    ref='The Epic Of Gilgamesh.txt'
    omission=len(normal_lines[ref])-len(normal_lines[short])
    assert normal_lines[ref][omission:]==normal_lines[short]
    corpus[short]['missing_first_nonblank_lines']=normal_lines[ref][:omission]
    corpus[short]['corrected']=reader_selection(normal_lines[short],coords,-omission)
    psds=groups(d.glob(TABLET+'*.psd*'))
    psds={sha:{'files':files,'layers':layer_headers(d/files[0]),
               'complete_control_jpeg_offset':(d/files[0]).read_bytes().find(plate_data)}
          for sha,files in psds.items()}
    base=photo&254
    expected=base.copy().ravel()
    prefix=np.unpackbits(np.frombuffer(raw+b'\0',dtype=np.uint8))
    expected[:len(prefix)]|=prefix
    differing=np.any(expected.reshape(photo.shape)!=tablet[:,:,:3],axis=2)
    outside=differing.copy()
    boxes={}
    for label,box in [('detached_mark',(180,92,193,99)),('caption',(300,668,416,737))]:
        x,y,x2,y2=box
        boxes[label]={'x_y_right_bottom_exclusive':box,'changed_pixels':int(differing[y:y2,x:x2].sum())}
        outside[y:y2,x:x2]=False
    assert not np.any(outside)
    r=tablet[:,:,0].astype('int16')
    q=photo[:,:,0].astype('int16')
    if args.image_out:
        difference=q-r
        coverage=np.where(difference>1,difference/np.maximum(q,1),0)
        pixels=np.uint8(255*(1-np.clip(coverage,0,1)))
        def crop(box,scale):
            im=Image.fromarray(pixels).crop(box)
            return im.resize((im.width*scale,im.height*scale),Image.Resampling.NEAREST)
        mark=crop((177,89,196,102),8)
        cap=crop((297,664,419,740),8)
        render=Image.new('L',(cap.width,cap.height+mark.height+8),255)
        render.paste(mark,(0,0))
        render.paste(cap,(0,mark.height+8))
        render.save(args.image_out)
    strips=[d/'fc4.png',*d.glob('Sin ti*tulo-1.png')]
    answer={'tablet_variants':groups(d.glob(TABLET+'*.png')),'plate_sha256':PLATE_HASH,
            'local_control':{'source':control_psd.name,'offset':control_offset,'bytes':control_length},
            'plate_publication':'https://www.gutenberg.org/files/11000/11000-h/11000-h.htm',
            'plate_record':'https://cdli.earth/artifacts/273176',
            'plate_image':'https://raw.githubusercontent.com/GITenberg/An-Old-Babylonian-Version-of-the-Gilgamesh-Epic_11000/5b22b9b87ba0cf6b97021db247987487d0bf27f1/11000-h/images/frontispiece.jpg',
            'png':png,'alpha':np.unique(tablet[:,:,3]).tolist(),'coordinates':{
                'info':'Red, green, blue low bits in row-major order. Pack MSB first and read up to first NUL.',
                'bytes':len(raw),'sha256':digest(raw),'values':coords,'duplicate_379_12_positions_one_based':[
                    i for i,c in enumerate(coords,1) if c==(379,12)]},
            'image_comparison':{'baseline':'Clear each RGB sample low bit in the plate and insert coordinate bytes plus the first NUL.',
                                'overlay_boxes':boxes,'outside_changed_pixels':int(outside.sum()),
                                'strong_changes_abs_difference_gt_one':int((np.max(abs(tablet[:,:,:3].astype('int16')-photo),axis=2)>1).sum())},
            'embedded_thumbnail':thumbnail_test(thumb,q,r),'book_comparisons':corpus,'psd_comparisons':psds,
            'strip_files':groups(strips),'strip_alignment':strip_comparison(d/'fc4.png',tablet)}
    print(json.dumps(answer,ensure_ascii=True,indent=2))

if __name__=='__main__':
    main()
