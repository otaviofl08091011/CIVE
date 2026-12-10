// Campaign orchestration; no semantic/image approval is inferred from queue admission.
const root='catalog-engine/piloto-001/agentes';
const roles=['NOMEN','VISUS','VERITAS'];
const valid=g=>/^\d{13}$/.test(g)&&[...g].reduce((s,n,i)=>s+Number(n)*(i%2?3:1),0)%10===0;
const clone=x=>JSON.parse(JSON.stringify(x));
const ticket=n=>'r'+String(n).padStart(4,'0');
export function enrollAll(queue,source,sourceSha,cfg,now){
 if(cfg.version!=='1.0'||cfg.target!==1000||cfg.source_sha!==sourceSha||source.length!==cfg.target||new Set(source).size!==source.length||!source.every(valid))throw Error('campaign source mismatch');
 const allowed=new Set(source),q=clone(queue);
 if(Object.keys(q.items).some(g=>!allowed.has(g)))throw Error('queue contains product outside campaign');
 const admitted=[];
 for(const g of source)if(!Object.hasOwn(q.items,g)){
  q.items[g]={state:'novo',audit_round:0,due:now,tasks:{NOMEN:{ticket:'r0001',status:'pending',attempt:1,previous:null},VISUS:{ticket:'r0001',status:'pending',attempt:1,previous:null}},last_audit:null,blockers:[],approved:false};
  admitted.push(g);
 }
 q.next_csv_index=source.length;
 q.campaign={id:cfg.id,target:cfg.target,source_sha:sourceSha};
 return {queue:q,admitted};
}
export function choose(candidates,max=3){
 const sorted=[...candidates].sort((a,b)=>a.due.localeCompare(b.due)||a.source_line-b.source_line);
 const fresh=sorted.filter(x=>!x.retry),retry=sorted.filter(x=>x.retry),out=[];
 if(fresh.length&&retry.length){out.push(...fresh.splice(0,Math.max(1,max-1)),retry.shift());}
 else out.push(...fresh.splice(0,max),...retry.splice(0,max));
 for(const x of [...fresh,...retry])if(out.length<max)out.push(x);
 return out.slice(0,max);
}
export function queueText(q){
 const {items,...metadata}=q;
 return '{\n'+Object.entries(metadata).map(([k,v])=>JSON.stringify(k)+':'+JSON.stringify(v)+',').join('\n')+'\n"items":{\n'+Object.entries(items).map(([g,v])=>JSON.stringify(g)+':'+JSON.stringify(v)).join(',\n')+'\n}\n}\n';
}
// read(path) yields {body,sha} or null for non-existent file; failures other than missing must propagate.
export function dispatch(queue,source,now,read){
 const index=new Map(source.map((g,i)=>[g,i+2]));
 const stats={target:source.length,enrolled:0,NOMEN:0,VISUS:0,VERITAS:0,all_three:0,resolved:0,resolved_with_photo:0,resolved_without_photo:0,resolved_photo_unknown:0,states:{},ready:{NOMEN:0,VISUS:0,VERITAS:0}};
 const candidates={NOMEN:[],VISUS:[],VERITAS:[]};
 const cache=new Map();
 function get(p,g,role,t){
  if(!p)return null;
  if(!cache.has(p))cache.set(p,read(p));
  const x=cache.get(p);
  return x&&x.body.gtin===g&&x.body.role===role&&(!t||t==='legacy'||x.body.ticket===t)?{path:p,sha:x.sha}:null;
 }
 for(const [g,item] of Object.entries(queue.items)){
  if(!index.has(g))throw Error('unexpected GTIN in queue');
  stats.enrolled++;stats.states[item.state]=(stats.states[item.state]||0)+1;
  if(item.approved===true&&item.state==='resolvido'){stats.resolved++;if(['awaiting_customer_photo','pending_enrichment'].includes(item.photo_status))stats.resolved_without_photo++;else if(item.photo_status==='verified')stats.resolved_with_photo++;else stats.resolved_photo_unknown++;}
  const due=typeof item.due==='string'&&Number.isFinite(Date.parse(item.due))&&Date.parse(item.due)<=Date.parse(now)&&item.state!=='resolvido';
  const refs={},seen={};
  for(const role of ['NOMEN','VISUS']){
   const t=item.tasks[role],p=t.status==='confirmed'?t.previous?.path:root+'/ciclos/'+g+'/'+role+'/'+t.ticket+'.json';
   const current=get(p,g,role,t.ticket);
   refs[role]=current&&(!t.previous?.sha||t.status!=='confirmed'||t.previous.sha===current.sha)?current:null;
   const prior=get(t.previous?.path,g,role)||get(root+'/'+role+'/'+g+'.json',g,role);
   seen[role]=!!(current||prior);
   if(seen[role])stats[role]++;
   // Existing malformed report is not silently overwritten; audit/admin must investigate.
   if(due&&t.status==='pending'&&!current&&!cache.get(p)){
    candidates[role].push({gtin:g,source_line:index.get(g),due:item.due,retry:seen[role]||t.attempt>1,ticket:t.ticket,attempt:t.attempt,report_path:p,task:t,peer_task:item.tasks[role==='NOMEN'?'VISUS':'NOMEN'],last_audit:item.last_audit});
   }
  }
  const audit=get(item.last_audit?.path,g,'VERITAS');
  seen.VERITAS=!!(audit&&audit.sha===item.last_audit.sha);
  if(seen.VERITAS)stats.VERITAS++;
  if(seen.NOMEN&&seen.VISUS&&seen.VERITAS)stats.all_three++;
  if(due&&refs.NOMEN&&refs.VISUS)candidates.VERITAS.push({gtin:g,source_line:index.get(g),due:item.due,retry:seen.VERITAS,round:item.audit_round+1,peer_report_revision:refs,tasks:item.tasks,last_audit:item.last_audit,blockers:item.blockers});
 }
 for(const role of roles)stats.ready[role]=candidates[role].length;
 // V5: align all role worklists to the same top three GTINs. Current candidate gates
 // prioritize completing a product; only the authoritative reducer may approve.
 const byGTIN=new Map();
 for(const r of roles)for(const t of candidates[r]){
   const x=byGTIN.get(t.gtin)||{gtin:t.gtin,due:t.due,source_line:t.source_line,retry:false,roles:[]};
   x.roles.push(r);x.retry ||= t.retry;byGTIN.set(t.gtin,x);
 }
 function score(x){
   const i=queue.items[x.gtin];let confirmed=0,validCandidates=0;
   for(const r of ['NOMEN','VISUS']){
     const t=i.tasks[r];if(t.status==='confirmed'){confirmed++;continue;}
     const p=root+'/ciclos/'+x.gtin+'/'+r+'/'+t.ticket+'.json',b=cache.get(p)?.body;
     const keys=r==='NOMEN'?['brand_confirmed','identity_confirmed','presentation_confirmed','normalized_title']:['identity_confirmed','actual_visual_inspection','all_visual_checks_pass','rights_verified'];
     if(b?.status==='candidate_confirmed'&&keys.every(k=>b.quality_gate?.[k]===true))validCandidates++;
   }
   // Preserve the VISUS -> VERITAS handoff for completed V5 no-image research.
   // This is dispatch priority only: the reducer must still verify the immutable
   // history and all approval gates. Legacy or technical failures earn no bonus.
   const vt=i.tasks.VISUS;
   const current=cache.get(root+'/ciclos/'+x.gtin+'/VISUS/'+vt.ticket+'.json')?.body;
   const s=current?.search_round;
   const documented= current?.execution_mode==='cloud-v5-staging'&&current?.image_reference===null&&s?.policy_id==='CIVE-PROVAO-024'&&s.completed===true&&s.outcome==='no_usable_image'&&Array.isArray(s.pages)&&s.pages.length>0;
   const continuing=i.tasks.NOMEN.status==='confirmed'&&Number.isInteger(i.photo_search?.rounds)&&i.photo_search.rounds>0&&i.photo_search.rounds<5;
   const handoff=i.tasks.NOMEN.status==='confirmed'&&documented&&x.roles.includes('VERITAS');
   const priority=handoff?4:continuing?3:0;
   return 4*confirmed+3*validCandidates+priority+(x.roles.includes('VERITAS')?(confirmed+validCandidates===2?3:1):(confirmed+validCandidates>0?2:0));
 }
 const focus=[...byGTIN.values()].sort((a,b)=>score(b)-score(a)||Number(b.retry)-Number(a.retry)||a.due.localeCompare(b.due)||a.source_line-b.source_line).slice(0,3).map(x=>x.gtin);
 const rank=new Map(focus.map((g,i)=>[g,i]));
 return {stats,focus,worklist:Object.fromEntries(roles.map(r=>[r,candidates[r].filter(t=>rank.has(t.gtin)).sort((a,b)=>rank.get(a.gtin)-rank.get(b.gtin))]))};
}
