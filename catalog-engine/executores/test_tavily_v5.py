import os,unittest,json
from unittest.mock import patch,Mock
from tavily_v5 import TavilySearch,normalize,ENDPOINT
class Tests(unittest.TestCase):
    def setUp(self):
        TavilySearch.reset()
        p=patch.dict(os.environ,{"TAVILY_API_KEY":"fixture-not-a-key","CIVE_TAVILY_QUOTA_REVIEWED":"1","CIVE_TAVILY_MAX_REQUESTS":"2"})
        p.start();self.addCleanup(p.stop)
    def test_provenance(self):
        d=normalize({"results":[{"url":"https://store.invalid/p","images":[{"url":"https://store.invalid/photo.jpg"}]}],"images":[{"url":"https://other.invalid/unlinked.jpg"}]})
        self.assertEqual(d["images"],[{"url":"https://store.invalid/p","img_src":"https://store.invalid/photo.jpg"}]);self.assertEqual(d["unlinked_image_count"],1)
    def test_no_fabricated_link(self):
        d=normalize({"results":[{"url":"https://store.invalid/p"}],"images":[{"url":"https://other.invalid/photo.jpg"}]})
        self.assertEqual(d["images"],[])
    def test_invalid_urls(self):
        self.assertEqual(normalize({"results":[{"url":"http://invalid.test"},{"url":"https://user:pass@invalid.test"}]})["pages"],[])
    @patch("tavily_v5.requests.Session")
    def test_one_basic_request_cached(self,S):
        session=S.return_value.__enter__.return_value;r=session.post.return_value.__enter__.return_value;r.status_code=200
        r.iter_content.return_value=[json.dumps({"results":[{"url":"https://store.invalid/p","images":[{"url":"https://store.invalid/photo.jpg"}]}],"usage":{"credits":1}}).encode()]
        self.assertTrue(TavilySearch.query("fixture"));self.assertTrue(TavilySearch.query("fixture",True));self.assertEqual(session.post.call_count,1)
        args,kw=session.post.call_args;self.assertEqual(args[0],ENDPOINT);self.assertFalse(kw["allow_redirects"]);self.assertEqual(kw["json"]["search_depth"],"basic");self.assertFalse(kw["json"]["auto_parameters"]);self.assertEqual(TavilySearch.credits,1)
    @patch("tavily_v5.requests.Session")
    def test_quota_stop(self,S):
        s=S.return_value.__enter__.return_value;s.post.return_value.__enter__.return_value.status_code=432
        with self.assertRaises(ValueError):TavilySearch.fetch("a")
        with self.assertRaisesRegex(ValueError,"quota stop"):TavilySearch.fetch("b")
        self.assertEqual(s.post.call_count,1)
    def test_cap(self):
        TavilySearch.attempts=2
        with self.assertRaisesRegex(ValueError,"budget"):TavilySearch.fetch("a")
    def test_operator_review(self):
        with patch.dict(os.environ,{"CIVE_TAVILY_QUOTA_REVIEWED":"0"}):
            with self.assertRaisesRegex(ValueError,"quota review"):TavilySearch.fetch("a")

    @patch("tavily_v5.requests.Session")
    def test_targeted_cache_is_separate_and_budget_shared(self,S):
        s=S.return_value.__enter__.return_value;r=s.post.return_value.__enter__.return_value;r.status_code=200
        r.iter_content.return_value=[json.dumps({"results":[{"url":"https://store.invalid/p"}],"usage":{"credits":1}}).encode()]
        TavilySearch.query("fixture",include_domains=["store.invalid"])
        TavilySearch.query("fixture",True,include_domains=["store.invalid"])
        TavilySearch.query("fixture",include_domains=["other.invalid"])
        self.assertEqual(s.post.call_count,2)
        self.assertEqual(s.post.call_args_list[0].kwargs["json"]["include_domains"],["store.invalid"])
        self.assertEqual(s.post.call_args_list[1].kwargs["json"]["include_domains"],["other.invalid"])
        self.assertEqual(TavilySearch.credits,2)
        with self.assertRaisesRegex(ValueError,"budget"):TavilySearch.query("new")
    def test_invalid_filter(self):
        with self.assertRaisesRegex(ValueError,"domain filter"):TavilySearch.fetch("fixture",include_domains=["https://private.invalid"])
        self.assertEqual(TavilySearch.attempts,0)

if __name__=="__main__":unittest.main()
