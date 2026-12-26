"""A project's sign-in settings, read and changed from the console.

The sign-in service itself is stood in for: what matters here is what Velte
writes into the project's two settings files, what it refuses to write, that
no secret is handed back, and that a service which does not start gets its
earlier files back."""

from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select
import yaml

from velte import runtime, signin
from velte.runtime import ProvisionError
from velte.store import Store, events, users
from velte.web import app_for


class Base(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.password = uuid4().hex
        self.store.add_user("owner@example.test", self.password, "Test", "owner")
        with self.store.db.connect() as con:
            self.owner = con.execute(select(users)).mappings().one()
        self.project = self.store.create(self.owner, "Trial", uuid4().hex)
        self.store.transition(self.project["id"], "ready", "Ready")
        self.project = dict(self.project) | {"state": "ready"}
        self.ref = self.project["ref"]
        self.path = runtime.directory(self.store.root, self.project)
        self.path.mkdir(parents=True)
        (self.path / "compose.yml").write_text(
            yaml.safe_dump(
                {
                    "services": {
                        "auth": {"image": "auth", "environment": {"A": "${SITE_URL}"}},
                        "db": {"image": "db"},
                    }
                }
            ),
            encoding="utf8",
        )
        (self.path / ".env").write_text(
            "\n".join(
                [
                    "ANON_KEY=a",
                    "DASHBOARD_USERNAME=velte",
                    "DASHBOARD_PASSWORD=p",
                    "SERVICE_ROLE_KEY=s",
                    "JWT_SECRET=secret",
                    "POSTGRES_PASSWORD=p",
                    "API_EXTERNAL_URL=http://127.0.0.1:24000/auth/v1",
                    "SITE_URL=http://127.0.0.1:24000",
                    "ADDITIONAL_REDIRECT_URLS=",
                    "JWT_EXPIRY=3600",
                    "DISABLE_SIGNUP=false",
                    "ENABLE_EMAIL_SIGNUP=true",
                    "ENABLE_EMAIL_AUTOCONFIRM=true",
                    "ENABLE_ANONYMOUS_USERS=false",
                    "# the template's stand-in mail server",
                    "SMTP_ADMIN_EMAIL=admin@example.com",
                    "SMTP_HOST=supabase-mail",
                    "SMTP_PORT=2500",
                    "SMTP_USER=fake_mail_user",
                    "SMTP_PASS=fake_mail_password",
                    "SMTP_SENDER_NAME=fake_sender",
                ]
            )
            + "\n",
            encoding="utf8",
        )
        self.started, self.broken = [], False

        def restart(path, project):
            self.started.append(
                ((path / ".env").read_text(encoding="utf8"), signin.own(path))
            )
            if self.broken and len(self.started) % 2:
                raise ProvisionError("The sign-in service did not start.")

        self.enterContext(patch.object(signin, "restart", restart))

    def env(self):
        return runtime.settings(self.path)

    def change(self, **wanted):
        answer, labels = signin.apply(self.store.root, self.project, wanted)
        return answer["values"], labels

    def refused(self, **wanted):
        with self.assertRaises(signin.SigninIssue) as caught:
            self.change(**wanted)
        return str(caught.exception)


class Values(Base):
    def test_additional_email_provider_and_session_options_round_trip(self):
        change = dict(otpExpiry=1800, otpLength=8, magicLink=False, currentPassword=True,
                      lowAalSeconds=900, notifyEmail=True, notifyEnrolled=True,
                      subjectReauth="Verify your account", smsPerHour=45, web3Per5=22)
        saved, _ = self.change(**change)
        self.assertEqual({k: saved[k] for k in change}, change)
        config = signin.own(self.path)
        self.assertEqual(config["GOTRUE_MAILER_OTP_LENGTH"], "8")
        self.assertEqual(config["GOTRUE_MAILER_NOTIFICATIONS_EMAIL_CHANGED_ENABLED"], "true")
        self.assertEqual(config["GOTRUE_SESSIONS_ALLOW_LOW_AAL"], "900s")
        self.change(lowAalSeconds=0)
        self.assertNotIn("GOTRUE_SESSIONS_ALLOW_LOW_AAL", signin.own(self.path))
        self.refused(otpLength=11)
        self.refused(otpExpiry=0)

    def test_mail_template_is_static_scoped_revocable_and_rolled_back(self):
        from velte.public import Public

        origin = "https://console.example.test"
        client = app_for(self.store, public_address=Public(origin, "console.example.test", 1)).test_client()
        key = "subjectRecovery"
        body = '<p>Use {{ .Token }} to continue.</p>'
        wanted = dict(template={"key": key, "body": body})
        self.refused(**wanted)
        with self.assertRaises(signin.SigninIssue):
            signin.apply(self.store.root, self.project, wanted, owner=False, template_origin=origin)
        self.assertEqual(set(signin.SUBJECTS), set(signin.MAIL_FIELDS))
        for bad in ("No recovery link", "{{ .Token }} {{ .Unknown }}",
                    "{{ .ConfirmationURL }} {{ .OldPhone }}", "{{ .Token }} {{ if .Email }}",
                    "x"*33000):
            with self.assertRaises(signin.SigninIssue):
                signin.apply(self.store.root, self.project, dict(template={"key": key, "body": bad}),
                             template_origin=origin)
        self.assertFalse(self.started)

        def save(html):
            signin.apply(self.store.root, self.project, dict(template={"key": key, "body": html}),
                         template_origin=origin)

        save(body)
        url = signin.own(self.path)["GOTRUE_MAILER_TEMPLATES_RECOVERY"]
        self.assertTrue(url.startswith(origin + "/auth-mail/" + self.ref + "/"))
        response = client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/plain")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.text, body)
        self.assertEqual(client.get(url.replace(key, "subjectInvite")).status_code, 404)
        self.assertEqual(client.get(url.replace(self.ref, "a"*20)).status_code, 404)
        self.assertEqual(client.get(url + "a").status_code, 404)
        self.assertEqual(signin.mail_editor(self.store.root, self.project, origin, False), {})
        self.started.clear()
        self.broken = True
        with self.assertRaises(signin.SigninIssue):
            save("Retry {{ .Token }}")
        self.assertEqual(client.get(url).text, body)
        self.broken = False
        save("New link {{ .ConfirmationURL }}")
        self.assertEqual(client.get(url).status_code, 404)
        save("")
        self.assertNotIn("GOTRUE_MAILER_TEMPLATES_RECOVERY", signin.own(self.path))
        self.assertFalse(signin.body_file(self.path, key).exists())

    def test_site_is_concrete_and_redirects_can_be_patterns(self):
        redirects = [
            "http://localhost:5188/account",
            "https://*.example.test/**",
            "com.example.app://callback",
        ]
        for url in ("https://*.example.test", "https://app.example.test/**"):
            with self.subTest(url=url):
                self.assertIn("wildcards", self.refused(siteUrl=url))
        for url in ("https://", "https:///reset", "http://:3000", "https://example.test:abc",
                    "https://example.test:99999", "http://localhost:"):
            with self.subTest(url=url):
                self.refused(siteUrl=url)
                self.refused(redirectUrls=[url])
        self.assertFalse(self.started)
        values, _ = self.change(redirectUrls=redirects)
        self.assertEqual(values["redirectUrls"], redirects)


    def test_a_new_project_reads_as_it_really_runs(self):
        values = signin.read(self.store.root, self.project)["values"]
        self.assertEqual(
            {k: values[k] for k in ("signups", "confirmEmail", "anonymous", "mail")},
            {"signups": True, "confirmEmail": False, "anonymous": False, "mail": False},
        )
        # The template's stand-in mail values are nobody's mail server.
        self.assertEqual(
            (values["mailHost"], values["mailFrom"], values["mailUser"]), ("", "", "")
        )
        self.assertFalse(values["hasMailPassword"])
        self.assertEqual(values["totp"], "enabled")
        self.assertFalse(values["limitByAddress"])
        self.assertEqual(values["passwordCharacters"], "any")

    def test_quoted_values_come_back_exactly(self):
        for text in ("plain-1", "two words", 'say "hi"', "it's", "pa$$ $HOME", "a\\b"):
            self.assertEqual(signin.bare(signin.quoted(text)), text)
        self.assertEqual(signin.quoted("http://localhost:3000/**"), "http://localhost:3000/**")
        self.assertEqual(signin.quoted("a $b"), '"a \\$b"')

    def test_changes_go_to_the_right_file_in_the_service_s_own_words(self):
        values, labels = self.change(
            signups=False, passwordLength=12, sessionSeconds=1800, totp="verify"
        )
        self.assertEqual(self.env()["DISABLE_SIGNUP"], "true")
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_PASSWORD_MIN_LENGTH"], "12")
        self.assertEqual(mine["GOTRUE_SESSIONS_TIMEBOX"], "1800s")
        self.assertEqual(mine["GOTRUE_MFA_TOTP_ENROLL_ENABLED"], "false")
        self.assertEqual(mine["GOTRUE_MFA_TOTP_VERIFY_ENABLED"], "true")
        self.assertEqual((values["signups"], values["sessionSeconds"]), (False, 1800))
        self.assertEqual(len(labels), 4)
        self.assertEqual(len(self.started), 1)
        # A limit of none is left out, since the service refuses a zero.
        self.change(sessionSeconds=0)
        self.assertNotIn("GOTRUE_SESSIONS_TIMEBOX", signin.own(self.path))

    def test_the_service_is_told_to_read_the_second_file_once(self):
        self.change(passwordLength=8)
        spec = yaml.safe_load((self.path / "compose.yml").read_text(encoding="utf8"))
        self.assertEqual(spec["services"]["auth"]["env_file"], ["auth.env"])
        self.assertNotIn("env_file", spec["services"]["db"])
        self.change(passwordLength=9)
        spec = yaml.safe_load((self.path / "compose.yml").read_text(encoding="utf8"))
        self.assertEqual(spec["services"]["auth"]["env_file"], ["auth.env"])

    def test_nothing_changed_restarts_nothing(self):
        values, labels = self.change(signups=True, passwordLength=6)
        self.assertEqual((labels, self.started), ([], []))
        self.assertFalse((self.path / "auth.env").exists())

    def test_other_lines_of_the_settings_file_are_kept(self):
        before = (self.path / ".env").read_text(encoding="utf8")
        self.change(siteUrl="http://localhost:3000", redirectUrls=["http://localhost:3000/**"])
        after = (self.path / ".env").read_text(encoding="utf8")
        self.assertIn("# the template's stand-in mail server", after)
        self.assertIn("JWT_SECRET=secret", after)
        self.assertEqual(self.env()["ADDITIONAL_REDIRECT_URLS"], "http://localhost:3000/**")
        self.assertEqual(len(after.splitlines()), len(before.splitlines()))

    def test_what_cannot_work_is_refused_and_nothing_is_written(self):
        before = (self.path / ".env").read_text(encoding="utf8")
        for wanted, said in (
            ({"passwordLength": 3}, "between 6 and 72"),
            ({"passwordLength": "12"}, "whole number"),
            ({"signups": "no"}, "on or off"),
            ({"siteUrl": ""}, "cannot be empty"),
            ({"siteUrl": "localhost:3000"}, "address such as"),
            ({"redirectUrls": ["http://a.example/ b"]}, "not an address"),
            ({"redirectUrls": ["http://a.example/$(x)"]}, "not an address"),
            ({"confirmEmail": True}, "needs a mail server"),
            ({"passkeys": True}, "application name"),
            ({"totp": "maybe"}, "authenticator apps"),
            ({"passwordCharacters": "emoji"}, "password requirements"),
            ({"somethingElse": 1}, "not a sign-in setting"),
            ({"mail": True}, "needs a host"),
            ({"mail": True, "mailHost": "smtp.example.com"}, "sender address"),
            ({"providers": {"github": {"enabled": True}}}, "client ID"),
            ({"providers": {"myspace": {"enabled": True}}}, "not one Velte sets up"),
        ):
            with self.subTest(wanted=wanted):
                self.assertIn(said, self.refused(**wanted))
        self.assertEqual((self.path / ".env").read_text(encoding="utf8"), before)
        self.assertFalse((self.path / "auth.env").exists())
        self.assertEqual(self.started, [])

    def test_a_passkey_origin_must_be_on_the_passkey_domain(self):
        wanted = dict(passkeys=True, passkeyName="App", passkeyDomain="example.com")
        self.assertIn(
            "not on example.com",
            self.refused(**wanted, passkeyOrigins=["https://example.org"]),
        )
        values, _ = self.change(
            **wanted, passkeyOrigins=["https://example.com", "https://app.example.com"]
        )
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_PASSKEY_ENABLED"], "true")
        self.assertEqual(mine["GOTRUE_WEBAUTHN_RP_ID"], "example.com")
        self.assertEqual(
            mine["GOTRUE_WEBAUTHN_RP_ORIGINS"],
            "https://example.com,https://app.example.com",
        )


class Mail(Base):
    def on(self, **more):
        return self.change(
            mail=True,
            mailHost="smtp.example.com",
            mailFrom="hello@example.com",
            **more,
        )

    def test_turning_mail_on_carries_nothing_of_the_stand_in_over(self):
        values, _ = self.on()
        env = self.env()
        self.assertEqual(env["SMTP_HOST"], "smtp.example.com")
        self.assertEqual(env["SMTP_PORT"], "587")
        self.assertEqual((env["SMTP_USER"], env["SMTP_PASS"]), ("", ""))
        self.assertEqual(signin.bare(env["SMTP_SENDER_NAME"]), "")
        self.assertTrue(values["mail"])
        self.assertFalse(values["hasMailPassword"])

    def test_the_password_is_written_but_never_handed_back(self):
        secret = 'pa$$ "w0rd" it\'s'
        values, labels = self.on(mailUser="mailer", mailPassword=secret, mailName="A & B")
        self.assertEqual(signin.bare(self.env()["SMTP_PASS"]), secret)
        self.assertEqual(signin.bare(self.env()["SMTP_SENDER_NAME"]), "A & B")
        self.assertTrue(values["hasMailPassword"])
        told = signin.read(self.store.root, self.project)
        self.assertNotIn("w0rd", str(told))
        self.assertNotIn("w0rd", " ".join(labels))
        # Saving something else keeps it.
        self.change(mailName="Other")
        self.assertEqual(signin.bare(self.env()["SMTP_PASS"]), secret)

    def test_confirmation_needs_mail_and_mail_cannot_go_while_it_is_on(self):
        self.on(confirmEmail=True)
        self.assertEqual(self.env()["ENABLE_EMAIL_AUTOCONFIRM"], "false")
        self.assertIn("needs a mail server", self.refused(mail=False))
        values, _ = self.change(mail=False, confirmEmail=False)
        self.assertEqual(self.env()["SMTP_HOST"], "supabase-mail")
        self.assertEqual(self.env()["SMTP_PASS"], "")
        self.assertEqual((values["mail"], values["mailHost"]), (False, ""))

    def test_mail_fields_are_ignored_while_mail_stays_off(self):
        values, labels = self.change(mail=False, mailHost="smtp.example.com")
        self.assertEqual((labels, self.started), ([], []))


class Providers(Base):
    def test_a_provider_gets_its_callback_and_keeps_its_secret_private(self):
        values, labels = self.change(
            providers={"github": {"enabled": True, "clientId": "abc", "secret": "s$1"}}
        )
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_EXTERNAL_GITHUB_ENABLED"], "true")
        self.assertEqual(mine["GOTRUE_EXTERNAL_GITHUB_CLIENT_ID"], "abc")
        self.assertEqual(mine["GOTRUE_EXTERNAL_GITHUB_SECRET"], "s$1")
        self.assertEqual(
            mine["GOTRUE_EXTERNAL_GITHUB_REDIRECT_URI"],
            "http://127.0.0.1:24000/auth/v1/callback",
        )
        self.assertEqual(
            values["providers"]["github"],
            {"enabled": True, "clientId": "abc", "hasSecret": True},
        )
        self.assertEqual(labels, ["GitHub sign-in"])
        told = signin.read(self.store.root, self.project)
        self.assertNotIn("s$1", str(told))
        self.assertEqual(told["callback"], "http://127.0.0.1:24000/auth/v1/callback")
        self.assertEqual(told["providers"][0], ["google", "Google"])

    def test_turning_one_off_keeps_what_was_entered_and_emptying_it_forgets(self):
        self.change(providers={"github": {"enabled": True, "clientId": "abc", "secret": "s"}})
        values, _ = self.change(providers={"github": {"enabled": False}})
        mine = signin.own(self.path)
        self.assertNotIn("GOTRUE_EXTERNAL_GITHUB_ENABLED", mine)
        self.assertNotIn("GOTRUE_EXTERNAL_GITHUB_REDIRECT_URI", mine)
        self.assertTrue(values["providers"]["github"]["hasSecret"])
        values, _ = self.change(providers={"github": {"clientId": ""}})
        self.assertNotIn("GOTRUE_EXTERNAL_GITHUB_SECRET", signin.own(self.path))
        self.assertFalse(values["providers"]["github"]["hasSecret"])


class Protection(Base):
    def test_captcha_needs_its_secret_and_keeps_it_private(self):
        self.assertIn("needs the secret key", self.refused(captcha=True))
        self.assertIn("hCaptcha or Turnstile", self.refused(captchaProvider="recaptcha"))
        self.assertFalse((self.path / "auth.env").exists())
        values, labels = self.change(
            captcha=True, captchaProvider="turnstile", captchaSecret="0x-trial-secret"
        )
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_SECURITY_CAPTCHA_ENABLED"], "true")
        self.assertEqual(mine["GOTRUE_SECURITY_CAPTCHA_PROVIDER"], "turnstile")
        self.assertEqual(mine["GOTRUE_SECURITY_CAPTCHA_SECRET"], "0x-trial-secret")
        self.assertTrue(values["hasCaptchaSecret"])
        self.assertNotIn("0x-trial-secret", repr(values) + repr(labels))
        # Off, the provider and its secret are remembered for next time.
        values, _ = self.change(captcha=False)
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_SECURITY_CAPTCHA_ENABLED"], "false")
        self.assertEqual(mine["GOTRUE_SECURITY_CAPTCHA_PROVIDER"], "turnstile")
        self.assertEqual((values["captcha"], values["hasCaptchaSecret"]), (False, True))

    def test_leaked_passwords_the_audit_trail_and_the_limits(self):
        values = signin.read(self.store.root, self.project)["values"]
        self.assertEqual(
            (values["leakedPasswords"], values["auditLogs"], values["requestSeconds"]),
            (False, True, 10),
        )
        self.assertEqual(values["dbConnections"], 0)
        self.change(leakedPasswords=True, auditLogs=False, requestSeconds=15, dbConnections=3)
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_PASSWORD_HIBP_ENABLED"], "true")
        self.assertEqual(mine["GOTRUE_AUDIT_LOG_DISABLE_POSTGRES"], "true")
        self.assertEqual(mine["GOTRUE_API_MAX_REQUEST_DURATION"], "15s")
        self.assertEqual(mine["GOTRUE_DB_MAX_POOL_SIZE"], "3")
        # No limit is the setting left out.
        self.change(dbConnections=0, auditLogs=True)
        mine = signin.own(self.path)
        self.assertNotIn("GOTRUE_DB_MAX_POOL_SIZE", mine)
        self.assertEqual(mine["GOTRUE_AUDIT_LOG_DISABLE_POSTGRES"], "false")
        for wrong in ({"requestSeconds": 0}, {"requestSeconds": 121}, {"dbConnections": 201}):
            self.refused(**wrong)

    def test_the_oauth_server_and_the_addresses_it_answers_at(self):
        told = signin.read(self.store.root, self.project)
        self.assertEqual(
            told["oauth"]["discovery"],
            "http://127.0.0.1:24000/auth/v1/.well-known/oauth-authorization-server",
        )
        self.assertEqual(told["oauth"]["token"], "http://127.0.0.1:24000/auth/v1/oauth/token")
        self.assertEqual(told["hooks"], list(signin.HOOKS))
        self.assertIn("needs the OAuth server", self.refused(oauthDynamic=True))
        self.assertIn("path", self.refused(oauthServer=True, oauthConsentPath="consent"))
        self.assertFalse((self.path / "auth.env").exists())
        values, _ = self.change(oauthServer=True, oauthDynamic=True)
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_OAUTH_SERVER_ENABLED"], "true")
        self.assertEqual(mine["GOTRUE_OAUTH_SERVER_ALLOW_DYNAMIC_REGISTRATION"], "true")
        # The page people are sent to is written out, so it is the one shown.
        self.assertEqual(mine["GOTRUE_OAUTH_SERVER_AUTHORIZATION_PATH"], "/oauth/consent")
        self.assertIn("needs the OAuth server", self.refused(oauthServer=False))


class Hooks(Base):
    FUNCTION = "pg-functions://postgres/public/add_plan"

    def setUp(self):
        super().setUp()
        self.found, self.asked = "ok", []

        def function_state(path, project, schema, name):
            self.asked.append((schema, name))
            return self.found

        self.enterContext(patch.object(signin, "function_state", function_state))

    def hook(self, key="customAccessToken", **change):
        return {"hooks": {key: change}}

    def test_a_function_hook_is_checked_in_the_database_before_it_is_saved(self):
        self.assertIn("needs something to call", self.refused(**self.hook(enabled=True)))
        self.assertIn(
            "function in this project's database",
            self.refused(**self.hook(enabled=True, uri="ftp://example.com/x")),
        )
        self.assertIn("not a hook", self.refused(hooks={"sendSms": {"enabled": True}}))
        self.found = "missing"
        said = self.refused(**self.hook(enabled=True, uri=self.FUNCTION))
        self.assertIn("has no function public.add_plan(event jsonb)", said)
        self.found = "function"
        said = self.refused(**self.hook(enabled=True, uri=self.FUNCTION))
        self.assertIn("not allowed to call public.add_plan", said)
        # A refusal leaves the files as they were, and starts nothing.
        self.assertFalse((self.path / "auth.env").exists())
        self.assertEqual(self.started, [])
        self.found = "ok"
        values, labels = self.change(**self.hook(enabled=True, uri=self.FUNCTION))
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_HOOK_CUSTOM_ACCESS_TOKEN_ENABLED"], "true")
        self.assertEqual(mine["GOTRUE_HOOK_CUSTOM_ACCESS_TOKEN_URI"], self.FUNCTION)
        self.assertEqual(
            values["hooks"]["customAccessToken"],
            {"enabled": True, "uri": self.FUNCTION, "hasSecret": False},
        )
        self.assertEqual(labels, ["customize access token hook"])
        self.assertEqual(self.asked[-1], ("public", "add_plan"))
        # A hook that is already on is not asked about again by another change.
        asked = len(self.asked)
        self.change(passwordLength=9)
        self.assertEqual(len(self.asked), asked)
        # Off, it keeps what it calls and leaves nothing switched on.
        self.change(**self.hook(enabled=False))
        mine = signin.own(self.path)
        self.assertNotIn("GOTRUE_HOOK_CUSTOM_ACCESS_TOKEN_ENABLED", mine)
        self.assertEqual(mine["GOTRUE_HOOK_CUSTOM_ACCESS_TOKEN_URI"], self.FUNCTION)

    def test_a_web_hook_needs_a_well_formed_secret_that_is_never_handed_back(self):
        address = "https://hooks.example.com/before-user"
        secret = "v1,whsec_" + "QUJD" * 11
        key = "beforeUserCreated"
        self.assertIn("needs a secret", self.refused(**self.hook(key, enabled=True, uri=address)))
        said = self.refused(**self.hook(key, enabled=True, uri=address, secret="hunter2"))
        self.assertIn("v1,whsec_", said)
        self.assertFalse((self.path / "auth.env").exists())
        values, labels = self.change(**self.hook(key, enabled=True, uri=address, secret=secret))
        mine = signin.own(self.path)
        self.assertEqual(mine["GOTRUE_HOOK_BEFORE_USER_CREATED_SECRETS"], secret)
        self.assertEqual(mine["GOTRUE_HOOK_BEFORE_USER_CREATED_URI"], address)
        self.assertTrue(values["hooks"][key]["hasSecret"])
        self.assertNotIn(secret, repr(values) + repr(labels))
        # The database is not asked about an address on the web.
        self.assertEqual(self.asked, [])
        # Calling a function instead forgets the secret, which it has no use for.
        values, _ = self.change(**self.hook(key, uri=self.FUNCTION))
        self.assertNotIn("GOTRUE_HOOK_BEFORE_USER_CREATED_SECRETS", signin.own(self.path))
        self.assertFalse(values["hooks"][key]["hasSecret"])


class Failing(Base):
    def test_a_service_that_does_not_start_gets_its_earlier_files_back(self):
        self.change(passwordLength=8)
        files = [".env", "auth.env", "compose.yml"]
        before = [(self.path / f).read_bytes() for f in files]
        self.started.clear()
        self.broken = True
        said = self.refused(passwordLength=20, signups=False)
        self.assertIn("earlier ones are back in place", said)
        self.assertEqual([(self.path / f).read_bytes() for f in files], before)
        # Started once with the new settings, then again with the earlier ones.
        self.assertEqual(len(self.started), 2)
        self.assertEqual(self.started[0][1]["GOTRUE_PASSWORD_MIN_LENGTH"], "20")
        self.assertEqual(self.started[1][1]["GOTRUE_PASSWORD_MIN_LENGTH"], "8")

    def test_a_first_change_that_fails_leaves_no_second_file(self):
        self.broken = True
        self.refused(passwordLength=20)
        self.assertFalse((self.path / "auth.env").exists())
        spec = yaml.safe_load((self.path / "compose.yml").read_text(encoding="utf8"))
        self.assertNotIn("env_file", spec["services"]["auth"])


class Routes(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        self.client = self.sign_in("owner@example.test", self.password)

    def sign_in(self, email, password):
        client = self.app.test_client()
        answer = client.post(
            "/api/login",
            json={"email": email, "password": password},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        client.csrf = client.get("/api/session").get_json()["csrf"]
        return client

    def post(self, values, client=None):
        client = client or self.client
        return client.post(
            f"/api/projects/{self.ref}/authentication",
            json={"values": values},
            headers={"X-CSRF-Token": client.csrf, "Origin": "http://localhost"},
        )

    def history(self):
        with self.store.db.connect() as con:
            return list(con.scalars(select(events.c.message).order_by(events.c.id)))

    def test_reading_needs_a_sign_in_and_gives_no_secret(self):
        address = f"/api/projects/{self.ref}/authentication"
        self.assertEqual(self.app.test_client().get(address).status_code, 401)
        self.post({"mail": True, "mailHost": "smtp.example.com",
                   "mailFrom": "a@example.com", "mailPassword": "hunter2-secret"})
        told = self.client.get(address)
        self.assertEqual(told.status_code, 200)
        self.assertNotIn("hunter2-secret", told.get_data(as_text=True))
        self.assertTrue(told.get_json()["values"]["hasMailPassword"])

    def test_a_change_is_saved_and_written_to_the_activity_without_values(self):
        answer = self.post({"signups": False, "mail": True, "mailHost": "smtp.example.com",
                            "mailFrom": "a@example.com", "mailPassword": "hunter2-secret"})
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        self.assertFalse(answer.get_json()["values"]["signups"])
        line = self.history()[-1]
        self.assertTrue(line.startswith("Authentication settings changed: "))
        self.assertIn("new sign-ups", line)
        self.assertNotIn("hunter2", line)

    def test_a_refusal_says_why_and_logs_nothing(self):
        before = self.history()
        answer = self.post({"confirmEmail": True})
        self.assertEqual(answer.status_code, 400)
        self.assertIn("mail server", answer.get_json()["error"])
        self.assertEqual(self.history(), before)

    def test_viewers_and_strangers_cannot_change_and_paused_projects_wait(self):
        viewer_password = uuid4().hex
        self.store.add_user("viewer@example.test", viewer_password, "Test", "viewer")
        viewer = self.sign_in("viewer@example.test", viewer_password)
        self.assertEqual(self.post({"signups": False}, viewer).status_code, 403)
        self.assertEqual(self.env()["DISABLE_SIGNUP"], "false")
        other = self.app.test_client()
        self.assertIn(
            other.post(f"/api/projects/{self.ref}/authentication", json={}).status_code,
            (401, 403),
        )
        self.store.transition(self.project["id"], "paused", "Paused")
        answer = self.post({"signups": False})
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(self.started, [])
