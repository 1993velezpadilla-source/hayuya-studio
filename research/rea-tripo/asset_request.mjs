// HAYUYA independent asset request preflight. No network or commercial API.
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const angles = ['front', 'left', 'back', 'right'];
const profiles = Object.freeze({
  hero: { triangleBudget: 2000000, textureSize: 4096 },
  environment: { triangleBudget: 100000, textureSize: 2048 },
  prop: { triangleBudget: 20000, textureSize: 2048 }
});
export function prepareAssetRequest({ views, profile = 'environment', seed = 0 } = {}) {
  if (!Object.hasOwn(profiles, profile)) throw new Error('Unknown asset profile');
  if (!views || typeof views !== 'object' || Array.isArray(views)) throw new Error('Expected named views');
  if (Object.keys(views).some(k => !angles.includes(k))) throw new Error('Unknown camera angle');
  if (!Number.isSafeInteger(seed) || seed < 0) throw new Error('Invalid seed');
  const references = angles.filter(a => Object.hasOwn(views, a)).map(angle => {
    const path = views[angle];
    if (typeof path !== 'string' || !path.trim() || /[\x00-\x1f]/.test(path) || /^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(path) || !/\.(png|jpe?g|webp)$/i.test(path)) throw new Error('Expected local image path');
    return { angle, path };
  });
  if (!references.some(r => r.angle === 'front')) throw new Error('Front reference required');
  if (new Set(references.map(r => r.path)).size !== references.length) throw new Error('Duplicate view path');
  return { schemaVersion: 1, profile, mode: references.length > 1 ? 'multiview' : 'single', references, seed, ...profiles[profile], materials: 'pbr', exportFormat: 'glb', networkRequired: false };
}
function selfTest() {
  const ok = x => prepareAssetRequest(x);
  assert.equal(ok({views:{front:'f.png'}}).mode,'single');
  assert.deepEqual(ok({views:{back:'b.png',front:'f.png',right:'r.png',left:'l.png'}}).references.map(r=>r.angle),angles);
  assert.equal(ok({views:{front:'f.png',back:'b.png'},profile:'hero'}).triangleBudget,2000000);
  assert.equal(ok({views:{front:'f.png'},profile:'hero'}).textureSize,4096);
  assert.equal(ok({views:{front:'f.png'}}).networkRequired,false);
  for (const input of [{},{views:{back:'b.png'}},{views:{front:'f.png',top:'t.png'}},{views:{front:'https://x/f.png'}},{views:{front:'f.png',left:'f.png'}},{views:{front:'f.png'},profile:'unknown'},{views:{front:'f.png'},seed:-1},{views:{front:'a.glb'}}]) assert.throws(()=>ok(input));
  console.log('PASS: 13 preflight assertions');
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) selfTest();
