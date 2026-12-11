import os,time,unittest
from unittest.mock import Mock,patch
from adaptive_v5 import AdaptiveGemini,Budget,BASE,FLASH
from providers import Search
from cloud_worker import Gemini
class TestAdaptive(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"CIVE_GEMINI_MODEL":BASE,"CIVE_ESCALATION_MODEL":FLASH,"CIVE_ALLOW_ESCALATION":"1","CIVE_QUOTA_REVIEWED":"1"})
        self.env.start();self.addCleanup(self.env.stop);Search.reset_execution()
    def test_cap_shared(self):
        b=Budget(2)
        def call(self,*a,**kw):
            self.calls+=1;self.usage["totalTokenCount"]+=10;return {}
        with patch.object(Gemini,"call",call):
            for i in range(2):AdaptiveGemini("fake",b).call([],"")
            self.assertEqual(b.calls,2);self.assertEqual(b.usage_by_model[BASE]["totalTokenCount"],20)
            with self.assertRaisesRegex(RuntimeError,"budget"):AdaptiveGemini("fake",b).call([],"")
    def test_quota_stops(self):
        b=Budget()
        def call(self,*a,**kw):self.calls+=1;raise RuntimeError("Gemini HTTP 429")
        with patch.object(Gemini,"call",call):
            with self.assertRaises(RuntimeError):AdaptiveGemini("fake",b).call([],"")
            with self.assertRaisesRegex(RuntimeError,"quota_stop"):AdaptiveGemini("fake",b).call([],"")
    def test_no_escalation_without_evidence(self):
        m=AdaptiveGemini("fake",Budget())
        self.assertFalse(m.can_escalate("NOMEN",{},{"gtin":"7894916503761","brand":"Aglucose"},[],None))
    def test_escalation_once_with_evidence(self):
        m=AdaptiveGemini("fake",Budget())
        row={"gtin":"7894916503761","brand":"Aglucose"}
        pages=[{"publisher_group":"a","text":"Aglucose 7894916503761"},{"publisher_group":"b","text":"Aglucose"}]
        self.assertTrue(m.can_escalate("NOMEN",{},row,pages,None));m.escalate("fixture")
        self.assertEqual(m.model,FLASH);self.assertFalse(m.can_escalate("NOMEN",{},row,pages,None))
    def test_no_escalation_unrecognizable_image(self):
        m=AdaptiveGemini("fake",Budget())
        row={"gtin":"7894916503761","brand":"Aglucose"}
        pages=[{"publisher_group":"a","text":"Aglucose 7894916503761"},{"publisher_group":"b","text":"Aglucose"}]
        self.assertFalse(m.can_escalate("VISUS",{"recognizable":False},row,pages,{"b64":"fixture"}))
    def test_quota_review_required(self):
        with patch.dict(os.environ,{"CIVE_QUOTA_REVIEWED":"0"}):
            self.assertFalse(AdaptiveGemini("fake",Budget()).enabled)
    @patch("providers.socket.getaddrinfo",return_value=[(None,None,None,None,("8.8.8.8",443))])
    @patch("providers.requests.Session")
    def test_auth_token_not_sent_to_other_host(self,session,dns):
        with patch.dict(os.environ,{"CIVE_SEARCH_AUTH":"cloud_run","CIVE_SEARCH_URL":"https://cive-search-test.run.app"}):
            with self.assertRaisesRegex(ValueError,"audience"):Search("https://other.example",True).query("fixture")
        session.return_value.__enter__.return_value.get.assert_not_called()
    @patch("providers.socket.getaddrinfo",return_value=[(None,None,None,None,("8.8.8.8",443))])
    @patch("providers.requests.Session")
    def test_authenticated_search_and_cache(self,session,dns):
        s=session.return_value.__enter__.return_value
        tok=Mock(status_code=200,text="abc.def.ghi")
        response=Mock(status_code=200);response.iter_content.return_value=[b'{"results":[{"url":"https://example.invalid/p"}]}']
        ctx=Mock();ctx.__enter__=Mock(return_value=response);ctx.__exit__=Mock(return_value=False)
        s.get.side_effect=[tok,ctx]
        url="https://cive-search-test.run.app"
        with patch.dict(os.environ,{"CIVE_SEARCH_AUTH":"cloud_run","CIVE_SEARCH_URL":url}):
            self.assertEqual(Search(url,True).query("fixture"),Search(url,True).query("fixture"))
        self.assertEqual(s.get.call_count,2);self.assertEqual(s.get.call_args_list[1].kwargs["headers"]["Authorization"],"Bearer abc.def.ghi");self.assertFalse(s.get.call_args_list[1].kwargs["allow_redirects"])
    def test_search_cap(self):
        Search._requests=12
        with patch.dict(os.environ,{"CIVE_SEARCH_AUTH":"cloud_run"}):
            with self.assertRaisesRegex(ValueError,"budget"):Search("https://fixture.run.app",True).query("fixture")

    def test_flash_generation_budget_and_low_thinking(self):
        m=AdaptiveGemini("fake",Budget());m.escalate("fixture")
        self.assertEqual(m.generation_config(),{"maxOutputTokens":6144,"thinkingConfig":{"thinkingLevel":"LOW","includeThoughts":False}})
        m.model=m.base_model
        self.assertEqual(m.generation_config()["maxOutputTokens"],2048)
    def test_actual_payload_and_truncated_recovery(self):
        from cloud_worker import ModelResponseError
        s=Mock();first=Mock(status_code=200);second=Mock(status_code=200)
        first.json.return_value={"candidates":[{"finishReason":"MAX_TOKENS","content":{"parts":[{"text":'{"ok":'}]}}],"usageMetadata":{"thoughtsTokenCount":6000,"candidatesTokenCount":10,"totalTokenCount":7000}}
        second.json.return_value={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":'{"ok":true}'}]}}],"usageMetadata":{"thoughtsTokenCount":200,"candidatesTokenCount":10,"totalTokenCount":1000}}
        s.post.side_effect=[first,second]
        b=Budget(2);m=AdaptiveGemini("fake",b,s);m.escalate("fixture")
        self.assertEqual(m.ask("test",{}),{"ok":True})
        cfg=[c.kwargs["json"]["generationConfig"] for c in s.post.call_args_list]
        self.assertEqual([x["maxOutputTokens"] for x in cfg],[6144,8192])
        self.assertTrue(all(x["thinkingConfig"]["thinkingLevel"]=="LOW" for x in cfg))
        self.assertEqual(b.calls,2);self.assertEqual(b.usage_by_model[FLASH]["thoughtsTokenCount"],6200)
        self.assertTrue(m.format_retry_used);self.assertEqual(m.flash_output_cap,6144)
    def test_truncated_without_budget_fails_closed(self):
        from cloud_worker import ModelResponseError
        s=Mock();s.post.return_value.status_code=200
        s.post.return_value.json.return_value={"candidates":[{"finishReason":"MAX_TOKENS","content":{"parts":[{"text":'{"ok":true}'}]}}]}
        b=Budget(1);m=AdaptiveGemini("fake",b,s);m.escalate("fixture")
        with self.assertRaisesRegex(ModelResponseError,"response_max_tokens"):m.ask("test",{})
        self.assertEqual(s.post.call_count,1)
    def test_safety_response_is_not_retried(self):
        from cloud_worker import ModelResponseError
        s=Mock();s.post.return_value.status_code=200
        s.post.return_value.json.return_value={"candidates":[{"finishReason":"SAFETY"}]}
        m=AdaptiveGemini("fake",Budget(),s);m.escalate("fixture")
        with self.assertRaisesRegex(ModelResponseError,"response_not_complete"):m.ask("test",{})
        self.assertEqual(s.post.call_count,1)
    def test_repeat_truncation_stays_unresolved(self):
        from cloud_worker import ModelResponseError
        s=Mock();s.post.return_value.status_code=200
        s.post.return_value.json.return_value={"candidates":[{"finishReason":"MAX_TOKENS"}]}
        m=AdaptiveGemini("fake",Budget(),s);m.escalate("fixture")
        with self.assertRaisesRegex(ModelResponseError,"response_max_tokens"):m.ask("test",{})
        self.assertEqual(s.post.call_count,2)

if __name__=="__main__":unittest.main()
