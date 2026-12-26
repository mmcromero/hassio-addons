"""Arrival evidence covers early refusals without logging request data."""
import unittest
import hashlib,hmac,json,time
import test_http as contracts


class WebhookArrival(unittest.TestCase):
    def setUp(self):
        self.fixture=contracts.HTTPContractTests();self.fixture.setUp()
        self.server=contracts.server

    def tearDown(self):self.fixture.tearDown()

    def test_signed_request_records_arrival_before_acceptance(self):
        with self.assertLogs(self.server.LOGGER,level='INFO') as logged:
            self.assertEqual(self.fixture.post_event()[0],200)
        self.assertIn(f'Meta webhook request: version={self.server.APP_VERSION} exact_path=True length=in_range signature_present=True',logged.output[0])
        self.assertIn('Meta webhook accepted:',logged.output[1])
        text=' '.join(logged.output)
        for private in ('customer-1','business-1','"oi"','test-meta-app-secret','sha256='):
            self.assertNotIn(private,text)

    def test_operational_receipt_counts_signed_direct_other_before_tests_policy(self):
        self.assertEqual(self.fixture.post_event()[0],200)
        def event(mid,recipient="business-1",echo=False):
            return {"sender":{"id":"99999999"},"recipient":{"id":recipient},
                    "timestamp":int(time.time()*1000),"message":{"mid":mid,"is_echo":echo,"attachments":[{"type":"image","payload":{"url":"PRIVATE"}}]}}
        payload={"object":"instagram","entry":[{"id":"business-1","messaging":[event("m2"),event("m2"),event("m3","other"),event("m4",echo=True)]}]}
        raw=json.dumps(payload).encode()
        signature="sha256="+hmac.new(self.fixture.config["meta_app_secret"].encode(),raw,hashlib.sha256).hexdigest()
        hdr={"X-Hub-Signature-256":signature,"Content-Type":"application/json"}
        self.assertEqual(self.fixture.request("/webhook/instagram","POST",raw,hdr)[0],200)
        self.assertEqual(self.fixture.request("/webhook/instagram","POST",raw,hdr)[0],200)
        self.assertEqual(self.fixture.request("/webhook/instagram","POST",raw,{**hdr,"X-Hub-Signature-256":"sha256="+"0"*64})[0],403)
        with self.server.database() as conn:
            self.assertEqual(dict(conn.execute("SELECT kind,count(*) FROM atendimento_metric_event GROUP BY kind")),{"text":1,"other":1})
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM inbound").fetchone()[0],1)
            self.assertNotIn("PRIVATE",str(conn.execute("SELECT * FROM atendimento_metric_event").fetchall()))

    def test_zero_length_is_observed_even_without_hmac_processing(self):
        with self.assertLogs(self.server.LOGGER,level='INFO') as logged:
            self.assertEqual(self.fixture.request('/webhook/instagram','POST',b'')[0],413)
        self.assertEqual(len(logged.output),1)
        self.assertIn('length=out_of_range signature_present=False',logged.output[0])

    def test_query_route_refusal_is_observed_without_logging_query(self):
        with self.assertLogs(self.server.LOGGER,level='INFO') as logged:
            self.assertEqual(self.fixture.request('/webhook/instagram?secret=PRIVATE_QUERY','POST',b'PRIVATE_BODY',
                {'X-Hub-Signature-256':'PRIVATE_SIGNATURE','Cookie':'PRIVATE_COOKIE'})[0],404)
        text=' '.join(logged.output)
        self.assertIn('exact_path=False',text)
        self.assertNotIn('PRIVATE',text)
        self.assertNotIn('secret=',text)

    def test_unrelated_post_does_not_claim_webhook_arrival(self):
        with self.assertNoLogs(self.server.LOGGER,level='INFO'):
            self.assertEqual(self.fixture.request('/not-webhook','POST',b'PRIVATE')[0],404)
