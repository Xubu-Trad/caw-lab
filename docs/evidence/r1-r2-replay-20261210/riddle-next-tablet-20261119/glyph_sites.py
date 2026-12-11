"""Compare punctuation and competing line readings at pixels on which predictions differ."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from caption_font import checked_image

TEXTS = {
    'line1':['1The old King had a Dream', 'IThe old King had a Dream', '1The old king had a Dream', 'The old King had a Dream'],
    'line2':['of 11 tablets Resting in the', 'of 12 tablets Resting in the', 'of 11 tablets Resting in one'],
    'line3':['fragrant Forest(beware for','fragrant Forest,beware for', 'fragrant Forest, beware for', 'fragrant Forest beware for','fragrant Forest;beware for','fragrant Forest.beware for'],
    'line4':['the 12th is a Herring of the','the 12th in a Herring of the','the 12th is a Herring of one','the 12th is a Herring of teh'],
    'line5':['color Red) they tell the story','color Red! they tell the story','color Red, they tell the story','color Red. they tell the story','color Red they tell the story','cold. Real they tell the story'],
    'line6':['of a song that only the his','of a song that only the, his','of a song that only the his true','of a song that only his'],
    'line7':['lover may hear','lover may hear.','lover may hear,','lover may hear!','lover may bear','true lover may hear'],
    'detached':['the','one','teh','The']}

def canvas(font,text,dx,dy):
    img=Image.new('L',(150,14))
    ImageDraw.Draw(img).text((dx,dy),text,font=font,fill=255,anchor='ls')
    return np.asarray(img,dtype=float)

def fit_levels(glyph,target):
    # Fit one global opacity curve in sixteen grayscale bins, on the calibration line only.
    stages,mean=[0.],[0.]
    for i in range(0,256,16):
        take=(glyph>max(i,0))&(glyph<=i+16)
        if np.any(take):
            stages.append(float(glyph[take].mean()))
            mean.append(float(np.median(target[take])))
    return np.array(stages),np.maximum.accumulate(mean)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('tablet','plate','font'):p.add_argument(arg,type=Path)
    p.add_argument('--comparison',type=Path)
    a=p.parse_args()
    src=checked_image(a.plate,'cb832039260309924a5dcbf039c4b5143607cdfa3f5d657c328372484a90137c')
    r=checked_image(a.tablet,'889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41')
    assert hashlib.sha256(a.font.read_bytes()).hexdigest()=='7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954'
    ink=np.where(src-r>1,(src-r)/np.maximum(1.,src),0)
    font=ImageFont.truetype(str(a.font),8,layout_engine=ImageFont.Layout.BASIC)
    sites={'line'+str(i+1):(298,666+10*i) for i in range(7)}
    sites['detached']=(178,90)
    def target(site):
        x,y=sites[site]
        out=ink[y:y+14,x:x+150].copy()
        # Each row's nominal measurement band is [y+2, y+12); may contain descenders.
        out[:2]=0
        out[12:]=0
        return out
    ref=target('line2')
    cosine=lambda a,b: float(np.sum(a*b)/np.sqrt((a*a).sum()*(b*b).sum()))
    _,dx,dy=max((cosine(g,ref),x,y) for x in range(0,5) for y in range(6,13)
                for g in [canvas(font,TEXTS['line2'][0],x,y)])
    stages,curve=fit_levels(canvas(font,TEXTS['line2'][0],dx,dy),ref)
    report={}
    for site,words in TEXTS.items():
        y=target(site)
        predictions={t:np.interp(canvas(font,t,dx,dy),stages,curve) for t in words}
        errs={t:float(np.sum((q-y)**2)) for t,q in predictions.items()}
        # Restrict comparison to model-discriminating pixels. All hypotheses use the fixed registration.
        winner=min(errs,key=errs.get)
        comparative={}
        for t in predictions:
            a0,a1=predictions[winner],predictions[t]
            different=(np.abs(a0-a1)>1e-8)
            if not np.any(different):continue
            comparative[t]={'different_pixels':int(different.sum()),'winner_squared_error':float(((y-a0)[different]**2).sum()),
                            'alternative_squared_error':float(((y-a1)[different]**2).sum())}
        report[site]={'best_of_list':winner,'errors':errs,'discriminating_sites':comparative}
    punctuation={}
    pixel_weighted={}
    strings = [''] + [chr(i) for i in range(32,127)]
    heldout = [('line1',lambda c:f'1The old {c}ing had a Dream'),
        ('line2',lambda c:f'of 11 tablets {c}esting in the'),
        ('line4',lambda c:f'the 12th is a {c}erring of the'),
        ('line6',lambda c:f'of a song {c}hat only the his'),
        ('line7',lambda c:f'{c}over may hear')]
    letter_controls={}
    for site,make in [('line3',lambda p:f'fragrant Forest{p}beware for'),
                      ('line5',lambda p:f'color Red{p} they tell the story'),
                      ('line7-terminal',lambda p:f'lover may hear{p}')]+heldout:
        label=site
        site=site.split('-')[0]
        y=target(site)
        observed={}
        gray_domain={}
        at_x,at_y=sites[site]
        background=src[at_y:at_y+14,at_x:at_x+150]
        for s in strings:
            txt=make(s)
            predicted=np.interp(canvas(font,txt,dx,dy),stages,curve)
            observed[txt]=round(float(((predicted-y)**2).sum()),5)
            gray_domain[txt]=round(float((((predicted-y)*background)**2).sum()),2)
        store=letter_controls if (site,make) in heldout else punctuation
        store[label]=dict(sorted(observed.items(),key=lambda kv:kv[1])[:12])
        pixel_weighted[label]=dict(sorted(gray_domain.items(),key=lambda kv:kv[1])[:5])
    # The original has a two-pixel terminal dot just left of the basic renderer's
    # nominal dot. Do not move any letters. Test every terminal character at all
    # three neighboring positions and explicitly retain the no-character control.
    word='lover may hear'
    word_ink=canvas(font,word,dx,dy)
    obs=target('line7')
    ending=[]
    for c in strings:
        suffix=canvas(font,word+c,dx,dy)-word_ink
        for shift in (-1,0,1):
            proposed=np.clip(word_ink+np.roll(suffix,shift,axis=1),0,255)
            projected=np.interp(proposed,stages,curve)
            ending.append({'character':c,'shift_x':shift,'error':float(np.sum((obs-projected)**2))})
    ending.sort(key=lambda row:row['error'])
    # Independent orientation control: compare each disputed glyph, using the other
    # site's native-size mark as the template in both orientations. No font involved.
    box3=ink[688:695,360:363]
    box5=ink[708:715,338:341]
    mirror={'same_orientation':cosine(box3,box5),'horizontally_mirrored':cosine(box3,box5[:,::-1])}
    samples={}
    for site,x,y,prefix in [('line3',360,688,'fragrant Forest'),('line5',338,708,'color Red')]:
        pix=ink[y:y+7,x:x+3]
        # The two alternatives differ specifically in which side of the glyph is dark.
        def matrix(ch):
            return np.interp(canvas(font,prefix+ch,dx,dy),stages,curve)[2:9,x-298:x-295]
        samples[site]={'observed':pix.round(2).tolist(),'reference_background':src[y:y+7,x:x+3].astype(int).tolist(),
                       'best_five_shapes':sorted((round(float(((pix-matrix(c))**2).sum()),5),c) for c in '()[]{}!.,|:;')[:5]}
    inside_case=[]
    for site,text,left,right in [('line3',TEXTS['line3'][0],len('fragrant Forest('),len(TEXTS['line3'][0])),
                                  ('line4',TEXTS['line4'][0],0,len(TEXTS['line4'][0])),
                                  ('line5',TEXTS['line5'][0],0,len('color Red'))]:
        reference=np.interp(canvas(font,text,dx,dy),stages,curve)
        y=target(site)
        at_x,at_y=sites[site]
        background=src[at_y:at_y+14,at_x:at_x+150]
        for token in re.finditer(r'[A-Za-z0-9]+',text[left:right]):
            prefix=re.search('[A-Za-z]',token.group())
            if prefix is None: continue
            ix=left+token.start()+prefix.start()
            alternative=text[:ix]+text[ix].swapcase()+text[ix+1:]
            other=np.interp(canvas(font,alternative,dx,dy),stages,curve)
            differ=np.abs(reference-other)>1e-8
            e0=np.sum((reference[differ]-y[differ])**2)
            e1=np.sum((other[differ]-y[differ])**2)
            gw=background[differ]
            g0=np.sum(((reference[differ]-y[differ])*gw)**2)
            g1=np.sum(((other[differ]-y[differ])*gw)**2)
            inside_case.append({'site':site,'token':token.group(),'alternative_character':alternative[ix],
                    'different_pixels':int(differ.sum()),'known_squared_error':[round(float(e0),5),round(float(g0),2)],
                    'toggled_squared_error':[round(float(e1),5),round(float(g1),2)]})
    if a.comparison:
        rows=['line3','line4','line5','line6','line7']
        sheet=Image.new('RGB',(820,338),'white')
        d=ImageDraw.Draw(sheet)
        regular=ImageFont.truetype(str(a.font),13)
        d.text((14,10),'Difference from unmarked plate',font=regular,fill='black')
        d.text((421,10),'Frozen 8 px DejaVu Sans rendering',font=regular,fill='black')
        for n,row in enumerate(rows):
            t=report[row]['best_of_list']
            if row=='line3': t='fragrant Forest(beware for'
            if row=='line5': t='color Red) they tell the story'
            y=35+n*36
            for left,val in ((15,target(row)),(421,np.interp(canvas(font,t,dx,dy),stages,curve))):
                tile=Image.fromarray(np.uint8(255*(1-np.clip(val[:12,:125],0,1)))).resize((375,36),Image.Resampling.NEAREST)
                sheet.paste(tile,(left,y))
        d.text((14,225),'Marks after Forest and Red, magnified from the original difference (left) and from the font (right)',font=regular,fill='black')
        for idx,(pix,ch) in enumerate([(box3,'('),(box5,')')]):
            x=20+idx*150
            tile=Image.fromarray(np.uint8(255*(1-np.clip(pix,0,1)))).resize((27,63),Image.Resampling.NEAREST)
            sheet.paste(tile,(x,250))
            generated=canvas(font,ch,2,9)[2:9,2:5]
            tile=Image.fromarray(np.uint8(255*(1-np.interp(generated,stages,curve)))).resize((27,63),Image.Resampling.NEAREST)
            sheet.paste(tile,(x+407,250))
        sheet.save(a.comparison)
    print(json.dumps({'registration':{'x':dx,'baseline':dy},'stages':stages.tolist(),'opacity':curve.tolist(),
                      'result':report, 'single_character_screen':punctuation,'single_character_letter_controls':letter_controls,
                      'squared_errors_raw_pixel_weighted':pixel_weighted,
                      'parenthetical_case_controls_unweighted_and_raw_pixel':inside_case,
                      'terminal_character_only_plus_minus_one_pixel':ending[:12],
                      'independent_mark_mirroring':mirror,'individual_mark_samples':samples},indent=2))

if __name__=='__main__':main()
