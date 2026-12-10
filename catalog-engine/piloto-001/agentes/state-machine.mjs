// Deterministic reference reducer; no external IO. Evidence truth is checked by agents, not inferred here.
export function transition(item,audit,now){
 const fail=m=>{throw Error(m)};
 if(!item||!audit||!audit.gtin||!Number.isFinite(Date.parse(now)))fail("invalid input");
 if(audit.round!==item.audit_round+1)fail("stale audit round");
 if(!audit.ref?.path||!audit.ref?.sha||!audit.independentEvidence?.length)fail("missing audit evidence");
 const next=JSON.parse(JSON.stringify(item));
 const confirmed={};
 for(const role of ["NOMEN","VISUS"]){
  const task=item.tasks[role],report=audit.reports?.[role],verdict=audit.verdicts?.[role];
  if(!task||!report||report.gtin!==audit.gtin||report.ticket!==task.ticket||!report.path||!report.sha)fail("missing or stale report "+role);
  if(task.status==="confirmed"&&(report.sha!==task.previous?.sha||report.path!==task.previous?.path))fail("changed confirmed report");
  if(!["confirm","absolve","reject","unresolved"].includes(verdict))fail("invalid verdict");
  const gates=role==="NOMEN"?["brand_confirmed","identity_confirmed","presentation_confirmed","normalized_title"]:["identity_confirmed","actual_visual_inspection","all_visual_checks_pass","rights_verified"];
  confirmed[role]=["confirm","absolve"].includes(verdict)&&gates.every(k=>audit.gates?.[role]?.[k]===true)&&report.evidence?.length>0;
  if(role==="VISUS"&&audit.photo_deferred===true&&audit.photo_search?.eligible===true&&verdict==="confirm")confirmed.VISUS=true;
  if(verdict==="absolve"&&!audit.absolutionEvidence?.[role]?.length)confirmed[role]=false;
  if(role==="NOMEN"&&audit.blockers?.some(b=>b.owner==="NOMEN"))confirmed[role]=false;
  if(role==="VISUS"&&audit.blockers?.some(b=>b.owner==="VISUS"))confirmed[role]=false;
 }
 if(!Array.isArray(audit.blockers)||audit.blockers.some(b=>!["NOMEN","VISUS","VERITAS"].includes(b.owner)||!b.reason))fail("unrouted blocker");
 const passed=confirmed.NOMEN&&confirmed.VISUS&&audit.audit_confirmed===true&&audit.blockers.length===0;
 const auditOnly=!passed&&confirmed.NOMEN&&confirmed.VISUS;
 for(const role of ["NOMEN","VISUS"]){
  const task=item.tasks[role],report=audit.reports[role];const previous={path:report.path,sha:report.sha};
  if(confirmed[role])next.tasks[role]={...task,status:"confirmed",previous};
  else{const attempt=task.attempt+1;next.tasks[role]={ticket:"r"+String(attempt).padStart(4,"0"),attempt,status:"pending",previous,reason:audit.actions?.[role]||"Buscar novas evidências para resolver os critérios pendentes."}}
 }
 next.audit_round=audit.round;next.last_audit=audit.ref;next.blockers=audit.blockers;next.approved=passed;
 if(audit.photo_search)next.photo_search=audit.photo_search;
 if(passed){next.photo_status=audit.photo_deferred===true?"awaiting_customer_photo":"verified";delete next.photo_enrichment;if(audit.photo_deferred===true)next.photo_submission={mode:"customer_manual",trigger:"product_registration",automatic_search:false};else delete next.photo_submission;}
 next.state=passed?"resolvido":auditOnly?"em_auditoria":!confirmed.NOMEN&&!confirmed.VISUS?"correcao_ambos":!confirmed.NOMEN?"correcao_nomen":"correcao_visus";
 const retries=Math.max(...Object.values(next.tasks).filter(t=>t.status==="pending").map(t=>t.attempt),0);
 const visualProgress=confirmed.NOMEN&&!confirmed.VISUS&&audit.photo_search?.rounds>0&&audit.photo_search.rounds<5&&audit.photo_search.rounds>(item.photo_search?.rounds||0);
 const delay=auditOnly?(item.audit_round>=6?86400000:60000):visualProgress?0:retries>=7?7*86400000:retries>=4?86400000:0;
 if(!passed&&delay&&!auditOnly)next.state="aguardando_evidencia";
 next.due=passed?null:new Date(Date.parse(now)+delay).toISOString();
 return next;
}
