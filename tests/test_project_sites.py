import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "project_sites", Path(__file__).resolve().parent.parent / "deploy" / "project_sites.py"
)
sites = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sites)

A = "aaaaaaaaaaaaaaaaaaaa.api.example.test"
B = "bbbbbbbbbbbbbbbbbbbb.api.example.test"


class ProjectSites(unittest.TestCase):
    """The nginx file the server keeps for project addresses."""

    def test_a_project_address_comes_from_the_template(self):
        self.assertEqual(sites.host("https://{ref}.api.example.test", "a" * 20), A)

    def test_https_only_once_a_certificate_exists(self):
        text = sites.render([(A, 24000), (B, 24003)], {A})
        self.assertIn("server_name %s %s;" % (A, B), text)
        self.assertEqual(text.count("listen 443 ssl;"), 1)
        self.assertIn("server_name %s;\n    ssl_certificate /etc/letsencrypt/live/%s/" % (A, A), text)
        self.assertIn("proxy_pass http://127.0.0.1:24000;", text)
        self.assertNotIn("24003", text)
        self.assertIn("/.well-known/acme-challenge/", text)

    def test_only_application_paths_reach_the_gateway(self):
        text = sites.render([(A, 24000)], {A})
        self.assertIn("location ~ ^/(rest|auth|storage|realtime|functions|graphql)/v1/ {", text)
        self.assertEqual(text.count("proxy_pass"), 1)
        self.assertIn("location / {\n        return 404;", text)
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", text)

    def test_no_projects_no_file(self):
        self.assertEqual(sites.render([], set()), "")

    def test_only_real_references_are_served(self):
        self.assertTrue(sites.REF.fullmatch("ee7f754e446c67d324ef"))
        self.assertFalse(sites.REF.fullmatch("x; return 200; #aaaaa"))
