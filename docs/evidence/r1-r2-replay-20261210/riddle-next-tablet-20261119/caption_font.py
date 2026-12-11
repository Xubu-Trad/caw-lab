"""Fit an editable-text font on line 2, then evaluate all other rows without refitting."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageFont, ImageDraw

def checked_image(path, digest):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    return np.asarray(Image.open(path).convert('L'), dtype=float)

def mask(font, text):
    im = Image.new('L',(220,30))
    ImageDraw.Draw(im).text((2,1),text,fill=255,font=font)
    ar = np.asarray(im,dtype=float)/255
    y,x = ar.nonzero()
    return ar[y.min():y.max()+1,x.min():x.max()+1]

def score(target,glyph):
    # All line hypotheses use the same fitting freedom: integer x/y shifts of one pixel.
    norm=np.linalg.norm(target)*np.linalg.norm(glyph)
    if not norm: return 0.
    h,w=glyph.shape
    canvas = np.pad(target,((1, max(2, h - target.shape[0] + 3)),
                              (1,max(2,w-target.shape[1]+3))))
    return max(float(np.sum(canvas[y:y+h,x:x+w]*glyph)/norm)
               for y in range(3) for x in range(3))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tablet',type=Path)
    parser.add_argument('plate',type=Path)
    parser.add_argument('fonts',type=Path,nargs='+')
    a=parser.parse_args()
    orig=checked_image(a.plate,'cb832039260309924a5dcbf039c4b5143607cdfa3f5d657c328372484a90137c')
    edit=checked_image(a.tablet,'889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41')
    ink=np.where(orig-edit>1,(orig-edit)/np.maximum(1,orig),0)
    # Independent bounding region for each line; all with row stride 10.
    lines=[ink[668+10*i:678+10*i,300:440] for i in range(7)]
    # Select exclusively on the known second line. No resizing or character replacement.
    train='of 11 tablets Resting in the'
    results=[]
    paths = sorted({p for folder in a.fonts for p in (folder.iterdir() if folder.is_dir() else [folder])})
    for path in paths:
        if path.suffix.lower() not in ('.ttf','.otf','.ttc'): continue
        for size in (8,9,10,11):
            for layout in (ImageFont.Layout.BASIC,):
                try:
                    f=ImageFont.truetype(str(path),size,layout_engine=layout)
                    candidate=mask(f,train)
                except (ValueError,OSError): continue
                if candidate.shape[1]<80 or candidate.shape[1]>140: continue
                results.append((score(lines[1],candidate),str(path),size,int(layout)))
    best=sorted(results,reverse=True)
    candidates={
        2:[train,train.replace('11','12'),train.replace('Resting','resting'),train.replace('the','one')],
        4:['the 12th is a Herring of the','the 12th is a Herring of one','the 12th in a Herring of the','the 12th is a Herring of teh'],
        5:['color Red! they tell the story','color Red, they tell the story','color Red. they tell the story','color Red they tell the story','cold. Real they tell the story'],
        6:['of a song that only the his','of a song that only the, his','of a song that only his','of a song that only the his true'],
        7:['lover may hear.','lover may hear','lover may hear,','lover may hear!','lover may bear.', 'true lover may hear.'],
    }
    # Transfer a word template from legible line 2, using native-size ink rather than a font.
    # Include all columns up to the next ink and enough vertical extent for a descender.
    orig_word = ink[678:688,397:410]
    gap_positions = list(range(393,396))
    similar = {}
    for lab, x,y in [('line4_start',300,698),('line4_end',397,698),('line5',380,708),('line6',380,718)]:
        target = ink[y:y+10,x:x+13]
        cosine = np.sum(target*orig_word)/(np.linalg.norm(target)*np.linalg.norm(orig_word))
        similar[lab] = round(float(cosine),5)
    # In the tested line-6 region there is no unrelated glyph to the right ("true")
    # or on a line between lines 6 and 7. Recovered threshold is >1 grayscale level.
    empirical={'line2_the_dot_product_norm':similar,
      'line6_blank_columns_after_the':{x:int(np.count_nonzero(ink[718:728,x])) for x in gap_positions},
      'line6_pixels_right_of_his_until_30_columns_past_right_edge_of_caption':int(np.count_nonzero(ink[718:728,407:446])),
      'line7_width':int(np.flatnonzero(lines[6].max(axis=0))[-1]+1),
      'line7_right_of_measured_last_letter':int(np.count_nonzero(ink[728:738,363:446])),
      'max_nonempty_caption_x':int(np.flatnonzero(ink[668:738,290:460].max(axis=0))[-1]+290)}
    print(json.dumps({'fit_model_count':len(best),'top_training':[[round(q,6),Path(n).name,s,l] for q,n,s,l in best[:12]],
                      'empirical':empirical,'comparisons':[
        {'model':[Path(name).name,size,layout], 'font_sha256':hashlib.sha256(Path(name).read_bytes()).hexdigest(),
         'scores':{i:{t:round(score(lines[i-1],mask(font,t)),5) for t in choices}
                                             for i,choices in candidates.items()}}
        for fit,name,size,layout in best[:5]
        for font in [ImageFont.truetype(name,size,layout_engine=ImageFont.Layout(layout))]]},indent=2))

if __name__=='__main__':main()
