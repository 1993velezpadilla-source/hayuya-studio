import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

// Structural preflight for self-contained, uncompressed GLB assets.
// Does not certify decoded pixels, geometric fidelity, UV overlap or art quality.
export function inspectAsset(bytes, {triangleBudget = 100000, textureSize = 2048} = {}) {
  const errors = [], textures = [];
  let triangles = 0;
  const fail = msg => { throw new Error(msg); };
  try {
    if (!Number.isSafeInteger(triangleBudget) || triangleBudget < 1 || ![2048,4096].includes(textureSize)) fail('invalid targets');
    if (!Buffer.isBuffer(bytes) || bytes.length < 28 || bytes.toString('ascii',0,4) !== 'glTF' || bytes.readUInt32LE(4) !== 2 || bytes.readUInt32LE(8) !== bytes.length) fail('invalid GLB header');
    let offset = 12, doc, bin;
    while (offset < bytes.length) {
      if (offset + 8 > bytes.length) fail('truncated chunk');
      const n = bytes.readUInt32LE(offset), type = bytes.readUInt32LE(offset+4);
      const end = offset + 8 + n;
      if (n % 4 || end > bytes.length) fail('invalid chunk length');
      const data = bytes.subarray(offset+8,end);
      if (type === 0x4e4f534a && offset === 12) doc = JSON.parse(data.toString('utf8'));
      else if (type === 0x004e4942 && doc && !bin) bin = data;
      else fail('unsupported chunk');
      offset = end;
    }
    if (!doc || !bin || doc.asset?.version !== '2.0' || doc.buffers?.length !== 1 || doc.buffers[0].uri !== undefined) fail('expected embedded GLB 2.0');
    const length = doc.buffers[0].byteLength;
    if (!Number.isSafeInteger(length) || length < 1 || length > bin.length || bin.length-length > 3) fail('invalid embedded buffer');
    const get = (arr,i) => { if (!Number.isSafeInteger(i) || i < 0 || !arr?.[i]) fail('invalid reference'); return arr[i]; };
    const view = i => {
      const v = get(doc.bufferViews,i), start = v.byteOffset ?? 0, n = v.byteLength;
      if (v.buffer !== 0 || !Number.isSafeInteger(start) || !Number.isSafeInteger(n) || start < 0 || n < 1 || start+n > length) fail('invalid buffer view');
      return {v, data:bin.subarray(start,start+n)};
    };
    const acc = (i,type,components) => {
      const a = get(doc.accessors,i), {v,data} = view(a.bufferView);
      const widths = {5121:1,5123:2,5125:4,5126:4};
      const width = widths[a.componentType], count = a.count, start = a.byteOffset ?? 0;
      const stride = v.byteStride ?? width*components;
      if (a.sparse || a.type !== type || !width || !Number.isSafeInteger(count) || count < 1 || !Number.isSafeInteger(start) || start < 0 || !Number.isSafeInteger(stride) || stride < width*components || start+(count-1)*stride+width*components > data.length) fail('invalid accessor');
      return {a,data,start,stride,width};
    };
    const texture = (info, role, attrs, count) => {
      if (!info) fail('missing '+role+' texture');
      const uv = acc(attrs['TEXCOORD_'+(info.texCoord ?? 0)],'VEC2',2);
      if (uv.a.count !== count || uv.a.componentType !== 5126) fail('invalid UV accessor');
      const t = get(doc.textures,info.index), im = get(doc.images,t.source);
      if (im.uri !== undefined || im.mimeType !== 'image/png') fail('expected embedded PNG texture');
      const {data} = view(im.bufferView);
      if (data.length < 33 || data.subarray(0,8).toString('hex') !== '89504e470d0a1a0a' || data.readUInt32BE(8) !== 13 || data.toString('ascii',12,16) !== 'IHDR') fail('invalid PNG header');
      const w = data.readUInt32BE(16), h = data.readUInt32BE(20);
      if (w < textureSize || h < textureSize) errors.push(role+': below texture target');
      textures.push({role,width:w,height:h});
    };
    for (const mesh of doc.meshes ?? []) for (const p of mesh.primitives ?? []) {
      if ((p.mode ?? 4) !== 4) fail('unsupported primitive mode');
      const attrs = p.attributes ?? {}, pos = acc(attrs.POSITION,'VEC3',3), normal = acc(attrs.NORMAL,'VEC3',3);
      if (pos.a.componentType !== 5126 || normal.a.componentType !== 5126 || normal.a.count !== pos.a.count) fail('invalid position or normal accessor');
      let count = pos.a.count;
      if (p.indices !== undefined) {
        const idx = acc(p.indices,'SCALAR',1); count = idx.a.count;
        if (![5121,5123,5125].includes(idx.a.componentType)) fail('invalid index type');
        for(let i=0;i<count;i++) if(idx.data.readUIntLE(idx.start+i*idx.stride,idx.width)>=pos.a.count) fail('index out of bounds');
      }
      if (count % 3) fail('incomplete triangle');
      triangles += count/3;
      const mat = get(doc.materials,p.material), pbr = mat.pbrMetallicRoughness;
      texture(pbr?.baseColorTexture,'baseColor',attrs,pos.a.count);
      texture(pbr?.metallicRoughnessTexture,'metallicRoughness',attrs,pos.a.count);
      texture(mat.normalTexture,'normal',attrs,pos.a.count);
    }
    if (!triangles || triangles > triangleBudget) errors.push('triangle budget violation');
  } catch(e) { errors.push(e.message); }
  return {passed:errors.length===0,triangles,textures,errors,visualApproved:false,scope:'GLB structure and PNG declared dimensions only'};
}

// Synthetic header fixtures, deliberately not decoded images or game assets.
function fixture({resolution=4096,missingUV=false,missingNormalMap=false,badIndex=false}={}) {
  const png=Buffer.alloc(36); Buffer.from('89504e470d0a1a0a','hex').copy(png); png.writeUInt32BE(13,8); png.write('IHDR',12); png.writeUInt32BE(resolution,16); png.writeUInt32BE(resolution,20);
  const bin=Buffer.alloc(140); png.copy(bin,104); bin.writeUInt16LE(badIndex?3:2,100);
  const doc={asset:{version:'2.0'},buffers:[{byteLength:140}],bufferViews:[{buffer:0,byteOffset:0,byteLength:36},{buffer:0,byteOffset:36,byteLength:36},{buffer:0,byteOffset:72,byteLength:24},{buffer:0,byteOffset:96,byteLength:6},{buffer:0,byteOffset:104,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3'},{bufferView:1,componentType:5126,count:3,type:'VEC3'},{bufferView:2,componentType:5126,count:3,type:'VEC2'},{bufferView:3,componentType:5123,count:3,type:'SCALAR'}],images:[{bufferView:4,mimeType:'image/png'}],textures:[{source:0}],materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0},metallicRoughnessTexture:{index:0}},...(missingNormalMap?{}:{normalTexture:{index:0}})}],meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1,...(missingUV?{}:{TEXCOORD_0:2})},indices:3,material:0}]}]};
  const json=Buffer.from(JSON.stringify(doc)), padded=Buffer.alloc(Math.ceil(json.length/4)*4,32); json.copy(padded);
  const head=Buffer.alloc(20), bhead=Buffer.alloc(8); head.write('glTF'); head.writeUInt32LE(2,4); head.writeUInt32LE(28+padded.length+bin.length,8); head.writeUInt32LE(padded.length,12); head.writeUInt32LE(0x4e4f534a,16); bhead.writeUInt32LE(bin.length); bhead.writeUInt32LE(0x004e4942,4); return Buffer.concat([head,padded,bhead,bin]);
}
function selfTest() {
  const check=(opts,targets)=>inspectAsset(fixture(opts),targets);
  assert.equal(check().passed,true);
  assert.equal(check().triangles,1);
  assert.equal(check().textures.length,3);
  assert.equal(check().visualApproved,false);
  assert.equal(check({resolution:2048},{textureSize:4096}).passed,false);
  assert.equal(check({missingUV:true}).passed,false);
  assert.equal(check({missingNormalMap:true}).passed,false);
  assert.equal(check({badIndex:true}).passed,false);
  assert.equal(check({}, {triangleBudget:0}).passed,false);
  assert.equal(inspectAsset(fixture().subarray(0,30)).passed,false);
  console.log('PASS: 10 structural assertions');
}
if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  if (!process.argv[2]) selfTest();
  else { const result=inspectAsset(readFileSync(process.argv[2]),{triangleBudget:Number(process.argv[3]??100000),textureSize:Number(process.argv[4]??2048)}); console.log(JSON.stringify(result,null,2)); process.exitCode=result.passed?0:3; }
}
