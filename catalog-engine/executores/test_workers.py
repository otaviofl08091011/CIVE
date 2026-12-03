import base64, json, unittest
from pathlib import Path
from unittest.mock import Mock, patch
from providers import anchored_evidence, exact_gtin, distinct_sources, rights_for
from worker import Worker, GitHub, valid_gtin, new_path, safe_title, role_gates, parse_source, N_KEYS, V_KEYS, VISUAL, ROOT

G="7896382708466"
ROW={"gtin":G,"brand":"VERZENIOS","manufacturer":"ELI LILLY","registration":"1126001990034","source_presentation":"100 MG COM REV X 30","raw_title":"VERZENIOS 100 MG","title_candidate":"Medicamento Verzenios 100 mg 30 comprimidos revestidos","expiry_policy":"required"}
PAGES=[{"url":"https://example.org/a","publisher_group":"example.org","text":"Synthetic example EAN "+G+" Verzenios 100 mg 30 tablets.","observed_at":"2026-12-03"},{"url":"https://example.net/b","publisher_group":"example.net","text":"Synthetic second source: Verzenios 100 mg 30 coated tablets.","observed_at":"2026-12-03"}]
EV=[{"source":0,"quote":"EAN "+G+" Verzenios 100 mg 30 tablets."},{"source":1,"quote":"Verzenios 100 mg 30 coated tablets."}]
class Tests(unittest.TestCase):
    def test_snapshot(self):
        path=Path(__file__).resolve().parent.parent/"piloto-001/cmed-candidatos.csv"
        self.assertEqual(len(parse_source(path.read_bytes())),1000)
    def test_wrong_snapshot(self): self.assertRaises(ValueError,parse_source,b"not the pinned source")
    def test_gtin(self):
        self.assertTrue(valid_gtin(G));self.assertFalse(valid_gtin(G[:-1]+"7"));self.assertFalse(valid_gtin("abc"))
    def test_paths(self):
        self.assertEqual(new_path(G,"VISUS","r0002"),ROOT+"/ciclos/"+G+"/VISUS/r0002.json")
        for role,ticket in [("VERITAS","r0001"),("NOMEN","../main"),("VISUS","legacy")]:
            self.assertRaises(ValueError,new_path,G,role,ticket)
    def test_evidence_hallucination(self):
        e=anchored_evidence({"evidence":EV+[{"source":0,"quote":"This is a fabricated assertion."},{"source":99,"quote":"Wrong source reference."}]},PAGES)
        self.assertEqual(len(e),2);self.assertTrue(exact_gtin(G,PAGES,e));self.assertTrue(distinct_sources(e))
    def test_repeated_feed_not_independent(self):
        self.assertFalse(distinct_sources([{"publisher_group":"x","fact":"same"},{"publisher_group":"y","fact":"same"}]))
    def test_title_brand(self):
        self.assertFalse(safe_title("Medicamento Orencia 100 mg",ROW))
        self.assertTrue(safe_title("Medicamento Verzenios 100 mg",ROW))
    def test_no_title_without_evidence(self):
        self.assertFalse(any(role_gates("NOMEN",{k:True for k in N_KEYS},[],PAGES,ROW,title=ROW["title_candidate"]).values()))
    def test_missing_rights(self):
        e=anchored_evidence({"evidence":EV},PAGES);g=role_gates("VISUS",{"identity_confirmed":True,"inspected":True},e,PAGES,ROW,image={"width":600,"height":600},visual={k:True for k in VISUAL})
        self.assertFalse(g["rights_verified"]);self.assertTrue(g["actual_visual_inspection"])
    def test_small_image(self):
        e=anchored_evidence({"evidence":EV},PAGES);g=role_gates("VISUS",{"identity_confirmed":True,"inspected":True},e,PAGES,ROW,image={"width":499,"height":800},visual={k:True for k in VISUAL})
        self.assertFalse(g["dimensions_verified"])
    def test_license_exact_checksum(self):
        registry={"images":{"https://example.org/image.jpg":{"image_sha256":"a","reviewed":True,"permission":"synthetic","proof":"synthetic proof of rights","source_url":"https://example.org/license"}}}
        web=Mock();web.page.return_value={"text":"synthetic proof of rights"}
        self.assertIsNone(rights_for("https://example.org/image.jpg","b",registry,web))
        self.assertIsNotNone(rights_for("https://example.org/image.jpg","a",registry,web))
        web.page.return_value={"text":"no proof"};self.assertIsNone(rights_for("https://example.org/image.jpg","a",registry,web))
    def test_git_write_scope(self):
        gh=GitHub("synthetic");gh.get=Mock()
        for p in ["index.html",ROOT+"/fila-v2.json",ROOT+"/ciclos/"+G+"/VERITAS/r0001.json"]:
            self.assertRaises(ValueError,gh.create,p,{})
        gh.get.assert_not_called()
    def test_existing_report_not_overwritten(self):
        gh=GitHub("synthetic");gh.get=Mock(return_value={"sha":"a","body":{}});gh.s.put=Mock()
        self.assertFalse(gh.create(new_path(G,"NOMEN","r0001"),{}));gh.s.put.assert_not_called()
    def test_nomen_real_shaped_mock(self):
        gh=Mock();gh.source.return_value={G:ROW};model=Mock();model.ask.return_value={**{k:True for k in N_KEYS},"proposed_title":ROW["title_candidate"],"evidence":EV,"reason":"synthetic"}
        w=Worker("NOMEN",gh,Mock(),model,Mock(),{});w.research=Mock(return_value=PAGES)
        result=w.nomen({"gtin":G,"ticket":"r0001","attempt":1},ROW,[])
        self.assertEqual(result["status"],"candidate_confirmed");self.assertFalse(result["approved"]);self.assertEqual(len(result["evidence"]),2)
    def test_visus_no_image_no_approval(self):
        gh=Mock();gh.source.return_value={G:ROW};search=Mock();search.query.return_value=[]
        w=Worker("VISUS",gh,search,Mock(),Mock(),{});w.research=Mock(return_value=PAGES)
        result=w.visus({"gtin":G,"ticket":"r0001","attempt":1},ROW,[])
        self.assertEqual(result["status"],"pending_evidence");self.assertFalse(result["approved"]);self.assertFalse(any(result["quality_gate"].values()))
    def test_audit_missing_independent_evidence(self):
        gh=Mock();gh.source.return_value={G:ROW};gh.read_ref.return_value={"evidence":[]};model=Mock()
        w=Worker("VERITAS",gh,Mock(),model,Mock(),{});w.research=Mock(return_value=[])
        self.assertIsNone(w.audit({"gtin":G,"round":1,"peer_report_revision":{"NOMEN":{},"VISUS":{}}},ROW));model.ask.assert_not_called()
if __name__=="__main__": unittest.main(verbosity=2)
