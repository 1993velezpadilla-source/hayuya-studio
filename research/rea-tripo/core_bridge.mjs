import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import { prepareAssetRequest } from './asset_request.mjs';

// Pure adapter: emits a staging plan, never writes to the live GPU queue.
export function buildCorePlan({ jobId, title, assetProfile = 'prop.static', ...input } = {}) {
  if (typeof jobId !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,71}$/.test(jobId)) throw new Error('Invalid job id');
  if (typeof title !== 'string' || !title.trim() || title.trim().length > 120) throw new Error('Invalid title');
  const supported = ['foliage.grass','foliage.tree','prop.static','prop.mechanical','environment.modular','character.creature','character.humanoid'];
  if (!supported.includes(assetProfile)) throw new Error('Unsupported asset profile');
  const a = prepareAssetRequest(input);
  const root = `hayuya/assets/${jobId}`;
  let i = 0;
  const files = a.references.map(r => {
    const ext = r.path.split('.').pop().toLowerCase().replace(/^jpeg$/, 'jpg');
    const destination = r.angle === 'front' ? `${root}/geometry/primary.${ext}` : `${root}/references/view-${String(++i).padStart(2,'0')}.${ext}`;
    return { angle: r.angle, source: r.path, destination };
  });
  const quality = a.profile === 'hero' ? 'ultra' : 'high';
  const request = {
    schema: 2, job_id: jobId, owner: 'HAYUYA_WEB', title: title.trim(),
    geometry_input: files[0].destination, reference_dir: i ? `${root}/references` : '', detail_dir: '',
    profile: quality === 'ultra' ? 'ultra' : 'monster',
    mode: assetProfile.startsWith('character.') ? 'character' : assetProfile === 'environment.modular' ? 'architecture' : 'prop',
    asset_profile: assetProfile, weapon_family: 'auto', animation_requested: false, motion_profile: 'hayuya_auto',
    texture_quality: quality, portable_target: quality === 'ultra' ? 'flagship' : 'high', gpu_vram: 24,
    backends: (i ? 'trellis,' : '') + 'hunyuan3d_2_1,pixal3d,unique3d,hi3dgen,trellis2,triposg,spar3d,triposr',
    retry_token: `local-${jobId}`
  };
  return { files, requestPath: `hayuya/jobs/requests/${jobId}.json`, request,
    targets: { triangleBudget: a.triangleBudget, textureSize: a.textureSize, seed: a.seed, materials: a.materials, exportFormat: a.exportFormat },
    queueSubmitted: false, targetsEnforced: false };
}
function selfTest() {
  const base = {jobId:'whisperwood-oak',title:'Whisperwood Oak',assetProfile:'foliage.tree',views:{front:'oak.png',right:'right.jpeg',back:'back.webp'},profile:'hero'};
  const plan = buildCorePlan(base);
  assert.equal(plan.request.schema,2);
  assert.equal(plan.request.geometry_input,'hayuya/assets/whisperwood-oak/geometry/primary.png');
  assert.equal(plan.request.reference_dir,'hayuya/assets/whisperwood-oak/references');
  assert.deepEqual(plan.files.map(f=>f.angle),['front','back','right']);
  assert.equal(plan.files[2].destination,'hayuya/assets/whisperwood-oak/references/view-02.jpg');
  assert.equal(plan.request.texture_quality,'ultra');
  assert.equal(plan.request.profile,'ultra');
  assert.equal(plan.request.animation_requested,false);
  assert.equal(plan.targets.triangleBudget,2000000);
  assert.equal(plan.targetsEnforced,false);
  assert.equal(plan.queueSubmitted,false);
  assert.ok(plan.request.backends.startsWith('trellis,'));
  assert.equal(plan.requestPath,'hayuya/jobs/requests/whisperwood-oak.json');
  const single=buildCorePlan({...base,views:{front:'oak.png'},profile:'prop'});
  assert.equal(single.request.reference_dir,'');
  assert.equal(single.request.backends.startsWith('trellis,'),false);
  assert.equal(single.request.texture_quality,'high');
  assert.equal(buildCorePlan({...base,assetProfile:'environment.modular'}).request.mode,'architecture');
  assert.equal(buildCorePlan({...base,assetProfile:'character.creature'}).request.mode,'character');
  for(const change of [{jobId:'../escape'},{title:''},{assetProfile:'unsupported'},{views:{back:'b.png'}}]) assert.throws(()=>buildCorePlan({...base,...change}));
  console.log('PASS: 22 core-bridge assertions');
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) selfTest();
