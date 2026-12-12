import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main, mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pc24x7_dev_native_locator_renew as m

class RenewTests(TestCase):
    def test_publication_uses_only_the_qualified_tunnel(self):
        url = "https://native-test.trycloudflare.com"
        pub = SimpleNamespace(healthy_urls=lambda: [url])
        sent = []
        pub.main = lambda: sent.extend(pub.healthy_urls()) or 0
        self.assertEqual(m.publish_checked(pub, url), 0)
        self.assertEqual(sent, [url])

    def test_no_empty_or_different_url_sent_after_health_race(self):
        for urls in ([], ["https://wrong.trycloudflare.com"]):
            pub = SimpleNamespace(healthy_urls=lambda: urls)
            sent = []
            pub.main = lambda: sent.extend(pub.healthy_urls()) or 0
            with self.assertRaises(m.Blocked):
                m.publish_checked(pub, "https://right.trycloudflare.com")
            self.assertEqual(sent, [])
            self.assertEqual(pub.healthy_urls(), urls)

    def test_wrong_host_does_not_read_state(self):
        with mock.patch.dict(m.os.environ, {"COMPUTERNAME": "OTHER"}):
            with self.assertRaisesRegex(m.Blocked, "wrong_host"):
                m.run(Path("."), Path("node"), "EXPECTED-HOST")

    def test_url_never_accepts_subdomain_escape_or_path(self):
        for url in ("https://t.trycloudflare.com.evil.test",
                    "https://t.trycloudflare.com/a",
                    "https://user@t.trycloudflare.com"):
            self.assertIsNone(m.URL_RE.fullmatch(url))

    def test_readback_verifies_binding_and_ttl(self):
        url = "https://native-test.trycloudflare.com"
        for issued, expiry, selected in ((100,1000,url),(99,999,url),(100,1001,url),
                                         (100,1000,"https://different.trycloudflare.com")):
            encoded = m.json.dumps({"issued_at":issued,"expires_at":expiry,"selected_url":selected})
            with mock.patch.object(m.subprocess,"run",return_value=SimpleNamespace(returncode=0,stdout=encoded)):
                if (issued,expiry,selected) == (100,1000,url):
                    self.assertEqual(m.readback(Path("node"),Path("resolver"),url,100,1000)["issued_at"], 100)
                else:
                    with self.assertRaises(m.Blocked):
                        m.readback(Path("node"),Path("resolver"),url,100,1000)

    def test_unauthorized_route_must_stay_protected(self):
        class Reply:
            def __init__(self, status): self.status=status
            def __enter__(self): return self
            def __exit__(self,*args): return False
        opener=mock.Mock()
        opener.open.side_effect=lambda req,timeout: Reply(200 if "/owners" in req.full_url else m.ROUTES[req.selector])
        with mock.patch.object(m,"build_opener",return_value=opener):
            self.assertFalse(m.ready("https://native-test.trycloudflare.com"))

if __name__ == "__main__":
    main()
