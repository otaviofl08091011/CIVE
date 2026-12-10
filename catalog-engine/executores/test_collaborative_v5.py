import io,unittest
from PIL import Image
from collaborative_v5 import canonical_gtin,intake,reduce_contribution,digest,TITLE_KEYS,PHOTO_KEYS,prepare_image
G="7896382708480";GT=canonical_gtin(G);TITLE="Synthetic approved title";SUB="fixture-submission";SHA="a"*64
def photo():
    b=io.BytesIO();Image.new("RGB",(80,60),"white").save(b,"PNG");return b.getvalue()
def ev(prefix):
    return [{"publisher_group":prefix+"1","fact":"literal first synthetic fact","url":"https://a.invalid","observed_at":"2026-12-10"},{"publisher_group":prefix+"2","fact":"literal second synthetic fact","url":"https://b.invalid","observed_at":"2026-12-10"}]
def reports(t):
    b={"gtin":t["gtin"],"submission_id":SUB,"title":TITLE}
    n={**b,"role":"NOMEN","gates":dict.fromkeys(TITLE_KEYS,True),"evidence":ev("n")} if not t["approved_title"] else None
    v={**b,"role":"VISUS","photo_sha256":t["photo_sha256"],"gates":dict.fromkeys(PHOTO_KEYS,True)} if t["photo"] else None
    a={**b,"role":"VERITAS","gates":dict.fromkeys(TITLE_KEYS+PHOTO_KEYS,True),"photo_sha256":t["photo_sha256"],"evidence":ev("a"),"nomen_digest":digest(n) if n else None,"visus_digest":digest(v) if v else None}
    return n,v,a
def existing(photo_sha=None):return {"gtin":GT,"approved":True,"title":TITLE,"photo_sha256":photo_sha,"version":1}
class Tests(unittest.TestCase):
    def test_gtin_normalization(self):
        self.assertEqual(canonical_gtin(G),GT);self.assertEqual(canonical_gtin(GT),GT)
        self.assertEqual(canonical_gtin("96385074"),"00000096385074")
        self.assertEqual(canonical_gtin("036000291452"),"00036000291452")
        for bad in ("00000000","123","7896382708481",7896382708480):self.assertRaises(ValueError,canonical_gtin,bad)
    def test_any_gtin_outside_cmed(self):
        self.assertEqual(intake("96385074","new product",None,None,SUB)["gtin"],"00000096385074")
    def test_title_required(self):self.assertRaises(ValueError,intake,G,None,photo(),None,SUB)
    def test_photo_cannot_replace(self):self.assertRaises(PermissionError,intake,G,None,photo(),existing(SHA),SUB)
    def test_title_cannot_replace(self):self.assertRaises(PermissionError,intake,G,"new name",None,existing(),SUB)
    def test_existing_missing_photo(self):
        t=intake(G,None,photo(),existing(),SUB);n,v,a=reports(t)
        r=reduce_contribution(t,existing(),n,v,a);self.assertEqual(r["status"],"ready_for_atomic_publish");self.assertEqual(r["title"],TITLE)
    def test_new_complete(self):
        t=intake(G,"raw title",photo(),None,SUB);r=reduce_contribution(t,None,*reports(t))
        self.assertEqual(r["status"],"ready_for_atomic_publish");self.assertEqual(r["title"],TITLE);self.assertEqual(r["photo_sha256"],t["photo_sha256"])
    def test_no_title_even_with_photo(self):
        t=intake(G,"raw title",photo(),None,SUB);n,v,a=reports(t)
        self.assertEqual(reduce_contribution(t,None,None,v,a)["owner"],"NOMEN")
    def test_no_photo_requires_024(self):
        t=intake(G,"raw title",None,None,SUB);self.assertEqual(reduce_contribution(t,None,*reports(t))["reason"],"photo_or_verified_024_required")
    def test_verified_024(self):
        t=intake(G,"raw title",None,None,SUB);r=reduce_contribution(t,None,*reports(t),verified_024={"gtin":GT,"eligible":True,"rounds":5,"sites":3,"history_digest":SHA})
        self.assertEqual(r["status"],"ready_for_atomic_publish");self.assertEqual(r["photo_status"],"awaiting_customer_photo");self.assertFalse(r["automatic_search"])
    def test_024_four_cycles_rejected(self):
        t=intake(G,"raw title",None,None,SUB);r=reduce_contribution(t,None,*reports(t),verified_024={"gtin":GT,"eligible":True,"rounds":4,"sites":3,"history_digest":SHA})
        self.assertEqual(r["status"],"pending")
    def test_concurrency(self):
        t=intake(G,None,photo(),existing(),SUB);self.assertEqual(reduce_contribution(t,{**existing(SHA),"version":2},*reports(t))["status"],"stale")
    def test_privacy_condition_and_identity(self):
        t=intake(G,None,photo(),existing(),SUB)
        for k in ("privacy_safe","adequate_condition","identity_confirmed","recognizable","inspected"):
            n,v,a=reports(t);v["gates"][k]=False;a["visus_digest"]=digest(v)
            self.assertEqual(reduce_contribution(t,existing(),n,v,a)["status"],"pending")
    def test_wrong_asset(self):
        t=intake(G,None,photo(),existing(),SUB);n,v,a=reports(t);a["photo_sha256"]=SHA
        self.assertEqual(reduce_contribution(t,existing(),n,v,a)["status"],"pending")
    def test_no_independent_audit(self):
        t=intake(G,"raw title",photo(),None,SUB);n,v,a=reports(t);a["evidence"]=n["evidence"]
        self.assertEqual(reduce_contribution(t,None,n,v,a)["reason"],"overlapping_sources")
    def test_wrong_submission(self):
        t=intake(G,"raw title",photo(),None,SUB);n,v,a=reports(t);a["submission_id"]="another-submission"
        self.assertEqual(reduce_contribution(t,None,n,v,a)["owner"],"VERITAS")
    def test_sanitized_photo(self):
        im=prepare_image(photo());self.assertEqual(im["mime"],"image/jpeg");self.assertEqual(len(im["sha256"]),64)
        self.assertRaises(Exception,prepare_image,b"not a photo")
if __name__=="__main__":unittest.main()
