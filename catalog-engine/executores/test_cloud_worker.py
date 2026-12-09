import json, os, unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch
from cloud_worker import (validate_packet, ReadOnlyGitHub, Gemini, choose_ticket, checkpoint_urls,
                          candidate_image, research, evaluate, CAMPAIGN, SOURCE_SHA, CONTROL,
                          ModelResponseError, answer_schema, validate_answer)
from worker import N_KEYS
G="7896382708466"
ROW={"gtin":G,"brand":"VERZENIOS","manufacturer":"LILLY","source_presentation":"100 MG 30","registration":"1126001990034","raw_title":"VERZENIOS 100 MG"}
NOW=datetime.now(timezone.utc).isoformat()
PAGES=[{"url":"https://example.org/a","publisher_group":"example.org","text":"Synthetic EAN "+G+" Verzenios 100 mg 30 tablets.","observed_at":NOW},
       {"url":"https://example.net/b","publisher_group":"example.net","text":"Synthetic package Verzenios 100 mg 30 tablets.","observed_at":NOW}]
E=[{"source":0,"quote":PAGES[0]["text"]},{"source":1,"quote":PAGES[1]["text"]}]
class CloudTests(unittest.TestCase):
    def setUp(self):
        self.controls={k:{"sha":"a"*40} for k in CONTROL}
        self.t={"gtin":G,"due":NOW,"retry":False}
        self.p={"campaign":CAMPAIGN,"role":"NOMEN","policy_status":"matched","generated_at":NOW,
                "revisions":{**{k:"a"*40 for k in CONTROL},"csv":SOURCE_SHA},
                "tasks":[self.t],"policy":[{"case_id":"CIVE-PROVAO-021"},{"case_id":"CIVE-PROVAO-022"}]}
    def test_packet(self):
        self.assertEqual(validate_packet(self.p,"NOMEN",self.controls,{G:ROW}),[self.t])
    def test_stale(self):
        self.p["generated_at"]=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError,"stale dispatch"):validate_packet(self.p,"NOMEN",self.controls,{G:ROW})
    def test_policy(self):
        self.p["policy"].pop()
        with self.assertRaises(ValueError):validate_packet(self.p,"NOMEN",self.controls,{G:ROW})
    def test_control_sha(self):
        self.p["revisions"]["queue"]="b"*40
        with self.assertRaises(ValueError):validate_packet(self.p,"NOMEN",self.controls,{G:ROW})
    def test_readonly(self):
        with self.assertRaises(PermissionError):ReadOnlyGitHub.create(None,"path",{})
    def test_checkpoint_scope(self):
        self.t["checkpoint"]={"stage":"research_saved","context_key":"a","body":{"gtin":"wrong","approved":False,"context_key":"a","evidence":[{"url":"https://example.org"}]}}
        self.assertEqual(checkpoint_urls(self.t),[])
    def test_candidate_requires_scope(self):
        web=Mock()
        self.assertEqual(candidate_image(PAGES,web,{},False,"VISUS"),(None,None,None));web.image.assert_not_called()
    @patch("cloud_worker.research",return_value=PAGES)
    def test_nomen(self,_):
        m=Mock();m.ask.return_value={**{k:True for k in N_KEYS},"proposed_title":"Medicamento Verzenios 100 mg 30 comprimidos","evidence":E}
        r=evaluate("NOMEN",self.t,ROW,self.p,m,Mock(),Mock(),{})
        self.assertEqual(r["status"],"candidate_only");self.assertFalse(r["approved"]);self.assertEqual(len(r["evidence"]),2)
    @patch("cloud_worker.research",return_value=PAGES)
    @patch("cloud_worker.owner_scope",return_value=True)
    def test_visus_without_image(self,*_):
        m=Mock();m.ask.return_value={"inspected":True,"identity_confirmed":True,"recognizable":True,"scope_conflict":False,"evidence":E}
        r=evaluate("VISUS",self.t,ROW,self.p,m,Mock(),Mock(),{})
        self.assertFalse(any(r["gates"].values()));self.assertFalse(r["approved"])
    @patch("cloud_worker.research",return_value=[])
    def test_missing_sources(self,_):
        m=Mock();r=evaluate("NOMEN",self.t,ROW,self.p,m,Mock(),Mock(),{})
        self.assertEqual(r["blockers"],["no_retrieved_sources"]);m.ask.assert_not_called()
    def test_model_no_grounding(self):
        s=Mock();s.post.return_value.status_code=200;s.post.return_value.json.return_value={"candidates":[{"content":{"parts":[{"text":"{\"ok\":true}"}]}}]}
        m=Gemini("synthetic",s);self.assertEqual(m.ask("test",{}),{"ok":True})
        payload=s.post.call_args.kwargs["json"];self.assertNotIn("tools",payload)
        self.assertEqual(payload["generationConfig"]["responseMimeType"],"application/json")
    def test_model_call_cap(self):
        m=Gemini("synthetic",Mock());m.calls=4
        with self.assertRaises(RuntimeError):m.ask("test",{})
    def test_role_schemas(self):
        for role in ("NOMEN","VISUS","VERITAS"):
            with self.subTest(role=role):
                schema=answer_schema(role)
                a={k: (False if v["type"]=="boolean" else [] if v["type"]=="array" else "") for k,v in schema["properties"].items()}
                self.assertEqual(validate_answer(a,schema),a)
                s=Mock();s.post.return_value.status_code=200
                s.post.return_value.json.return_value={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(a)}]}}]}
                self.assertEqual(Gemini("synthetic",s).ask("test",{},role=role),a)
                cfg=s.post.call_args.kwargs["json"]["generationConfig"]
                self.assertEqual(cfg["responseJsonSchema"],schema)
                self.assertEqual(cfg["maxOutputTokens"],2048)
    def test_malformed_answers(self):
        schema=answer_schema("NOMEN")
        a={k:(False if v["type"]=="boolean" else [] if v["type"]=="array" else "") for k,v in schema["properties"].items()}
        for bad,code in [([],"response_not_object"),({},"response_missing_field"),
                         ({**a,"brand_confirmed":"true"},"response_invalid_boolean"),
                         ({**a,"proposed_title":42},"response_invalid_string"),
                         ({**a,"evidence":{}},"response_invalid_evidence_array"),
                         ({**a,"evidence":[{"source":True,"quote":"text"}]},"response_invalid_evidence_item")]:
            with self.subTest(code=code),self.assertRaisesRegex(ModelResponseError,code):
                validate_answer(bad,schema)
    def test_parse_diagnostics(self):
        for candidate,code in [
            ({"finishReason":"MAX_TOKENS"},"response_max_tokens"),
            ({"finishReason":"SAFETY"},"response_not_complete"),
            ({},"response_missing_parts"),
            ({"content":{"parts":[{"text":"secret","thought":True}]}},"response_empty_text"),
            ({"content":{"parts":[{"text":"{"}]}},"response_invalid_json"),
            ({"content":{"parts":[{"text":"[]"}]}},"response_not_object")]:
            with self.subTest(code=code):
                s=Mock();s.post.return_value.status_code=200
                s.post.return_value.json.return_value={"candidates":[candidate]}
                with self.assertRaisesRegex(ModelResponseError,code):
                    Gemini("synthetic",s).ask("test",{})
                self.assertEqual(s.post.call_count,1)
    def test_no_candidate(self):
        s=Mock();s.post.return_value.status_code=200;s.post.return_value.json.return_value={"candidates":[]}
        with self.assertRaisesRegex(ModelResponseError,"no_candidate"):
            Gemini("synthetic",s).ask("test",{})
if __name__=="__main__":unittest.main()
