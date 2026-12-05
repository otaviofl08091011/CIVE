import assert from 'node:assert/strict';
import {validGTIN,selectDecisions,compilePacket} from './context-core.mjs';
import {test} from 'node:test';
const mk=n=>({case_id:'CIVE-PROVAO-'+String(n).padStart(3,'0'),decision:'fixture',derived_guidance:['fixture'],limits:'fixture'});
const g='7891317181611', sha='a'.repeat(40),now='2026-12-04T23:00:00Z',due='2026-12-03T00:00:00Z',root='catalog-engine/piloto-001/agentes';
function fixture(role='NOMEN'){
 const task={ticket:'r0001',attempt:1,status:'pending',previous:null};
 const item={state:'novo',due,audit_round:0,tasks:{NOMEN:{...task},VISUS:{...task}},blockers:[]};
 const t={gtin:g,source_line:2,due,ticket:'r0001',attempt:1,report_path:root+'/ciclos/'+g+'/'+role+'/r0001.json',round:1,peer_report_revision:Object.fromEntries(['NOMEN','VISUS'].map(r=>[r,{path:root+'/ciclos/'+g+'/'+r+'/r0001.json',sha}]))};
 return {role,protocol:{batch_limit:3,quality_gate:{title:[],image:[],audit:[]},executor:{}},criteria:{rules:[]},decisions:[mk(4),mk(16),mk(20),mk(21)],dispatch:{campaign:'test',worklist:{[role]:[t]}},queue:{campaign:{id:'test',source_sha:sha},items:{[g]:item}},sourceLines:['header','"1234567890123","'+g+'",fixture'],sourceSha:sha,revisions:{queue:sha},now};
}
test('GTIN check digit and string',()=>{assert(validGTIN(g));assert(!validGTIN('7891317181612'));assert(!validGTIN(Number(g)))});
test('cross-role and future decisions',()=>{assert.deepEqual(selectDecisions([mk(4),mk(16),mk(21)],'NOMEN').map(x=>x.case_id),[mk(16).case_id,mk(21).case_id]);assert.equal(selectDecisions([mk(8),mk(13)],'VISUS').length,2);assert.equal(selectDecisions([mk(19)],'VERITAS').length,1)});
test('packet only contains dispatched ticket',()=>{const f=fixture(),p=compilePacket(f);assert.equal(p.items.length,1);assert.equal(p.items[0].dispatch.gtin,g);assert.equal(p.revisions.queue,sha);assert(!p.decisions.some(x=>x.case_id===mk(4).case_id))});
test('fails closed on incorrect CSV, SHA, due, ticket and duplicate work',()=>{for(const modify of [f=>f.sourceLines[1]='wrong',f=>f.sourceSha='b'.repeat(40),f=>f.queue.items[g].due='2027-01-01',f=>f.queue.items[g].tasks.NOMEN.ticket='r0002',f=>f.dispatch.worklist.NOMEN.push(f.dispatch.worklist.NOMEN[0])]){const f=fixture();modify(f);assert.throws(()=>compilePacket(f))}});
test('audit references validated',()=>{const f=fixture('VERITAS');assert.equal(compilePacket(f).items.length,1);f.dispatch.worklist.VERITAS[0].peer_report_revision.VISUS.path='wrong';assert.throws(()=>compilePacket(f))});
test('preserves limitations and addenda',()=>{const d={...mk(16),addenda:[{id:'test',derived_guidance:['fixture addendum']}]};const p=selectDecisions([d],'NOMEN')[0];assert.deepEqual(p.addenda,d.addenda);assert.equal(p.limits,d.limits)});
