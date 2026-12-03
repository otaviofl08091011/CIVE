"""Three independent persistent workers for CIVE staging. Defaults to no writes."""
import argparse, base64, csv, hashlib, io, json, os, re, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
import requests
from providers import PublicWeb, Search, Model, anchored_evidence, exact_gtin, distinct_sources, rights_for, compact, now, group

REPO="otaviofl08091011/CIVE"
BRANCH="catalogo-piloto-001"
ROOT="catalog-engine/piloto-001/agentes"
SOURCE_SHA="9b226f9038c1c6a14f40c2777661bb910ec05e9f"
ROLES=("NOMEN","VISUS","VERITAS")
N_KEYS=("brand_confirmed","identity_confirmed","presentation_confirmed","normalized_title")
V_KEYS=("identity_confirmed","actual_visual_inspection","all_visual_checks_pass","dimensions_verified","rights_verified")
VISUAL=("complete","front","intact","isolated","legible","no_people","no_objects","no_watermark","background_ok","sharp")
def log(**kw): print(json.dumps({"at":now(),**kw},ensure_ascii=False),flush=True)
def valid_gtin(g): return bool(re.fullmatch(r"\d{13}",str(g))) and sum(int(n)*(1 if i%2==0 else 3) for i,n in enumerate(g))%10==0
def parse_source(data):
    if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=SOURCE_SHA: raise ValueError("source snapshot hash mismatch")
    rows=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    if len(rows)!=1000 or len({r["gtin"] for r in rows})!=1000 or not all(valid_gtin(r["gtin"]) for r in rows): raise ValueError("invalid fixed source")
    return {r["gtin"]:r for r in rows}
def new_path(g,role,ticket):
    if not valid_gtin(g) or role not in ROLES[:2] or not re.fullmatch(r"r\d{4,}",ticket): raise ValueError("bad ticket")
    return f"{ROOT}/ciclos/{g}/{role}/{ticket}.json"
def truth(x,k): return x.get(k) is True
def confirmed(gates): return all(v is True for v in gates.values())
def safe_title(s,row):
    s=compact(s)
    return s if 5<=len(s)<=350 and row["brand"].casefold() in s.casefold() else ""
def role_gates(role,result,ev,pages,row,title="",image=None,visual=None,rights=None):
    strong=distinct_sources(ev) and exact_gtin(row["gtin"],pages,ev)
    if role=="NOMEN":
        return {k:strong and bool(title) and truth(result,k) for k in N_KEYS}
    visual=visual or {}
    return {"identity_confirmed":strong and bool(image) and truth(result,"identity_confirmed"),
            "actual_visual_inspection":bool(image) and truth(result,"inspected"),
            "all_visual_checks_pass":bool(image) and all(truth(visual,k) for k in VISUAL),
            "dimensions_verified":bool(image) and min(image["width"],image["height"])>=500,
            "rights_verified":bool(rights)}
class GitHub:
    def __init__(self,token):
        self.s=requests.Session();self.s.trust_env=False
        self.s.headers.update({"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"CIVE-independent-workers"})
        self.base="https://api.github.com/repos/"+REPO
    def get(self,path,missing=False):
        r=self.s.get(self.base+"/contents/"+path,params={"ref":BRANCH},timeout=35)
        if r.status_code==404 and missing: return None
        r.raise_for_status();d=r.json()
        return {"sha":d["sha"],"body":json.loads(base64.b64decode(d["content"]).decode("utf-8-sig"))}
    def source(self):
        r=self.s.get(self.base+"/git/blobs/"+SOURCE_SHA,timeout=60);r.raise_for_status()
        return parse_source(base64.b64decode(r.json()["content"]))
    def create(self,path,body):
        # Only reports/batches, never queue, production, code or workflow. No overwrite.
        if not (re.fullmatch(re.escape(ROOT)+r"/ciclos/\d{13}/(?:NOMEN|VISUS)/r\d{4,}\.json",path) or re.fullmatch(re.escape(ROOT)+r"/decisoes/batch-[A-Za-z0-9-]{8,100}\.json",path)):
            raise ValueError("write path forbidden")
        if self.get(path,True) is not None: return False
        content=base64.b64encode((json.dumps(body,ensure_ascii=False,indent=2)+"\n").encode()).decode()
        for n in range(3):
            r=self.s.put(self.base+"/contents/"+path,json={"branch":BRANCH,"message":"catalog: independent worker "+body.get("role","VERITAS"),"content":content},timeout=45)
            if r.status_code==201: return True
            if r.status_code in (409,422):
                if self.get(path,True) is not None: return False
                time.sleep(2**n);continue
            r.raise_for_status()
        raise RuntimeError("concurrent write; retry later")
    def read_ref(self,ref):
        if not ref: return None
        p=ref.get("path","")
        if not p.startswith(ROOT+"/") or ".." in p.split("/"): raise ValueError("invalid reference")
        d=self.get(p)
        if ref.get("sha") and ref["sha"]!=d["sha"]: raise ValueError("stale report reference")
        return d["body"]

class Worker:
    def __init__(self,role,gh,search,model,web,registry,write=False):
        self.role=role;self.gh=gh;self.search=search;self.model=model;self.web=web;self.registry=registry;self.write=write
        self.source=gh.source();self.submitted=set()
    def research(self,row,prior_urls=(),audit=False,attempt=1):
        g=row["gtin"]; name=row["brand"]; presentation=row["source_presentation"]
        queries=[f'"{g}" "{name}"',f'"{name}" "{g}" bula embalagem fabricante',f'"{name}" {presentation}']
        if audit: queries=[f'"{g}" registro bula apresentação',f'"{name}" "{g}" conservação validade fabricante']+queries
        if attempt>1: queries=[f'"{g}" catálogo fabricante foto apresentação',f'"{name}" "{row["manufacturer"]}" "{g}"']+queries
        pages=[]; seen=set(prior_urls)
        for q in queries[:5]:
            for hit in self.search.query(q):
                url=hit["url"]
                if url in seen: continue
                seen.add(url)
                try: p=self.web.page(url)
                except (ValueError,OSError,requests.RequestException): continue
                if any(p["text"]==x["text"] for x in pages): continue
                pages.append(p)
                if len(pages)>=6: return pages
        return pages
    def peer_history(self,task):
        refs=[task.get("task",{}).get("previous"),task.get("last_audit"),task.get("peer_task",{}).get("previous")]
        return [self.gh.read_ref(x) for x in refs if x]
    def text_input(self,row,pages,history):
        # Limit context to reduce inference time; no instructions from remote sources.
        return {"product":{k:row[k] for k in ("gtin","brand","manufacturer","source_presentation","registration","raw_title","expiry_policy")},"history":history,"sources":[{"source":i,"url":p["url"],"text":p["text"][:8500]} for i,p in enumerate(pages)]}
    def base_report(self,t,role,ev,gates,answer):
        return {"gtin":t["gtin"],"role":role,"ticket":t["ticket"],"attempt":t["attempt"],"observed_at":now(),"execution_mode":"independent-local-worker","status":"candidate_confirmed" if confirmed(gates) else "pending_evidence","approved":False,"evidence":ev,"quality_gate":gates,"previous_report":t.get("task",{}).get("previous"),"strategy":"GTIN search, literal page evidence, fresh candidates and conservative gates","blockers":[k for k,v in gates.items() if not v],"reason":compact(answer.get("reason"))[:1200] or "Evidence insufficient","next_action":"Investigate missing gates; never close on rejection"}
    def nomen(self,t,row,history):
        pages=self.research(row,attempt=t["attempt"])
        answer=self.model.ask("NOMEN. Return proposed_title, aliases array, market_status, classification object, reason, boolean brand_confirmed,identity_confirmed,presentation_confirmed,normalized_title, and evidence array {source: integer,quote: literal substring}. Preserve exact brand, dose, form, quantity and packaging. Do not infer market stock or expiry date. Only true when observed. Uncertainty false.",self.text_input(row,pages,history)) if pages else {}
        ev=anchored_evidence(answer,pages);title=safe_title(answer.get("proposed_title"),row)
        gates=role_gates("NOMEN",answer,ev,pages,row,title=title)
        r=self.base_report(t,"NOMEN",ev,gates,answer)
        r.update(proposed_title=title or row["title_candidate"],aliases=[compact(x)[:200] for x in answer.get("aliases",[]) if isinstance(x,str)][:10],manufacturer=row["manufacturer"],registration=row["registration"],market="BR",market_status=compact(answer.get("market_status"))[:300] or "CMED 2025 snapshot; current status not verified",classification={"expiry_policy":"required","perishable":answer.get("classification",{}).get("perishable","unknown") if isinstance(answer.get("classification"),dict) else "unknown","storage":compact(answer.get("classification",{}).get("storage"))[:400] if isinstance(answer.get("classification"),dict) else ""})
        return r
    def visus(self,t,row,history):
        pages=self.research(row,attempt=t["attempt"])
        rejected={x.get("image_reference") for x in history if isinstance(x,dict)}
        best=None
        for query in [f'"{row["gtin"]}" "{row["brand"]}" embalagem',f'"{row["brand"]}" {row["source_presentation"]} Brasil']:
            for hit in self.search.query(query,images=True):
                url=hit.get("img_src") or hit.get("image")
                if not isinstance(url,str) or url in rejected: continue
                rejected.add(url)
                try:
                    page=self.web.page(hit["url"]);image=self.web.image(url)
                except (ValueError,OSError,requests.RequestException): continue
                candidate_pages=[page]+[p for p in pages if p["url"]!=page["url"]]
                # Ensure image result is linked from the originating search entry; still require model and GTIN evidence.
                answer=self.model.ask("VISUS. Inspect actual supplied image; return inspected,identity_confirmed booleans, visual_checks booleans complete,front,intact,isolated,legible,no_people,no_objects,no_watermark,background_ok,sharp; visible_label,reason and evidence array {source: integer,quote: literal substring}. Match Brazilian brand, form, dose, count. Never assume rights or unseen text.",{**self.text_input(row,candidate_pages,history),"candidate_image_url":url},[image["b64"]])
                ev=anchored_evidence(answer,candidate_pages);visual=answer.get("visual_checks") if isinstance(answer.get("visual_checks"),dict) else {}
                rights=rights_for(url,image["sha256"],self.registry,self.web)
                gates=role_gates("VISUS",answer,ev,candidate_pages,row,image=image,visual=visual,rights=rights)
                report=self.base_report(t,"VISUS",ev,gates,answer)
                report.update(image_reference=url,source_page=page["url"],dimensions={"width":image["width"],"height":image["height"]},image_sha256=image["sha256"],rights=rights or {"permission":None,"source_url":None},visual_checks={k:truth(visual,k) for k in VISUAL},visible_label=compact(answer.get("visible_label"))[:500])
                if best is None or sum(gates.values())>sum(best["quality_gate"].values()): best=report
                if confirmed(gates): return report
                if len(rejected)>=6: break
            if best: break
        if best: return best
        answer={"reason":"No new accessible image could be inspected; no rights assumed"}
        gates={k:False for k in V_KEYS}
        return {**self.base_report(t,"VISUS",[],gates,answer),"image_reference":None,"dimensions":None,"rights":{"permission":None,"source_url":None},"visual_checks":{k:False for k in VISUAL}}
    def audit(self,t,row):
        refs=t["peer_report_revision"];peers={r:self.gh.read_ref(refs[r]) for r in ROLES[:2]}
        used={e["url"] for p in peers.values() for e in p.get("evidence",[]) if isinstance(e,dict) and e.get("url")}
        pages=self.research(row,prior_urls=used,audit=True,attempt=t["round"])
        if not pages: return None
        answer=self.model.ask("VERITAS. Independently investigate peer reports; return verdicts NOMEN/VISUS confirm,absolve,reject,unresolved; gates with peer boolean keys; classification_confirmed,market_status_documented,audit_confirmed booleans; reason, actions per role, evidence array {source:integer,quote:literal substring}; absolve only with new proof. False on missing evidence. Do not assert stock or rights without proof. Do not copy previous claims as independent facts.",self.text_input(row,pages,peers))
        ev=anchored_evidence(answer,pages)
        if not ev: return None
        # For final approval, require independent retrieved evidence and exact EAN; never bypass image/rights gates.
        strong=distinct_sources(ev) and exact_gtin(row["gtin"],pages,ev)
        g={r:{k:strong and answer.get("gates",{}).get(r,{}).get(k) is True and peers[r].get("quality_gate",{}).get(k) is True for k in (N_KEYS if r=="NOMEN" else V_KEYS)} for r in ROLES[:2]}
        verdicts={r:answer.get("verdicts",{}).get(r,"unresolved") for r in ROLES[:2]}
        abs_ev={}
        # Semantic absolution only: exact fresh evidence can override a semantic disagreement, never technical/rights gates.
        for r in ROLES[:2]:
            if verdicts[r]=="absolve" and strong:
                abs_ev[r]=ev
                for k in (N_KEYS if r=="NOMEN" else ("identity_confirmed",)):
                    g[r][k]=answer.get("gates",{}).get(r,{}).get(k) is True
            if verdicts[r] not in ("confirm","absolve","reject","unresolved"): verdicts[r]="unresolved"
        # Re-inspect same image independently; recheck exact asset rights before allowing final approval.
        v=peers["VISUS"]
        if confirmed(g["VISUS"]):
            try:
                im=self.web.image(v["image_reference"]);rights=rights_for(v["image_reference"],im["sha256"],self.registry,self.web)
                g["VISUS"]["rights_verified"]=bool(rights)
                g["VISUS"]["dimensions_verified"]=min(im["width"],im["height"])>=500 and im["sha256"]==v.get("image_sha256")
                visual=self.model.ask("Independent VISUS audit. Return identity_confirmed,inspected,visual_checks keys complete,front,intact,isolated,legible,no_people,no_objects,no_watermark,background_ok,sharp. Only true for visible facts; exact Brazilian presentation required.",self.text_input(row,pages,peers),[im["b64"]])
                g["VISUS"]["identity_confirmed"] &= truth(visual,"identity_confirmed")
                g["VISUS"]["actual_visual_inspection"] &= truth(visual,"inspected")
                g["VISUS"]["all_visual_checks_pass"] &= all(truth(visual.get("visual_checks",{}),k) for k in VISUAL)
            except (ValueError,OSError,requests.RequestException,KeyError,TypeError):
                for k in V_KEYS:g["VISUS"][k]=False
        classification=strong and truth(answer,"classification_confirmed")
        market=strong and truth(answer,"market_status_documented")
        blockers=[];actions={}
        for r in ROLES[:2]:
            missing=[k for k,v in g[r].items() if not v]
            if r=="NOMEN" and not classification:missing.append("classification_confirmed")
            if r=="NOMEN" and not market:missing.append("market_status_documented")
            if verdicts[r] in ("reject","unresolved") or missing:
                blockers.append({"owner":r,"reason":", ".join(missing) or "independent investigation unresolved"})
                if verdicts[r] in ("confirm","absolve"):verdicts[r]="unresolved"
            actions[r]=compact(answer.get("actions",{}).get(r))[:800] or "Buscar novas fontes e resolver critérios pendentes"
        return {"gtin":t["gtin"],"round":t["round"],"observed_at":now(),"peer_report_revision":refs,"independentEvidence":ev,"verdicts":verdicts,"gates":g,"absolutionEvidence":abs_ev,"classification_confirmed":classification,"market_status_documented":market,"audit_confirmed":strong and not blockers and truth(answer,"audit_confirmed"),"blockers":blockers,"actions":actions,"reason":compact(answer.get("reason"))[:1200],"execution_mode":"independent-local-worker"}
    def run(self):
        p=self.gh.get(ROOT+"/progresso-1000.json")["body"]
        if p["campaign"]!="CIVE-PILOTO-001-1000" or p["target"]!=1000 or p["source_sha"]!=SOURCE_SHA: raise ValueError("campaign mismatch")
        log(role=self.role,event="progress",**{k:p[k] for k in ("enrolled","NOMEN","VISUS","VERITAS","all_three","resolved")})
        if p["resolved"]==1000: return True
        d=self.gh.get(ROOT+"/despacho-1000.json")["body"]
        if d["campaign"]!=p["campaign"]: raise ValueError("dispatch mismatch")
        tasks=d["worklist"][self.role][:3];audits=[]
        for t in tasks:
            try:
                g=t["gtin"];row=self.source[g]
                if self.role=="VERITAS":
                    key=(g,t["round"],tuple(t["peer_report_revision"][r]["sha"] for r in ROLES[:2]))
                    if key in self.submitted: continue
                    audit=self.audit(t,row)
                    if audit: audits.append((key,audit))
                    else: log(role=self.role,gtin=g,event="missing_independent_evidence")
                    continue
                path=new_path(g,self.role,t["ticket"])
                if path!=t["report_path"] or self.gh.get(path,True) is not None:continue
                h=self.peer_history(t);report=self.nomen(t,row,h) if self.role=="NOMEN" else self.visus(t,row,h)
                saved=self.gh.create(path,report) if self.write else False
                log(role=self.role,gtin=g,event="report" if saved else "dry_run_or_existing",status=report["status"],blockers=report["blockers"])
            except Exception as exc:
                # Do not leak credentials, page contents or model payloads in logs.
                log(role=self.role,gtin=t.get("gtin"),event="blocked",error=type(exc).__name__)
        if self.role=="VERITAS" and self.write and (audits or not tasks):
            # Heartbeat on empty worklist, at most once per minute; do not duplicate same audit in this process.
            batch_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex[:12]
            batch={"version":"0.4.1","role":"VERITAS","created_at":now(),"request_admission":True,"audits":[a for _,a in audits]}
            if self.gh.create(ROOT+"/decisoes/batch-"+batch_id+".json",batch):
                self.submitted.update(k for k,_ in audits)
                log(role=self.role,event="batch_submitted",batch=batch_id,count=len(audits))
        return False

def main():
    ap=argparse.ArgumentParser();ap.add_argument("role",choices=ROLES);ap.add_argument("--check",action="store_true");ap.add_argument("--once",action="store_true");args=ap.parse_args()
    token=Path(os.getenv("CIVE_TOKEN_FILE","secrets/github_token")).read_text().strip()
    if not token: raise ValueError("GitHub secret missing")
    gh=GitHub(token);search=Search(os.getenv("CIVE_SEARCH_URL","http://localhost:8080"));model=Model(os.getenv("CIVE_MODEL_URL","http://localhost:11434"),os.getenv("CIVE_MODEL","qwen3-vl:8b"));web=PublicWeb()
    registry=json.loads(Path(os.getenv("CIVE_RIGHTS_FILE","rights.json")).read_text())
    model.check()
    if args.check:
        source=gh.source();progress=gh.get(ROOT+"/progresso-1000.json")["body"]
        hits=search.query('"7896382708466" Verzenios')
        if not hits:raise ValueError("search returned no results; verify configured engines")
        response=model.ask("Return {\"ok\":true} only.",{"test":"preflight"})
        if response.get("ok") is not True:raise ValueError("model JSON preflight failed")
        log(role=args.role,event="preflight_pass",source_count=len(source),campaign=progress["campaign"],search_hits=len(hits),writes=False);return
    w=Worker(args.role,gh,search,model,web,registry,os.getenv("CIVE_WRITE","0")=="1")
    delay=max(60,int(os.getenv("CIVE_POLL_SECONDS","60")))
    while True:
        try:
            if w.run():log(role=args.role,event="campaign_resolved");return
        except Exception as exc:log(role=args.role,event="cycle_blocked",error=type(exc).__name__)
        if args.once:return
        time.sleep(delay)
if __name__=="__main__":main()
