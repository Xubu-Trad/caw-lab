import fs from 'node:fs';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';

// Run with node. Inputs are local preserved evidence; the script is read-only.
const lab = new URL('../../../../', import.meta.url);
const read = (base, file) => fs.readFileSync(new URL(file, base));
const hash = input => crypto.createHash('sha256').update(input).digest('hex');
const tx = JSON.parse(read(lab, 'docs/evidence/endpoint_2026-09-05/chain/r2_rpc_response.json')).result;
assert.equal(tx.hash, '0xcae4b15350b3ccc2b37fec5caa718560241ec181bc49741d5d1199d1d32412d4');
const id = Buffer.from(tx.input.slice(2), 'hex').toString('ascii');
assert.match(id, /^[a-zA-Z]{8}$/);
const bits = Array.from(id, c => c === c.toUpperCase() ? '1' : '0').join('');
const reverse = s => Array.from(s).reverse().join('');
const complement = s => Array.from(s, c => c === '0' ? '1' : '0').join('');
const mask = s => ({ bits:s, decimal: Number.parseInt(s, 2) });
const tag = JSON.parse(read(lab, 'docs/evidence/r1-upper-strip-20261118/software.json')).id3_user_text_field;
assert.equal(tag, 'Software = RYO OS 0.43');

const hex = read(lab,'layers/R2-020_hex_transposition/EVIDENCE/zrUfKaKV.hex').toString('ascii');
assert.equal(hash(hex),'18f043170bc47a7d3aa9ee6989fe964803d240c90d62717b7fb7ad16539acd76');
const reading = Buffer.from(Array.from(hex, (_, i) => hex[(320 + 641*i) % hex.length]).join(''),'hex').toString('ascii');
assert.equal(hash(reading),'2a77d034354b3ee698dd0266f93dfd5627e033cb8f79ec891498b80b7eab0e52');
const png = read(lab,'docs/assets/r1-tablet.png');
assert.equal(hash(png),'889253e7fa85f5e5fd05622b8a105fd61acf83bdfdae3e600bdfedd173b2da41');
const start = png.lastIndexOf('IEND') + 7;
const verse = Buffer.from(png.subarray(start, png.indexOf(0x82,start)).toString('ascii').replaceAll(' ',''),'hex').toString('ascii');
assert.equal(hash(verse),'c1dfa2443b0a167034ae06ea67bcac44f1c3714d54a8c671d971b9613f5de19a');
const words = reading.trim().split(/\s+/);
assert.equal(words.length, verse.length);
const ordinary = reading.match(/[A-Za-z]+(?:'[A-Za-z]+)*/g);
function marked(source, test, target) {
  return Array.from(source, (v,i) => test(v) ? target[i] : '').join('');
}
const align = (seq) => ({
  verseUppercaseToR2Initial: marked(verse, v=>/[A-Z]/.test(v),seq.map(s=>s[0])),
  r2CapitalizedTokenToVerseCharacter: marked(seq, v=>/^[A-Z]/.test(v),verse),
  verseDigitToR2Initial: marked(verse,v=>/\d/.test(v),seq.map(s=>s[0])),
});
function imageDimensionCandidate(dimension) {
  const raw = Buffer.from(Array.from(hex, (_,i)=>hex[(dimension/2+(dimension+1)*i)%hex.length]).join(''),'hex');
  return {dimension, start:dimension/2, stride:dimension+1, bytes:raw.length, sha256:hash(raw),
    printableOrLF:[...raw].filter(byte=>byte===10 || byte>=32 && byte<=126).length, equalsReading:hash(raw)===hash(reading)};
}
const width=png.readUInt32BE(16), height=png.readUInt32BE(20);
console.log(JSON.stringify({
  source:{id,transaction:tx.hash,input:tx.input,tag,plaintextHash:hash(reading),verseHash:hash(verse)},
  caseControls:{forward:mask(bits),reverse:mask(reverse(bits)),inverted:mask(complement(bits)),reverseInverted:mask(reverse(complement(bits)))},
  comparableKnownIDs:['58bZfQ1','yhcajZq0'].map(id=>({id, eightAsciiLetters:/^[a-zA-Z]{8}$/.test(id)})),
  literal:{ascii:String.fromCharCode(parseInt(bits,2)),r2Token42to44:words.slice(41,44)},
  shapes:{poemBytes:verse.length,r2WhitespaceTokens:words.length,alphabeticWords:ordinary.length,punctuationOnly:words.filter(v=>/^\W+$/.test(v)),upperHexLetters:(hex.match(/[A-F]/g)||[]).length,lowerHexLetters:(hex.match(/[a-f]/g)||[]).length},
  alignedMarkers:{forward:align(words),reverseTokenOrder:align([...words].reverse())},
  imageDimensionRule:{width:imageDimensionCandidate(width),height:imageDimensionCandidate(height),
    neighboringWidths:[width-2,width+2].map(imageDimensionCandidate),
    algebra:{length:hex.length,inverseOfOriginalStep9:9*(width+1)%(hex.length),
      fourNibbleRotation:((hex.length-4)*(width+1))%hex.length}},
  layout:{upperLetters:reading.replace(/[^A-Z]/g,''),multipleSpaces:Array.from(reading.matchAll(/ {2,}/g), m=>({zeroBasedOffset:m.index,width:m[0].length})),nonemptyLineFirsts:reading.split('\n').filter(v=>v.trim()).map(v=>v[0]).join('')}
},null,2));
