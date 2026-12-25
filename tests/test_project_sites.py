import importlib.util
import re
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "project_sites", Path(__file__).resolve().parent.parent / "deploy" / "project_sites.py"
)
sites = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sites)

RA, RB = "a" * 20, "b" * 20
A = RA + ".database.example.test"
B = RB + ".database.example.test"
GATE = ("k" * 43, "https://console.example.test")


class ProjectSites(unittest.TestCase):
    """The nginx file the server keeps for project addresses."""

    def test_a_project_address_comes_from_the_template(self):
        self.assertEqual(sites.host("https://{ref}.database.example.test", RA), A)

    def test_https_only_once_a_certificate_exists(self):
        text = sites.render([(A, 24000, RA), (B, 24003, RB)], {A})
        self.assertIn("server_name %s %s %s %s;" % (A, sites.studio_host(A, RA), B, sites.studio_host(B, RB)), text)
        self.assertEqual(text.count("listen 443 ssl;"), 2)
        self.assertIn("server_name %s;\n    listen 443 ssl;" % A, text)
        self.assertIn("proxy_pass http://127.0.0.1:24000;", text)
        self.assertNotIn("24003", text)
        self.assertIn("/.well-known/acme-challenge/", text)

    def test_only_application_paths_reach_the_gateway(self):
        text = sites.render([(A, 24000, RA)], {A})
        self.assertIn("location ~ ^/(rest|auth|storage|realtime|functions|graphql)/v1/ {", text)
        self.assertEqual(text.count("proxy_pass"), 1)
        self.assertIn("location / {\n        return 404;", text)
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", text)

    def test_studio_has_its_own_address_beside_the_projects(self):
        self.assertEqual(sites.studio_host(A, RA), RA + "-studio.database.example.test")
        text = sites.render([(A, 24000, RA)], {A}, GATE)
        self.assertIn("server_name %s %s;" % (A, sites.studio_host(A, RA)), text)
        api = text[text.index("server_name %s;" % A):text.index("server_name %s;" % sites.studio_host(A, RA))]
        # Uploaded files and functions are on the project's address: no
        # Studio, no sign-in check there.
        self.assertNotIn("auth_request", api)
        self.assertNotIn("velte-studio", api)
        self.assertIn("location / {\n        return 404;", api)
        self.assertEqual(text.count("ssl_certificate /etc/letsencrypt/live/%s/fullchain.pem;" % A), 2)

    def test_studio_is_behind_the_console(self):
        text = sites.render([(A, 24000, RA)], {A}, GATE)
        self.assertIn("location / {\n        auth_request /velte-studio/check;", text)
        self.assertIn("error_page 401 = @velte_sign_in;", text)
        self.assertIn("return 302 https://console.example.test/project?ref=%s;" % RA, text)
        self.assertIn("proxy_set_header X-Velte-Gate %s;" % GATE[0], text)
        self.assertIn("proxy_set_header X-Velte-Project %s;" % RA, text)
        self.assertIn("location = /velte-studio/check {\n        internal;", text)
        icons = text[text.index("location ~ ^/(favicon"):]
        icons = icons[:icons.index("}")]
        self.assertNotIn("auth_request", icons)
        self.assertIn("proxy_set_header Authorization $velte_studio;", text)
        self.assertEqual(text.count("map $http_origin $velte_origin {"), 1)
        self.assertIn("proxy_set_header Origin $velte_origin;", text)
        # Studio refuses anything that says it came through a proxy.
        studio = text[text.index("auth_request /velte-studio/check;"):]
        self.assertIn('proxy_set_header X-Forwarded-For "";', studio)
        self.assertIn("'home = \"https://console.example.test\";'", studio)
        # The API is still open to applications, with the caller's address.
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", text)

    def test_only_authenticated_studio_allows_the_console_to_frame_it(self):
        text = sites.render([(A, 24000, RA), (B, 24003, RB)], {A, B}, GATE)
        self.assertEqual(text.count("map $upstream_http_content_security_policy"), 1)
        self.assertIn("default $upstream_http_content_security_policy;", text)
        self.assertIn("frame-ancestors " + GATE[1] + '"', text)
        self.assertEqual(text.count("proxy_hide_header X-Frame-Options;"), 2)
        self.assertEqual(text.count("proxy_hide_header Content-Security-Policy;"), 2)
        self.assertIn("add_header Content-Security-Policy $velte_studio_extra_csp always;", text)
        self.assertNotIn("frame-ancestors *", text)
        for block in text.split("\nserver {")[1:]:
            self.assertEqual("add_header Content-Security-Policy" in block,
                             "auth_request /velte-studio/check;" in block)
            self.assertEqual("velte:ready" in block,
                             "auth_request /velte-studio/check;" in block)
        with self.assertRaises(ValueError):
            sites.render([(A, 24000, RA)], {A}, (GATE[0], "https://bad.test; *"))

    def test_only_studio_and_gateway_frame_directives_are_replaced(self):
        policy = re.compile(sites.STUDIO_FRAME_POLICIES, re.IGNORECASE)
        for value in (
            "frame-ancestors 'none';",
            "frame-ancestors 'self'",
            "frame-ancestors 'none';, frame-ancestors 'self'",
            "frame-ancestors 'self',FRAME-ANCESTORS 'none' ; ",
        ):
            self.assertIsNotNone(policy.fullmatch(value), value)
        for value in (
            "script-src 'self'; frame-ancestors 'none';",
            "frame-ancestors 'self'; object-src 'none'",
            "frame-ancestors 'self', default-src 'none'",
            "frame-ancestors https://elsewhere.example.test",
        ):
            self.assertIsNone(policy.fullmatch(value), value)

    def test_studio_filters_match_gateway_script_once(self):
        script = (sites.APP / "runtime/studio-brand.js").read_text(encoding="utf8")
        for before, after in sites.studio_filters(GATE[1]):
            self.assertEqual(script.lower().count(before.lower()), 1, before)
            script = script.replace(before, after)
        self.assertIn("velteShare(kept)", script)
        self.assertIn("velteReturn(moved(location.pathname))", script)
        self.assertIn('location.replace("/project/default/integrations")', script)

    def test_the_gate_needs_the_consoles_key(self):
        import os, tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"VELTE_PUBLIC_URL": "https://console.example.test/"}):
            self.assertIsNone(sites.gate(Path(tmp)))
            (Path(tmp) / "studio-gate.key").write_text("k" * 43 + "\n")
            self.assertEqual(sites.gate(Path(tmp)), GATE)
            (Path(tmp) / "studio-gate.key").write_text("x; return 200;")
            self.assertIsNone(sites.gate(Path(tmp)))

    def test_no_projects_no_file(self):
        self.assertEqual(sites.render([], set()), "")

    def test_only_real_references_are_served(self):
        self.assertTrue(sites.REF.fullmatch("ee7f754e446c67d324ef"))
        self.assertFalse(sites.REF.fullmatch("x; return 200; #aaaaa"))
