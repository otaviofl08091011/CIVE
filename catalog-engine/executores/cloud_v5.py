"""V5 cloud executor. V4 remains read-only. Writes only immutable staging reports/batches.
The reducer alone owns approvals, queue and receipts. One GTIN per invocation.
"""
import argparse, base64, hashlib, json, os, re, time
from datetime import datetime, timezone
from pathlib import Path
import requests
import cloud_worker as v4
from adaptive_v5 import AdaptiveGemini,Budget
from worker import GitHub, ROOT, ROLES, SOURCE_SHA, N_KEYS
from providers import Search, anchored_evidence, compact, now
from v5_core import AUTH_PATH, authorization, image_queries, select_candidates, completion_priority, verified_receipt, explicit_restriction
V_KEYS=("identity_confirmed","actual_visual_inspection","all_visual_checks_pass","rights_verified")
BRANCH="catalogo-cerebro-v5"
SEEDS_PATH=Path(__file__).with_name("v5_sources.json")
class StagingGitHub(GitHub):
    def __init__(self,token):
        super().__init__(token)
        self.ref=BRANCH
    def get(self,path,missing=False):
        r=self.s.get(self.base+"/contents/"+path,params={"ref":self.ref},timeout=35)
        if missing and r.status_code==404:return None
        r.raise_for_status();d=r.json()
        return {"sha":d["sha"],"body":json.loads(base64.b64decode(d["content"]).decode("utf-8-sig"))}
    def create(self,path,body):
        if os.getenv("CIVE_V5_STAGING")!="1" or os.getenv("CIVE_WRITE")!="1":raise PermissionError("explicit staging opt-in required")
        g=body.get("gtin")
        if body.get("role") in ("NOMEN","VISUS"):
            expected=f'{ROOT}/ciclos/{g}/{body["role"]}/{body["ticket"]}.json'
            if not v4.valid_gtin(g) or not re.fullmatch(r"r\d{4,}",body.get("ticket","")) or path!=expected:raise ValueError("invalid report")
        elif body.get("role")=="VERITAS":
            if not re.fullmatch(re.escape(ROOT)+r"/decisoes/batch-[A-Za-z0-9-]{8,100}\.json",path) or len(body.get("audits",[]))!=1:raise ValueError("invalid batch")
        else:raise ValueError("write role forbidden")
        if self.get(path,True) is not None:return False
        content=base64.b64encode((json.dumps(body,ensure_ascii=False,indent=2)+"\n").encode()).decode()
        r=self.s.put(self.base+"/contents/"+path,json={"branch":BRANCH,"message":"catalog(v5): "+body["role"],"content":content},timeout=45)
        if r.status_code==201:return True
        if r.status_code in (409,422) and self.get(path,True) is not None:return False
        r.raise_for_status();raise RuntimeError("report not committed")
def load_controls(gh):
    controls={k:gh.get(p) for k,p in v4.CONTROL.items()}
    q=controls["queue"]["body"];d=controls["dispatch"]["body"]
    if q.get("campaign",{}).get("source_sha")!=SOURCE_SHA or d.get("campaign")!=v4.CAMPAIGN:raise ValueError("campaign mismatch")
    if controls["protocol"]["body"].get("owner_image_authorization",{}).get("id")!="CIVE-PROVAO-023":raise ValueError("V5 policy not installed")
    return controls
def packet(gh,role,controls,source):
    p=gh.get(ROOT+"/runtime-inbox/"+role+".json")["body"]
    # V5 uses live authoritative revisions, not an arbitrary six-hour TTL.
    # A stale SHA, future timestamp or changed ticket still fails closed.
    tasks=v4.validate_packet(p,role,controls,source,max_age=None)
    for t in tasks:v4.validate_current_ticket(t,role,controls)
    if not {"CIVE-PROVAO-023","CIVE-PROVAO-024","CIVE-PROVAO-025","CIVE-PROVAO-026"}<={x.get("case_id") for x in p["policy"]}:raise ValueError("V5 policy not compiled")
    return p,tasks
def checked_answer(model,role,row,pages,policy,peers=None,image=None,url=None):
    windows=[{**p,"text":v4.source_excerpt(p,row,6500)} for p in pages]
    data={"product":{k:row[k] for k in ("gtin","brand","manufacturer","source_presentation","registration","raw_title")},"policy":policy,"sources":[{"source":i,"url":p["url"],"text":p["text"]} for i,p in enumerate(windows)],"peer_reports":peers or {},"candidate_image_url":url}
    prompt={"NOMEN":"Confirm exact identity, presentation, title and brand. Normalize according to policy. No expiry or market gate.","VISUS":"Inspect actual image, exact brand, dose, form, count. Recognizable enough to identify. Angle, hands, background and pixels are not gates.","VERITAS":"Independently verify exact peer title and inspect same peer image. Confirm identity only if evidence supports it."}[role]
    prompt+=" Cite literal source substrings, including exact GTIN and brand in one excerpt; substantive independent sources required. No inferred expiry or stock. Do not assess individual license availability; scope_conflict means concrete known explicit restriction, not absent license."
    if role=="VERITAS" and image is None:prompt+=" No photograph supplied: verify text identity independently; keep image_confirmed, inspected and recognizable false. Absence of a photograph alone does not constitute an identity conflict."
    ans=model.ask(prompt,data,image,role=role)
    ev=anchored_evidence(ans,windows)
    strong=v4.evidence_ok(ev,windows,row) and ans.get("independent_sources_confirmed") is True and ans.get("no_unresolved_identity_conflict") is True
    # Escalation is not a vote or a substitute for evidence. Revalidate the stronger
    # answer against exactly the same retrieved text and image bytes.
    needed={"NOMEN":N_KEYS,"VISUS":("inspected","identity_confirmed","recognizable"),"VERITAS":("title_confirmed",)+(("image_confirmed","inspected","recognizable") if image else ())}[role]
    if (not strong or not all(ans.get(k) is True for k in needed)) and isinstance(model,AdaptiveGemini) and model.can_escalate(role,ans,row,windows,image):
        model.escalate("evidence_present_analysis_inconclusive")
        try:
            ans=model.ask(prompt+" Resolve ambiguity conservatively. If conflict persists, do not confirm.",data,image,role=role)
            ev=anchored_evidence(ans,windows)
            strong=v4.evidence_ok(ev,windows,row) and ans.get("independent_sources_confirmed") is True and ans.get("no_unresolved_identity_conflict") is True
        finally:model.model=model.base_model
    return ans,ev,strong
def seed_urls(t,role,gh):
    # Search is optional; earlier evidence and reviewed source URLs are leads, never automatic proof.
    catalog=json.loads(SEEDS_PATH.read_text(encoding="utf-8"))
    cfg=catalog.get("products",{}).get(t["gtin"],{})
    urls=list(cfg.get(role,[]))
    if role=="VERITAS" and t.get("last_audit"):
        try:
            audit=gh.read_ref(t["last_audit"])
            if audit.get("gtin")==t["gtin"] and audit.get("role")=="VERITAS":
                urls.extend(x["url"] for x in audit.get("independentEvidence",[]) if isinstance(x.get("url"),str))
        except (ValueError,KeyError,OSError,requests.RequestException):pass
    if role!="VERITAS":
        for r in ("NOMEN","VISUS"):
            ref=t["tasks"].get(r,{}).get("previous")
            if ref:
                try:
                    b=gh.read_ref(ref)
                    urls.extend(x["url"] for x in (b or {}).get("evidence",[]) if isinstance(x.get("url"),str))
                except (ValueError,KeyError,OSError,requests.RequestException):continue
    return list(dict.fromkeys(urls))[:20]
def generic_candidate(url):
    # Exact known placeholders or explicit placeholder filename; not a licensing check.
    return bool(re.search(r"brace_tarja_vermelha|/tarja_vermelha\.png|/pharmaceutic_form/|/14981921\.webp|placeholder|no[-_]image",url or "",re.I))
def candidates(web,pages,row,attempt=1):
    # First extract candidate assets from actual pages; then six configured image searches.
    for p in pages:
        if v4.restricted_image_page(p):continue
        links=[x["url"] for x in p.get("img_links",[]) if v4.relevant_link(x,row)]
        for u in list(dict.fromkeys(links+p.get("images",[])))[:8]:
            yield {"url":u,"origin":p["url"]}
    endpoint=os.getenv("CIVE_SEARCH_URL","")
    if not endpoint or os.getenv("CIVE_ALLOW_SEARCH")!="1":return
    search=Search(endpoint,public_only=True)
    queries=image_queries(row);offset=(attempt-1)%len(queries)
    for query in queries[offset:]+queries[:offset]:
        if time.monotonic()>web.deadline-20:break
        try:
            for hit in search.query(query,images=True):
                asset=hit.get("img_src") or hit.get("image")
                if asset:yield {"url":asset,"origin":hit.get("url")}
                elif os.getenv("CIVE_SEARCH_PROVIDER")=="tavily":
                    try:
                        p=web.page(v4.original_url(hit["url"]))
                        if v4.restricted_image_page(p):continue
                        links=[x["url"] for x in p.get("img_links",[]) if v4.relevant_link(x,row)]
                        for u in list(dict.fromkeys(links+p.get("images",[])))[:4]:yield {"url":u,"origin":p["url"]}
                    except (ValueError,OSError,requests.RequestException,KeyError):continue
        except (ValueError,OSError,requests.RequestException):continue
def base_report(t,role,ev,gates):
    return {"gtin":t["gtin"],"role":role,"ticket":t["ticket"],"attempt":t["attempt"],"observed_at":now(),"execution_mode":"cloud-v5-staging","status":"candidate_confirmed" if all(gates.values()) else "pending_evidence","approved":False,"evidence":ev,"quality_gate":gates,"blockers":[k for k,v in gates.items() if not v],"previous_report":t["tasks"][role].get("previous")}
def run_nomen(gh,t,row,policy,model,web):
    pages=v4.research(t,row,"NOMEN",model,web,{},extra_urls=seed_urls(t,"NOMEN",gh))
    gates=dict.fromkeys(N_KEYS,False);ev=[];title=""
    if len({p["publisher_group"] for p in pages})>=2:
        a,ev,strong=checked_answer(model,"NOMEN",row,pages,policy)
        title=compact(a.get("proposed_title"))
        checks=v4.title_checks(title,row)
        plausible=5<=len(title)<=350 and row["brand"].casefold() in title.casefold()
        gates={k:bool(strong and plausible and a.get(k) is True and all(checks.values())) for k in N_KEYS}
    return {**base_report(t,"NOMEN",ev,gates),"proposed_title":title}
def photo_search_history(gh,gtin,current):
    from urllib.parse import urlsplit
    prefix=f"{ROOT}/ciclos/{gtin}/VISUS/"
    rounds=[];seen=set();last=float("inf");b=current
    for _ in range(64):
        if not isinstance(b,dict):break
        ticket=b.get("ticket","");m=re.fullmatch(r"r(\d{4,})",ticket)
        if not m or b.get("gtin")!=gtin or b.get("role")!="VISUS" or ticket in seen or int(m[1])>=last:break
        seen.add(ticket);last=int(m[1]);s=b.get("search_round") or {}
        pages=[]
        if b.get("execution_mode")=="cloud-v5-staging" and b.get("image_reference","missing") is None and s.get("policy_id")=="CIVE-PROVAO-024" and s.get("outcome")=="no_usable_image" and s.get("completed") is True:
            for p in s.get("pages",[])[:20]:
                try:
                    u=urlsplit(p["url"]);datetime.fromisoformat(p["observed_at"].replace("Z","+00:00"))
                    if u.scheme=="https" and u.hostname and not u.username and not u.password and p["publisher_group"].strip() and re.fullmatch(r"[a-f0-9]{64}",p["text_sha256"]):
                        pages.append((u.scheme+"://"+u.netloc+u.path,u.hostname.removeprefix("www.")))
                except (ValueError,KeyError,TypeError,AttributeError):continue
            if pages:rounds.append((ticket,pages))
        p=b.get("previous_report")
        if not p or not re.fullmatch(r"[a-f0-9]{40}",p.get("sha","")) or not p.get("path","").startswith(prefix) or not re.fullmatch(r"r\d{4,}\.json",p["path"][len(prefix):]):break
        try:
            b=gh.read_ref(p)
            if p["path"]!=prefix+b.get("ticket","")+".json":break
        except (ValueError,KeyError,OSError,requests.RequestException,AttributeError):break
    urls=set();hosts=set();tickets=[]
    for ticket,pages in reversed(rounds):
        if not any(u not in urls for u,h in pages):continue
        tickets.append(ticket)
        for u,h in pages:urls.add(u);hosts.add(h)
    return {"rounds":len(tickets),"sites":len(hosts),"tickets":tickets,"eligible":len(tickets)>=5 and len(hosts)>=3}

def run_visus(gh,t,row,policy,model,web):
    prior=t["tasks"]["VISUS"].get("previous")
    history=gh.read_ref(prior) if prior else {}
    past_pages=set();past_rejected=set();seen=set();b=history
    for _ in range(20):
        if not b or b.get("ticket") in seen or b.get("gtin")!=t["gtin"] or b.get("role")!="VISUS":break
        seen.add(b.get("ticket"))
        past_pages.update(x["url"] for x in (b.get("search_round") or {}).get("pages",[]) if isinstance(x.get("url"),str))
        past_rejected.update(x["url"] for x in b.get("candidate_attempts",[]) if x.get("reason")=="restriction_or_invalid_provenance")
        ref=b.get("previous_report")
        if not ref:break
        try:b=gh.read_ref(ref)
        except (ValueError,KeyError,OSError,requests.RequestException):break
    pages=v4.research(t,row,"VISUS",model,web,{},extra_urls=seed_urls(t,"VISUS",gh),prior_urls=past_pages)
    declaration=gh.get(AUTH_PATH)["body"]
    by_url={p["url"]:p for p in pages}
    def acquire(c):
        p=by_url.get(c["origin"]) or web.page(v4.original_url(c["origin"]))
        if v4.restricted_image_page(p) or explicit_restriction(p):raise ValueError("restricted or illustrative source")
        target=v4.original_url(c["url"])
        linked=p.get("images",[])+[x["url"] for x in p.get("img_links",[])]
        if not any(u.split("#",1)[0]==target for u in linked):raise ValueError("image not linked by origin")
        return p,web.image(target)
    def authorize(c,p,im):return authorization(t["gtin"],c["url"],c["origin"],im["sha256"],declaration,p,BRANCH)
    def inspect(c,p,im):
        src=[p]+[x for x in pages if x["url"]!=p["url"]]
        a,ev,strong=checked_answer(model,"VISUS",row,src,policy,image=im,url=c["url"])
        return {**a,"evidence":ev,"evidence_ok":strong and a.get("scope_conflict") is False}
    rejected=past_rejected|{x["url"] for x in (history or {}).get("candidate_attempts",[]) if x.get("reason") in ("identity_or_visual_evidence_failed","restriction_or_invalid_provenance")}
    available=(c for c in candidates(web,pages,row,t["attempt"]) if c["url"] not in rejected and not generic_candidate(c["url"]))
    selected=select_candidates(available,acquire,inspect,authorize,max_attempts=8,can_continue=lambda:model.calls<v4.MAX_CALLS and time.monotonic()<web.deadline-20)
    if isinstance(model,AdaptiveGemini) and model.budget.stop_reason:raise RuntimeError(model.budget.stop_reason)
    if not selected["candidate"]:
        observations=v4.pending_research(pages,row,"no_usable_image").get("research_observations",[])
        attempts=selected["attempts"]
        # Actual retrieved pages, not requested URLs. A pure infrastructure/model failure does not count.
        completed=bool(pages) and (not attempts or any(not x.get("reason","").startswith("candidate_error:") for x in attempts))
        if not completed:
            v4.log(event="v5_visual_technical_incomplete",gtin=t["gtin"],ticket=t["ticket"],pages=len(pages),attempts=len(attempts))
            return None
        from urllib.parse import urlsplit
        def page_key(u):
            p=urlsplit(u);return (p.scheme,p.netloc,p.path)
        if not any(page_key(p["url"]) not in {page_key(u) for u in past_pages} for p in pages):
            v4.log(event="v5_visual_no_new_page",gtin=t["gtin"],ticket=t["ticket"])
            return None
        search_round={"policy_id":"CIVE-PROVAO-024","outcome":"no_usable_image","completed":completed,"pages":[{"url":p["url"],"publisher_group":p["publisher_group"],"observed_at":p["observed_at"],"text_sha256":hashlib.sha256(p["text"].encode()).hexdigest()} for p in pages[:20]]}
        return {**base_report(t,"VISUS",[],dict.fromkeys(V_KEYS,False)),"image_reference":None,"candidate_attempts":attempts,"research_observations":observations,"search_round":search_round}
    c,im,a=selected["candidate"],selected["asset"],selected["inspection"]
    return {**base_report(t,"VISUS",a["evidence"],dict.fromkeys(V_KEYS,True)),"image_reference":c["url"],"source_page":c["origin"],"image_sha256":im["sha256"],"dimensions":{"width":im["width"],"height":im["height"]},"rights":selected["rights"],"candidate_attempts":selected["attempts"]}
def run_veritas(gh,t,row,policy,model,web):
    refs=t["peer_report_revision"];peers={r:gh.read_ref(refs[r]) for r in ("NOMEN","VISUS")}
    for r,b in peers.items():
        if b.get("gtin")!=t["gtin"] or b.get("role")!=r:raise ValueError("peer identity mismatch")
    pages=v4.research(t,row,"VERITAS",model,web,peers,extra_urls=seed_urls(t,"VERITAS",gh))
    if len({p["publisher_group"] for p in pages})<2:
        v4.log(event="v5_audit_waiting_independent_evidence",gtin=t["gtin"],evidence_count=len(pages),reason="insufficient_retrieved_groups");return None
    v=peers["VISUS"];im=None;rights=None
    if v.get("image_reference") and v.get("source_page") and v.get("image_sha256"):
        try:
            origin=web.page(v4.original_url(v["source_page"]))
            target=v4.original_url(v["image_reference"])
            linked=origin.get("images",[])+[x["url"] for x in origin.get("img_links",[])]
            if not v4.restricted_image_page(origin) and any(u.split("#",1)[0]==target for u in linked):
                candidate=web.image(target)
                if candidate["sha256"]==v["image_sha256"]:
                    rights=authorization(t["gtin"],v["image_reference"],v["source_page"],candidate["sha256"],gh.get(AUTH_PATH)["body"],origin,BRANCH)
                    if rights:im=candidate
        except (ValueError,OSError,requests.RequestException,KeyError):pass
    a,ev,strong=checked_answer(model,"VERITAS",row,pages,policy,peers,im,v.get("image_reference"))
    if not strong:
        # No independent corroboration is not a peer failure. Do not invalidate a valid title.
        v4.log(event="v5_audit_waiting_independent_evidence",gtin=t["gtin"],evidence_count=len(ev),reason="independent_literal_identity_not_confirmed")
        return None
    n=peers["NOMEN"]
    if t.get("tasks",{}).get("NOMEN",{}).get("status")=="confirmed" and a.get("title_confirmed") is not True:
        # An inconclusive model answer is not evidence of a new title error.
        # Do not approve, or invalidate a confirmed peer; route to audit retry.
        v4.log(event="v5_title_reconfirmation_required",gtin=t["gtin"],round=t["round"])
        return None
    ng={k:bool(strong and a.get("title_confirmed") is True and n.get("quality_gate",{}).get(k) is True) for k in N_KEYS}
    vg={"identity_confirmed":bool(strong and im and a.get("image_confirmed") is True),"actual_visual_inspection":bool(im and a.get("inspected") is True),"all_visual_checks_pass":bool(im and a.get("recognizable") is True),"rights_verified":bool(rights and a.get("scope_conflict") is False)}
    vg={k:bool(val and v.get("quality_gate",{}).get(k) is True) for k,val in vg.items()}
    history=photo_search_history(gh,t["gtin"],v) if v.get("image_reference","missing") is None else {"eligible":False}
    deferred=history["eligible"] and all(ng.values()) and im is None
    gates={"NOMEN":ng,"VISUS":vg};verdicts={r:"confirm" if all(g.values()) else "unresolved" for r,g in gates.items()}
    if deferred:verdicts["VISUS"]="confirm"
    blockers=[{"owner":r,"reason":",".join(k for k,val in gates[r].items() if not val)} for r in gates if verdicts[r]!="confirm"]
    return {"gtin":t["gtin"],"round":t["round"],"observed_at":now(),"peer_report_revision":refs,"independentEvidence":ev,"verdicts":verdicts,"gates":gates,"blockers":blockers,"actions":{r:"Resolve only remaining identity/evidence gates" for r in gates},"audit_confirmed":not blockers,"photo_deferred":deferred,"photo_search_verified":bool(history["eligible"]),"execution_mode":"cloud-v5-staging"}
def current(gh,role,t,source):
    controls=load_controls(gh);p,tasks=packet(gh,role,controls,source)
    matches=[x for x in tasks if x["gtin"]==t["gtin"]]
    if len(matches)!=1:raise ValueError("ticket no longer dispatched")
    x=matches[0]
    keys=("round","peer_report_revision") if role=="VERITAS" else ("ticket","attempt","report_path")
    if any(x.get(k)!=t.get(k) for k in keys):raise ValueError("stale research")
    v4.validate_current_ticket(x,role,controls)
    return x
def batch_path(t):
    # One immutable decision per current round + peer revisions, even across process restart.
    identity=json.dumps([t["gtin"],t["round"],t["peer_report_revision"]],sort_keys=True,separators=(",",":"))
    return ROOT+"/decisoes/batch-v5-"+t["gtin"]+"-r"+str(t["round"])+"-"+hashlib.sha256(identity.encode()).hexdigest()[:20]+".json"
def execute_role(gh,role,t,p,source,deadline,budget=None):
    current(gh,role,t,source)
    if gh.get(batch_path(t) if role=="VERITAS" else t["report_path"],True) is not None:return True
    row=source[t["gtin"]];model=AdaptiveGemini(os.environ["GEMINI_API_KEY"],budget or Budget());model.deadline=min(deadline,time.monotonic()+v4.MAX_TICKET_SECONDS)
    web=v4.ResearchWeb();web.deadline=model.deadline
    t={**t,"_v5_targeted_discovery":True}
    if role=="NOMEN":result=run_nomen(gh,t,row,p["policy"],model,web)
    elif role=="VISUS":result=run_visus(gh,t,row,p["policy"],model,web)
    else:result=run_veritas(gh,t,row,p["policy"],model,web)
    if result is None:return False
    result["model_trace"]=model.trace
    current(gh,role,t,source)
    if role=="VERITAS":
        path=batch_path(t)
        body={"version":"0.4.1","role":"VERITAS","created_at":now(),"request_admission":False,"audits":[result]}
    else:path=t["report_path"];body=result
    saved=gh.create(path,body)
    if not saved and gh.get(path,True) is not None:return True
    v4.log(event="v5_report",role=role,gtin=t["gtin"],saved=saved,usage=model.usage,blockers=result.get("blockers",[]))
    return saved
def nexus(gh,source,focus=None,max_seconds=900):
    deadline=time.monotonic()+max_seconds;started=time.monotonic();done=set();attempted={};selected=focus;baseline=None
    budget=Budget(int(os.getenv("CIVE_MAX_MODEL_CALLS","12")))
    Search.reset_execution();invalid_controls=0;last_write=None;skipped=set();visited=set()
    # Explicit focus remains strict. Automatic runs may try up to three dispatched
    # GTINs, with one shared time/model/search budget and one verified approval target.
    def rotate(reason):
        nonlocal selected,baseline,last_write
        if focus is not None:return False
        if selected:skipped.add(selected)
        v4.log(event="v5_rotate_product",gtin=selected,reason=reason,visited=len(visited))
        selected=None;baseline=None;last_write=None
        return len(visited)<3
    while time.monotonic()<deadline-20:
        controls=load_controls(gh);q=controls["queue"]["body"];choices=[]
        if selected and q["items"].get(selected,{}).get("approved"):
            item=q["items"][selected];audit=gh.read_ref(item["last_audit"]);batch=audit["batch_ref"]
            receipt=gh.get(ROOT+"/execucoes/"+batch["path"].rsplit("/",1)[-1],True)
            if baseline is not None and item["audit_round"]>baseline and receipt and verified_receipt(item,receipt["body"],selected,item["audit_round"],batch["sha"]):
                v4.log(event="approved_verified",gtin=selected,elapsed_seconds=round(time.monotonic()-started,2),audit=item["last_audit"]);return True
            if baseline is None:raise ValueError("already approved before execution")
        if selected and not q["items"].get(selected,{}).get("approved"):
            item=q["items"].get(selected,{})
            if item.get("state")=="aguardando_evidencia" and item.get("due") and v4.age(item["due"])<0:
                v4.log(event="v5_focus_deferred",gtin=selected,due=item["due"],approved=0)
                if rotate("deferred"):continue
                return False
        try:
            for role in ("VERITAS","VISUS","NOMEN"):
                p,tasks=packet(gh,role,controls,source)
                choices.extend((role,t,p) for t in tasks if not q["items"][t["gtin"]].get("approved"))
        except (ValueError,KeyError,TypeError) as exc:
            invalid_controls+=1
            # Do not leak request content, credentials or arbitrary upstream errors.
            msg=str(exc)
            safe=msg if msg in ("campaign or policy mismatch","stale dispatch; refresh reducer","source mismatch","latest owner decisions missing","batch exceeds policy","invalid ticket","duplicate ticket","V5 policy not compiled","terminal or missing ticket","ticket due mismatch","ticket missing from dispatch","audit round or peer mismatch","stale ticket") or msg in {"stale control "+k for k in v4.CONTROL} else type(exc).__name__
            v4.log(event="v5_dispatch_rejected",reason=safe,consecutive=invalid_controls,gtin=selected)
            if invalid_controls>=3:return False
            time.sleep(10);continue
        invalid_controls=0
        if selected is None:
            available=[x for x in choices if x[1]["gtin"] not in skipped]
            if not available or len(visited)>=3:
                v4.log(event="v5_dispatch_exhausted",approved=0,visited=len(visited),usage=budget.usage_by_model);return False
            selected=min(available,key=lambda x:(*completion_priority(q["items"][x[1]["gtin"]],x[1]),0 if x[0]=="VERITAS" else 1))[1]["gtin"]
            visited.add(selected)
            v4.log(event="v5_focus_selected",gtin=selected,visited=len(visited))
        if selected is not None and baseline is None:baseline=q["items"][selected]["audit_round"]
        if budget.stop_reason or not budget.remaining():
            v4.log(event="v5_budget_stop",gtin=selected,reason=budget.stop_reason or "execution_cap",usage=budget.usage_by_model);return False
        progressed=False
        for role,t,p in choices:
            if t["gtin"]!=selected:continue
            key=(role,selected,t.get("ticket"),t.get("round"))
            if key in done:continue
            count,last=attempted.get(key,(0,0))
            if count>=2 or (count and time.monotonic()-last<60):continue
            attempted[key]=(count+1,time.monotonic())
            try:
                task={**t,"_discovery_variant":count} if role=="VERITAS" else ({**t,"_discovery_variant":t.get("attempt",1)+count} if role=="VISUS" and count else t)
                if execute_role(gh,role,task,p,source,deadline,budget):
                    done.add(key);progressed=True;last_write=time.monotonic();break
            except (ValueError,OSError,requests.RequestException,RuntimeError) as exc:
                v4.log(event="v5_role_retry",role=role,gtin=selected,error=type(exc).__name__)
        if not progressed:
            active=[(role,selected,t.get("ticket"),t.get("round")) for role,t,p in choices if t["gtin"]==selected]
            if selected and (not active or all(k in done for k in active)) and (last_write is None or time.monotonic()-last_write>=90):
                v4.log(event="v5_focus_no_work",gtin=selected,approved=0)
                if rotate("no_work"):continue
                return False
            if active and all(k not in done and attempted.get(k,(0,0))[0]>=2 for k in active):
                v4.log(event="v5_attempts_exhausted",gtin=selected,roles=sorted({k[0] for k in active}),approved=0,usage=budget.usage_by_model)
                if rotate("attempts_exhausted"):continue
                return False
            time.sleep(10)
    v4.log(event="v5_timeout_unresolved",gtin=selected,approved=0,usage=budget.usage_by_model);return False
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--gtin");ap.add_argument("--search-smoke",action="store_true");ap.add_argument("--max-seconds",type=int,default=900);args=ap.parse_args()
    if args.search_smoke:
        if os.getenv("CIVE_ALLOW_SEARCH")!="1":raise ValueError("search not enabled")
        if os.getenv("CIVE_SEARCH_PROVIDER")=="tavily":
            from tavily_v5 import TavilySearch
            TavilySearch.reset()
            data=TavilySearch.fetch('"Aglucose" 100 mg 30 comprimidos embalagem 7894916503761')
            v4.log(event="v5_tavily_smoke",general_results=len(data["pages"]),linked_image_results=len(data["images"]),unlinked_image_results=data["unlinked_image_count"],writes=False,model_calls=0)
            raise SystemExit(0 if data["pages"] and (data["images"] or data["unlinked_image_count"]) else 3)
        if os.getenv("CIVE_SEARCH_AUTH")!="cloud_run":raise ValueError("authenticated search not enabled")
        Search.reset_execution();provider=Search(os.environ["CIVE_SEARCH_URL"],public_only=True)
        general=provider.query('"7894916503761" Aglucose');images=provider.query('"Aglucose" embalagem',images=True)
        v4.log(event="v5_search_smoke",general_results=len(general),image_results=len(images),writes=False,model_calls=0)
        raise SystemExit(0 if general and any(x.get("img_src") or x.get("image") for x in images) else 3)
    if not 60<=args.max_seconds<=1800:raise ValueError("invalid budget")
    if os.getenv("CIVE_V5_STAGING")!="1" or os.getenv("CIVE_WRITE")!="1" or os.getenv("CIVE_ALLOW_API")!="1" or os.getenv("CIVE_ALLOW_GROUNDING","0")!="0":raise ValueError("explicit staging/API opt-in required")
    if not os.getenv("CIVE_ALLOWED_DOMAINS"):os.environ["CIVE_ALLOWED_DOMAINS"]=v4.DEFAULT_DOMAINS+",saojoaofarmacias.com.br,farmacia3000toledo.com.br,apppharma.com.br,agillecorp.com.br,avfarma.com.br,natusfarma.com.br,natusfarma.vtexassets.com,aspp.com.br,bayer.com.br,drogariavenancio.com.br,farmaciasindependente.com.br,drogariasaopaulo.com.br,redetotalfarma.com.br,ultramedpopular.com.br,consultaprodutos.com.br,oncoexpress.com.br,novamedicamentos.com.br,sampharma.com.br,farmaindex.com"
    if os.getenv("CIVE_ALLOW_IMAGE_PROCESSING")!="1":raise ValueError("explicit image-processing opt-in required")
    if os.getenv("CIVE_ALLOW_SEARCH")=="1" and not os.getenv("CIVE_SEARCH_URL"):raise ValueError("search enabled but endpoint absent")
    gh=StagingGitHub(os.environ["GITHUB_TOKEN"]);source=gh.source()
    if args.gtin and args.gtin not in source:raise ValueError("GTIN outside campaign")
    raise SystemExit(0 if nexus(gh,source,args.gtin,args.max_seconds) else 2)
if __name__=="__main__":main()
