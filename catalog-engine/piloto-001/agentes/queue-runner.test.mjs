import assert from 'node:assert/strict';
import {applyDecision,processQueue} from './queue-runner.mjs';
const R='catalog-engine/piloto-001/agentes/',g='7896382708466',now='2026-12-03T20:00:00Z';
const f={url:'https://example.invalid/test',publisher_group:'synthetic fixture',fact:'synthetic test only'};
const sha=n=>String(n).repeat(40);
const tasks=()=>Object.fromEntries(['NOMEN','VISUS'].map(role=>[role,{ticket:'r0001',status:'pending',attempt:1,previous:null}]));
function fixture(){
 const item={state:'novo',audit_round:0,due:now,tasks:tasks(),last_audit:null,blockers:[],approved:false};
 const n={path:R+'ciclos/'+g+'/NOMEN/r0001.json',sha:sha(1),body:{gtin:g,role:'NOMEN',ticket:'r0001',attempt:1,proposed_title:'synthetic title',evidence:[f],quality_gate:{brand_confirmed:true,identity_confirmed:true,presentation_confirmed:true,normalized_title:true}}};
 const v={path:R+'ciclos/'+g+'/VISUS/r0001.json',sha:sha(2),body:{gtin:g,role:'VISUS',ticket:'r0001',attempt:1,image_reference:'https://example.invalid/test.jpg',dimensions:{width:1000,height:1000},rights:{status:'verified',permission:'synthetic permission',source_url:f.url},evidence:[f],quality_gate:{identity_confirmed:true,actual_visual_inspection:true,all_visual_checks_pass:true,dimensions_verified:true,rights_verified:true}}};
 const d={path:R+'decisoes-v5/'+g+'/r0001.json',sha:sha(3),body:{schema_version:'0.5.0',role:'VERITAS',gtin:g,round:1,observed_at:now,independentEvidence:[f],peer_report_revision:{NOMEN:{path:n.path,sha:n.sha},VISUS:{path:v.path,sha:v.sha}},verdicts:{NOMEN:'confirm',VISUS:'confirm'},gates:{NOMEN:{...n.body.quality_gate},VISUS:{...v.body.quality_gate}},classification_confirmed:true,market_status_documented:true,audit_confirmed:true,blockers:[],actions:{}}};
 const files={[n.path]:n,[v.path]:v,[d.path]:d};
 const load=p=>{if(!files[p]){const e=Error('missing');e.code='ENOENT';throw e;}return files[p];};
 return {item,n,v,d,load,files};
}
let count=0;
function test(name,fn){fn();count++;console.log('PASS '+name);}
test('all gates + actual reports resolve',()=>{const x=fixture();assert.equal(applyDecision(g,x.item,x.d,x.load,now).state,'resolvido');});
test('rejection issues new VISUS ticket',()=>{const x=fixture();x.d.body.verdicts.VISUS='reject';const y=applyDecision(g,x.item,x.d,x.load,now);assert.equal(y.state,'correcao_visus');assert.equal(y.tasks.VISUS.ticket,'r0002');assert.equal(y.approved,false);});
test('unverified rights cannot be overridden by boolean',()=>{const x=fixture();x.v.body.rights.status='not_verified';assert.equal(applyDecision(g,x.item,x.d,x.load,now).approved,false);});
test('uninspected photo cannot pass',()=>{const x=fixture();x.v.body.quality_gate.actual_visual_inspection=false;assert.equal(applyDecision(g,x.item,x.d,x.load,now).approved,false);});
test('no photo cannot pass',()=>{const x=fixture();x.v.body.image_reference=null;assert.equal(applyDecision(g,x.item,x.d,x.load,now).approved,false);});
test('smaller recognizable photo can pass',()=>{const x=fixture();x.v.body.dimensions.width=400;x.v.body.quality_gate.dimensions_verified=false;assert.equal(applyDecision(g,x.item,x.d,x.load,now).approved,true);});
test('recognizability still required',()=>{const x=fixture();x.v.body.quality_gate.all_visual_checks_pass=false;assert.equal(applyDecision(g,x.item,x.d,x.load,now).approved,false);});
test('stale blob blocked',()=>{const x=fixture();x.d.body.peer_report_revision.VISUS.sha=sha(9);assert.throws(()=>applyDecision(g,x.item,x.d,x.load,now),/hash/);});
test('stale ticket blocked',()=>{const x=fixture();x.v.body.ticket='r9999';assert.throws(()=>applyDecision(g,x.item,x.d,x.load,now),/ticket/);});
test('absolution needs evidence',()=>{const x=fixture();x.d.body.verdicts.VISUS='absolve';assert.throws(()=>applyDecision(g,x.item,x.d,x.load,now),/absolution/);});
test('classification and market optional',()=>{const x=fixture();delete x.d.body.classification_confirmed;delete x.d.body.market_status_documented;assert.equal(applyDecision(g,x.item,x.d,x.load,now).approved,true);});
test('invalid decision preserves queue',()=>{const x=fixture();x.d.body.peer_report_revision.VISUS.sha=sha(9);const q={version:'0.4.0',next_csv_index:1,items:{[g]:x.item}};const y=processQueue(q,[g],x.load,now);assert.deepEqual(y.queue,q);assert.equal(y.errors.length,1);});
test('replay is idempotent',()=>{const x=fixture();const q={version:'0.4.0',next_csv_index:1,items:{[g]:x.item}};const y=processQueue(q,[g],x.load,now);assert.equal(y.events.length,1);assert.equal(processQueue(y.queue,[g],x.load,now).events.length,0);});
test('admission without duplicate',()=>{const x=fixture();const q={version:'0.4.0',next_csv_index:0,items:{}};const y=processQueue(q,[g],x.load,now);assert.equal(y.queue.next_csv_index,1);assert.equal(y.queue.items[g].tasks.NOMEN.ticket,'r0001');});
console.log(count+' runner tests passed (synthetic fixtures only)');
