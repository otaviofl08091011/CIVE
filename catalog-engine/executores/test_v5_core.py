import unittest
from v5_core import authorization,select_candidates,verified_receipt,completion_priority,image_queries
G="7896382708480";SHA="a"*64;ORIGIN="https://example.invalid/product";URL="https://example.invalid/image.jpg";BRANCH="catalogo-cerebro-v5"
D={"id":"CIVE-PROVAO-023","scope":"global_catalog_staging","status":"owner_attests_permission_obtained"}
P={"url":ORIGIN,"text":"synthetic product page"}
class Tests(unittest.TestCase):
    def auth(self,**kwargs):
        return authorization(**{**dict(gtin=G,url=URL,origin=ORIGIN,sha=SHA,declaration=D,page=P,branch=BRANCH),**kwargs})
    def test_global_auth(self):
        self.assertEqual(self.auth()["permission"],"owner_attested_permission_obtained")
        self.assertFalse(self.auth()["independent_license_verified"])
    def test_bad_gtin(self):self.assertIsNone(self.auth(gtin="123"))
    def test_wrong_branch(self):self.assertIsNone(self.auth(branch="main"))
    def test_missing_declaration(self):self.assertIsNone(self.auth(declaration={}))
    def test_known_restriction(self):self.assertIsNone(self.auth(page={"url":ORIGIN,"text":"Reprodução proibida"}))
    def test_origin_mismatch(self):self.assertIsNone(self.auth(page={"url":URL}))
    def test_bad_hash(self):self.assertIsNone(self.auth(sha="x"))
    def test_no_credential_urls(self):self.assertIsNone(self.auth(url="https://user:pass@example.invalid/a"))
    def test_second_valid_image(self):
        cs=[{"url":URL+str(i),"origin":ORIGIN} for i in range(3)]
        def acquire(c):return P,{"sha256":str(cs.index(c))*64}
        def inspect(c,p,a):return dict(inspected=True,identity_confirmed=c==cs[1],recognizable=True,evidence_ok=True)
        r=select_candidates(cs,acquire,inspect,lambda c,p,a:self.auth(url=c["url"],sha=a["sha256"]))
        self.assertEqual(r["candidate"],cs[1]);self.assertEqual(len(r["attempts"]),2)
    def test_uninspected_never_selected(self):
        r=select_candidates([{"url":URL,"origin":ORIGIN}],lambda c:(P,{"sha256":SHA}),lambda *a:dict(inspected=False,identity_confirmed=True,recognizable=True,evidence_ok=True),lambda *a:self.auth())
        self.assertIsNone(r["candidate"])
    def test_no_evidence_never_selected(self):
        r=select_candidates([{"url":URL,"origin":ORIGIN}],lambda c:(P,{"sha256":SHA}),lambda *a:dict(inspected=True,identity_confirmed=True,recognizable=True,evidence_ok=False),lambda *a:self.auth())
        self.assertIsNone(r["candidate"])
    def test_receipt(self):
        audit={"path":"fixture","sha":"b"*40};item={"state":"resolvido","approved":True,"audit_round":2,"last_audit":audit}
        receipt={"batch_sha":"c"*40,"applied":[{"gtin":G,"approved":True,"state":"resolvido","audit":audit}]}
        self.assertTrue(verified_receipt(item,receipt,G,2,"c"*40))
        self.assertFalse(verified_receipt(item,receipt,G,2,"d"*40))
        self.assertFalse(verified_receipt({**item,"approved":False},receipt,G,2,"c"*40))
        self.assertFalse(verified_receipt(item,{"batch_sha":"c"*40,"applied":[]},G,2,"c"*40))
    def test_query_variants(self):
        self.assertEqual(len(image_queries(dict(gtin=G,brand="Example",source_presentation="10 mg 20",registration="R",manufacturer="M"))),6)
    def test_priority(self):
        t={"due":"2026-12-10","source_line":1,"retry":False}
        a={"tasks":{"NOMEN":{"status":"confirmed"},"VISUS":{"status":"pending"}}};b={"tasks":{"NOMEN":{"status":"pending"},"VISUS":{"status":"pending"}}}
        self.assertLess(completion_priority(a,t),completion_priority(b,t))
if __name__=="__main__":unittest.main()
