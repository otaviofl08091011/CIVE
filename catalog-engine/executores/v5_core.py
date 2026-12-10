"""Deterministic V5 policy, image selection and coordinator helpers."""
import re, unicodedata
from urllib.parse import urlsplit
POLICY_ID="CIVE-PROVAO-023"
AUTH_PATH="catalog-engine/piloto-001/agentes/supervisao/autorizacao-global-v5.json"
def valid_gtin(g):
    return isinstance(g,str) and bool(re.fullmatch(r"\d{13}",g)) and sum(int(c)*(1 if i%2==0 else 3) for i,c in enumerate(g))%10==0
def url_ok(u):
    try:
        p=urlsplit(u)
        return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password
    except (ValueError,TypeError,AttributeError):return False
def explicit_restriction(page):
    t=unicodedata.normalize("NFKD",str(page.get("text",""))).encode("ascii","ignore").decode().lower()
    return bool(re.search(r"reproducao\s+(?:e\s+distribuicao\s+)?proibida|proibid[ao]\s+(?:a\s+)?reproducao|uso\s+(?:da[s]?\s+)?image(?:m|ns)\s+nao\s+autorizado",t))
def authorization(gtin,url,origin,sha,declaration,page,branch):
    if branch not in ("catalogo-cerebro-v5","catalogo-piloto-001"):return None
    if not valid_gtin(gtin) or not url_ok(url) or not url_ok(origin) or not re.fullmatch(r"[a-f0-9]{64}",sha or ""):return None
    if page.get("url")!=origin or explicit_restriction(page):return None
    if declaration.get("id")!=POLICY_ID or declaration.get("scope")!="global_catalog_staging" or declaration.get("status")!="owner_attests_permission_obtained":return None
    return {"permission":"owner_attested_permission_obtained","source_url":"https://github.com/otaviofl08091011/CIVE/blob/"+branch+"/"+AUTH_PATH,"asset_sha256":sha,"origin":origin,"gtin":gtin,"policy_id":POLICY_ID,"independent_license_verified":False}
def image_queries(row):
    g,b,p,r,m=(row[k] for k in ("gtin","brand","source_presentation","registration","manufacturer"))
    return list(dict.fromkeys([f'"{g}" "{b}" embalagem',f'"{g}" foto produto',f'"{b}" {p} caixa',f'"{r}" "{b}" embalagem',f'"{b}" "{m}" {p} fotografia',f'"{b}" {p} distribuidor']))
def select_candidates(candidates,acquire,inspect,authorize,max_attempts=8,can_continue=lambda:True):
    if not 1<=max_attempts<=12:raise ValueError("invalid attempt budget")
    seen,hashes,attempts=set(),set(),[]
    for c in candidates:
        if len(attempts)>=max_attempts or not can_continue():break
        url,origin=c.get("url"),c.get("origin")
        if not url_ok(url) or not url_ok(origin) or (url,origin) in seen:continue
        seen.add((url,origin));result={"url":url,"origin":origin}
        try:
            page,asset=acquire(c);sha=asset.get("sha256","")
            if not re.fullmatch(r"[a-f0-9]{64}",sha):raise ValueError("missing hash")
            result["sha256"]=sha
            rights=authorize(c,page,asset)
            if not rights:result["reason"]="restriction_or_invalid_provenance"
            elif sha in hashes:result["reason"]="duplicate_asset"
            else:
                hashes.add(sha);v=inspect(c,page,asset)
                if all(v.get(k) is True for k in ("inspected","identity_confirmed","recognizable","evidence_ok")):
                    result["reason"]="valid_candidate";attempts.append(result)
                    return {"candidate":c,"page":page,"asset":asset,"inspection":v,"rights":rights,"attempts":attempts}
                result["reason"]="identity_or_visual_evidence_failed"
        except Exception as e:result["reason"]="candidate_error:"+type(e).__name__
        attempts.append(result)
    return {"candidate":None,"attempts":attempts}
def completion_priority(item,task):
    confirmed=sum(v.get("status")=="confirmed" for v in item["tasks"].values())
    return (-confirmed,not task.get("retry",False),task["due"],task.get("source_line",0))
def verified_receipt(item,receipt,gtin,round_number,batch_sha):
    if not item or item.get("audit_round")!=round_number or item.get("approved") is not True or item.get("state")!="resolvido":return False
    if receipt.get("batch_sha")!=batch_sha:return False
    audit=item.get("last_audit",{})
    return any(x.get("gtin")==gtin and x.get("approved") is True and x.get("state")=="resolvido" and x.get("audit")==audit and bool(re.fullmatch(r"[a-f0-9]{40}",audit.get("sha",""))) for x in receipt.get("applied",[]))
