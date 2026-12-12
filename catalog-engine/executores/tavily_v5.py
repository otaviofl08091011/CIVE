"""Official Tavily REST search. Discovery only, never evidence or authorization."""
import hashlib,json,os,re,time
from urllib.parse import urlsplit
import requests
ENDPOINT="https://api.tavily.com/search"
def https_url(value):
    if not isinstance(value,str):return False
    try:
        u=urlsplit(value)
        return u.scheme=="https" and bool(u.hostname) and not u.username and not u.password and u.port in (None,443)
    except ValueError:return False
def normalize(data):
    if not isinstance(data,dict) or not isinstance(data.get("results"),list):raise ValueError("invalid Tavily response")
    pages=[];images=[];seen=set()
    for r in data["results"][:12]:
        if not isinstance(r,dict) or not https_url(r.get("url")):continue
        origin=r["url"]
        if origin not in seen:pages.append({"url":origin});seen.add(origin)
        nested=r.get("images",[])
        if isinstance(nested,list):
            for im in nested[:5]:
                url=im.get("url") if isinstance(im,dict) else im
                if https_url(url):images.append({"url":origin,"img_src":url})
    # Top-level image search has no reliable source-page link. Count for smoke
    # only; never associate arbitrary image URLs with unrelated search results.
    raw=data.get("images",[])
    unlinked=sum(https_url(x.get("url") if isinstance(x,dict) else x) for x in raw[:30]) if isinstance(raw,list) else 0
    return {"pages":pages,"images":images[:12],"unlinked_image_count":unlinked}
class TavilySearch:
    cache={};attempts=0;credits=0;stop=None
    @classmethod
    def reset(cls):cls.cache.clear();cls.attempts=0;cls.credits=0;cls.stop=None
    @classmethod
    def query(cls,q,images=False,*,include_domains=None):
        data=cls.fetch(q,include_domains=include_domains)
        # For image discovery, linked assets first; page leads allow fetching actual
        # product HTML and finding its own images, never guessing provenance.
        return (data["images"]+data["pages"])[:12] if images else data["pages"]
    @classmethod
    def fetch(cls,q,*,include_domains=None):
        if cls.stop:raise ValueError(cls.stop)
        if not isinstance(q,str) or not 1<=len(q)<=400:raise ValueError("invalid search query")
        domains=None
        if include_domains is not None:
            if not isinstance(include_domains,(list,tuple)) or not 1<=len(include_domains)<=100 or any(not isinstance(d,str) or not re.fullmatch(r"[a-z0-9.-]{1,253}",d) or "." not in d for d in include_domains):raise ValueError("invalid search domain filter")
            domains=sorted(set(include_domains))
        cache_key=(q,tuple(domains or ()))
        if cache_key in cls.cache:return cls.cache[cache_key]
        cap=int(os.getenv("CIVE_TAVILY_MAX_REQUESTS","6"))
        if not 1<=cap<=12:raise ValueError("invalid Tavily execution cap")
        if cls.attempts>=cap:raise ValueError("Tavily execution budget exhausted")
        key=os.getenv("TAVILY_API_KEY","")
        if not key or os.getenv("CIVE_TAVILY_QUOTA_REVIEWED")!="1":raise ValueError("Tavily authorization and quota review required")
        cls.attempts+=1
        # Count each attempt conservatively, even if response/usage is missing.
        cls.credits+=1
        with requests.Session() as s:
            s.trust_env=False
            with s.post(ENDPOINT,headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},json={"query":q,"topic":"general","search_depth":"basic","auto_parameters":False,"max_results":8,"include_answer":False,"include_raw_content":False,"include_images":True,"include_image_descriptions":True,"include_usage":True,"country":"brazil","language":"pt","safe_search":True,**({"include_domains":domains} if domains is not None else {})},timeout=(5,20),allow_redirects=False,stream=True) as r:
                if r.status_code!=200:
                    if r.status_code in (401,403,429,432,433):cls.stop="Tavily access or quota stop"
                    raise ValueError("Tavily HTTP "+str(r.status_code))
                raw=bytearray();end=time.monotonic()+20
                for chunk in r.iter_content(16384):
                    raw.extend(chunk)
                    if len(raw)>1_000_000 or time.monotonic()>end:raise ValueError("Tavily response budget")
        data=json.loads(raw);result=normalize(data)
        usage=data.get("usage") or {}
        credits=usage.get("credits") if isinstance(usage,dict) else None
        if type(credits) is int and credits>1:
            cls.credits+=credits-1;cls.stop="unexpected Tavily credit usage";raise ValueError(cls.stop)
        cls.cache[cache_key]=result
        print(json.dumps({"event":"v5_tavily_search","query_sha256":hashlib.sha256(q.encode()).hexdigest(),"pages":len(result["pages"]),"linked_images":len(result["images"]),"unlinked_images":result["unlinked_image_count"],"attempts":cls.attempts,"reserved_credits":cls.credits,"targeted_domains":len(domains or ())}),flush=True)
        return result
