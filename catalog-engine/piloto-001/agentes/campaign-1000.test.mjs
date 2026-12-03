import assert from 'node:assert/strict';
import {enrollAll,choose,queueText,dispatch} from './campaign-1000.mjs';
const now='2026-12-03T20:30:00Z',sha='synthetic';
const source=Array.from({length:1000},(_,i)=>{const b=String(789999000000+i);const c=(10-[...b].reduce((s,n,j)=>s+Number(n)*(j%2?3:1),0)%10)%10;return b+c});
const cfg={version:'1.0',target:1000,source_sha:sha,id:'test'};
const q={items:{},next_csv_index:0,limits:{active_window:12}};
let n=0;function t(name,f){f();n++;console.log('PASS '+name)}
t('enroll all 1000 without approval',()=>{const x=enrollAll(q,source,sha,cfg,now);assert.equal(x.admitted.length,1000);assert.equal(Object.keys(x.queue.items).length,1000);assert.equal(x.queue.next_csv_index,1000);assert.equal(Object.values(x.queue.items).some(i=>i.approved),false)});
t('preserve existing correction exactly and idempotent',()=>{const x=enrollAll(q,source,sha,cfg,now).queue;const g=source[0];x.items[g].state='correcao_visus';x.items[g].tasks.VISUS.attempt=2;const y=enrollAll(x,source,sha,cfg,now);assert.equal(y.admitted.length,0);assert.deepEqual(y.queue.items[g],x.items[g]);assert.deepEqual(JSON.parse(queueText(y.queue)),y.queue)});
t('reject wrong source or duplicate',()=>{assert.throws(()=>enrollAll(q,source,'wrong',cfg,now));assert.throws(()=>enrollAll(q,[...source.slice(0,999),source[0]],sha,cfg,now))});
t('fair first pass and retry',()=>{const list=Array.from({length:6},(_,i)=>({due:now,source_line:i,retry:i<3}));const x=choose(list);assert.equal(x.length,3);assert.equal(x.filter(y=>y.retry).length,1);assert.equal(x.filter(y=>!y.retry).length,2)});
t('queued not researched',()=>{const x=enrollAll(q,source,sha,cfg,now).queue;const y=dispatch(x,source,now,()=>null);assert.equal(y.stats.enrolled,1000);assert.equal(y.stats.all_three,0);assert.equal(y.stats.NOMEN,0);assert.equal(y.stats.ready.NOMEN,1000);assert.equal(y.worklist.NOMEN.length,3);assert.equal(y.worklist.VERITAS.length,0)});
t('real shaped report references gate audit eligibility',()=>{const x=enrollAll(q,source,sha,cfg,now).queue,g=source[0];const y=dispatch(x,source,now,p=>{for(const r of ['NOMEN','VISUS'])if(p.endsWith('/'+g+'/'+r+'/r0001.json'))return {sha:'a'.repeat(40),body:{gtin:g,role:r,ticket:'r0001'}};return null});assert.equal(y.stats.NOMEN,1);assert.equal(y.stats.VISUS,1);assert.equal(y.stats.all_three,0);assert.equal(y.worklist.VERITAS[0].gtin,g);assert.ok(!y.worklist.NOMEN.some(z=>z.gtin===g))});
console.log(n+' campaign tests passed; synthetic fixtures only');
