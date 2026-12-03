import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {transition} from './state-machine.mjs';

const ROOT=path.dirname(fileURLToPath(import.meta.url));
const REL='catalog-engine/piloto-001/agentes/';
const roles=['NOMEN','VISUS'];
const gtinOK=g=>/^\d{13}$/.test(g)&&[...g].reduce((s,x,i)=>s+Number(x)*(i%2?3:1),0)%10===0;
const ticket=n=>'r'+String(n).padStart(4,'0');
const refOK=x=>x&&typeof x.path==='string'&&x.path.startsWith(REL)&&/^[0-9a-f]{40}$/.test(x.sha);
const factOK=e=>e&&/^https:\/\/[^/\s]+/.test(e.url||'')&&typeof e.publisher_group==='string'&&e.publisher_group.trim()&&typeof(e.fact||e.excerpt)==='string'&&(e.fact||e.excerpt).trim();
const evidenceOK=e=>Array.isArray(e)&&e.length>0&&e.every(factOK);
const blob=b=>crypto.createHash('sha1').update(Buffer.from('blob '+b.length+'\0')).update(b).digest('hex');
function local(rel){if(typeof rel!=='string'||!rel.startsWith(REL)||rel.includes('..')||rel.includes('\\'))throw Error('unsafe path');return path.join(ROOT,rel.slice(REL.length));}
function read(rel){const bytes=fs.readFileSync(local(rel));return {path:rel,sha:blob(bytes),body:JSON.parse(bytes.toString('utf8').replace(/^\uFEFF/,''))};}
function same(a,b){return a?.path===b?.path&&a?.sha===b?.sha;}
function requireThat(v,msg){if(!v)throw Error(msg);}
function reportPath(gtin,role,t){return REL+'ciclos/'+gtin+'/'+role+'/'+t+'.json';}
function auditPath(gtin,n){return REL+'decisoes-v5/'+gtin+'/'+ticket(n)+'.json';}

export function applyDecision(gtin,item,decision,load,now){
 requireThat(gtinOK(gtin)&&item?.tasks&&Number.isInteger(item.audit_round),'invalid item');
 const d=decision.body;
 requireThat(decision.path===auditPath(gtin,item.audit_round+1)&&refOK(decision),'invalid decision ref');
 requireThat(d.schema_version==='0.5.0'&&d.role==='VERITAS'&&d.gtin===gtin&&d.round===item.audit_round+1,'invalid decision header');
 requireThat(Number.isFinite(Date.parse(d.observed_at)),'missing observation time');
 requireThat(evidenceOK(d.independentEvidence),'missing independent evidence');
 requireThat(Array.isArray(d.blockers)&&d.blockers.every(b=>roles.includes(b.owner)&&typeof b.reason==='string'&&b.reason.trim()),'unrouted blockers');
 const reports={},gates={};
 for(const role of roles){
  const t=item.tasks[role];
  requireThat(t&&['pending','confirmed'].includes(t.status)&&Number.isInteger(t.attempt)&&t.attempt>=0,'bad task');
  const expected=t.status==='confirmed'?t.previous?.path:reportPath(gtin,role,t.ticket);
  const r=d.peer_report_revision?.[role];
  requireThat(refOK(r)&&r.path===expected,'wrong report path '+role);
  const loaded=load(expected),b=loaded.body;
  requireThat(same(r,loaded)&&b.gtin===gtin&&b.role===role,'report hash or identity mismatch '+role);
  if(t.status==='confirmed')requireThat(same(r,t.previous),'changed confirmed report');
  if(t.ticket!=='legacy')requireThat(b.ticket===t.ticket&&b.attempt===t.attempt,'wrong ticket '+role);
  requireThat(evidenceOK(b.evidence),'report evidence absent '+role);
  reports[role]={gtin,ticket:t.ticket,path:r.path,sha:r.sha,evidence:b.evidence};
  gates[role]={...d.gates?.[role]};
  const verdict=d.verdicts?.[role];
  if(verdict==='absolve')requireThat(evidenceOK(d.absolutionEvidence?.[role]),'absolution lacks evidence '+role);
  // A favorable verdict requires actual structured supporting data, not just a boolean.
  // Auditor may supply corrected facts with independent evidence (absolution).
  const supplement=verdict==='absolve'?d.corrected_facts?.[role]:null;
  const material=supplement||b;
  if(role==='NOMEN'){
   if(typeof material.proposed_title!=='string'||!material.proposed_title.trim())gates[role].normalized_title=false;
   if(t.ticket!=='legacy'&&!supplement)for(const k of ['brand_confirmed','identity_confirmed','presentation_confirmed','normalized_title'])if(b.quality_gate?.[k]!==true)gates[role][k]=false;
  }else{
   for(const k of ['identity_confirmed','actual_visual_inspection','all_visual_checks_pass','dimensions_verified','rights_verified'])if(material.quality_gate?.[k]!==true)gates[role][k]=false;
   if(!/^https:\/\/[^/\s]+/.test(material.image_reference||''))gates[role].identity_confirmed=false;
   const dim=material.dimensions;
   if(!dim||!Number.isInteger(dim.width)||!Number.isInteger(dim.height)||Math.min(dim.width,dim.height)<500)gates[role].dimensions_verified=false;
   const rights=material.rights;
   if(!rights||rights.status!=='verified'||typeof rights.permission!=='string'||!rights.permission.trim()||!/^https:\/\/[^/\s]+/.test(rights.source_url||''))gates[role].rights_verified=false;
  }
 }
 const audit={...d,gtin,round:d.round,ref:{path:decision.path,sha:decision.sha},reports,gates};
 return transition(item,audit,now);
}
export function processQueue(queue,ids,load,now,{admitLimit=3,window=12}={}){
 requireThat(queue?.version==='0.4.0'&&Number.isInteger(queue.next_csv_index)&&queue.next_csv_index>=0&&queue.next_csv_index<=ids.length&&queue.items,'invalid queue');
 requireThat(Number.isFinite(Date.parse(now)),'invalid clock');
 requireThat(ids.every(gtinOK)&&new Set(ids).size===ids.length,'invalid source GTINs');
 const next=JSON.parse(JSON.stringify(queue)),events=[],errors=[];
 for(const [g,item] of Object.entries(next.items)){
  requireThat(ids.includes(g),'queue contains unknown GTIN '+g);
  if(item.state==='resolvido')continue;
  if(!item.due||Date.parse(item.due)>Date.parse(now))continue;
  const p=auditPath(g,item.audit_round+1);
  try{
   const d=load(p);
   next.items[g]=applyDecision(g,item,d,load,now);
   events.push({gtin:g,decision:d.sha,from:item.state,to:next.items[g].state,tickets:Object.fromEntries(roles.map(r=>[r,next.items[g].tasks[r].ticket]))});
  }catch(e){if(e.code!=='ENOENT')errors.push({gtin:g,error:String(e.message||e)});}
 }
 const active=()=>Object.values(next.items).filter(x=>x.state!=='resolvido'&&x.due&&Date.parse(x.due)<=Date.parse(now)).length;
 let admitted=0;
 while(next.next_csv_index<ids.length&&admitted<admitLimit&&active()<window){
  const g=ids[next.next_csv_index++];
  if(next.items[g])continue;
  next.items[g]={state:'novo',audit_round:0,due:now,tasks:Object.fromEntries(roles.map(r=>[r,{ticket:'r0001',status:'pending',attempt:1,previous:null}])),last_audit:null,blockers:[],approved:false};
  admitted++;events.push({gtin:g,to:'novo'});
 }
 if(events.length||next.next_csv_index!==queue.next_csv_index)next.updated_at=now;
 return {queue:next,events,errors};
}
function sourceIds(){
 const csv=fs.readFileSync(path.join(ROOT,'../cmed-candidatos.csv'),'utf8').replace(/^\uFEFF/,'');
 const lines=csv.trimEnd().split(/\r?\n/);
 requireThat(lines[0].startsWith('source_id,gtin,'),'unexpected CSV header');
 return lines.slice(1).map(l=>{const m=l.match(/^"\d{13}","(\d{13})",/);requireThat(m,'unexpected CSV row');return m[1];});
}
function main(){
 const q=read(REL+'fila-v2.json').body;
 const out=processQueue(q,sourceIds(),read,new Date().toISOString());
 if(JSON.stringify(q)!==JSON.stringify(out.queue)){
  const target=path.join(ROOT,'fila-v2.json');
  fs.writeFileSync(target+'.tmp',JSON.stringify(out.queue,null,2)+'\n');
  fs.renameSync(target+'.tmp',target);
 }
 console.log(JSON.stringify({events:out.events,errors:out.errors},null,2));
 // Invalid proposals are never applied. Return failure for review, after valid changes.
 if(out.errors.length)process.exitCode=2;
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url))main();
