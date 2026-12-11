// Usage: node audio-records.mjs path/to/fresh.wav
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createCipheriv, createDecipheriv, createHash } from 'node:crypto';

const wav = readFileSync(process.argv[2]);
let pcm;
for (let i = 12; i + 8 <= wav.length;) {
  const size = wav.readUInt32LE(i + 4);
  if (wav.toString('ascii', i, i + 4) === 'data') pcm = wav.subarray(i + 8, i + 8 + size);
  i += 8 + size + (size % 2);
}
const sha = b => createHash('sha256').update(b).digest('hex');
assert.equal(sha(pcm), '9a50dfecbbe8612b6470f804e6a752d2d98ad43c2daae126fd80fc4bf094086d');
const carrier = Buffer.alloc(pcm.length / 4);
for (let j = 0; j < carrier.length; j++) carrier[j] = ((pcm[4*j] & 15) << 4) | (pcm[4*j+2] & 15);
const key = Buffer.alloc(32);
key.write('enkidu');
const header = Buffer.from('DSSF');
const encryptedStart = 26;
assert.equal(carrier.toString('ascii',0,4),'DSCF');
function aes(input, encrypt = false) {
  const cipher = (encrypt ? createCipheriv : createDecipheriv)('aes-256-ecb',key,null);
  cipher.setAutoPadding(false);
  return Buffer.concat([cipher.update(input), cipher.final()]);
}
// Search every possible ciphertext-byte alignment. A hit is a lead until
// checked as a header or footer. Keep the source carrier read-only.
function scan(source) {
  const hits=[];
  for (let offset=0; offset<16; offset++) {
    const end=offset + 16*Math.floor((source.length-offset)/16);
    const plain=aes(source.subarray(offset,end));
    for(let i=plain.indexOf(header);i>=0;i=plain.indexOf(header,i+1)) hits.push(offset+i);
  }
  return hits.sort((a,b)=>a-b);
}
const ciphertextBytes=32 + 21192 + 8;
const plain=aes(carrier.subarray(encryptedStart, encryptedStart+ciphertextBytes));
assert.equal(plain.subarray(4,24).toString().replace(/\0+$/,''),'enkidu.txt');
assert.equal(plain.readUInt32BE(24),21192);
assert.equal(sha(plain.subarray(32,-8)),'4f4edfdece802b300aeab48932b115d83eb04575753bfd128a3cc47c5cc25b19');
const hits=scan(carrier);
const extra=Buffer.alloc(48);
header.copy(extra); extra.write('control.txt',4); extra.writeUInt32BE(8,24);
extra.write('CONTROL!',32); header.copy(extra,44);
const clone=Buffer.from(carrier);
const pos=encryptedStart+ciphertextBytes+37;
aes(extra,true).copy(clone,pos);
const control=scan(clone);
assert(control.includes(pos) && control.includes(pos+44));
console.log(JSON.stringify({pcmSha256:sha(pcm),carrierBytes:carrier.length,alignmentCount:16,
  encryptedStart,encryptedEndExclusive:encryptedStart+ciphertextBytes,markerOffsets:hits,
  controlInjectedAt:pos,controlDetectedOffsets:control},null,2));
