import unittest
from universal_http import profile, PORT
from ssh_start import COMMAND_ALLOWLIST, RESTRICTED_DISABLED

class NativeHTTPTests(unittest.TestCase):
    def test_restricted_native_profile(self):
        key = "k"*43
        args, env = profile("100.91.192.102", key)
        self.assertNotIn(key, args)
        self.assertEqual(env["MCP_SSH_HTTP_TOKEN"], key)
        self.assertIn("--disable-stdio", args)
        self.assertIn("--enable-http", args)
        self.assertEqual(args[args.index("--http-port")+1], str(PORT))
        self.assertEqual(args[args.index("--host-allowlist")+1], "100.91.192.102/32")
        self.assertEqual(args[args.index("--command-allowlist")+1],COMMAND_ALLOWLIST)
        self.assertEqual(args[args.index("--disable-tools")+1],",".join(RESTRICTED_DISABLED))
        self.assertNotIn("--enable-sudo", args)
        self.assertNotIn("--enable-terminal", args)
        self.assertNotIn("tunnel-client", " ".join(args))
    def test_reject_empty_or_bad_credential(self):
        for k in ("", "x"*42, "x"*43+"\n", " "*43):
            with self.assertRaises(ValueError): profile("100.91.192.102",k)
    def test_reject_bad_host(self):
        with self.assertRaises(ValueError): profile("0.0.0.0/0", "k"*43)

    def test_admin_http_no_openai_transport(self):
        key="k"*43
        args, env=profile("100.91.192.102",key,True)
        self.assertIn("--enable-http",args)
        self.assertIn("--disable-stdio",args)
        self.assertIn("--enable-sudo",args)
        self.assertEqual(args[args.index("--command-allowlist")+1],"(?s).*")
        self.assertNotIn(key,args)
        self.assertNotIn("tunnel-client"," ".join(args))
