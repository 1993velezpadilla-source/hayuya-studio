import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

// Independent HAYUYA stage contract; no remote service calls or GPU execution.
export function planProduction({ assetId, geometrySeed=0, textureSeed=0, profile='environment', textureSize=4096 }={}) {
  if (typeof assetId!=='string'||!/^[a-z0-9][a-z0-9_-]{0,71}$/.test(assetId)) throw new Error('invalid asset id');
  for(const seed of [geometrySeed,textureSeed]) if(!Number.isSafeInteger(seed)||seed<0) throw new Error('invalid seed');
  const budgets={hero:2000000,environment:100000,prop:20000};
  if(!Object.hasOwn(budgets,profile)||![2048,4096,8192].includes(textureSize)) throw new Error('invalid profile or texture size');
  return {assetId,profile, stages:[
    {id:'geometry',seed:geometrySeed,retainRaw:true,output:'source.glb'},
    {id:'retopology',input:'source.glb',triangleBudget:budgets[profile],output:'game.glb'},
    {id:'uv',input:'game.glb',output:'unwrapped.glb'},
    {id:'texture',seed:textureSeed,input:'unwrapped.glb',maps:{baseColor:textureSize,normal:textureSize,metallicRoughness:textureSize},output:'textured.glb'},
    {id:'qa',input:'textured.glb',requires:['geometry','decodedTextures','uv','visualReview'],output:'report.json'}
  ],state:'planned',qualityCertified:false};
}
function test(){
 const p=planProduction({assetId:'oak',profile:'hero'});
 assert.equal(p.stages[0].retainRaw,true);
 assert.equal(p.stages[1].triangleBudget,2000000);
 assert.equal(p.stages[3].maps.normal,4096);
 assert.equal(p.qualityCertified,false);
 assert.equal(p.state,'planned');
 const q=planProduction({assetId:'oak',profile:'hero',textureSeed:2});
 assert.deepEqual(p.stages[0],q.stages[0]);
 assert.notEqual(p.stages[3].seed,q.stages[3].seed);
 assert.equal(planProduction({assetId:'rock',profile:'prop',textureSize:8192}).stages[3].maps.baseColor,8192);
 for(const x of [{assetId:'../bad'},{assetId:'a',geometrySeed:-1},{assetId:'a',textureSeed:1.2},{assetId:'a',profile:'bad'},{assetId:'a',textureSize:123}]) assert.throws(()=>planProduction(x));
 console.log('PASS: 13 production-plan assertions');
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)test();
