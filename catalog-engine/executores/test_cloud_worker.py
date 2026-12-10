import json, os, unittest, requests, time, hashlib
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch
from cloud_worker import (validate_packet, ReadOnlyGitHub, Gemini, choose_ticket, checkpoint_urls,
                          candidate_image, research, evaluate, CAMPAIGN, SOURCE_SHA, CONTROL,
                          ModelResponseError, answer_schema, validate_answer, source_excerpt, relevant_link,
                          discover_urls, expand_excerpt, ResearchWeb, MAX_PAGE_ATTEMPTS, MAX_IMAGE_ATTEMPTS,
                          identity_proof, evidence_ok, title_checks, quantity_signature, validate_current_ticket,
                          pending_research, peer_image_pages, owner_scope, MAX_REQUEST_TEXT_BYTES,
                          checkpoint_context, checkpoint_candidate)
from worker import N_KEYS
from providers import PublicWeb, Search, public_url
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
        m=Mock();m.ask.return_value={**{k:True for k in N_KEYS},"independent_sources_confirmed":True,"no_unresolved_identity_conflict":True,"proposed_title":"Medicamento Verzenios 100 mg 30 comprimidos","evidence":E}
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

class V3Tests(unittest.TestCase):
    def test_excerpt_exact_and_relevant(self):
        text="noise "*1800 + "EAN "+G+" Verzenios 100 mg 30 tablets. "+ "tail "*2000
        excerpt=source_excerpt({"text":text},ROW)
        self.assertLessEqual(len(excerpt),4000);self.assertIn(G,excerpt);self.assertIn(excerpt,text)
        self.assertLess(len(excerpt),8500)
    def test_source_link_matches_only_target(self):
        self.assertTrue(relevant_link({"url":"https://example.org/"+G},ROW))
        self.assertTrue(relevant_link({"url":"https://example.org/x","label":"VERZENIOS 100 mg"},ROW))
        self.assertFalse(relevant_link({"url":"https://example.org/other","label":"unrelated"},ROW))
    @patch.dict(os.environ,{"CIVE_ALLOW_SEARCH":"0","CIVE_SEARCH_URL":"https://example.org"})
    @patch("cloud_worker.Search")
    def test_search_off_by_default(self,search):
        self.assertEqual(discover_urls(ROW),[]);search.assert_not_called()
    @patch.dict(os.environ,{"CIVE_ALLOW_SEARCH":"1","CIVE_SEARCH_URL":"https://example.org"})
    @patch("cloud_worker.Search")
    def test_search_bounded(self,search):
        search.return_value.query.return_value=[{"url":"https://example.org/"+str(i)} for i in range(30)]
        self.assertEqual(len(discover_urls(ROW)),12)
        self.assertEqual(search.return_value.query.call_count,2)
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    @patch("cloud_worker.discover_urls",return_value=[])
    @patch("cloud_worker.reviewed_urls",return_value=["https://example.org/a","https://example.org/b","https://example.net/c"])
    def test_research_prefers_independent_hosts(self,*_):
        web=Mock()
        def page(url):
            return {"url":url,"publisher_group":url.split("/")[2],"text":G+" "+url,"observed_at":NOW,"links":[]}
        web.page.side_effect=page
        pages=research({"gtin":G},ROW,"NOMEN",Mock(),web,{})
        self.assertEqual([p["url"] for p in pages],["https://example.org/a","https://example.net/c","https://example.org/b"])
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    @patch("cloud_worker.discover_urls",return_value=[])
    @patch("cloud_worker.reviewed_urls",return_value=["https://example.org/a","https://example.net/b"])
    def test_veritas_excludes_peer_host(self,*_):
        web=Mock();web.page.return_value=PAGES[1]
        pages=research({"gtin":G},ROW,"VERITAS",Mock(),web,{"NOMEN":{"evidence":[{"url":"https://example.org/old","publisher_group":"example.org"}]}})
        web.page.assert_called_once_with("https://example.net/b")
        self.assertEqual(pages,[PAGES[1]])
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    @patch("cloud_worker.discover_urls",return_value=[])
    @patch("cloud_worker.reviewed_urls",return_value=["https://example.org/"+str(i) for i in range(40)])
    def test_research_cap(self,*_):
        web=Mock();web.page.side_effect=ValueError("fixture")
        self.assertEqual(research({"gtin":G},ROW,"NOMEN",Mock(),web,{}),[])
        self.assertEqual(web.page.call_count,MAX_PAGE_ATTEMPTS)
    def test_extract_product_image_and_links(self):
        web=ResearchWeb();web.fetch=Mock(return_value=(200,b'<html><head><script type="application/ld+json">{"@type":"Product","image":["/pack.jpg"]}</script></head><body>Verzenios <a href="/variant">Verzenios</a><img src="/other.jpg" alt="Verzenios"></body></html>',"text/html"))
        p=web.page("https://example.org/p")
        self.assertIn("https://example.org/pack.jpg",p["images"])
        self.assertEqual(p["img_links"][0]["url"],"https://example.org/other.jpg")
        self.assertEqual(p["links"][0]["label"],"Verzenios")
    @patch.dict(os.environ,{"CIVE_ALLOW_IMAGE_PROCESSING":"1"})
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    def test_image_budget(self,_):
        web=Mock();web.image.side_effect=ValueError("fixture")
        p={**PAGES[0],"images":["https://example.org/"+str(i)+".jpg" for i in range(10)]}
        self.assertEqual(candidate_image([p],web,{},True,"VISUS",ROW),(None,None,None))
        self.assertEqual(web.image.call_count,MAX_IMAGE_ATTEMPTS)
    @patch.dict(os.environ,{"CIVE_ALLOW_IMAGE_PROCESSING":"1"})
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    def test_veritas_requires_peer_image(self,_):
        web=Mock()
        p={**PAGES[0],"images":["https://example.org/pack.jpg"]}
        self.assertEqual(candidate_image([p],web,{"VISUS":{"image_reference":None}},True,"VERITAS",ROW),(None,None,None))
        web.image.assert_not_called()
    @patch("cloud_worker.research",return_value=PAGES)
    def test_unresolved_conflict_blocks_candidate(self,_):
        m=Mock();m.ask.return_value={**{k:True for k in N_KEYS},"independent_sources_confirmed":True,"no_unresolved_identity_conflict":False,"proposed_title":"Medicamento Verzenios 100 mg 30 comprimidos","evidence":E}
        r=evaluate("NOMEN",{"gtin":G},ROW,{"policy":[]},m,Mock(),Mock(),{})
        self.assertEqual(r["status"],"pending_evidence")
        self.assertFalse(r["gates"]["identity_confirmed"])
    def test_dosing_accessory_required_and_capacity_omitted(self):
        pages=[{**p,"text":p["text"]+" + Copo Dosador"} for p in PAGES]
        evidence=[{"source":i,"quote":p["text"]} for i,p in enumerate(pages)]
        with patch("cloud_worker.research",return_value=pages):
            for title in ["Medicamento Verzenios 100 mg 30 comprimidos","Medicamento Verzenios 100 mg 30 comprimidos + Copo Dosador 10 mL"]:
                m=Mock();m.ask.return_value={**{k:True for k in N_KEYS},"independent_sources_confirmed":True,"no_unresolved_identity_conflict":True,"proposed_title":title,"evidence":evidence}
                r=evaluate("NOMEN",{"gtin":G},ROW,{"policy":[]},m,Mock(),Mock(),{})
                self.assertFalse(r["gates"]["normalized_title"]);self.assertFalse(r["approved"])
    @patch("cloud_worker.time.sleep")
    def test_transient_retry_capped(self,_):
        s=Mock();bad=Mock(status_code=503);good=Mock(status_code=200)
        good.json.return_value={"candidates":[{"content":{"parts":[{"text":"{\"ok\":true}"}]}}]}
        s.post.side_effect=[bad,good];m=Gemini("synthetic",s)
        self.assertEqual(m.ask("test",{}),{"ok":True});self.assertEqual(m.calls,2)
    @patch("cloud_worker.time.sleep")
    def test_no_retry_on_quota(self,_):
        s=Mock();s.post.return_value.status_code=429;m=Gemini("synthetic",s)
        with self.assertRaisesRegex(RuntimeError,"Gemini HTTP 429"):m.ask("test",{})
        self.assertEqual(m.calls,1)
    @patch("cloud_worker.research")
    def test_adaptive_second_pass(self,research_mock):
        pages=[{**p,"text":p["text"]+" filler "*2000} for p in PAGES]
        research_mock.return_value=pages
        m=Mock();base={**{k:True for k in N_KEYS},"independent_sources_confirmed":True,"no_unresolved_identity_conflict":True,"proposed_title":"Medicamento Verzenios 100 mg 30 comprimidos"}
        m.ask.side_effect=[{**base,"evidence":E[:1]},{**base,"evidence":E}]
        r=evaluate("NOMEN",{"gtin":G},ROW,{"policy":[]},m,Mock(),Mock(),{})
        self.assertEqual(m.ask.call_count,2);self.assertEqual(r["status"],"candidate_only");self.assertFalse(r["approved"])


    def test_expansion_retains_first_pass(self):
        text="x"*8000+" EAN "+G+" Verzenios 100 mg "+"y"*13000
        small=source_excerpt({"text":text},ROW)
        large=expand_excerpt({"text":text},small)
        self.assertIn(small,large);self.assertIn(large,text);self.assertLessEqual(len(large),8500)
    @patch("cloud_worker.research")
    def test_failed_adaptive_pass_keeps_evidence(self,research_mock):
        pages=[{**p,"text":p["text"]+" filler "*2000} for p in PAGES]
        research_mock.return_value=pages
        m=Mock();base={**{k:True for k in N_KEYS},"independent_sources_confirmed":False,"no_unresolved_identity_conflict":False,"proposed_title":"Medicamento Verzenios 100 mg 30 comprimidos","evidence":E[:1]}
        m.ask.side_effect=[base,RuntimeError("Gemini HTTP 429")]
        r=evaluate("NOMEN",{"gtin":G},ROW,{"policy":[]},m,Mock(),Mock(),{})
        self.assertEqual(m.ask.call_count,2);self.assertEqual(r["status"],"pending_evidence")
        self.assertEqual(len(r["evidence"]),1);self.assertFalse(r["approved"])


class V4Tests(unittest.TestCase):
    def test_unrelated_barcode_on_page_is_not_proof(self):
        ev=[{"url":p["url"],"publisher_group":p["publisher_group"],"fact":"Verzenios 100 mg 30 tablets." + str(i)} for i,p in enumerate(PAGES)]
        self.assertFalse(evidence_ok(ev,PAGES,ROW))
    def test_exact_brand_gtin_link(self):
        ev=[{"url":p["url"],"publisher_group":p["publisher_group"],"fact":p["text"]} for p in PAGES]
        self.assertTrue(identity_proof(ev,ROW))
        ev[0]["fact"]=ev[0]["fact"].replace(G,G+"0")
        self.assertFalse(identity_proof(ev,ROW))
    def test_equivalent_concentration(self):
        row={**ROW,"source_presentation":"10 mg/mL XPE CT FR × 120 mL + COP × 10 mL"}
        self.assertTrue(all(title_checks("Verzenios 50 mg/5 mL Xarope 120 mL + Copo Dosador",row).values()))
        self.assertFalse(title_checks("Verzenios 5 mg/mL Xarope 120 mL + Copo Dosador",row)["dose_matches"])
        self.assertFalse(title_checks("Verzenios 10 mg/mL Xarope 60 mL + Copo Dosador",row)["volume_matches"])
    def test_tablet_count_and_dose(self):
        row={**ROW,"source_presentation":"100 mg COM REV CT BL AL AL × 30"}
        self.assertTrue(all(title_checks("Verzenios 100 mg 30 comprimidos",row).values()))
        self.assertFalse(title_checks("Verzenios 150 mg 30 comprimidos",row)["dose_matches"])
        self.assertFalse(title_checks("Verzenios 100 mg 60 comprimidos",row)["explicit_quantity_matches"])
    def test_validated_live_ticket(self):
        path=f"catalog-engine/piloto-001/agentes/ciclos/{G}/NOMEN/r0001.json"
        t={"gtin":G,"due":NOW,"ticket":"r0001","attempt":1,"report_path":path}
        controls={"queue":{"body":{"items":{G:{"state":"novo","due":NOW,"tasks":{"NOMEN":{"ticket":"r0001","attempt":1,"status":"pending"}}}}}},
                  "dispatch":{"body":{"worklist":{"NOMEN":[t.copy()]}}}}
        validate_current_ticket(t,"NOMEN",controls)
        with self.assertRaises(ValueError):validate_current_ticket({**t,"ticket":"r0002"},"NOMEN",controls)
        controls["queue"]["body"]["items"][G]["state"]="resolvido"
        with self.assertRaises(ValueError):validate_current_ticket(t,"NOMEN",controls)
    def test_audit_current_round(self):
        t={"gtin":G,"due":NOW,"round":2,"peer_report_revision":{"NOMEN":{"sha":"a"},"VISUS":{"sha":"b"}}}
        controls={"queue":{"body":{"items":{G:{"state":"em_auditoria","due":NOW,"audit_round":1}}}},
                  "dispatch":{"body":{"worklist":{"VERITAS":[t.copy()]}}}}
        validate_current_ticket(t,"VERITAS",controls)
        with self.assertRaises(ValueError):validate_current_ticket({**t,"round":3},"VERITAS",controls)
    @patch("cloud_worker.research",return_value=PAGES)
    def test_model_wrong_strength_cannot_be_candidate(self,_):
        m=Mock();m.ask.return_value={**{k:True for k in N_KEYS},"independent_sources_confirmed":True,"no_unresolved_identity_conflict":True,"proposed_title":"Medicamento Verzenios 150 mg 30 comprimidos","evidence":E}
        result=evaluate("NOMEN",{"gtin":G},ROW,{"policy":[]},m,Mock(),Mock(),{})
        self.assertFalse(result["gates"]["presentation_confirmed"]);self.assertEqual(result["status"],"pending_evidence")


class V4ResourceTests(unittest.TestCase):
    @patch("cloud_worker.research",return_value=PAGES[:1])
    def test_single_publisher_skips_model_and_image(self,_):
        m=Mock();web=Mock();gh=Mock()
        result=evaluate("VISUS",{"gtin":G},ROW,{"policy":[]},m,web,gh,{})
        self.assertEqual(result["blockers"],["insufficient_distinct_publishers"])
        self.assertEqual(result["evidence"],[]);self.assertTrue(result["research_observations"])
        m.ask.assert_not_called();web.image.assert_not_called();gh.get.assert_not_called()
    @patch("cloud_worker.research",return_value=PAGES)
    def test_first_pass_failure_preserves_observations(self,_):
        m=Mock();m.ask.side_effect=RuntimeError("Gemini HTTP 503")
        result=evaluate("NOMEN",{"gtin":G},ROW,{"policy":[]},m,Mock(),Mock(),{})
        self.assertEqual(result["blockers"],["model_unavailable"]);self.assertFalse(result["approved"])
        self.assertEqual(len(result["research_observations"]),2);self.assertEqual(result["evidence"],[])
    def test_oversize_model_request_is_not_billed(self):
        s=Mock();m=Gemini("synthetic",s)
        with self.assertRaisesRegex(RuntimeError,"text budget"):m.ask("test",{"data":"x"*MAX_REQUEST_TEXT_BYTES})
        self.assertEqual(m.calls,0);s.post.assert_not_called()
    def test_expired_ticket_is_not_billed(self):
        s=Mock();m=Gemini("synthetic",s);m.deadline=time.monotonic()-1
        with self.assertRaisesRegex(RuntimeError,"deadline"):m.ask("test",{})
        self.assertEqual(m.calls,0);s.post.assert_not_called()
    def test_public_web_deadline(self):
        w=PublicWeb();w.deadline=time.monotonic()-1
        with self.assertRaises(TimeoutError):w.fetch("https://example.org")
    @patch.dict(os.environ,{"CIVE_ALLOWED_DOMAINS":"example.org"})
    @patch("providers.socket.getaddrinfo")
    def test_off_list_never_resolves_dns(self,dns):
        with self.assertRaisesRegex(ValueError,"allowlist"):public_url("https://unapproved.example")
        dns.assert_not_called()
    @patch("providers.socket.getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",443))])
    def test_cloud_search_refuses_private_host(self,_):
        with self.assertRaisesRegex(ValueError,"non-public"):Search("https://example.org",public_only=True).query("fixture")
    def test_combination_drug_strengths(self):
        row={**ROW,"source_presentation":"10 mg/g + 0,443 mg/g CREM × 40 g"}
        self.assertTrue(title_checks("Verzenios 10 mg/g + 0,443 mg/g Creme 40 g",row)["dose_matches"])
        self.assertFalse(title_checks("Verzenios 10 mg/g Creme 40 g",row)["dose_matches"])
    def test_unrelated_publisher_not_corroboration(self):
        ev=[{"url":PAGES[0]["url"],"publisher_group":"a","fact":PAGES[0]["text"]},{"url":PAGES[1]["url"],"publisher_group":"b","fact":"Unrelated brand 99 mg"}]
        self.assertFalse(identity_proof(ev,ROW))
    @patch.dict(os.environ,{"CIVE_ALLOW_IMAGE_PROCESSING":"1"})
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    def test_peer_image_origin_separate_from_text(self,_):
        image="https://example.org/pack.jpg"
        origin={**PAGES[0],"images":[image]}
        web=Mock();web.page.return_value=origin
        independent=[PAGES[1]]
        result=peer_image_pages(independent,web,{"VISUS":{"image_reference":image,"evidence":[{"url":origin["url"]}]}},True)
        self.assertEqual(independent,[PAGES[1]]);self.assertEqual(result,[PAGES[1],origin])
    @patch.dict(os.environ,{"CIVE_ALLOW_IMAGE_PROCESSING":"1"})
    @patch("cloud_worker.original_url",side_effect=lambda u:u)
    def test_peer_origin_attempt_cap(self,_):
        web=Mock();web.page.side_effect=ValueError("fixture")
        peers={"VISUS":{"image_reference":"https://example.org/pack.jpg","evidence":[{"url":"https://example.org/"+str(i)} for i in range(10)]}}
        self.assertEqual(peer_image_pages([],web,peers,True),[]);self.assertEqual(web.page.call_count,3)
    def test_scope_requires_manifest_membership(self):
        gh=Mock()
        auth={"id":"CIVE-AUT-IMAGENS-20261206","campaign":CAMPAIGN,"status":"owner_attests_permission_obtained","scope":{"cohort_manifest":"manifest","manifest_sha":"x","gtins":[G]}}
        manifest={"campaign":CAMPAIGN,"source_sha":SOURCE_SHA,"groups":[{"products":[{"gtin":G}]}]}
        gh.get.side_effect=[{"body":auth},{"sha":"x","body":manifest}]
        self.assertTrue(owner_scope(gh,G))
        manifest["groups"]=[]
        gh.get.side_effect=[{"body":auth},{"sha":"x","body":manifest}]
        self.assertFalse(owner_scope(gh,G))


class V4CheckpointTests(unittest.TestCase):
    def fixture(self,role="NOMEN"):
        p={"role":role,"campaign":CAMPAIGN,"revisions":{k:"a"*40 for k in ("csv","protocol","criteria","decisions")}}
        t={"gtin":G,"ticket":"r0001","round":2,"attempt":1,"due":NOW,"source_line":12,
           "tasks":{role:{"status":"pending","ticket":"r0001"}}}
        ctx=checkpoint_context(p,t)
        key=hashlib.sha256(json.dumps(ctx,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
        path=f'catalog-engine/piloto-001/agentes/runtime-checkpoints/{role}/{G}/{ctx["ticket"]}/{key}/research.json'
        t["checkpoint"]={"stage":"not_started","path":path,"context_key":key,"ticket":ctx["ticket"]}
        return p,t
    def test_handoff_only_real_observations(self):
        p,t=self.fixture()
        result=pending_research(PAGES,ROW,"fixture")
        handoff=checkpoint_candidate(p,t,result)
        self.assertEqual(handoff["path"],t["checkpoint"]["path"])
        self.assertFalse(handoff["body"]["approved"]);self.assertEqual(handoff["body"]["stage"],"research")
        self.assertEqual(len(handoff["body"]["evidence"]),2)
        self.assertNotIn("gates",handoff["body"])
    def test_handoff_no_overwrite_and_no_empty(self):
        p,t=self.fixture()
        self.assertIsNone(checkpoint_candidate(p,t,{"evidence":[]}))
        t["checkpoint"]["stage"]="research_saved"
        self.assertIsNone(checkpoint_candidate(p,t,pending_research(PAGES,ROW,"fixture")))
    def test_handoff_binds_audit_round(self):
        p,t=self.fixture("VERITAS")
        self.assertEqual(checkpoint_candidate(p,t,pending_research(PAGES,ROW,"fixture"))["body"]["ticket"],"r0002")
        t["round"]=3
        with self.assertRaisesRegex(ValueError,"checkpoint context mismatch"):checkpoint_candidate(p,t,pending_research(PAGES,ROW,"fixture"))
    def test_checkpoint_key_matches_real_compiler_snapshot(self):
        # Actual inbox fixture retrieved from staging on 2026-12-10.
        p={"role":"VISUS","campaign":CAMPAIGN,"revisions":{"csv":"9b226f9038c1c6a14f40c2777661bb910ec05e9f","protocol":"a45b84913c21808b338e1550e6df4f8f7c3000f8","criteria":"25e989ffe04b6878a514804cccbbb66f93fbff38","decisions":"0a5c17bc58a6b905f5f355bfa1022c16a7d857bf"}}
        t={"gtin":"7896658002120","ticket":"r0001","due":"2026-12-03T20:23:22.147Z","attempt":1,"source_line":25,"tasks":{"NOMEN":{"ticket":"r0001","status":"pending","attempt":1,"previous":None},"VISUS":{"ticket":"r0001","status":"pending","attempt":1,"previous":None}},"last_audit":None}
        ctx=checkpoint_context(p,t)
        self.assertEqual(hashlib.sha256(json.dumps(ctx,ensure_ascii=False,separators=(",",":")).encode()).hexdigest(),"5a24bdc6cdf75e28f1a91b0ebbff3b0155f42d86b88cb4eef8b4833c846b10ae")
    def test_handoff_rejects_credentials(self):
        p,t=self.fixture()
        r={"evidence":[{"url":"https://user:password@example.org/page","publisher_group":"test","fact":"Verzenios 100 mg 30 comprimidos","observed_at":NOW}]}
        self.assertIsNone(checkpoint_candidate(p,t,r))

if __name__=="__main__":unittest.main()
