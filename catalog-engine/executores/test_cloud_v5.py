"""No external calls: exercise V5 actual adapter contracts with synthetic data."""
import os, unittest, time
from unittest.mock import Mock,patch
from cloud_v5 import StagingGitHub, batch_path, execute_role, run_veritas, run_visus, nexus, ROOT, BRANCH, generic_candidate, seed_urls
G="7896382708480";T={"gtin":G,"round":2,"peer_report_revision":{"NOMEN":{"sha":"a"*40},"VISUS":{"sha":"b"*40}}}
class Integration(unittest.TestCase):
    def test_known_generic_candidate(self):
        self.assertTrue(generic_candidate("https://cdn.sara.com.br/tempProductMedia/brace_tarja_vermelha_380_712_50.webp"))
        self.assertTrue(generic_candidate("https://back.apppharma.com.br/public/imagem/tarja_vermelha.png"))
        self.assertFalse(generic_candidate("https://example.invalid/product-specific.webp"))
    def test_source_manifest_without_search(self):
        gh=Mock()
        self.assertTrue(seed_urls({"gtin":"7894916503761","tasks":{}},"VISUS",gh))
        gh.read_ref.assert_not_called()
    def test_batch_identity_stable(self):
        self.assertEqual(batch_path(T),batch_path(dict(reversed(list(T.items())))))
        self.assertNotEqual(batch_path(T),batch_path({**T,"round":3}))
    def test_writes_require_explicit_opt_in(self):
        gh=StagingGitHub("fixture")
        with patch.dict(os.environ,{"CIVE_WRITE":"0","CIVE_V5_STAGING":"1"}):
            with self.assertRaises(PermissionError):gh.create("forbidden",{})
    def test_queue_write_forbidden(self):
        gh=StagingGitHub("fixture");gh.get=Mock()
        with patch.dict(os.environ,{"CIVE_WRITE":"1","CIVE_V5_STAGING":"1"}):
            with self.assertRaises(ValueError):gh.create(ROOT+"/fila-v2.json",{"role":"VERITAS"})
        gh.get.assert_not_called()
    @patch("cloud_v5.current")
    @patch("cloud_v5.v4.Gemini")
    def test_existing_batch_no_model_call(self,model,current):
        gh=Mock();gh.get.return_value={"body":{}}
        self.assertTrue(execute_role(gh,"VERITAS",T,{}, {},time.monotonic()+300))
        model.assert_not_called();gh.create.assert_not_called()
    @patch("cloud_v5.v4.research",return_value=[])
    def test_missing_independent_sources_does_not_reject_peers(self,_):
        gh=Mock();gh.read_ref.side_effect=[{"gtin":G,"role":"NOMEN"},{"gtin":G,"role":"VISUS"}]
        self.assertIsNone(run_veritas(gh,T,{},[],Mock(),Mock()))
        gh.create.assert_not_called()
    @patch("cloud_v5.packet")
    @patch("cloud_v5.load_controls")
    def test_nexus_rejects_already_approved(self,load,packet):
        load.return_value={"queue":{"body":{"items":{G:{"approved":True,"state":"resolvido","audit_round":1,"last_audit":{"path":"a","sha":"b"*40}}}}}}
        gh=Mock();gh.read_ref.return_value={"batch_ref":{"path":"decisoes/batch-test.json","sha":"c"*40}}
        gh.get.return_value=None
        with self.assertRaisesRegex(ValueError,"already approved"):nexus(gh,{},G,60)

class DispatchFreshness(unittest.TestCase):
    def fixture(self):
        from datetime import datetime,timezone,timedelta
        import cloud_worker as v4
        from cloud_v5 import packet
        old=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
        gtin=G;path=ROOT+"/ciclos/"+G+"/VISUS/r0002.json"
        t={"gtin":gtin,"due":old,"ticket":"r0002","attempt":2,"report_path":path}
        controls={k:{"sha":str(i)*40,"body":{}} for i,k in enumerate(v4.CONTROL,1)}
        controls["queue"]["body"]={"items":{G:{"due":old,"state":"correcao_visus","approved":False,"tasks":{"VISUS":{"status":"pending","ticket":"r0002","attempt":2}}}}}
        controls["dispatch"]["body"]={"worklist":{"VISUS":[t.copy()]}}
        p={"campaign":v4.CAMPAIGN,"role":"VISUS","policy_status":"matched","generated_at":old,"revisions":{**{k:c["sha"] for k,c in controls.items()},"csv":v4.SOURCE_SHA},"tasks":[t],"policy":[{"case_id":"CIVE-PROVAO-"+str(i).zfill(3)} for i in range(21,27)]}
        gh=Mock();gh.get.return_value={"body":p}
        return v4,packet,gh,p,controls
    def test_old_but_current_v5_packet(self):
        v4,packet,gh,p,c=self.fixture()
        self.assertEqual(packet(gh,"VISUS",c,{G:{}})[1],p["tasks"])
        with self.assertRaisesRegex(ValueError,"stale dispatch"):v4.validate_packet(p,"VISUS",c,{G:{}})
    def test_old_packet_changed_revision_rejected(self):
        _,packet,gh,p,c=self.fixture();c["queue"]["sha"]="f"*40
        with self.assertRaisesRegex(ValueError,"stale control queue"):packet(gh,"VISUS",c,{G:{}})
    def test_old_packet_changed_ticket_rejected(self):
        _,packet,gh,p,c=self.fixture();c["queue"]["body"]["items"][G]["tasks"]["VISUS"]["attempt"]=3
        with self.assertRaisesRegex(ValueError,"stale ticket"):packet(gh,"VISUS",c,{G:{}})
    def test_future_packet_rejected(self):
        from datetime import datetime,timezone,timedelta
        _,packet,gh,p,c=self.fixture();p["generated_at"]=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        with self.assertRaisesRegex(ValueError,"stale dispatch"):packet(gh,"VISUS",c,{G:{}})
    @patch("cloud_v5.time.sleep")
    @patch("cloud_v5.v4.log")
    @patch("cloud_v5.packet",side_effect=ValueError("stale control queue"))
    @patch("cloud_v5.load_controls")
    def test_fail_fast_invalid_controls(self,load,p,log,sleep):
        load.return_value={"queue":{"body":{"items":{G:{"approved":False}}}}}
        self.assertFalse(nexus(Mock(),{G:{}},G,900))
        self.assertEqual(p.call_count,3);self.assertEqual(sleep.call_count,2)
        self.assertEqual(log.call_args.kwargs["reason"],"stale control queue")

if __name__=="__main__":unittest.main()
