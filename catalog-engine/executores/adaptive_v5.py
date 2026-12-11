"""Bounded PROVAO-026 policy. No quota inference or automatic paid model fallback."""
import os,re,time
import cloud_worker as v4
BASE="gemini-3.1-flash-lite"
FLASH="gemini-3.8-flash"
ALLOWED_BASE={BASE,"gemini-3.5-flash-lite"}
class Budget:
    def __init__(self,max_calls=12):
        if type(max_calls) is not int or not 1<=max_calls<=12:raise ValueError("invalid execution call cap")
        self.max_calls=max_calls;self.calls=0;self.stop_reason=None;self.usage_by_model={}
    def remaining(self):return max(0,self.max_calls-self.calls)
    def check(self):
        if self.stop_reason:raise RuntimeError(self.stop_reason)
        if not self.remaining():raise RuntimeError("execution_model_budget_exhausted")
class AdaptiveGemini(v4.Gemini):
    def __init__(self,key,budget,session=None):
        super().__init__(key,session=session)
        self.budget=budget
        if self.model not in ALLOWED_BASE:raise ValueError("base model not approved")
        self.base_model=self.model
        self.escalation=os.getenv("CIVE_ESCALATION_MODEL",FLASH)
        if self.escalation!=FLASH:raise ValueError("escalation model not approved")
        self.enabled=os.getenv("CIVE_ALLOW_ESCALATION")=="1" and os.getenv("CIVE_QUOTA_REVIEWED")=="1"
        self.escalated=False
        self.trace=[]
        self.usage["thoughtsTokenCount"]=0
        self.flash_output_cap=6144
        self.format_retry_used=False
    def generation_config(self):
        if self.model==FLASH:
            return {"maxOutputTokens":self.flash_output_cap,"thinkingConfig":{"thinkingLevel":"LOW","includeThoughts":False}}
        return super().generation_config()
    def ask(self,instruction,data,image=None,role=None):
        try:
            return super().ask(instruction,data,image,role)
        except v4.ModelResponseError as exc:
            # Exception text is a fixed code emitted by our parser, not model content.
            v4.log(event="v5_model_response_rejected",role=role,model=self.model,reason=str(exc),calls=self.calls)
            if str(exc)!="response_max_tokens" or self.model!=FLASH or self.format_retry_used or self.budget.stop_reason or self.budget.remaining()<1 or self.calls>=v4.MAX_CALLS or self.deadline-time.monotonic()<35:
                raise
            # One bounded same-model recovery, inside existing role/execution caps.
            # A partial JSON is never accepted or repaired into an approval.
            self.format_retry_used=True;self.flash_output_cap=8192
            v4.log(event="v5_model_format_retry",role=role,model=self.model,reason="response_max_tokens",max_output_tokens=self.flash_output_cap)
            try:
                return super().ask(instruction+" Return a concise complete JSON object; use short literal evidence quotes and a brief reason.",data,image,role)
            except v4.ModelResponseError as retry_exc:
                v4.log(event="v5_model_response_rejected",role=role,model=self.model,reason=str(retry_exc),calls=self.calls)
                raise
            finally:self.flash_output_cap=6144
    def call(self,parts,instruction,schema=None):
        self.budget.check()
        self.call_limit=min(v4.MAX_CALLS,self.calls+self.budget.remaining())
        prev=self.calls;before=dict(self.usage);model=self.model
        try:return super().call(parts,instruction,schema)
        except RuntimeError as e:
            # Never bypass quota or access denial by switching models.
            if str(e) in ("Gemini HTTP 429","Gemini HTTP 403","Gemini HTTP 401"):
                self.budget.stop_reason="provider_access_or_quota_stop"
            raise
        finally:
            count=self.calls-prev;self.budget.calls+=count
            totals=self.budget.usage_by_model.setdefault(model,{"http_attempts":0,**dict.fromkeys(before,0)})
            totals["http_attempts"]+=count
            for k,v in self.usage.items():totals[k]+=v-before[k]
            self.trace.append({"model":model,"http_attempts":count,"usage":{k:v-before[k] for k,v in self.usage.items()}})
    def can_escalate(self,role,answer,row,pages,image):
        if not self.enabled or self.escalated or self.budget.stop_reason or self.calls>=v4.MAX_CALLS or self.budget.remaining()<1 or self.deadline-time.monotonic()<35:return False
        if len({p["publisher_group"] for p in pages})<2:return False
        brand=v4.normalize_identity_text(row.get("brand"))
        if not brand or not any(v4.literal_number(p["text"],row["gtin"]) and brand in v4.normalize_identity_text(p["text"]) for p in pages):return False
        if answer.get("scope_conflict") is True:return False
        if role=="VISUS" and (not image or answer.get("recognizable") is not True or answer.get("inspected") is not True):return False
        if role=="VERITAS" and image and answer.get("recognizable") is not True:return False
        return True
    def escalate(self,reason):
        if self.escalated or not self.enabled:raise RuntimeError("escalation_not_authorized")
        self.escalated=True;self.model=self.escalation
        v4.log(event="v5_model_escalation",model=self.model,reason=reason)
