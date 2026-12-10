import {transition} from './state-machine.mjs';
import {photoSearchHistory} from './photo-deferral.mjs';
const roles=['NOMEN','VISUS'];
const keys={NOMEN:['brand_confirmed','identity_confirmed','presentation_confirmed','normalized_title'],VISUS:['identity_confirmed','actual_visual_inspection','all_visual_checks_pass','rights_verified']};
const root='catalog-engine/piloto-001/agentes';
const clone=x=>JSON.parse(JSON.stringify(x));
const nonempty=x=>typeof x==='string'&&x.trim().length>0;
const validGTIN=x=>/^\d{13}$/.test(x)&&[...x].reduce((a,n,i)=>a+Number(n)*(i%2?3:1),0)%10===0;
const shaOk=x=>/^[a-f0-9]{40}$/.test(x||'');
const evidenceOk=e=>Array.isArray(e)&&e.length>0&&e.every(x=>x&&/^https?:\/\//.test(x.url||'')&&nonempty(x.publisher_group)&&nonempty(x.fact||x.excerpt)&&nonempty(x.observed_at||x.date));
const roundTicket=n=>'r'+String(n).padStart(4,'0');
const due=(x,now)=>x.state!=='resolvido'&&Number.isFinite(Date.parse(x.due))&&Date.parse(x.due)<=Date.parse(now);
const fail=m=>{throw Error(m)};
function currentRef(gtin,role,task){
 if(task.status==='confirmed'){
  const p=task.previous;
  if(!p||!shaOk(p.sha))fail('confirmed task missing previous SHA');
  const legacy=root+'/'+role+'/'+gtin+'.json';
  const current=root+'/ciclos/'+gtin+'/'+role+'/'+task.ticket+'.json';
  if(p.path!==legacy&&p.path!==current)fail('unsafe confirmed path');
  return p;
 }
 if(task.status!=='pending'||!/^r\d{4,}$/.test(task.ticket))fail('invalid task');
 return {path:root+'/ciclos/'+gtin+'/'+role+'/'+task.ticket+'.json'};
}
export function applyDecision(item,proposal,read,now){
 const g=proposal.gtin;
 if(!validGTIN(g)||!item||item.state==='resolvido'||!due(item,now))fail('product not eligible');
 if(!Number.isInteger(proposal.round)||proposal.round!==item.audit_round+1)fail('stale round');
 if(!evidenceOk(proposal.independentEvidence))fail('independent evidence missing');
 if(!Array.isArray(proposal.blockers)||proposal.blockers.some(b=>![...roles,"VERITAS"].includes(b.owner)||!nonempty(b.reason)))fail('unrouted blocker');
 const reports={},gates={},verdicts={},absolutionEvidence={};let photoSearch=null,photoDeferred=false;
 for(const role of roles){
  const task=item.tasks[role],ref=currentRef(g,role,task),given=proposal.peer_report_revision?.[role];
  if(given?.path!==ref.path||!shaOk(given?.sha))fail('wrong report reference '+role);
  const loaded=read(ref.path);
  if(loaded.sha!==given.sha||(ref.sha&&ref.sha!==loaded.sha))fail('stale SHA '+role);
  const b=loaded.body;
  if(b.gtin!==g||b.role!==role||(task.ticket!=='legacy'&&b.ticket!==task.ticket))fail('wrong report identity '+role);
  reports[role]={gtin:g,ticket:task.ticket,path:ref.path,sha:loaded.sha,evidence:evidenceOk(b.evidence)?b.evidence:[]};
  const v=proposal.verdicts?.[role];
  if(!['confirm','absolve','reject','unresolved'].includes(v))fail('invalid verdict '+role);
  verdicts[role]=v;
  const abs=proposal.absolutionEvidence?.[role];
  absolutionEvidence[role]=evidenceOk(abs)?abs:[];
  gates[role]={};
  for(const k of keys[role]){
   const audited=proposal.gates?.[role]?.[k]===true;
   const reported=b.quality_gate?.[k]===true;
   // A genuine independent absolution may override a semantic disagreement, never a missing visual inspection, recognizability or rights.
   const semantic=role==='NOMEN'||k==='identity_confirmed';
   gates[role][k]=audited&&(reported||(v==='absolve'&&semantic&&absolutionEvidence[role].length>0));
  }
  if(role==='NOMEN'&&!nonempty(b.proposed_title))gates.NOMEN.normalized_title=false;
  if(role==='VISUS'){
   if(b.execution_mode==='cloud-v5-staging'&&b.image_reference===null&&b.search_round){
    if(JSON.stringify(b.previous_report??null)!==JSON.stringify(task.previous??null)&&task.status!=='confirmed')fail('invalid visual history link');
    photoSearch=photoSearchHistory(g,loaded,read);
    if(proposal.photo_deferred===true){
     if(!photoSearch.eligible||v!=='confirm'||proposal.photo_search_verified!==true)fail('photo deferral without verified search history');
     photoDeferred=true;
    }
   }
   if(!/^https?:\/\//.test(b.image_reference||''))gates.VISUS.identity_confirmed=false;
   // Dimensions are informational; reject no image solely for size. Actual recognizability is audited.
   const dim=b.dimensions;
   if(dim!=null&&(!Number.isFinite(dim.width)||!Number.isFinite(dim.height)||Math.min(dim.width,dim.height)<=0))fail('invalid image dimensions');
   if(!nonempty(b.rights?.permission)||!/^https?:\/\//.test(b.rights?.source_url||''))gates.VISUS.rights_verified=false;
   if(b.execution_mode==='cloud-v5-staging'){
    const r=b.rights||{};
    if(r.policy_id!=='CIVE-PROVAO-023'||r.permission!=='owner_attested_permission_obtained'||r.independent_license_verified!==false||r.gtin!==g||r.asset_sha256!==b.image_sha256||!/^([a-f0-9]{64})$/.test(b.image_sha256||'')||r.origin!==b.source_page||!/^https:\/\//.test(b.source_page||'')||r.source_url!=='https://github.com/otaviofl08091011/CIVE/blob/catalogo-cerebro-v5/catalog-engine/piloto-001/agentes/supervisao/autorizacao-global-v5.json')gates.VISUS.rights_verified=false;
   }
  }
 }
 if(proposal.photo_deferred===true&&!photoDeferred)fail('invalid photo deferral');
 const audit={photo_deferred:photoDeferred,photo_search:photoSearch,gtin:g,round:proposal.round,ref:proposal.ref,independentEvidence:proposal.independentEvidence,reports,verdicts,gates,absolutionEvidence,classification_confirmed:proposal.classification_confirmed===true,market_status_documented:proposal.market_status_documented===true,audit_confirmed:proposal.audit_confirmed===true,blockers:proposal.blockers,actions:proposal.actions||{}};
 // A legacy report lacks complete structured gates: it may be kept only via independently evidenced absolution and otherwise gets requeued.
 return transition(item,audit,now);
}
export function admit(queue,sourceIds,now,max=3){
 const q=clone(queue);
 if(!Number.isInteger(q.next_csv_index)||q.next_csv_index<0||q.next_csv_index>sourceIds.length)fail('invalid cursor');
 const capacity=Math.max(0,(q.limits?.active_window||12)-Object.values(q.items).filter(x=>due(x,now)).length);
 const admitted=[];
 while(admitted.length<Math.min(max,capacity)&&q.next_csv_index<sourceIds.length){
  const g=sourceIds[q.next_csv_index++];
  if(!validGTIN(g))fail('invalid source GTIN');
  if(Object.hasOwn(q.items,g))continue;
  q.items[g]={state:'novo',audit_round:0,due:now,tasks:{NOMEN:{ticket:'r0001',status:'pending',attempt:1,previous:null},VISUS:{ticket:'r0001',status:'pending',attempt:1,previous:null}},last_audit:null,blockers:[],approved:false};
  admitted.push(g);
 }
 return {queue:q,admitted};
}
export function validateBatch(batch){
 if(batch.version!=='0.4.1'||!Array.isArray(batch.audits)||batch.audits.length>3||new Set(batch.audits.map(x=>x.gtin)).size!==batch.audits.length)fail('invalid batch');
 if(batch.audits.some(x=>!validGTIN(x.gtin)||!Number.isInteger(x.round)||x.round<1))fail('invalid audit identity');
 return true;
}
export {root,roundTicket};
