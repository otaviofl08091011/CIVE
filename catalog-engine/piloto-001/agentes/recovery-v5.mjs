// A one-shot, auditable recovery of an unchanged title checkpoint, never approval.
const root='catalog-engine/piloto-001/agentes';
const keys=['brand_confirmed','identity_confirmed','presentation_confirmed','normalized_title'];
const equalRef=(a,b)=>a?.path===b?.path&&a?.sha===b?.sha&&/^[a-f0-9]{40}$/.test(a?.sha||'');
const facts=b=>JSON.stringify((b.independentEvidence||[]).map(e=>[e.url,e.publisher_group,e.fact]).sort());
const fail=m=>{throw Error(m)};
export function recover(item,request,read,now){
 const g=request.gtin, p=root+'/ciclos/'+g+'/';
 if(!/^\d{13}$/.test(g)||item?.approved!==false||item.state!=='aguardando_evidencia'||item.audit_round!==request.expected_round||!equalRef(item.last_audit,request.latest))fail('recovery precondition changed');
 if(request.latest.path!==p+'VERITAS/r'+String(request.expected_round).padStart(4,'0')+'.json'||request.prior.path!==p+'VERITAS/r'+String(request.expected_round-1).padStart(4,'0')+'.json')fail('invalid audit paths');
 function exact(ref){const x=read(ref.path);if(!x||x.sha!==ref.sha||x.body.gtin!==g)fail('recovery revision mismatch');return x.body;}
 const old=exact(request.prior),last=exact(request.latest);
 if(old.role!=='VERITAS'||last.role!=='VERITAS'||old.round!==request.expected_round-1||last.round!==request.expected_round)fail('audit identity mismatch');
 if(old.verdicts?.NOMEN!=='confirm'||last.verdicts?.NOMEN!=='unresolved'||!keys.every(k=>old.gates?.NOMEN?.[k]===true)||!Array.isArray(old.independentEvidence)||new Set(old.independentEvidence.map(x=>x.publisher_group)).size<2||facts(old)!==facts(last))fail('not an unchanged inconclusive title decision');
 if(old.blockers?.some(b=>b.owner==='NOMEN')||!equalRef(old.peer_report_revision?.NOMEN,last.peer_report_revision?.NOMEN)||!equalRef(item.tasks.NOMEN.previous,old.peer_report_revision.NOMEN))fail('title checkpoint changed');
 const n=exact(old.peer_report_revision.NOMEN);
 if(n.role!=='NOMEN'||old.peer_report_revision.NOMEN.path!==p+'NOMEN/'+n.ticket+'.json'||!keys.every(k=>n.quality_gate?.[k]===true)||!n.proposed_title||!n.evidence?.length||item.tasks.NOMEN.status!=='pending'||item.tasks.NOMEN.attempt!==Number(n.ticket.slice(1))+1)fail('invalid title checkpoint');
 const v=exact(item.tasks.VISUS.previous);
 if(v.role!=='VISUS'||v.search_round?.completed!==false||!equalRef(item.tasks.VISUS.previous,last.peer_report_revision.VISUS)||item.tasks.VISUS.status!=='pending')fail('not an incomplete visual round');
 const next=structuredClone(item);
 // Historical audit remains untouched. This restores a scheduling checkpoint,
 // not the approval: a new independent final audit must confirm every gate.
 next.tasks.NOMEN={ticket:n.ticket,attempt:Number(n.ticket.slice(1)),status:'confirmed',previous:old.peer_report_revision.NOMEN};
 next.state='correcao_visus';next.due=now;
 next.blockers=[...item.blockers.filter(b=>b.owner==='VISUS'),{owner:'VERITAS',reason:'Reconfirm title in the next independent audit; recovery is not approval.'}];
 next.recovery_checkpoint={id:request.id,prior:request.prior,latest:request.latest,restored_at:now};
 return next;
}
