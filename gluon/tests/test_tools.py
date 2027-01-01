#!/bin/python
# -*- coding: utf-8 -*-

"""
    Unit tests for gluon.tools
"""
import base64
import datetime
import io
import json
import os
import shutil
import smtplib
import ssl
import sys
import tempfile
import time
import unittest
from unittest import mock

DEFAULT_URI = os.getenv("DB", "sqlite:memory")

from pydal.objects import Table
from pydal.utils import utcnow

from gluon import H3, SPAN, TABLE, TD, TR, URL, A, current, tools
from gluon.dal import DAL, Field
from gluon.globals import Request, Response, Session
from gluon.http import HTTP
from gluon.languages import TranslatorFactory
from gluon.storage import Storage
from gluon.tools import (Auth, Crud, Expose, Mail, Recaptcha2, Wiki, csv_safe,
                         csv_safe_text, prettydate, prevent_open_redirect)

IS_IMAP = "imap" in DEFAULT_URI


class TestMail(unittest.TestCase):
    """
    Test the Mail class.
    """

    class Message(object):
        def __init__(self, sender, to, payload):
            self.sender = sender
            self.to = to
            self.payload = payload
            self._parsed_payload = None

        @property
        def parsed_payload(self):
            if self._parsed_payload is None:
                import email

                self._parsed_payload = email.message_from_string(self.payload)
            return self._parsed_payload

    class DummySMTP(object):
        """
        Dummy smtp server

        NOTE: Test methods should take care of always leaving inbox and users empty when they finish.
        """

        inbox = []
        users = {}

        last = None

        def __init__(self, address, port, **kwargs):
            self.address = address
            self.port = port
            self.has_quit = False
            self.tls = False
            self.tls_context = None
            self.init_kwargs = kwargs
            TestMail.DummySMTP.last = self

        def login(self, username, password):
            if username not in self.users or self.users[username] != password:
                raise smtplib.SMTPAuthenticationError(535, b"Authentication failed")
            self.username = username
            self.password = password

        def sendmail(self, sender, to, payload):
            self.inbox.append(TestMail.Message(sender, to, payload))

        def quit(self):
            self.has_quit = True

        def ehlo(self, hostname=None):
            pass

        def starttls(self, *args, **kwargs):
            self.tls = True
            # Mail.send now hands a context in. Record it instead of dropping
            # it: without the parameter this raised a TypeError, which
            # Mail.send swallows, so every test here would have gone silently
            # false rather than failing.
            self.tls_context = kwargs.get("context")
            TestMail.DummySMTP.last = self

    def setUp(self):
        self.original_SMTP = smtplib.SMTP
        self.original_SMTP_SSL = smtplib.SMTP_SSL
        smtplib.SMTP = TestMail.DummySMTP
        smtplib.SMTP_SSL = TestMail.DummySMTP

    def tearDown(self):
        smtplib.SMTP = self.original_SMTP
        smtplib.SMTP_SSL = self.original_SMTP_SSL

    def test_hello_world(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                # If reply_to is omitted, then mail.settings.sender is used
                reply_to="us@example.com",
                message="world",
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertEqual(message.sender, mail.settings.sender)
        self.assertEqual(message.to, ["somebody@example.com"])
        header = "To: somebody@example.com\nReply-To: us@example.com\nSubject: hello\n"
        self.assertTrue(header in message.payload)
        self.assertTrue(message.payload.endswith("world"))

    def test_failed_login(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.login = "username:password"
        self.assertFalse(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                # If reply_to is omitted, then mail.settings.sender is used
                reply_to="us@example.com",
                message="world",
            )
        )

    def test_login(self):
        TestMail.DummySMTP.users["username"] = "password"
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.login = "username:password"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                # If reply_to is omitted, then mail.settings.sender is used
                reply_to="us@example.com",
                message="world",
            )
        )
        del TestMail.DummySMTP.users["username"]
        TestMail.DummySMTP.inbox.pop()

    def test_html(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                # If reply_to is omitted, then mail.settings.sender is used
                reply_to="us@example.com",
                message="<html><head></head><body></body></html>",
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertTrue("Content-Type: text/html" in message.payload)

    def test_alternative(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                message=("Text only", "<html><pre>HTML Only</pre></html>"),
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertTrue(message.parsed_payload.is_multipart())
        self.assertTrue(
            message.parsed_payload.get_content_type() == "multipart/alternative"
        )
        parts = message.parsed_payload.get_payload()
        self.assertTrue("Text only" in parts[0].as_string())
        self.assertTrue("<html><pre>HTML Only</pre></html>" in parts[1].as_string())

    def test_ssl(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.ssl = True
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                # If reply_to is omitted, then mail.settings.sender is used
                reply_to="us@example.com",
                message="world",
            )
        )
        TestMail.DummySMTP.inbox.pop()

    # Mail.send talks to the relay the operator configured and authenticates to
    # it with settings.login. It called starttls() and SMTP_SSL() without a
    # context, so the TLS layer used ssl._create_stdlib_context()
    # (check_hostname=False, verify_mode=CERT_NONE) and never checked the server
    # certificate: an on-path attacker presenting a forged one read the
    # credentials and everything the framework mails, password reset links
    # included.

    def _send_one(self, mail):
        return mail.send(
            to=["somebody@example.com"],
            subject="hello",
            reply_to="us@example.com",
            message="world",
        )

    def test_starttls_uses_verifying_context(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.tls = True
        self.assertTrue(self._send_one(mail))
        TestMail.DummySMTP.inbox.pop()
        ctx = TestMail.DummySMTP.last.tls_context
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

    def test_ssl_uses_verifying_context(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.ssl = True
        self.assertTrue(self._send_one(mail))
        TestMail.DummySMTP.inbox.pop()
        ctx = TestMail.DummySMTP.last.init_kwargs.get("context")
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

    def test_self_signed_certificate_opts_out(self):
        # The escape hatch for a relay with a self-signed certificate, same
        # opt-in as ldap_auth and freeipa_auth. It has to keep working, and it
        # has to be the only way to get the old behaviour back.
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.tls = True
        mail.settings.self_signed_certificate = True
        self.assertTrue(self._send_one(mail))
        TestMail.DummySMTP.inbox.pop()
        self.assertIsNone(TestMail.DummySMTP.last.tls_context)

    def test_tls(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        mail.settings.tls = True
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                # If reply_to is omitted, then mail.settings.sender is used
                reply_to="us@example.com",
                message="world",
            )
        )
        TestMail.DummySMTP.inbox.pop()

    def test_attachment(self):
        module_file = os.path.abspath(__file__)
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                message="world",
                attachments=Mail.Attachment(module_file),
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        attachment = message.parsed_payload.get_payload(1).get_payload(decode=True)
        with open(module_file, "rb") as mf:
            self.assertEqual(attachment, mf.read())
        # Test missing attachment name error
        stream = open(module_file)
        self.assertRaises(
            Exception, lambda *args, **kwargs: Mail.Attachment(*args, **kwargs), stream
        )
        stream.close()
        # Test you can define content-id and content type
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                message="world",
                attachments=Mail.Attachment(
                    module_file, content_id="trololo", content_type="tra/lala"
                ),
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertTrue("Content-Type: tra/lala" in message.payload)
        self.assertTrue("Content-Id: <trololo>" in message.payload)

    def test_nonascii_subject(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="Ünïcödé subject: äöü",
                message="world",
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        # Must be RFC 2047 encoded, not a raw unicode string
        self.assertIn("=?utf-8?", message.payload)
        # Decoded subject must round-trip correctly
        import email.header
        parsed = message.parsed_payload
        decoded = email.header.decode_header(parsed["Subject"])
        subject = "".join(
            part.decode(enc or "utf-8") if isinstance(part, bytes) else part
            for part, enc in decoded
        )
        self.assertEqual(subject, "Ünïcödé subject: äöü")

    def test_nonascii_from(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                message="world",
                from_address="Ünïcödé Sender <you@example.com>",
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertIn("=?utf-8?", message.payload)

    def test_nonascii_custom_header(self):
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                message="world",
                headers={"X-Custom": "Héllo"},
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertIn("=?utf-8?", message.payload)

    def test_lazyt_message(self):
        """lazyT passed as message should not raise AttributeError (issue #2524)."""
        T = TranslatorFactory("", "en")
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        lazy_body = T("Hello, please verify your email")
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject=T("Email verification"),
                message=lazy_body,
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertIn("Hello, please verify your email", message.payload)

    def test_lazyt_html_message(self):
        """lazyT passed as html part of message should not raise AttributeError."""
        T = TranslatorFactory("", "en")
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        lazy_html = T("<html><body>Verify your email</body></html>")
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject=T("Email verification"),
                message=(None, lazy_html),
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertIn("Content-Type: text/html", message.payload)

    def test_lazyt_raw_message(self):
        """lazyT passed as raw message should not raise AttributeError."""
        T = TranslatorFactory("", "en")
        mail = Mail()
        mail.settings.server = "smtp.example.com:25"
        mail.settings.sender = "you@example.com"
        self.assertTrue(
            mail.send(
                to=["somebody@example.com"],
                subject="hello",
                message=T("raw body text"),
                raw=True,
            )
        )
        message = TestMail.DummySMTP.inbox.pop()
        self.assertIn("raw body text", message.payload)


# TODO: class TestAuthJWT(unittest.TestCase):
class TestAuthJWT(unittest.TestCase):
    def setUp(self):
        from gluon import current
        from gluon.tools import AuthJWT

        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        self.current = current
        self.current.request = self.request
        self.current.response = self.response
        self.current.session = self.session
        self.current.T = self.T

        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.user_data = dict(username="jwtuser", password="jwtuser123")
        self.db.auth_user.insert(
            username=self.user_data["username"],
            password=str(
                self.db.auth_user.password.requires[0](self.user_data["password"])[0]
            ),
        )
        self.jwtauth = AuthJWT(self.auth, secret_key="secret", verify_expiration=True)

    def test_jwt_token_manager(self):
        import gluon.serializers

        self.request.vars.update(self.user_data)
        self.token = self.jwtauth.jwt_token_manager()
        self.assertIsNotNone(self.token)
        del self.request.vars["username"]
        del self.request.vars["password"]
        self.request.vars._token = gluon.serializers.json_parser.loads(self.token)[
            "token"
        ]
        self.token = self.jwtauth.jwt_token_manager()
        self.assertIsNotNone(self.token)

    def test_allows_jwt(self):
        import gluon.serializers

        self.request.vars.update(self.user_data)
        self.token = self.jwtauth.jwt_token_manager()
        self.assertIsNotNone(self.token)
        del self.request.vars["username"]
        del self.request.vars["password"]
        self.token = self.jwtauth.jwt_token_manager()
        self.request.vars._token = gluon.serializers.json_parser.loads(self.token)[
            "token"
        ]

        @self.jwtauth.allows_jwt()
        def optional_auth():
            self.assertEqual(self.user_data["username"], self.auth.user.username)

        optional_auth()

    def _set_time_zone(self, zone):
        self.addCleanup(time.tzset)
        patcher = mock.patch.dict(os.environ, TZ=zone)
        patcher.start()
        self.addCleanup(patcher.stop)
        time.tzset()

    @unittest.skipUnless(hasattr(time, "tzset"), "the time zone cannot be changed")
    def test_token_times_are_seconds_since_the_epoch(self):
        self.request.vars.update(self.user_data)
        for zone in ("UTC0", "EST5", "JST-9"):
            with self.subTest(zone=zone):
                self._set_time_zone(zone)
                before = int(time.time())
                token = json.loads(self.jwtauth.jwt_token_manager())["token"]
                after = int(time.time())
                claims = json.loads(self.jwtauth.jwt_b64d(token.split(".")[1]))
                self.assertGreaterEqual(claims["iat"], before)
                self.assertLessEqual(claims["iat"], after)
                self.assertEqual(claims["exp"], claims["iat"] + self.jwtauth.expiration)

    @unittest.skipUnless(hasattr(time, "tzset"), "the time zone cannot be changed")
    def test_expiration_of_a_token_from_another_server(self):
        for zone in ("UTC0", "EST5", "JST-9"):
            with self.subTest(zone=zone):
                self._set_time_zone(zone)
                now = int(time.time())
                valid = self.jwtauth.generate_token({"exp": now + 60})
                self.assertEqual(self.jwtauth.load_token(valid), {"exp": now + 60})
                expired = self.jwtauth.generate_token({"exp": now - 60})
                with self.assertRaises(HTTP) as err:
                    self.jwtauth.load_token(expired)
                self.assertEqual(err.exception.body, "Token is expired")

    def test_allows_jwt_rejects_oversized_token_required(self):
        self.request.env.http_authorization = "Bearer " + (
            "x" * self.jwtauth.max_header_length
        )

        @self.jwtauth.allows_jwt(required=True)
        def protected_action():
            return "ok"

        with self.assertRaises(HTTP) as err:
            protected_action()
        self.assertEqual(err.exception.status, 400)

    def test_allows_jwt_rejects_oversized_token_optional(self):
        self.request.env.http_authorization = "Bearer " + (
            "x" * self.jwtauth.max_header_length
        )

        @self.jwtauth.allows_jwt(required=False)
        def optional_action():
            return "ok"

        with self.assertRaises(HTTP) as err:
            optional_action()
        self.assertEqual(err.exception.status, 400)


class TestAuthVerifyEmail(unittest.TestCase):
    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        current.request = self.request
        current.response = self.response
        current.session = self.session
        current.T = self.T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)

    def _verify_email_with_arg(self, arg):
        from gluon.storage import List

        self.request.args = List(["verify_email", arg])
        try:
            self.auth.verify_email()
        except HTTP:
            pass

    def test_reserved_key_does_not_activate_account(self):
        # a reserved registration_key must not be accepted as a
        # verification token, otherwise verify_email/<state> would clear it
        for state in ("disabled", "blocked", "pending"):
            uid = self.db.auth_user.insert(
                username="u_" + state, password="x", registration_key=state
            )
            self.db.commit()
            self._verify_email_with_arg(state)
            self.assertEqual(self.db.auth_user[uid].registration_key, state)

    def test_valid_key_verifies_account(self):
        from gluon.utils import web2py_uuid

        key = web2py_uuid()
        uid = self.db.auth_user.insert(
            username="legit", password="x", registration_key=key
        )
        self.db.commit()
        self._verify_email_with_arg(key)
        self.assertEqual(self.db.auth_user[uid].registration_key, "")


class TestAuthConfirmRegistration(unittest.TestCase):
    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        current.request = self.request
        current.response = self.response
        current.session = self.session
        current.T = self.T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.auth.settings.prevent_password_reset_attacks = False
        self.auth.settings.login_after_password_change = False

    def _confirm(self, key):
        # render the form, then submit it with the formkey it issued
        self.request._vars = Storage(key=key)
        self.request._post_vars = Storage()
        try:
            formkey = self.auth.confirm_registration().formkey
        except HTTP:
            return
        self.request._post_vars = Storage(
            first_name="a",
            last_name="b",
            new_password="Secret123!",
            new_password2="Secret123!",
            _formname="no_table/create",
            _formkey=formkey,
        )
        self.request._vars = Storage(self.request._post_vars, key=key)
        try:
            self.auth.confirm_registration()
        except HTTP:
            pass

    def test_reset_key_does_not_reactivate_account(self):
        # confirm_registration looks the user up by reset_password_key and
        # clears registration_key, so it must refuse the same account states
        # reset_password refuses
        for state in ("disabled", "blocked", "pending"):
            key = "%d-%s" % (time.time(), state)
            uid = self.db.auth_user.insert(
                username="u_" + state,
                password="x",
                registration_key=state,
                reset_password_key=key,
            )
            self.db.commit()
            self._confirm(key)
            self.assertEqual(self.db.auth_user[uid].registration_key, state)

    def test_valid_key_confirms_registration(self):
        key = "%d-legit" % time.time()
        uid = self.db.auth_user.insert(
            username="legit", password="x", reset_password_key=key
        )
        self.db.commit()
        self._confirm(key)
        self.assertEqual(self.db.auth_user[uid].reset_password_key, "")
        self.assertEqual(self.db.auth_user[uid].first_name, "a")


class TestAuthTokenExpiry(unittest.TestCase):
    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        current.request = self.request
        current.response = self.response
        current.session = self.session
        current.T = self.T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False, enable_tokens=True)
        self.uid = self.db.auth_user.insert(username="victim", password="x")

    def _login_with(self, token):
        self.auth.user = None
        self.session.auth = None
        self.request.env.http_web2py_user_token = token
        self.request.vars._token = None
        self.auth.requires_login_or_token()
        return self.auth.user

    def test_expired_token_is_rejected(self):
        self.db.auth_token.insert(
            user_id=self.uid,
            token="expired",
            expires_on=datetime.datetime(2000, 1, 1),
        )
        self.db.commit()
        self.assertEqual(self._login_with("expired"), None)

    def test_missing_token_does_not_match_null_row(self):
        # token is None when neither the header nor _token is sent, which
        # makes the lookup a "token IS NULL" query
        self.db.auth_token.insert(user_id=self.uid, token=None)
        self.db.commit()
        self.assertEqual(self._login_with(None), None)

    def test_valid_token_logs_user_in(self):
        self.db.auth_token.insert(user_id=self.uid, token="live")
        self.db.commit()
        self.assertEqual(self._login_with("live").username, "victim")


class TestManageTokens(unittest.TestCase):
    # manage_tokens grids the whole auth_token table, so any logged-in user
    # could read every other user's bearer token from the listing and replay
    # it via requires_login_or_token. The grid must be scoped to the caller.
    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        current.request = self.request
        current.response = self.response
        current.session = self.session
        current.T = self.T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False, enable_tokens=True)
        self.uid1 = self.db.auth_user.insert(username="alice", password="x")
        self.uid2 = self.db.auth_user.insert(username="bob", password="x")
        self.db.auth_token.insert(user_id=self.uid1, token="alice-token")
        self.db.auth_token.insert(user_id=self.uid2, token="bob-secret-token")
        self.db.commit()

    def test_manage_tokens_hides_other_users_tokens(self):
        from gluon.storage import List

        self.auth.login_user(self.db.auth_user(self.uid1))
        # /user/manage_tokens lands on the grid's own listing level
        self.request.args = List(["manage_tokens"])
        html = str(self.auth.manage_tokens())
        self.assertIn("alice-token", html)
        self.assertNotIn("bob-secret-token", html)


class TestWikiFirstParagraph(unittest.TestCase):
    def _wiki(self, groups=None, user=None):
        # build a Wiki without running __init__ (which needs a full
        # request/db context); first_paragraph and can_read only touch
        # settings and auth
        wiki = Wiki.__new__(Wiki)
        wiki.settings = Storage(manage_permissions=True, groups=groups or [])
        wiki.auth = Storage(user=user)
        return wiki

    def _page(self, can_read):
        return Storage(
            body="teaser paragraph\n\n## heading\n\nmore body",
            can_read=can_read,
            can_edit=[],
            created_by=0,
        )

    def test_unreadable_page_body_not_leaked_in_preview(self):
        # an anonymous searcher must not receive the body of a page whose
        # read access is restricted to a group they are not in
        wiki = self._wiki()
        page = self._page(can_read=["admins"])
        self.assertFalse(wiki.can_read(page))
        self.assertEqual(wiki.first_paragraph(page), "")

    def test_readable_page_preview_is_returned(self):
        wiki = self._wiki()
        page = self._page(can_read=["everybody"])
        self.assertTrue(wiki.can_read(page))
        self.assertEqual(wiki.first_paragraph(page), "teaser paragraph")


class TestWikiTemplateBody(unittest.TestCase):
    # _edit is reachable as /wiki/_edit/<newslug>/<id> with a raw page id, so
    # the template pre-fill must honour can_read; otherwise a wiki_author could
    # read the body of any restricted page by using it as a "template".
    def _wiki(self, groups=None, user=None, pages=None):
        wiki = Wiki.__new__(Wiki)
        wiki.settings = Storage(manage_permissions=True, groups=groups or [])
        pages = pages or {}
        db = Storage(wiki_page=lambda id: pages.get(id))
        wiki.auth = Storage(user=user, db=db)
        return wiki

    def _page(self, can_read):
        return Storage(body="secret body", can_read=can_read, can_edit=[], created_by=0)

    def test_unreadable_template_body_not_leaked(self):
        page = self._page(can_read=["admins"])
        wiki = self._wiki(pages={7: page})
        self.assertFalse(wiki.can_read(page))
        self.assertEqual(wiki._template_body(7, "Slug"), "## Slug\n\npage content")

    def test_readable_template_body_is_used(self):
        page = self._page(can_read=["everybody"])
        wiki = self._wiki(pages={7: page})
        self.assertEqual(wiki._template_body(7, "Slug"), "secret body")

    def test_no_template_returns_default(self):
        wiki = self._wiki()
        self.assertEqual(wiki._template_body(0, "Slug"), "## Slug\n\npage content")

    def test_missing_template_returns_default(self):
        wiki = self._wiki(pages={})
        self.assertEqual(wiki._template_body(99, "Slug"), "## Slug\n\npage content")


class TestWikiPreview(unittest.TestCase):
    # /wiki/_preview renders whatever is posted, and with more than one render
    # engine configured the engine is taken from the same post vars, so asking
    # for the html one echoes the posted body back as markup. It needs the same
    # authoring permission as the edit and create forms it belongs to.
    def _wiki(self, groups=None, user=None):
        wiki = Wiki.__new__(Wiki)
        wiki.settings = Storage(
            manage_permissions=True,
            groups=groups or [],
            render={"rst": lambda page: page.body},
            extra={},
        )
        wiki.auth = Storage(user=user, settings=Storage(login_url="/a/c/login"))
        wiki.env = {}
        return wiki

    def _post(self, body, render):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/welcome"
        request.post_vars.update(body=body, render=render, tags=None)
        current.request = request

    def test_anonymous_preview_is_refused(self):
        wiki = self._wiki()
        self._post("<script>alert(1)</script>", "html")
        self.assertRaises(HTTP, wiki.preview, wiki.get_renderer())

    def test_author_preview_still_renders(self):
        wiki = self._wiki(groups=["wiki_author"], user=Storage(id=1))
        self._post("<b>hello</b>", "html")
        self.assertIn("<b>hello</b>", wiki.preview(wiki.get_renderer()))


class TestWikiSearchSerialization(unittest.TestCase):
    # the rendered (html/load) search path withholds restricted page bodies
    # via first_paragraph, but the serialized path (any other extension, e.g.
    # .json) returned as_dict() for every matched page. as_dict() carries the
    # full body, so an unauthorised searcher could read restricted pages.
    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        current.request = self.request
        current.response = self.response
        current.session = self.session
        current.T = self.T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.wiki = Wiki(self.auth, manage_permissions=True)

    def _add_page(self, slug, body, can_read):
        pid = self.db.wiki_page.insert(
            slug=slug,
            title="secret topic %s" % slug,
            body=body,
            can_read=can_read,
            can_edit=["admins"],
            tags=["shared"],
        )
        self.db.wiki_tag.insert(name="shared", wiki_page=pid)
        return pid

    def test_restricted_body_not_leaked_on_json_path(self):
        # anonymous searcher, manage_permissions on, restrict_search off
        self._add_page("public", "PUBLIC BODY", ["everybody"])
        self._add_page("restricted", "RESTRICTED SECRET BODY", ["admins"])
        self.db.commit()
        self.request.extension = "json"
        result = self.wiki.search(
            query=self.db.wiki_page.title.contains("secret topic"),
            cloud=False,
        )
        bodies = [row.get("body") for row in result["content"]]
        self.assertIn("PUBLIC BODY", bodies)
        self.assertNotIn("RESTRICTED SECRET BODY", bodies)

    def test_restricted_page_not_listed_on_html_path(self):
        # same searcher, but the html/load listing: the title and slug of a
        # page the requester cannot read must not appear there either
        self._add_page("public", "PUBLIC BODY", ["everybody"])
        self._add_page("restricted", "RESTRICTED SECRET BODY", ["admins"])
        self.db.commit()
        self.request.extension = "html"
        result = self.wiki.search(
            query=self.db.wiki_page.title.contains("secret topic"),
            cloud=False,
        )
        html = str(result["content"])
        self.assertIn("secret topic public", html)
        self.assertNotIn("secret topic restricted", html)


@unittest.skipIf(IS_IMAP, "TODO: Imap raises 'Connection refused'")
# class TestAuth(unittest.TestCase):
#
#     def setUp(self):
#         request = Request(env={})
#         request.application = 'a'
#         request.controller = 'c'
#         request.function = 'f'
#         request.folder = 'applications/admin'
#         response = Response()
#         session = Session()
#         T = TranslatorFactory('', 'en')
#         session.connect(request, response)
#         from gluon.globals import current
#         current.request = request
#         current.response = response
#         current.session = session
#         current.T = T
#         self.db = DAL(DEFAULT_URI, check_reserved=['all'])
#         self.auth = Auth(self.db)
#         self.auth.define_tables(username=True, signature=False)
#         self.db.define_table('t0', Field('tt'), self.auth.signature)
#         self.auth.enable_record_versioning(self.db)
#         # Create a user
#         self.auth.get_or_create_user(dict(first_name='Bart',
#                                           last_name='Simpson',
#                                           username='bart',
#                                           email='bart@simpson.com',
#                                           password='bart_password',
#                                           registration_key='bart',
#                                           registration_id=''
#                                           ))
#         # self.auth.settings.registration_requires_verification = False
#         # self.auth.settings.registration_requires_approval = False
#
#     def test_assert_setup(self):
#         self.assertEqual(self.db(self.db.auth_user.username == 'bart').select().first()['username'], 'bart')
#         self.assertTrue('auth_user' in self.db)
#         self.assertTrue('auth_group' in self.db)
#         self.assertTrue('auth_membership' in self.db)
#         self.assertTrue('auth_permission' in self.db)
#         self.assertTrue('auth_event' in self.db)
#
#     def test_enable_record_versioning(self):
#         self.assertTrue('t0_archive' in self.db)
#
#     def test_basic_blank_forms(self):
#         for f in ['login', 'retrieve_password',
#                   'retrieve_username',
#                   # 'register'  # register complain about : client_side=self.settings.client_side
#                   ]:
#             html_form = getattr(self.auth, f)().xml()
#             self.assertTrue('name="_formkey"' in html_form)
#
#         # NOTE: Not sure it is the proper way to logout_bare() as there is not methods for that and auth.logout() failed
#         self.auth.logout_bare()
#         # self.assertTrue(self.auth.is_logged_in())
#
#         for f in ['logout', 'verify_email', 'reset_password',
#                   'change_password', 'profile', 'groups']:
#             self.assertRaisesRegexp(HTTP, "303*", getattr(self.auth, f))
#
#         self.assertRaisesRegexp(HTTP, "401*", self.auth.impersonate)
#
#         try:
#             for t in ['t0_archive', 't0', 'auth_cas', 'auth_event',
#                       'auth_membership', 'auth_permission', 'auth_group',
#                       'auth_user']:
#                 self.db[t].drop()
#         except SyntaxError as e:
#             # GAE doesn't support drop
#             pass
#         return
#
#     def test_get_or_create_user(self):
#         self.db.auth_user.insert(email='user1@test.com', username='user1', password='password_123')
#         self.db.commit()
#         # True case
#         self.assertEqual(self.auth.get_or_create_user({'email': 'user1@test.com',
#                                                        'username': 'user1',
#                                                        'password': 'password_123'
#                                                        })['username'], 'user1')
#         # user2 doesn't exist yet and get created
#         self.assertEqual(self.auth.get_or_create_user({'email': 'user2@test.com',
#                                                        'username': 'user2'})['username'], 'user2')
#         # user3 for corner case
#         self.assertEqual(self.auth.get_or_create_user({'first_name': 'Omer',
#                                                        'last_name': 'Simpson',
#                                                        'email': 'user3@test.com',
#                                                        'registration_id': 'user3',
#                                                        'username': 'user3'})['username'], 'user3')
#         # False case
#         self.assertEqual(self.auth.get_or_create_user({'email': ''}), None)
#         self.db.auth_user.truncate()
#         self.db.commit()
#
#     def test_login_bare(self):
#         # The following test case should succeed but failed as I never received the user record but False
#         self.auth.login_bare(username='bart@simpson.com', password='bart_password')
#         self.assertTrue(self.auth.is_logged_in())
#         # Failing login because bad_password
#         self.assertEqual(self.auth.login_bare(username='bart', password='wrong_password'), False)
#         self.db.auth_user.truncate()
#
#     def test_register_bare(self):
#         # corner case empty register call register_bare without args
#         self.assertRaises(ValueError, self.auth.register_bare)
#         # failing register_bare user already exist
#         self.assertEqual(self.auth.register_bare(username='bart', password='wrong_password'), False)
#         # successful register_bare
#         self.assertEqual(self.auth.register_bare(username='user2',
#                                                  email='user2@test.com',
#                                                  password='password_123')['username'], 'user2')
#         # raise ValueError
#         self.assertRaises(ValueError, self.auth.register_bare,
#                           **dict(wrong_field_name='user3', password='password_123'))
#         # raise ValueError wrong email
#         self.assertRaises(ValueError, self.auth.register_bare,
#                           **dict(email='user4@', password='password_123'))
#         self.db.auth_user.truncate()
#         self.db.commit()
#
#     def test_bulk_register(self):
#         self.auth.login_bare(username='bart', password='bart_password')
#         self.auth.settings.bulk_register_enabled = True
#         bulk_register_form = self.auth.bulk_register(max_emails=10).xml()
#         self.assertTrue('name="_formkey"' in bulk_register_form)
#
#     def test_change_password(self):
#         self.auth.login_bare(username='bart', password='bart_password')
#         change_password_form = getattr(self.auth, 'change_password')().xml()
#         self.assertTrue('name="_formkey"' in change_password_form)
#
#     def test_profile(self):
#         self.auth.login_bare(username='bart', password='bart_password')
#         profile_form = getattr(self.auth, 'profile')().xml()
#         self.assertTrue('name="_formkey"' in profile_form)
#
#     # def test_impersonate(self):
#     #     # Create a user to be impersonated
#     #     self.auth.get_or_create_user(dict(first_name='Omer',
#     #                                       last_name='Simpson',
#     #                                       username='omer',
#     #                                       email='omer@test.com',
#     #                                       password='password_omer',
#     #                                       registration_key='',
#     #                                       registration_id=''))
#     #     # Create impersonate group, assign bart to impersonate group and add impersonate permission over auth_user
#     #     self.auth.add_group('impersonate')
#     #     self.auth.add_membership(user_id=1,
#     #                              group_id=self.db(self.db.auth_user.username == 'bart'
#     #                                               ).select(self.db.auth_user.id).first().id)
#     #     self.auth.add_permission(group_id=self.db(self.db.auth_group.role == 'impersonate'
#     #                                               ).select(self.db.auth_group.id).first().id,
#     #                              name='impersonate',
#     #                              table_name='auth_user',
#     #                              record_id=0)
#     #     # Bart login
#     #     self.auth.login_bare(username='bart', password='bart_password')
#     #     self.assertTrue(self.auth.is_logged_in())
#     #     # Bart impersonate Omer
#     #     omer_id = self.db(self.db.auth_user.username == 'omer').select(self.db.auth_user.id).first().id
#     #     impersonate_form = self.auth.impersonate(user_id=omer_id)
#     #     self.assertTrue(self.auth.is_impersonating())
#     #     self.assertEqual(impersonate_form, 'test')
#
#     # def test_impersonate(self):
#     #     request = Request(env={})
#     #     request.application = 'a'
#     #     request.controller = 'c'
#     #     request.function = 'f'
#     #     request.folder = 'applications/admin'
#     #     response = Response()
#     #     session = Session()
#     #     T = TranslatorFactory('', 'en')
#     #     session.connect(request, response)
#     #     from gluon.globals import current
#     #     current.request = request
#     #     current.response = response
#     #     current.session = session
#     #     current.T = T
#     #     db = DAL(DEFAULT_URI, check_reserved=['all'])
#     #     auth = Auth(db)
#     #     auth.define_tables(username=True, signature=False)
#     #     db.define_table('t0', Field('tt'), auth.signature)
#     #     auth.enable_record_versioning(db)
#     #     # Create a user
#     #     auth.get_or_create_user(dict(first_name='Bart',
#     #                                       last_name='Simpson',
#     #                                       username='bart',
#     #                                       email='bart@simpson.com',
#     #                                       password='bart_password',
#     #                                       registration_key='bart',
#     #                                       registration_id=''
#     #                                       ))
#     #     # Create a user to be impersonated
#     #     auth.get_or_create_user(dict(first_name='Omer',
#     #                                       last_name='Simpson',
#     #                                       username='omer',
#     #                                       email='omer@test.com',
#     #                                       password='password_omer',
#     #                                       registration_key='',
#     #                                       registration_id=''))
#     #     # Create impersonate group, assign bart to impersonate group and add impersonate permission over auth_user
#     #     auth.add_group('impersonate')
#     #     auth.add_membership(user_id=1,
#     #                              group_id=db(db.auth_user.username == 'bart'
#     #                                               ).select(db.auth_user.id).first().id)
#     #     auth.add_permission(group_id=db(db.auth_group.role == 'impersonate'
#     #                                               ).select(db.auth_group.id).first().id,
#     #                              name='impersonate',
#     #                              table_name='auth_user',
#     #                              record_id=0)
#     #     # Bart login
#     #     auth.login_bare(username='bart', password='bart_password')
#     #     # Bart impersonate Omer
#     #     omer_id = db(db.auth_user.username == 'omer').select(db.auth_user.id).first().id
#     #     impersonate_form = auth.impersonate(user_id=omer_id)
#     #     self.assertTrue(auth.is_impersonating())
#     #     self.assertEqual(impersonate_form, 'test')
class TestAuth(unittest.TestCase):
    def myassertRaisesRegex(self, *args, **kwargs):
        return getattr(self, "assertRaisesRegex")(*args, **kwargs)

    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        T = TranslatorFactory("", "en")
        self.session.connect(self.request, self.response)
        from gluon.globals import current

        self.current = current
        self.current.request = self.request
        self.current.response = self.response
        self.current.session = self.session
        self.current.T = T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.db.define_table("t0", Field("tt"), self.auth.signature)
        self.auth.enable_record_versioning(self.db)
        self.auth.settings.registration_requires_verification = False
        self.auth.settings.registration_requires_approval = False
        # Create a user
        # Note: get_or_create_user() doesn't seems to create user properly it better to use register_bare() and
        #       prevent login_bare() test from succeed. db insert the user manually not properly work either.
        # Not working
        # self.auth.get_or_create_user(dict(first_name='Bart',
        #                                   last_name='Simpson',
        #                                   username='bart',
        #                                   email='bart@simpson.com',
        #                                   password='bart_password',
        #                                   # registration_key=None,
        #                                   #registration_id='bart@simpson.com'
        #                                  ),
        #                              login=False)
        # Not working
        # self.db.auth_user.insert(first_name='Bart',
        #                         last_name='Simpson',
        #                         username='bart',
        #                         email='bart@simpson.com',
        #                         password='bart_password')
        # self.db.commit()
        self.auth.register_bare(
            first_name="Bart",
            last_name="Simpson",
            username="bart",
            email="bart@simpson.com",
            password="bart_password",
        )

    def test_last_visit_is_refreshed(self):
        # the session of an active user must not expire
        self.auth.login_bare("bart", "bart_password")
        self.session.auth.expiration = self.auth.settings.long_expiration
        now = self.request.now
        # a visit one hour ago is recent enough to not write the session again
        recent = now - datetime.timedelta(hours=1)
        self.session.auth.last_visit = recent
        Auth(self.db)
        self.assertEqual(self.session.auth.last_visit, recent)
        # more than a tenth of the expiration time, in whole days
        self.session.auth.last_visit = now - datetime.timedelta(days=20)
        self.assertTrue(Auth(self.db).is_logged_in())
        self.assertEqual(self.session.auth.last_visit, now)

    def test_assert_setup(self):
        self.assertTrue("auth_user" in self.db)
        self.assertTrue("auth_group" in self.db)
        self.assertTrue("auth_membership" in self.db)
        self.assertTrue("auth_permission" in self.db)
        self.assertTrue("auth_event" in self.db)
        bart_record = self.db(self.db.auth_user.username == "bart").select().first()
        self.assertEqual(bart_record["username"], "bart")
        self.assertEqual(bart_record["registration_key"], "")
        bart_id = self.db(self.db.auth_user.username == "bart").select().first().id
        bart_group_id = (
            self.db(self.db.auth_group.role == "user_{0}".format(bart_id))
            .select()
            .first()
            .id
        )
        self.assertTrue(
            self.db(
                (self.db.auth_membership.group_id == bart_group_id)
                & (self.db.auth_membership.user_id == bart_id)
            )
            .select()
            .first()
        )

    # Just calling many form functions
    def test_basic_blank_forms(self):
        for f in ["login", "retrieve_password", "retrieve_username", "register"]:
            html_form = getattr(self.auth, f)().xml()
            self.assertTrue('name="_formkey"' in html_form)

        for f in [
            "logout",
            "verify_email",
            "reset_password",
            "change_password",
            "profile",
            "groups",
        ]:
            self.myassertRaisesRegex(HTTP, "303*", getattr(self.auth, f))

        self.myassertRaisesRegex(HTTP, "401*", self.auth.impersonate)

        try:
            for t in [
                "t0_archive",
                "t0",
                "auth_cas",
                "auth_event",
                "auth_membership",
                "auth_permission",
                "auth_group",
                "auth_user",
            ]:
                self.db[t].drop()
        except SyntaxError as e:
            # GAE doesn't support drop
            pass
        return

    def test_get_vars_next(self):
        self.current.request.vars._next = "next_test"
        self.assertEqual(self.auth.get_vars_next(), "next_test")

    def test_cas_logout_open_redirect(self):
        from gluon.storage import List

        # the CAS provider redirects to `service` after logout; a service on a
        # host outside the allowlist must not be usable as a redirect target
        self.current.request.args = List(["cas", "logout"])
        self.current.request.vars.service = "https://evil.example/"
        self.myassertRaisesRegex(HTTP, "403*", self.auth)

        # a service on an allowed host (cas_domains) still redirects there
        self.current.session.auth = None
        host = self.auth.settings.cas_domains[0]
        allowed = "https://%s/a/default/user/login" % host
        self.current.request.args = List(["cas", "logout"])
        self.current.request.vars.service = allowed
        with self.assertRaises(HTTP) as cm:
            self.auth()
        self.assertEqual(cm.exception.status, 303)
        self.assertEqual(cm.exception.headers["Location"], allowed)

    # TODO: def test_navbar(self):
    # TODO: def test___get_migrate(self):

    def test_enable_record_versioning(self):
        self.assertTrue("t0_archive" in self.db)

    # TODO: def test_define_signature(self):
    # TODO: def test_define_signature(self):
    # TODO: def test_define_table(self):

    def test_log_event_percent_sign(self):
        # issue 2211: a percent sign in free text is not a placeholder
        cases = [
            ("this %a and 100% done", None, "this %a and 100% done"),
            ("50%", {"id": 7}, "50%"),
            ("100%% done", None, "100% done"),
            ("user %(id)s is 100%% done", {"id": 7}, "user 7 is 100% done"),
            ("user %(id)s is 100% done", {"id": 7}, "user %(id)s is 100% done"),
            ("user %s", (7,), "user 7"),
        ]
        for description, vars, expected in cases:
            self.auth.log_event(description, vars, origin="percent")
            row = self.db(self.db.auth_event.origin == "percent").select().last()
            self.assertEqual(row.description, expected)

    def test_log_event(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        bart_id = (
            self.db(self.db.auth_user.username == "bart")
            .select(self.db.auth_user.id)
            .first()
            .id
        )
        # user logged in
        self.auth.log_event(
            description="some_log_event_description_%(var1)s",
            vars={"var1": "var1"},
            origin="log_event_test_1",
        )
        rtn = (
            self.db(self.db.auth_event.origin == "log_event_test_1")
            .select(
                *[
                    self.db.auth_event[f]
                    for f in self.db.auth_event.fields
                    if f not in ("id", "time_stamp")
                ]
            )
            .first()
            .as_dict()
        )
        self.assertEqual(
            set(rtn.items()),
            set(
                {
                    "origin": "log_event_test_1",
                    "client_ip": None,
                    "user_id": bart_id,
                    "description": "some_log_event_description_var1",
                }.items()
            ),
        )
        # user not logged
        self.auth.logout_bare()
        self.auth.log_event(
            description="some_log_event_description_%(var2)s",
            vars={"var2": "var2"},
            origin="log_event_test_2",
        )
        rtn = (
            self.db(self.db.auth_event.origin == "log_event_test_2")
            .select(
                *[
                    self.db.auth_event[f]
                    for f in self.db.auth_event.fields
                    if f not in ("id", "time_stamp")
                ]
            )
            .first()
            .as_dict()
        )
        self.assertEqual(
            set(rtn.items()),
            set(
                {
                    "origin": "log_event_test_2",
                    "client_ip": None,
                    "user_id": None,
                    "description": "some_log_event_description_var2",
                }.items()
            ),
        )
        # no logging tests
        self.auth.settings.logging_enabled = False
        count_log_event_test_before = self.db(self.db.auth_event.id > 0).count()
        self.auth.log_event(
            description="some_log_event_description_%(var3)s",
            vars={"var3": "var3"},
            origin="log_event_test_3",
        )
        count_log_event_test_after = self.db(self.db.auth_event.id > 0).count()
        self.assertEqual(count_log_event_test_after, count_log_event_test_before)
        self.auth.settings.logging_enabled = True
        count_log_event_test_before = self.db(self.db.auth_event.id > 0).count()
        self.auth.log_event(
            description=None, vars={"var4": "var4"}, origin="log_event_test_4"
        )
        count_log_event_test_after = self.db(self.db.auth_event.id > 0).count()
        self.assertEqual(count_log_event_test_after, count_log_event_test_before)
        # TODO: Corner case translated description...

    def test_get_or_create_user(self):
        self.db.auth_user.insert(
            email="user1@test.com", username="user1", password="password_123"
        )
        self.db.commit()
        # True case
        self.assertEqual(
            self.auth.get_or_create_user(
                {
                    "email": "user1@test.com",
                    "username": "user1",
                    "password": "password_123",
                }
            )["username"],
            "user1",
        )
        # user2 doesn't exist yet and get created
        self.assertEqual(
            self.auth.get_or_create_user(
                {"email": "user2@test.com", "username": "user2"}
            )["username"],
            "user2",
        )
        # user3 for corner case
        self.assertEqual(
            self.auth.get_or_create_user(
                {
                    "first_name": "Omer",
                    "last_name": "Simpson",
                    "email": "user3@test.com",
                    "registration_id": "user3",
                    "username": "user3",
                }
            )["username"],
            "user3",
        )
        # False case
        self.assertEqual(self.auth.get_or_create_user({"email": ""}), None)
        self.db.auth_user.truncate()
        self.db.commit()

    # TODO: def test_basic(self):
    # TODO: def test_login_user(self):
    # TODO: def test__get_login_settings(self):

    def test_login_bare(self):
        self.auth.login_bare(username="bart", password="bart_password")
        self.assertTrue(self.auth.is_logged_in())
        self.auth.logout_bare()
        # Failing login because wrong_password
        self.assertFalse(
            self.auth.login_bare(username="bart", password="wrong_password")
        )
        # NOTE : The following failed for some reason, but I can't find out why
        # self.auth = Auth(self.db)
        # self.auth.define_tables(username=False, signature=False)
        # self.auth.settings.registration_requires_verification = False
        # self.auth.settings.registration_requires_approval = False
        # self.auth.register_bare(first_name='Omer',
        #                         last_name='Simpson',
        #                         # no username field passed, failed with :
        #                         # ValueError('register_bare: userfield not provided or invalid')
        #                         # Or
        #                         # username='omer',
        #                         # Or
        #                         # username='omer@simpson.com',
        #                         # In either previous cases, it failed with :
        #                         # self.assertTrue(self.auth.is_logged_in()) AssertionError: False is not true
        #                         email='omer@simpson.com',
        #                         password='omer_password')
        # self.auth.login_bare(username='omer@sympson.com', password='omer_password')
        # self.assertTrue(self.auth.is_logged_in())

    def test_register_bare(self):
        # corner case empty register call register_bare without args
        self.assertRaises(ValueError, self.auth.register_bare)
        # failing register_bare user already exist
        self.assertEqual(
            self.auth.register_bare(username="bart", password="wrong_password"), False
        )
        # successful register_bare
        self.assertEqual(
            self.auth.register_bare(
                username="user2", email="user2@test.com", password="password_123"
            )["username"],
            "user2",
        )
        # raise ValueError
        self.assertRaises(
            ValueError,
            self.auth.register_bare,
            **dict(wrong_field_name="user3", password="password_123")
        )
        # raise ValueError wrong email
        self.assertRaises(
            ValueError,
            self.auth.register_bare,
            **dict(email="user4@", password="password_123")
        )
        self.db.auth_user.truncate()
        self.db.commit()

    # TODO: def test_cas_login(self):
    # TODO: def test_cas_validate(self):
    # TODO: def test__reset_two_factor_auth(self):
    # TODO: def test_when_is_logged_in_bypass_next_in_url(self):
    # TODO: def test_login(self):
    # TODO: def test_logout(self):

    def test_logout_bare(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        self.assertTrue(self.auth.is_logged_in())
        self.auth.logout_bare()
        self.assertFalse(self.auth.is_logged_in())

    # TODO: def test_register(self):

    def test_is_logged_in(self):
        self.auth.user = "logged_in"
        self.assertTrue(self.auth.is_logged_in())
        self.auth.user = None
        self.assertFalse(self.auth.is_logged_in())

    # TODO: def test_verify_email(self):
    # TODO: def test_retrieve_username(self):

    def test_random_password(self):
        # let just check that the function is callable
        self.assertTrue(self.auth.random_password())

    # TODO: def test_reset_password_deprecated(self):
    # TODO: def test_confirm_registration(self):
    # TODO: def test_email_registration(self):

    def test_bulk_register(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        self.auth.settings.bulk_register_enabled = True
        bulk_register_form = self.auth.bulk_register(max_emails=10).xml()
        self.assertTrue('name="_formkey"' in bulk_register_form)

    # TODO: def test_manage_tokens(self):
    # TODO: def test_reset_password(self):
    # TODO: def test_request_reset_password(self):
    # TODO: def test_email_reset_password(self):
    # TODO: def test_retrieve_password(self):

    def test_change_password(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        change_password_form = getattr(self.auth, "change_password")().xml()
        self.assertTrue('name="_formkey"' in change_password_form)

    def test_profile(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        profile_form = getattr(self.auth, "profile")().xml()
        self.assertTrue('name="_formkey"' in profile_form)

    # TODO: def test_run_login_onaccept(self):
    # TODO: def test_jwt(self):
    # TODO: def test_is_impersonating(self):

    def test_impersonate(self):
        # Create a user to be impersonated
        self.auth.get_or_create_user(
            dict(
                first_name="Omer",
                last_name="Simpson",
                username="omer",
                email="omer@test.com",
                password="password_omer",
                registration_key="",
                registration_id="",
            ),
            login=False,
        )
        self.db.commit()
        self.assertFalse(self.auth.is_logged_in())
        # Create impersonate group, assign bart to impersonate group and add impersonate permission over auth_user
        group_id = self.auth.add_group("impersonate")
        self.auth.add_membership(
            user_id=self.db(self.db.auth_user.username == "bart")
            .select(self.db.auth_user.id)
            .first()
            .id,
            group_id=group_id,
        )
        self.auth.add_permission(
            group_id=group_id, name="impersonate", table_name="auth_user", record_id=0
        )
        # Bart login
        # self.auth.login_bare(username='bart', password='bart_password')
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        self.assertTrue(self.auth.is_logged_in())
        bart_id = (
            self.db(self.db.auth_user.username == "bart")
            .select(self.db.auth_user.id)
            .first()
            .id
        )
        self.assertEqual(self.auth.user_id, bart_id)
        # self.session.auth = self.auth
        # self.assertTrue(self.session.auth)

        # basic impersonate() test that return a read form
        self.assertEqual(
            self.auth.impersonate().xml(),
            '<form action="" enctype="multipart/form-data" method="post"><table><tr id="no_table_user_id__row"><td class="w2p_fl"><label class="" for="no_table_user_id" id="no_table_user_id__label">User Id: </label></td><td class="w2p_fw"><input class="integer" id="no_table_user_id" name="user_id" type="text" value="" /></td><td class="w2p_fc"></td></tr><tr id="submit_record__row"><td class="w2p_fl"></td><td class="w2p_fw"><input type="submit" value="Submit" /></td><td class="w2p_fc"></td></tr></table></form>',
        )
        # bart impersonate itself
        self.assertEqual(self.auth.impersonate(bart_id), None)
        self.assertFalse(
            self.auth.is_impersonating()
        )  # User shouldn't impersonate itself?
        # Bart impersonate Omer
        omer_id = (
            self.db(self.db.auth_user.username == "omer")
            .select(self.db.auth_user.id)
            .first()
            .id
        )
        impersonate_form = self.auth.impersonate(user_id=omer_id)
        self.assertTrue(self.auth.is_impersonating())
        self.assertEqual(self.auth.user_id, omer_id)  # we make it really sure
        self.assertEqual(
            impersonate_form.xml(),
            '<form action="" enctype="multipart/form-data" method="post"><table><tr id="auth_user_id__row"><td class="w2p_fl"><label class="readonly" for="auth_user_id" id="auth_user_id__label">Id: </label></td><td class="w2p_fw"><span id="auth_user_id">2</span></td><td class="w2p_fc"></td></tr><tr id="auth_user_first_name__row"><td class="w2p_fl"><label class="readonly" for="auth_user_first_name" id="auth_user_first_name__label">First name: </label></td><td class="w2p_fw">Omer</td><td class="w2p_fc"></td></tr><tr id="auth_user_last_name__row"><td class="w2p_fl"><label class="readonly" for="auth_user_last_name" id="auth_user_last_name__label">Last name: </label></td><td class="w2p_fw">Simpson</td><td class="w2p_fc"></td></tr><tr id="auth_user_email__row"><td class="w2p_fl"><label class="readonly" for="auth_user_email" id="auth_user_email__label">E-mail: </label></td><td class="w2p_fw">omer@test.com</td><td class="w2p_fc"></td></tr><tr id="auth_user_username__row"><td class="w2p_fl"><label class="readonly" for="auth_user_username" id="auth_user_username__label">Username: </label></td><td class="w2p_fw">omer</td><td class="w2p_fc"></td></tr></table><div style="display:none;"><input name="id" type="hidden" value="2" /></div></form>',
        )
        self.auth.logout_bare()
        # Failing impersonation
        # User lacking impersonate membership
        self.auth.login_user(
            self.db(self.db.auth_user.username == "omer").select().first()
        )  # bypass login_bare()
        # self.assertTrue(self.auth.is_logged_in())  # For developing test
        # self.assertFalse(self.auth.is_impersonating())  # For developing test
        self.myassertRaisesRegex(HTTP, "403*", self.auth.impersonate, bart_id)
        self.auth.logout_bare()
        # Try impersonate a non existing user
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        # self.assertTrue(self.auth.is_logged_in())  # For developing test
        # self.assertFalse(self.auth.is_impersonating())  # For developing test
        self.myassertRaisesRegex(
            HTTP, "401*", self.auth.impersonate, 1000
        )  # user with id 1000 shouldn't exist
        # Try impersonate user with id = 0 or '0' when bart impersonating omer
        self.auth.impersonate(user_id=omer_id)
        self.assertTrue(self.auth.is_impersonating())
        self.assertEqual(self.auth.impersonate(user_id=0), None)

    # TODO: def test_update_groups(self):

    def test_groups(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        self.assertEqual(
            self.auth.groups().xml(),
            "<table><tr><td><h3>user_1(1)</h3></td></tr><tr><td><p></p></td></tr></table>",
        )

    def test_not_authorized(self):
        self.current.request.ajax = "facke_ajax_request"
        self.myassertRaisesRegex(HTTP, "403*", self.auth.not_authorized)
        self.current.request.ajax = None
        self.assertEqual(self.auth.not_authorized(), self.auth.messages.access_denied)

    def test_allows_jwt(self):
        self.myassertRaisesRegex(HTTP, "400*", self.auth.allows_jwt)

    # TODO: def test_requires(self):

    # def test_login(self):
    # Basic testing above in "test_basic_blank_forms()" could be refined here

    # TODO: def test_requires_login_or_token(self):
    # TODO: def test_requires_membership(self):
    # TODO: def test_requires_permission(self):
    # TODO: def test_requires_signature(self):

    def test_add_group(self):
        self.assertEqual(
            self.auth.add_group(role="a_group", description="a_group_role_description"),
            self.db(self.db.auth_group.role == "a_group")
            .select(self.db.auth_group.id)
            .first()
            .id,
        )

    def test_del_group(self):
        bart_group_id = 1  # Should be group 1, 'user_1'
        self.assertEqual(self.auth.del_group(group_id=bart_group_id), None)

    def test_id_group(self):
        self.assertEqual(self.auth.id_group(role="user_1"), 1)
        # If role don't exist it return None
        self.assertEqual(self.auth.id_group(role="non_existing_role_name"), None)

    def test_user_group(self):
        self.assertEqual(self.auth.user_group(user_id=1), 1)
        # Bart should be user 1 and it unique group should be 1, 'user_1'

    def test_user_group_role(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        user_group_role = (
            "user_%s"
            % self.db(self.db.auth_user.username == "bart")
            .select(self.db.auth_user.id)
            .first()
            .id
        )
        self.assertEqual(self.auth.user_group_role(), user_group_role)
        self.auth.logout_bare()
        # with user_id args
        self.assertEqual(self.auth.user_group_role(user_id=1), "user_1")
        # test None
        self.auth.settings.create_user_groups = None
        self.assertEqual(self.auth.user_group_role(user_id=1), None)

    def test_has_membership(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        self.assertTrue(self.auth.has_membership("user_1"))
        self.assertFalse(self.auth.has_membership("user_555"))
        self.assertTrue(self.auth.has_membership(group_id=1))
        self.auth.logout_bare()
        self.assertTrue(self.auth.has_membership(role="user_1", user_id=1))
        self.assertTrue(self.auth.has_membership(group_id=1, user_id=1))
        # check that event is logged
        count_log_event_test_before = self.db(self.db.auth_event.id > 0).count()
        self.assertTrue(self.auth.has_membership(group_id=1, user_id=1))
        count_log_event_test_after = self.db(self.db.auth_event.id > 0).count()
        self.assertEqual(count_log_event_test_after, count_log_event_test_before)

    def test_add_membership(self):
        user = (
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        user_id = user.id
        role_name = "test_add_membership_group"
        group_id = self.auth.add_group(role_name)
        self.assertFalse(self.auth.has_membership(role_name))

        self.auth.add_membership(group_id=group_id, user_id=user_id)
        self.assertTrue(self.auth.has_membership(group_id, user_id=user_id))
        self.auth.del_membership(group_id=group_id, user_id=user_id)
        self.assertFalse(self.auth.has_membership(group_id, user_id=user_id))

        self.auth.add_membership(role=role_name, user_id=user_id)
        self.assertTrue(self.auth.has_membership(group_id, user_id=user_id))
        self.auth.del_membership(group_id=group_id, user_id=user_id)
        self.assertFalse(self.auth.has_membership(group_id, user_id=user_id))

        with self.myassertRaisesRegex(ValueError, "^group_id not provided or invalid$"):
            self.auth.add_membership(
                group_id="not_existing_group_name", user_id=user_id
            )
        with self.myassertRaisesRegex(ValueError, "^group_id not provided or invalid$"):
            self.auth.add_membership(role="not_existing_role_name", user_id=user_id)
        with self.myassertRaisesRegex(ValueError, "^user_id not provided or invalid$"):
            self.auth.add_membership(group_id=group_id, user_id=None)
        with self.myassertRaisesRegex(ValueError, "^user_id not provided or invalid$"):
            self.auth.add_membership(role=role_name, user_id=None)

        self.auth.login_user(user)

        self.auth.add_membership(group_id=group_id)
        self.assertTrue(self.auth.has_membership(group_id))
        self.auth.del_membership(group_id=group_id)
        self.assertFalse(self.auth.has_membership(group_id))

        self.auth.add_membership(role=role_name)
        self.assertTrue(self.auth.has_membership(group_id))
        self.auth.del_membership(group_id=group_id)
        self.assertFalse(self.auth.has_membership(group_id))

        # default usage (group_id=role_name)
        self.auth.add_membership(role_name)
        self.assertTrue(self.auth.has_membership(group_id))
        self.auth.del_membership(group_id=group_id)
        self.assertFalse(self.auth.has_membership(group_id))

        # re-adding a membership should return the existing membership
        record0_id = self.auth.add_membership(group_id)
        self.assertTrue(self.auth.has_membership(group_id))
        record1_id = self.auth.add_membership(group_id)
        self.assertEqual(record0_id, record1_id)
        self.auth.del_membership(group_id=group_id)
        self.assertFalse(self.auth.has_membership(group_id))

        with self.myassertRaisesRegex(ValueError, "^group_id not provided or invalid$"):
            self.auth.add_membership(group_id="not_existing_group_name")
        with self.myassertRaisesRegex(ValueError, "^group_id not provided or invalid$"):
            self.auth.add_membership(role="not_existing_role_name")

    def test_del_membership(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        count_log_event_test_before = self.db(self.db.auth_event.id > 0).count()
        user_1_role_id = (
            self.db(self.db.auth_membership.group_id == self.auth.id_group("user_1"))
            .select(self.db.auth_membership.id)
            .first()
            .id
        )
        self.assertEqual(self.auth.del_membership("user_1"), user_1_role_id)
        count_log_event_test_after = self.db(self.db.auth_event.id > 0).count()
        # check that event is logged
        self.assertEqual(count_log_event_test_after, count_log_event_test_before)
        # not logged in test case
        group_id = self.auth.add_group("some_test_group")
        membership_id = self.auth.add_membership("some_test_group")
        self.assertEqual(self.auth.user_groups[group_id], "some_test_group")
        self.auth.logout_bare()
        # not deleted
        self.assertFalse(self.auth.del_membership("some_test_group"))
        self.assertEqual(
            set(self.db.auth_membership(membership_id).as_dict().items()),
            set({"group_id": 2, "user_id": 1, "id": 2}.items()),
        )  # is not deleted
        # deleted
        bart_id = (
            self.db(self.db.auth_user.username == "bart")
            .select(self.db.auth_user.id)
            .first()
            .id
        )
        self.assertTrue(self.auth.del_membership("some_test_group", user_id=bart_id))
        self.assertEqual(
            self.db.auth_membership(membership_id), None
        )  # is really deleted

    def test_has_permission(self):
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        bart_id = (
            self.db(self.db.auth_user.username == "bart")
            .select(self.db.auth_user.id)
            .first()
            .id
        )
        self.auth.add_permission(
            group_id=self.auth.id_group("user_1"),
            name="some_permission",
            table_name="auth_user",
            record_id=0,
        )
        # True case
        self.assertTrue(
            self.auth.has_permission(
                name="some_permission",
                table_name="auth_user",
                record_id=0,
                user_id=bart_id,
                group_id=self.auth.id_group("user_1"),
            )
        )
        # False case
        self.assertFalse(
            self.auth.has_permission(
                name="some_other_permission",
                table_name="auth_user",
                record_id=0,
                user_id=bart_id,
                group_id=self.auth.id_group("user_1"),
            )
        )

    def test_add_permission(self):
        count_log_event_test_before = self.db(self.db.auth_event.id > 0).count()
        permission_id = self.auth.add_permission(
            group_id=self.auth.id_group("user_1"),
            name="some_permission",
            table_name="auth_user",
            record_id=0,
        )
        count_log_event_test_after = self.db(self.db.auth_event.id > 0).count()
        # check that event is logged
        self.assertEqual(count_log_event_test_after, count_log_event_test_before)
        # True case
        permission_count = self.db(self.db.auth_permission.id == permission_id).count()
        self.assertTrue(permission_count)
        # False case
        permission_count = self.db(
            (self.db.auth_permission.group_id == self.auth.id_group("user_1"))
            & (self.db.auth_permission.name == "no_permission")
            & (self.db.auth_permission.table_name == "no_table")
            & (self.db.auth_permission.record_id == 0)
        ).count()
        self.assertFalse(permission_count)
        # corner case
        self.auth.login_user(
            self.db(self.db.auth_user.username == "bart").select().first()
        )  # bypass login_bare()
        permission_id = self.auth.add_permission(
            group_id=0,
            name="user_1_permission",
            table_name="auth_user",
            record_id=0,
        )
        permission_name = (
            self.db(self.db.auth_permission.id == permission_id)
            .select(self.db.auth_permission.name)
            .first()
            .name
        )
        self.assertEqual(permission_name, "user_1_permission")
        # add an existing permission
        permission_id = self.auth.add_permission(
            group_id=0,
            name="user_1_permission",
            table_name="auth_user",
            record_id=0,
        )
        self.assertTrue(permission_id)

    def test_del_permission(self):
        permission_id = self.auth.add_permission(
            group_id=self.auth.id_group("user_1"),
            name="del_permission_test",
            table_name="auth_user",
            record_id=0,
        )
        count_log_event_test_before = self.db(self.db.auth_event.id > 0).count()
        self.assertTrue(
            self.auth.del_permission(
                group_id=self.auth.id_group("user_1"),
                name="del_permission_test",
                table_name="auth_user",
                record_id=0,
            )
        )
        count_log_event_test_after = self.db(self.db.auth_event.id > 0).count()
        # check that event is logged
        self.assertEqual(count_log_event_test_after, count_log_event_test_before)
        # really deleted
        permission_count = self.db(self.db.auth_permission.id == permission_id).count()
        self.assertFalse(permission_count)

    # TODO: def test_accessible_query(self):
    # TODO: def test_archive(self):
    # TODO: def test_wiki(self):
    # TODO: def test_wikimenu(self):
    # End Auth test


class TestAuthTokenLogin(unittest.TestCase):
    """
    Regression tests for Auth.requires_login_or_token().

    A token is an alternative to a password, not a way around it, so it
    has to honor the same account state login_bare() honors: a user with
    a non-blank registration_key (pending/disabled/blocked/verifying) is
    refused, which means blocking a user also revokes its tokens. The
    token must also be unexpired -- auth_token.expires_on was defined but
    never enforced, so any token was valid forever.
    """

    INELIGIBLE_KEYS = (
        "disabled",
        "blocked",
        "pending",
        "pending-approval",
        "verification-key",
    )

    def setUp(self):
        self._make_env()
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        auth = Auth(self.db)
        auth.define_tables(username=True, signature=False, enable_tokens=True)
        self.uid = self.db.auth_user.insert(
            first_name="Bart",
            last_name="Simpson",
            username="bart",
            email="bart@simpson.com",
            password="bart_password",
            registration_key="",
        )
        # a group to check that a refused token loads no permissions either
        group_id = self.db.auth_group.insert(role="admin")
        self.db.auth_membership.insert(user_id=self.uid, group_id=group_id)
        self.db.commit()

    def _make_env(self):
        """A brand new request/session, i.e. an unauthenticated caller."""
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        response = Response()
        session = Session()
        session.connect(request, response)
        current.request = request
        current.response = response
        current.session = session
        current.T = TranslatorFactory("", "en")
        return request

    def _add_token(self, token, expires_on=None):
        kwargs = {"user_id": self.uid, "token": token}
        if expires_on is not None:
            kwargs["expires_on"] = expires_on
        self.db.auth_token.insert(**kwargs)
        self.db.commit()

    def _set_registration_key(self, registration_key):
        self.db.auth_user[self.uid].update_record(
            registration_key=registration_key
        )
        self.db.commit()

    def _login_with(self, token, gae=False):
        """Authenticate from a clean session; returns the Auth instance."""
        from gluon.settings import global_settings

        request = self._make_env()
        request.vars._token = token
        auth = Auth(self.db)
        auth.settings.enable_tokens = True
        previous_gae = global_settings.web2py_runtime_gae
        global_settings.web2py_runtime_gae = gae
        try:
            auth.requires_login_or_token()
        finally:
            global_settings.web2py_runtime_gae = previous_gae
        return auth

    def _assert_denied(self, auth):
        """A refused token starts no session and loads no groups."""
        self.assertIsNone(auth.user)
        self.assertFalse(auth.user_groups)

    def test_valid_token_logs_the_user_in(self):
        self._add_token("live")
        for gae in (False, True):
            with self.subTest(gae=gae):
                auth = self._login_with("live", gae=gae)
                self.assertEqual(auth.user.username, "bart")
                self.assertEqual(list(auth.user_groups.values()), ["admin"])

    def test_unknown_token_is_refused(self):
        self._add_token("live")
        for gae in (False, True):
            with self.subTest(gae=gae):
                self._assert_denied(self._login_with("nosuchtoken", gae=gae))

    def test_expired_token_is_refused(self):
        self._add_token("stale", expires_on=datetime.datetime(2000, 1, 1))
        for gae in (False, True):
            with self.subTest(gae=gae):
                self._assert_denied(self._login_with("stale", gae=gae))

    def test_token_is_refused_for_ineligible_registration_key(self):
        # login_bare() refuses these states; a token must not bypass them
        for gae in (False, True):
            for registration_key in self.INELIGIBLE_KEYS:
                with self.subTest(gae=gae, registration_key=registration_key):
                    token = "%s-%s" % (registration_key, gae)
                    self._add_token(token)
                    self._set_registration_key(registration_key)
                    self._assert_denied(self._login_with(token, gae=gae))

    def test_blank_registration_key_still_allows_token_login(self):
        # the states login_bare() accepts must keep working
        for gae in (False, True):
            for index, registration_key in enumerate((None, "", "   ")):
                with self.subTest(gae=gae, registration_key=registration_key):
                    token = "blank-%s-%s" % (index, gae)
                    self._add_token(token)
                    self._set_registration_key(registration_key)
                    auth = self._login_with(token, gae=gae)
                    self.assertEqual(auth.user.username, "bart")

    def test_blocking_a_user_revokes_an_already_issued_token(self):
        # the reported case: a token issued while the account was healthy
        # must stop working the moment the account is disabled
        self._add_token("issued-before")
        self.assertEqual(self._login_with("issued-before").user.username, "bart")
        self._set_registration_key("disabled")
        self._assert_denied(self._login_with("issued-before"))


class TestAuthAlternateLoginRegistrationKey(unittest.TestCase):
    """
    Regression tests for accounts authenticated by an alternate login
    method or a central login_form. These have no local password, so the
    registration_key check in login_bare() was skipped and a pending,
    disabled or blocked account was still logged in.
    """

    INELIGIBLE_KEYS = ("disabled", "blocked", "pending", "verification-key")

    def setUp(self):
        self._make_env()
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        auth = Auth(self.db)
        auth.define_tables(username=True, signature=False)
        # provisioned by an alternate login method: no local password
        self.uid = self.db.auth_user.insert(
            first_name="Bart",
            last_name="Simpson",
            username="bart",
            email="bart@simpson.com",
            password=None,
            registration_key="",
        )
        self.db.commit()

    def _make_env(self, http_authorization=None):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        if http_authorization:
            request.env.http_authorization = http_authorization
        response = Response()
        session = Session()
        session.connect(request, response)
        current.request = request
        current.response = response
        current.session = session
        current.T = TranslatorFactory("", "en")

    def _set_registration_key(self, registration_key):
        self.db.auth_user[self.uid].update_record(registration_key=registration_key)
        self.db.commit()

    def _auth(self):
        auth = Auth(self.db)
        # stands in for e.g. ldap_auth: the directory accepts the password
        auth.settings.login_methods = [lambda username, password: True]
        return auth

    def _login_form_auth(self):
        class LoginForm(object):
            def get_user(self):
                return dict(username="bart", email="bart@simpson.com")

        auth = Auth(self.db)
        auth.settings.login_form = LoginForm()
        return auth

    def test_login_bare_refuses_ineligible_registration_key(self):
        for registration_key in self.INELIGIBLE_KEYS:
            with self.subTest(registration_key=registration_key):
                self._set_registration_key(registration_key)
                self._make_env()
                self.assertFalse(self._auth().login_bare("bart", "secret"))

    def test_basic_login_refuses_ineligible_registration_key(self):
        credentials = base64.b64encode(b"bart:secret").decode()
        self._set_registration_key("blocked")
        self._make_env(http_authorization="Basic " + credentials)
        auth = self._auth()
        auth.settings.allow_basic_login = True
        self.assertFalse(auth.basic()[2])

    def test_login_bare_still_accepts_eligible_user(self):
        for registration_key in (None, "", "   "):
            with self.subTest(registration_key=registration_key):
                self._set_registration_key(registration_key)
                self._make_env()
                user = self._auth().login_bare("bart", "secret")
                self.assertEqual(user.username, "bart")

    def test_login_form_refuses_ineligible_registration_key(self):
        for registration_key in self.INELIGIBLE_KEYS:
            with self.subTest(registration_key=registration_key):
                self._set_registration_key(registration_key)
                self._make_env()
                auth = self._login_form_auth()
                with self.assertRaises(HTTP) as cm:
                    auth.login(next="/a/c/index")
                self.assertEqual(cm.exception.status, 403)
                self.assertIsNone(current.session.auth)

    def test_login_form_still_logs_in_eligible_user(self):
        self._make_env()
        auth = self._login_form_auth()
        with self.assertRaises(HTTP) as cm:
            auth.login(next="/a/c/index")
        self.assertEqual(cm.exception.status, 303)
        self.assertEqual(current.session.auth.user.username, "bart")


class TestAuthHostHeaderPoisoning(unittest.TestCase):
    """
    Regression tests for Host-header poisoning in Auth.url(scheme=True).

    Without this guard, an attacker can submit a password-reset request
    with `Host: attacker.com` and the framework emails the victim a reset
    link rooted at attacker.com -- the token leaks on click (CWE-640).
    """

    def _make_auth(self, http_host, host_names=None):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        request.env.http_host = http_host
        response = Response()
        session = Session()
        T = TranslatorFactory("", "en")
        session.connect(request, response)
        current.request = request
        current.response = response
        current.session = session
        current.T = T
        db = DAL(DEFAULT_URI, check_reserved=["all"])
        auth = Auth(db, host_names=host_names)
        auth.define_tables(username=True, signature=False)
        auth.settings.function = "user"
        return auth, db

    def tearDown(self):
        # cleanup any tables this test left behind
        try:
            db = getattr(self, "_db", None)
            if db is not None:
                for t in (
                    "auth_cas",
                    "auth_event",
                    "auth_membership",
                    "auth_permission",
                    "auth_group",
                    "auth_user",
                ):
                    if t in db:
                        db[t].drop()
        except Exception:
            pass

    def test_absolute_url_refuses_request_host_without_allowlist(self):
        # Default config: no settings.host, no host_names. The pre-fix
        # behavior used request.env.http_host directly, allowing the
        # attacker to poison absolute URLs. Post-fix: HTTP 500.
        auth, self._db = self._make_auth("attacker.example")
        self.assertIsNone(auth.settings.host)
        with self.assertRaises(HTTP) as cm:
            auth.url("user", args=("reset_password",), scheme=True)
        self.assertEqual(cm.exception.status, 500)

    def test_absolute_url_uses_explicit_settings_host(self):
        # If the developer pinned settings.host, that wins regardless of
        # the attacker's Host header.
        auth, self._db = self._make_auth("attacker.example")
        auth.settings.host = "good.example"
        url = auth.url("user", args=("reset_password",), scheme=True)
        self.assertIn("//good.example", str(url))
        self.assertNotIn("attacker.example", str(url))

    def test_absolute_url_with_host_names_allowlist_accepts_match(self):
        # Host header is in the allowlist -> validated, URL minted.
        auth, self._db = self._make_auth(
            "good.example", host_names=["good.example"]
        )
        url = auth.url("user", args=("reset_password",), scheme=True)
        self.assertIn("//good.example", str(url))

    def test_absolute_url_with_host_names_allowlist_rejects_mismatch(self):
        # Host header is NOT in the allowlist. Auth.__init__ raises 403
        # via select_host before Auth.url() is ever reached -- this is
        # the existing behavior we are relying on, and the test guards
        # against a regression.
        with self.assertRaises(HTTP) as cm:
            self._make_auth("attacker.example", host_names=["good.example"])
        self.assertEqual(cm.exception.status, 403)

    def test_host_names_given_as_a_string(self):
        # issue 1981: one name in appconfig.ini arrives as a string
        auth, self._db = self._make_auth("good.example", host_names="good.example")
        self.assertIn("//good.example", str(auth.url("user", scheme=True)))
        with self.assertRaises(HTTP) as cm:
            self._make_auth("attacker.example", host_names="good.example")
        self.assertEqual(cm.exception.status, 403)

    def test_relative_url_unaffected_by_missing_host(self):
        # scheme=False is the common case and must still work without
        # any host configuration -- we are not breaking that.
        auth, self._db = self._make_auth("attacker.example")
        url = auth.url("user", args=("login",))
        self.assertTrue(str(url).startswith("/"))
        self.assertNotIn("attacker.example", str(url))

    def test_email_reset_password_link_not_poisoned(self):
        # End-to-end: the password-reset link that would have been
        # emailed must not contain the attacker's Host header.
        auth, self._db = self._make_auth("attacker.example")
        auth.settings.host = "good.example"
        link = auth.url(
            "user",
            args=("reset_password",),
            vars={"key": "abc"},
            scheme=True,
        )
        self.assertIn("//good.example", str(link))
        self.assertNotIn("attacker.example", str(link))


class TestAuthTwoFactor(unittest.TestCase):
    """
    Regression tests for the second challenge in Auth.login().

    A two_factor_methods / two_factor_onvalidation callback that returns
    None leaves session.auth_two_factor unset, and the code check used to
    compare the submitted value against str(None). Submitting the literal
    string "None" then passed the second factor (CWE-287).
    """

    def _set_post(self, request, **kw):
        request._get_vars = Storage()
        request._post_vars = Storage(kw)
        request._vars = Storage(kw)

    def _make_auth(self):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        request.env.request_method = "POST"
        response = Response()
        session = Session()
        session.connect(request, response)
        current.request = request
        current.response = response
        current.session = session
        current.T = TranslatorFactory("", "en")
        db = DAL(DEFAULT_URI, check_reserved=["all"])
        auth = Auth(db)
        auth.define_tables(username=True, signature=False)
        auth.settings.registration_requires_verification = False
        auth.settings.registration_requires_approval = False
        auth.register_bare(
            first_name="Bart",
            last_name="Simpson",
            username="bart",
            email="bart@simpson.com",
            password="bart_password",
        )
        auth.csrf_prevention = False
        auth.settings.auth_two_factor_enabled = True
        self._db = db
        return auth, request, session

    def _first_factor(self, auth, request):
        self._set_post(
            request,
            username="bart",
            password="bart_password",
            _formname="login",
        )
        auth.login(next="/")

    def _second_factor(self, auth, request, code):
        self._set_post(request, authentication_code=code, _formname="login")
        try:
            auth.login(next="/")
        except HTTP:
            pass  # redirect to next on success
        return auth.is_logged_in()

    def tearDown(self):
        try:
            db = getattr(self, "_db", None)
            if db is not None:
                for t in (
                    "auth_cas",
                    "auth_event",
                    "auth_membership",
                    "auth_permission",
                    "auth_group",
                    "auth_user",
                ):
                    if t in db:
                        db[t].drop()
        except Exception:
            pass

    def test_two_factor_method_returning_none_rejects_none_literal(self):
        # An external OTP client owns the code, so two_factor_methods
        # returns None -- no code is issued for this session.
        auth, request, session = self._make_auth()
        auth.settings.two_factor_methods = [lambda user, code: None]
        self._first_factor(auth, request)
        self.assertIsNotNone(session.auth_two_factor_user)
        self.assertIsNone(session.auth_two_factor)
        self.assertFalse(self._second_factor(auth, request, "None"))

    def test_onvalidation_returning_none_rejects_none_literal(self):
        # The framework issued a real code, but the onvalidation callback
        # overwrites it with its None return value on a failed check.
        auth, request, session = self._make_auth()
        auth.settings.mailer = Storage(send=lambda **kw: True)
        auth.settings.two_factor_onvalidation = [lambda user, otp: None]
        self._first_factor(auth, request)
        self.assertIsNotNone(session.auth_two_factor_user)
        self.assertFalse(self._second_factor(auth, request, "None"))

    def test_valid_code_still_accepted(self):
        auth, request, session = self._make_auth()
        auth.settings.two_factor_methods = [lambda user, code: "123456"]
        self._first_factor(auth, request)
        self.assertEqual(session.auth_two_factor, "123456")
        self.assertTrue(self._second_factor(auth, request, "123456"))
        self.assertEqual(auth.user.username, "bart")

    def test_wrong_code_still_rejected(self):
        auth, request, session = self._make_auth()
        auth.settings.two_factor_methods = [lambda user, code: "123456"]
        self._first_factor(auth, request)
        self.assertFalse(self._second_factor(auth, request, "654321"))


class TestCrud(unittest.TestCase):
    # With crud.settings.auth set every Crud action is gated by the
    # permission for the operation it performs. search ran its query with no
    # check at all, and the update form deleted the record with only the
    # update permission, which Crud.delete itself refuses.
    def setUp(self):
        self.request = Request(env={})
        self.request.application = "a"
        self.request.controller = "c"
        self.request.function = "f"
        self.request.folder = "applications/admin"
        self.response = Response()
        self.session = Session()
        self.session.connect(self.request, self.response)
        current.request = self.request
        current.response = self.response
        current.session = self.session
        current.T = TranslatorFactory("", "en")
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.db.define_table("t_crud", Field("name"))
        self.record_id = self.db.t_crud.insert(name="keep")
        uid = self.db.auth_user.insert(username="alice", password="x")
        self.auth.login_user(self.db.auth_user(uid))
        self.group_id = self.auth.add_group("editors")
        self.auth.add_membership(self.group_id, uid)
        self.auth.add_permission(self.group_id, "update", "t_crud", self.record_id)
        self.crud = Crud(self.db)
        self.crud.settings.auth = self.auth

    def _post_update(self, ondelete=None, **extra):
        formname = "t_crud/%s" % self.record_id
        # the first call renders the form and issues its formkey
        formkey = self.crud.update(self.db.t_crud, self.record_id, ondelete=ondelete).formkey
        post = dict(
            _formname=formname,
            _formkey=formkey,
            id=str(self.record_id),
            name="keep",
            **extra
        )
        self.request._get_vars = Storage()
        self.request._post_vars = Storage(post)
        self.request._vars = Storage(post)
        return self.crud.update(self.db.t_crud, self.record_id, ondelete=ondelete)

    def test_search_requires_select_permission(self):
        with self.assertRaises(HTTP):
            self.crud.search(self.db.t_crud)
        self.auth.add_permission(self.group_id, "select", "t_crud", 0)
        form, results = self.crud.search(self.db.t_crud)
        self.assertIn("chkname", str(form))

    def test_update_form_does_not_delete_without_delete_permission(self):
        deleted = []
        form = self._post_update(
            ondelete=lambda form, table: deleted.append((form, table)),
            delete_this_record="on",
        )
        self.assertNotIn("delete_this_record", str(form))
        self.assertFalse(self.crud.deleted)
        self.assertEqual(deleted, [])
        self.assertEqual(self.db(self.db.t_crud).count(), 1)

    def test_update_form_deletes_with_delete_permission(self):
        self.auth.add_permission(self.group_id, "delete", "t_crud", self.record_id)
        form = self._post_update(delete_this_record="on")
        self.assertEqual(self.db(self.db.t_crud).count(), 0)


class TestService(unittest.TestCase):
    def setUp(self):
        self.old_request = getattr(current, "request", None)
        self.old_response = getattr(current, "response", None)

    def tearDown(self):
        if self.old_request is None:
            del current.request
        else:
            current.request = self.old_request
        if self.old_response is None:
            del current.response
        else:
            current.response = self.old_response

    def test_jsonrpc2_does_not_mutate_registered_methods(self):
        service = tools.Service()

        @service.jsonrpc
        def legacy():
            return "legacy"

        @service.jsonrpc2
        def modern():
            return "modern"

        current.request = Storage(
            body=io.BytesIO(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "legacy",
                        "params": [],
                    }
                ).encode("utf8")
            ),
            is_local=False,
        )
        current.response = Storage(headers={})

        service.serve_jsonrpc2()

        self.assertEqual(set(service.jsonrpc_procedures), {"legacy"})
        self.assertEqual(set(service.jsonrpc2_procedures), {"modern"})

    def test_serve_csv_neutralizes_formula_injection(self):
        service = tools.Service()

        @service.csv
        def evil():
            # attacker-controlled values that reached the database / response
            return [
                {"name": "=cmd|'/c calc'!A1", "note": "ok"},
                {"name": "+danger", "note": "-2+3"},
            ]

        current.request = Storage(args=["evil"], vars=Storage())
        current.response = Storage(headers={})

        out = service.serve_csv()

        # the dangerous leading characters must be defused with a leading quote
        self.assertIn("'=cmd", out)
        self.assertIn("'+danger", out)
        self.assertIn("'-2+3", out)
        # a benign value is preserved verbatim
        self.assertIn("ok", out)
        # and no raw formula survives at the start of a field
        for field in out.replace("\r", "").split("\n"):
            for cell in field.split(","):
                cell = cell.strip().strip('"')
                self.assertFalse(
                    cell[:1] in ("=", "+", "-", "@"),
                    "unescaped formula cell: %r" % cell,
                )

    def test_serve_csv_rows_branch_neutralizes_formula_injection(self):
        # a @service.csv function may return DAL Rows; those go through
        # pydal's export_to_csv_file() and must be defused on the serialized
        # text, while genuine numeric columns keep their value (not '-5).
        db = DAL(DEFAULT_URI, check_reserved=["all"])
        try:
            db.define_table("evil_rows", Field("name"), Field("amount", "integer"))
            db.evil_rows.insert(name="=cmd|'/c calc'!A1", amount=-5)
            db.commit()

            service = tools.Service()

            @service.csv
            def evil():
                return db(db.evil_rows).select()

            current.request = Storage(args=["evil"], vars=Storage())
            current.response = Storage(headers={})

            out = service.serve_csv()

            self.assertIn("'=cmd", out)  # string formula neutralized
            self.assertIn(",-5", out)  # genuine number preserved
            self.assertNotIn("'-5", out)
        finally:
            db.evil_rows.drop()
            db.close()


# TODO: class TestPluginManager(unittest.TestCase):


# TODO: class TestWiki(unittest.TestCase):


# TODO: class TestConfig(unittest.TestCase):


class TestToolsFunctions(unittest.TestCase):
    """
    Test suite for all the tools.py functions
    """

    def test_csv_safe_neutralizes_formula_prefixes(self):
        # string cells starting with a formula trigger get quoted ...
        for payload in ("=1+1", "+1", "-1+cmd", "@SUM(A1)", "\tx", "\rx"):
            self.assertEqual(csv_safe(payload), "'" + payload)
        # ... while harmless strings and non-strings are left untouched
        self.assertEqual(csv_safe("hello"), "hello")
        self.assertEqual(csv_safe("a=b"), "a=b")
        self.assertEqual(csv_safe(""), "")
        self.assertEqual(csv_safe(-5), -5)
        self.assertEqual(csv_safe(3.14), 3.14)
        self.assertEqual(csv_safe(None), None)

    def test_csv_safe_text_neutralizes_serialized_rows(self):
        # text emitted by a writer we do not control (e.g. pydal's
        # export_to_csv_file) is re-parsed and dangerous cells get quoted
        src = "id,name\r\n1,=cmd|'/C calc'!A0\r\n2,@SUM(1+1)\r\n"
        out = csv_safe_text(src)
        self.assertIn("'=cmd|'/C calc'!A0", out)
        self.assertIn("'@SUM(1+1)", out)
        self.assertNotIn(",=cmd", out)
        # genuine numbers keep their type/meaning, structure is preserved
        out = csv_safe_text("a,b\r\n-5,3.14\r\n")
        self.assertIn("-5,3.14", out)
        self.assertNotIn("'-5", out)
        # a value carrying the delimiter still round-trips (quoting preserved)
        self.assertIn('"x, y"', csv_safe_text('h\r\n"x, y"\r\n'))
        # TSV uses a tab delimiter
        self.assertIn("\t'=evil", csv_safe_text("h\tk\r\nok\t=evil\r\n", delimiter="\t"))
        # empty / falsy input is returned untouched
        self.assertEqual(csv_safe_text(""), "")
        self.assertEqual(csv_safe_text(None), None)

    def test_prettydate(self):
        # plain
        now = datetime.datetime.now()
        self.assertEqual(prettydate(d=now), "now")
        one_second = now - datetime.timedelta(seconds=1)
        self.assertEqual(prettydate(d=one_second), "1 second ago")
        more_than_one_second = now - datetime.timedelta(seconds=2)
        self.assertEqual(prettydate(d=more_than_one_second), "2 seconds ago")
        one_minute = now - datetime.timedelta(seconds=60)
        self.assertEqual(prettydate(d=one_minute), "1 minute ago")
        more_than_one_minute = now - datetime.timedelta(seconds=61)
        self.assertEqual(prettydate(d=more_than_one_minute), "1 minute ago")
        two_minutes = now - datetime.timedelta(seconds=120)
        self.assertEqual(prettydate(d=two_minutes), "2 minutes ago")
        more_than_two_minutes = now - datetime.timedelta(seconds=121)
        self.assertEqual(prettydate(d=more_than_two_minutes), "2 minutes ago")
        one_hour = now - datetime.timedelta(seconds=60 * 60)
        self.assertEqual(prettydate(d=one_hour), "1 hour ago")
        more_than_one_hour = now - datetime.timedelta(seconds=3601)
        self.assertEqual(prettydate(d=more_than_one_hour), "1 hour ago")
        two_hours = now - datetime.timedelta(seconds=2 * 60 * 60)
        self.assertEqual(prettydate(d=two_hours), "2 hours ago")
        more_than_two_hours = now - datetime.timedelta(seconds=2 * 60 * 60 + 1)
        self.assertEqual(prettydate(d=more_than_two_hours), "2 hours ago")
        one_day = now - datetime.timedelta(days=1)
        self.assertEqual(prettydate(d=one_day), "1 day ago")
        more_than_one_day = now - datetime.timedelta(days=2)
        self.assertEqual(prettydate(d=more_than_one_day), "2 days ago")
        one_week = now - datetime.timedelta(days=7)
        self.assertEqual(prettydate(d=one_week), "1 week ago")
        more_than_one_week = now - datetime.timedelta(days=8)
        self.assertEqual(prettydate(d=more_than_one_week), "1 week ago")
        two_weeks = now - datetime.timedelta(days=14)
        self.assertEqual(prettydate(d=two_weeks), "2 weeks ago")
        more_than_two_weeks = now - datetime.timedelta(days=15)
        self.assertEqual(prettydate(d=more_than_two_weeks), "2 weeks ago")
        three_weeks = now - datetime.timedelta(days=21)
        self.assertEqual(prettydate(d=three_weeks), "3 weeks ago")
        one_month = now - datetime.timedelta(days=27)
        self.assertEqual(prettydate(d=one_month), "1 month ago")
        more_than_one_month = now - datetime.timedelta(days=28)
        self.assertEqual(prettydate(d=more_than_one_month), "1 month ago")
        two_months = now - datetime.timedelta(days=60)
        self.assertEqual(prettydate(d=two_months), "2 months ago")
        three_months = now - datetime.timedelta(days=90)
        self.assertEqual(prettydate(d=three_months), "3 months ago")
        one_year = now - datetime.timedelta(days=365)
        self.assertEqual(prettydate(d=one_year), "1 year ago")
        more_than_one_year = now - datetime.timedelta(days=366)
        self.assertEqual(prettydate(d=more_than_one_year), "1 year ago")
        two_years = now - datetime.timedelta(days=2 * 365)
        self.assertEqual(prettydate(d=two_years), "2 years ago")
        more_than_two_years = now - datetime.timedelta(days=2 * 365 + 1)
        self.assertEqual(prettydate(d=more_than_two_years), "2 years ago")
        # date()
        d = now.date()
        self.assertEqual(prettydate(d=d), "now")
        one_day = now.date() - datetime.timedelta(days=1)
        self.assertEqual(prettydate(d=one_day), "1 day ago")
        tow_days = now.date() - datetime.timedelta(days=2)
        self.assertEqual(prettydate(d=tow_days), "2 days ago")
        # from now
        # from now is picky depending of the execution time, so we can't use sharp value like 1 second or 1 day
        in_one_minute = now - datetime.timedelta(seconds=-65)
        self.assertEqual(prettydate(d=in_one_minute), "1 minute from now")
        in_twenty_three_hours = now - datetime.timedelta(hours=-23.5)
        self.assertEqual(prettydate(d=in_twenty_three_hours), "23 hours from now")
        in_one_year = now - datetime.timedelta(days=-366)
        self.assertEqual(prettydate(d=in_one_year), "1 year from now")
        # utc=True
        now = utcnow()
        self.assertEqual(prettydate(d=now, utc=True), "now")
        one_second = now - datetime.timedelta(seconds=1)
        self.assertEqual(prettydate(d=one_second, utc=True), "1 second ago")
        # not d or invalid date
        self.assertEqual(prettydate(d=None), "")
        self.assertEqual(prettydate(d="invalid_date"), "[invalid date]")


pjoin = os.path.join


def have_symlinks():
    return os.name == "posix"


class Test_Expose__in_base(unittest.TestCase):
    def test_in_base(self):
        are_under = [
            # (sub, base)
            ("/foo/bar", "/foo"),
            ("/foo", "/foo"),
            ("/foo", "/"),
            ("/", "/"),
        ]
        for sub, base in are_under:
            self.assertTrue(
                Expose._Expose__in_base(subdir=sub, basedir=base, sep="/"),
                "%s is not under %s" % (sub, base),
            )

    def test_not_in_base(self):
        are_not_under = [
            # (sub, base)
            ("/foobar", "/foo"),
            ("/foo", "/foo/bar"),
            ("/bar", "/foo"),
            ("/foo/bar", "/bar"),
            ("/", "/x"),
        ]
        for sub, base in are_not_under:
            self.assertFalse(
                Expose._Expose__in_base(subdir=sub, basedir=base, sep="/"),
                "%s should not be under %s" % (sub, base),
            )


class TestExpose(unittest.TestCase):
    def setUp(self):
        self.base_dir = tempfile.mkdtemp()

        self.make_dirs()
        self.touch_files()
        self.make_readme()
        if have_symlinks():
            self.make_symlinks()

        # $BASE/
        # |-- inside/
        # |   |-- dir1/
        # |   |   |-- file1
        # |   |   `-- file2
        # |   |-- dir2/
        # |   |   |-- link_to_dir1/@ -> $BASE/inside/dir1/
        # |   |   `-- link_to_file1@ -> $BASE/inside/dir1/file1
        # |   |-- link_to_outside/@ -> $BASE/outside/
        # |   |-- link_to_file3@ -> $BASE/outside/file3
        # |   `-- README
        # `-- outside/
        #     `-- file3

        self.set_expectations()
        tools.URL = lambda args: URL(a="a", c="c", f="f", args=args)

    def tearDown(self):
        tools.URL = URL
        shutil.rmtree(self.base_dir)

    def make_dirs(self):
        """setup directory structure"""
        for d in (["inside"], ["inside", "dir1"], ["inside", "dir2"], ["outside"]):
            os.mkdir(pjoin(self.base_dir, *d))

    def touch_files(self):
        """create some files"""
        for f in (
            ["inside", "dir1", "file1"],
            ["inside", "dir1", "file2"],
            ["outside", "file3"],
        ):
            with open(pjoin(self.base_dir, *f), "a"):
                pass

    def make_readme(self):
        with open(pjoin(self.base_dir, "inside", "README"), "w") as f:
            f.write("README content")

    def make_symlinks(self):
        """setup extension for posix systems"""
        # inside links
        os.symlink(
            pjoin(self.base_dir, "inside", "dir1"),
            pjoin(self.base_dir, "inside", "dir2", "link_to_dir1"),
        )
        os.symlink(
            pjoin(self.base_dir, "inside", "dir1", "file1"),
            pjoin(self.base_dir, "inside", "dir2", "link_to_file1"),
        )
        # outside links
        os.symlink(
            pjoin(self.base_dir, "outside"),
            pjoin(self.base_dir, "inside", "link_to_outside"),
        )
        os.symlink(
            pjoin(self.base_dir, "outside", "file3"),
            pjoin(self.base_dir, "inside", "link_to_file3"),
        )

    def set_expectations(self):
        url = lambda args: URL("a", "c", "f", args=args)

        self.expected_folders = {}
        self.expected_folders["inside"] = SPAN(
            H3("Folders"),
            TABLE(
                TR(TD(A("dir1", _href=url(args=["dir1"])))),
                TR(TD(A("dir2", _href=url(args=["dir2"])))),
                _class="table",
            ),
        )
        self.expected_folders[pjoin("inside", "dir1")] = ""
        if have_symlinks():
            self.expected_folders[pjoin("inside", "dir2")] = SPAN(
                H3("Folders"),
                TABLE(
                    TR(TD(A("link_to_dir1", _href=url(args=["dir2", "link_to_dir1"])))),
                    _class="table",
                ),
            )
        else:
            self.expected_folders[pjoin("inside", "dir2")] = ""

        self.expected_files = {}
        self.expected_files["inside"] = SPAN(
            H3("Files"),
            TABLE(
                TR(TD(A("README", _href=url(args=["README"]))), TD("")),
                _class="table",
            ),
        )
        self.expected_files[pjoin("inside", "dir1")] = SPAN(
            H3("Files"),
            TABLE(
                TR(TD(A("file1", _href=url(args=["dir1", "file1"]))), TD("")),
                TR(TD(A("file2", _href=url(args=["dir1", "file2"]))), TD("")),
                _class="table",
            ),
        )
        if have_symlinks():
            self.expected_files[pjoin("inside", "dir2")] = SPAN(
                H3("Files"),
                TABLE(
                    TR(
                        TD(
                            A(
                                "link_to_file1",
                                _href=url(args=["dir2", "link_to_file1"]),
                            )
                        ),
                        TD(""),
                    ),
                    _class="table",
                ),
            )
        else:
            self.expected_files[pjoin("inside", "dir2")] = ""

    def make_expose(self, base, show="", follow_symlink_out=False):
        current.request = Request(env={})
        current.request.raw_args = show
        current.request.args = show.split("/")
        return Expose(
            base=pjoin(self.base_dir, base),
            basename=base,
            follow_symlink_out=follow_symlink_out,
        )

    def test_expose_inside_state(self):
        expose = self.make_expose(base="inside", show="")
        self.assertEqual(expose.args, [])
        self.assertEqual(expose.folders, ["dir1", "dir2"])
        self.assertEqual(expose.filenames, ["README"])

    @unittest.skipUnless(have_symlinks(), "requires symlinks")
    def test_expose_inside_state_floow_symlink_out(self):
        expose = self.make_expose(base="inside", show="", follow_symlink_out=True)
        self.assertEqual(expose.args, [])
        self.assertEqual(expose.folders, ["dir1", "dir2", "link_to_outside"])
        self.assertEqual(expose.filenames, ["README", "link_to_file3"])

    def test_expose_inside_dir1_state(self):
        expose = self.make_expose(base="inside", show="dir1")
        self.assertEqual(expose.args, ["dir1"])
        self.assertEqual(expose.folders, [])
        self.assertEqual(expose.filenames, ["file1", "file2"])

    def test_expose_inside_dir2_state(self):
        expose = self.make_expose(base="inside", show="dir2")
        self.assertEqual(expose.args, ["dir2"])
        if have_symlinks():
            self.assertEqual(expose.folders, ["link_to_dir1"])
            self.assertEqual(expose.filenames, ["link_to_file1"])
        else:
            self.assertEqual(expose.folders, [])
            self.assertEqual(expose.filenames, [])

    def test_expose_base_inside_state(self):
        expose = self.make_expose(base="", show="inside")
        self.assertEqual(expose.args, ["inside"])
        if have_symlinks():
            self.assertEqual(expose.folders, ["dir1", "dir2", "link_to_outside"])
            self.assertEqual(expose.filenames, ["README", "link_to_file3"])
        else:
            self.assertEqual(expose.folders, ["dir1", "dir2"])
            self.assertEqual(expose.filenames, ["README"])

    def test_expose_base_inside_dir2_state(self):
        expose = self.make_expose(base="", show="inside/dir2")
        self.assertEqual(expose.args, ["inside", "dir2"])
        if have_symlinks():
            self.assertEqual(expose.folders, ["link_to_dir1"])
            self.assertEqual(expose.filenames, ["link_to_file1"])
        else:
            self.assertEqual(expose.folders, [])
            self.assertEqual(expose.filenames, [])

    def assertSameXML(self, a, b):
        self.assertEqual(
            a if isinstance(a, str) else a.xml(), b if isinstance(b, str) else b.xml()
        )

    def run_test_xml_for(self, base, show):
        expose = self.make_expose(base, show)
        path = pjoin(base, show).rstrip(os.path.sep)
        request = Request(env={})
        self.assertSameXML(expose.table_files(), self.expected_files[path])
        self.assertSameXML(expose.table_folders(), self.expected_folders[path])

    def test_xml_inside(self):
        self.run_test_xml_for(base="inside", show="")

    def test_xml_dir1(self):
        self.run_test_xml_for(base="inside", show="dir1")

    def test_xml_dir2(self):
        self.run_test_xml_for(base="inside", show="dir2")

    def test_file_not_found(self):
        with self.assertRaises(HTTP):
            self.make_expose(base="inside", show="dir1/file_not_found")

    def test_not_authorized(self):
        with self.assertRaises(HTTP):
            self.make_expose(base="inside", show="link_to_file3")

    def test_private_entries_hidden_from_listing(self):
        # Guard that the relative-path isprivate() keeps filtering "private"
        # components and editor backups (*~) out of the listing (dotfiles are
        # also excluded by glob itself).
        inside = pjoin(self.base_dir, "inside")
        for name in (".hidden", ".env", "secret.txt~"):
            with open(pjoin(inside, name), "a"):
                pass
        os.mkdir(pjoin(inside, ".git"))
        os.mkdir(pjoin(inside, "private"))
        expose = self.make_expose(base="inside", show="")
        self.assertNotIn(".hidden", expose.filenames)
        self.assertNotIn(".env", expose.filenames)
        self.assertNotIn("secret.txt~", expose.filenames)
        self.assertNotIn(".git", expose.folders)
        self.assertNotIn("private", expose.folders)
        # non-private entries must still be listed
        self.assertIn("README", expose.filenames)
        self.assertEqual(sorted(expose.folders), ["dir1", "dir2"])

    def test_private_file_not_downloadable(self):
        # Regression: the direct-download branch never applied isprivate(), so
        # a file hidden from the listing was still served on a direct request.
        inside = pjoin(self.base_dir, "inside")
        with open(pjoin(inside, ".env"), "w") as fp:
            fp.write("SECRET=1")
        with self.assertRaises(HTTP) as ctx:
            self.make_expose(base="inside", show=".env")
        self.assertEqual(ctx.exception.status, 404)

    def test_base_with_private_component_lists_files(self):
        # Regression: "private" in <absolute path> previously hid every file
        # when the base directory itself contained a "private" component.
        os.mkdir(pjoin(self.base_dir, "private"))
        os.mkdir(pjoin(self.base_dir, "private", "pub"))
        with open(pjoin(self.base_dir, "private", "pub", "visible.txt"), "a"):
            pass
        expose = self.make_expose(base=pjoin("private", "pub"), show="")
        self.assertIn("visible.txt", expose.filenames)

    def test_isprivate_fails_closed_when_relpath_raises(self):
        # When the path cannot be made relative to base (e.g. a different
        # drive on Windows raises ValueError), isprivate() must fail closed
        # and treat the entry as private.
        expose = self.make_expose(base="inside", show="")
        real_relpath = os.path.relpath

        def boom(*args, **kwargs):
            raise ValueError("path is on mount '%s', start on '%s'" % args[:2])

        os.path.relpath = boom
        try:
            self.assertTrue(expose.isprivate(pjoin(self.base_dir, "inside", "x")))
        finally:
            os.path.relpath = real_relpath


class Test_OpenRedirectPrevention(unittest.TestCase):
    def test_open_redirect(self):
        bad_urls = [
            "/",
            "//",
            "~/",
            "//example.com",
            "///example.com",
            "/\\example.com",
            "/\\example.com",
            "~/example.com",
            "//example.com/a/b/c",
            "//example.com/a/b/c",
            "~/example.com/a/b/c",
            "\\\\/example.com",
            "\\\\example.com",
            "\\\\\\example.com",
            "\\\\\\\\example.com",
            "\\\\\\\\\\example.com",
        ]
        good_urls = [
            "a/b/c",
            "/a",
            "/a/b",
            "/a/b/c",
            "//test.com",
            "//test.com/a/c",
            "http://test.com/a/c",
            "https://test.com/a/c",
        ]
        prefixes = ["", ":", "http:", "https:", "ftp:"]
        for prefix in prefixes:
            for url in bad_urls:
                self.assertEqual(prevent_open_redirect(prefix + url, "test.com"), None)
        for prefix in prefixes:
            for url in good_urls:
                self.assertEqual(prevent_open_redirect(url, "test.com"), url)
        # extra corner cases
        self.assertEqual(prevent_open_redirect("https:/example.com"), None)
        self.assertEqual(prevent_open_redirect("/%09/www.example.org/"), None)
        # C0 control characters / DEL must be rejected: they can bypass the
        # prefix checks and be stripped by browsers from the Location header.
        for c in ("\x00", "\x01", "\x08", "\x0e", "\x1f", "\x7f"):
            self.assertEqual(
                prevent_open_redirect(c + "//evil.com", "test.com"), None)
            self.assertEqual(
                prevent_open_redirect("/foo" + c + "bar", "test.com"), None)


class TestCASServiceAllowlist(unittest.TestCase):
    """Regression tests for the CAS provider service-URL allowlist.

    Before this guard was added, `Auth.cas_login` accepted any value for
    `request.vars.service` and redirected the authenticated user there with
    a freshly-minted CAS ticket appended, leaking the ticket to attacker-
    controlled origins.
    """

    def setUp(self):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        request.env.http_host = "cas.example.com"
        request.env.remote_addr = "127.0.0.1"
        response = Response()
        session = Session()
        T = TranslatorFactory("", "en")
        session.connect(request, response)
        from gluon.globals import current

        current.request = request
        current.response = response
        current.session = session
        current.T = T
        self.current = current
        self.request = request
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.auth.settings.cas_domains = ["cas.example.com"]

    def tearDown(self):
        self.db.commit()
        self.db.close()

    def test_default_denies_external_service(self):
        # No allowlist configured → only same-host services accepted.
        self.assertFalse(
            self.auth._is_allowed_cas_service("https://evil.example/")
        )
        self.assertFalse(
            self.auth._is_allowed_cas_service("http://evil.example/path")
        )

    def test_default_allows_same_host_service(self):
        self.assertTrue(
            self.auth._is_allowed_cas_service("https://cas.example.com/app")
        )

    def test_list_allowlist_exact_and_origin_match(self):
        self.auth.settings.cas_allowed_services = [
            "https://relying.example/app",
            "https://other.example",
        ]
        self.assertTrue(
            self.auth._is_allowed_cas_service("https://relying.example/app")
        )
        self.assertTrue(
            self.auth._is_allowed_cas_service("https://other.example")
        )
        # Different path, no trailing-slash prefix entry → reject.
        self.assertFalse(
            self.auth._is_allowed_cas_service("https://relying.example/other")
        )

    def test_list_allowlist_prefix_requires_trailing_slash(self):
        # Prefix-match entries must end with "/" so that "https://good.example"
        # does not match "https://good.example.attacker.com/...".
        self.auth.settings.cas_allowed_services = ["https://good.example/"]
        self.assertTrue(
            self.auth._is_allowed_cas_service("https://good.example/")
        )
        self.assertTrue(
            self.auth._is_allowed_cas_service("https://good.example/anything")
        )
        self.assertFalse(
            self.auth._is_allowed_cas_service(
                "https://good.example.attacker.com/x"
            )
        )

    def test_callable_allowlist(self):
        self.auth.settings.cas_allowed_services = (
            lambda u: u.startswith("https://ok.example/")
        )
        self.assertTrue(
            self.auth._is_allowed_cas_service("https://ok.example/foo")
        )
        self.assertFalse(
            self.auth._is_allowed_cas_service("https://nope.example/foo")
        )

    def test_rejects_non_https_schemes(self):
        # http:// is rejected even if explicitly listed: tickets would be
        # exposed in plaintext in transit and in proxy/server access logs.
        self.auth.settings.cas_allowed_services = [
            "http://internal.example/",
            "http://internal.example/app",
        ]
        self.assertFalse(
            self.auth._is_allowed_cas_service("http://internal.example/")
        )
        self.assertFalse(
            self.auth._is_allowed_cas_service("http://internal.example/app")
        )
        # Non-http schemes are also rejected.
        self.auth.settings.cas_allowed_services = ["javascript:alert(1)"]
        self.assertFalse(
            self.auth._is_allowed_cas_service("javascript:alert(1)")
        )
        self.assertFalse(self.auth._is_allowed_cas_service("file:///etc/passwd"))
        self.assertFalse(self.auth._is_allowed_cas_service("ftp://example/"))

    def test_rejects_control_characters(self):
        # CRLF / NUL must not be accepted — browsers strip them from
        # Location headers and the residual prefix would bypass the check.
        self.auth.settings.cas_allowed_services = ["https://ok.example/"]
        self.assertFalse(
            self.auth._is_allowed_cas_service(
                "https://ok.example/\r\nLocation: https://evil/"
            )
        )
        self.assertFalse(
            self.auth._is_allowed_cas_service("https://ok.example/\x00")
        )

    def test_cas_login_blocks_disallowed_service(self):
        # Reproduces the original bug: a request to cas/login with an
        # attacker-controlled service URL must be rejected, not redirected.
        self.request.vars.service = "https://attacker.example/"
        with self.assertRaises(HTTP) as ctx:
            self.auth.cas_login()
        self.assertEqual(ctx.exception.status, 403)

    def test_cas_login_does_not_poison_session_with_invalid_service(self):
        # An invalid request.vars.service must not overwrite a previously
        # stored session._cas_service value.
        self.current.session._cas_service = "https://cas.example.com/legit"
        self.request.vars.service = "https://attacker.example/"
        with self.assertRaises(HTTP):
            self.auth.cas_login()
        self.assertEqual(
            self.current.session._cas_service, "https://cas.example.com/legit"
        )

    def test_cas_validate_refuses_ticket_for_disallowed_service(self):
        user_id = self.db.auth_user.insert(
            username="alice", email="alice@example.com", password="x"
        )
        self.db.commit()
        table = self.auth.table_cas()
        ticket = "ST-test-ticket-1234567890"
        table.insert(
            service="https://attacker.example/",
            user_id=user_id,
            ticket=ticket,
            created_on=self.request.now,
            renew=False,
        )
        self.db.commit()
        self.request.vars.ticket = ticket
        with self.assertRaises(HTTP) as ctx:
            self.auth.cas_validate(version=2)
        # cas_validate always returns 200 with an XML body. Failure is signalled
        # in the body, not the status code.
        self.assertEqual(ctx.exception.status, 200)
        body = ctx.exception.body
        if isinstance(body, bytes):
            body = body.decode("utf8")
        self.assertIn("authenticationFailure", body)
        # And the stored ticket must have been purged.
        self.assertIsNone(table(ticket=ticket))

    def _cas_validate_ticket(self, service, ticket):
        self.request.vars.clear()
        self.request.vars.service = service
        self.request.vars.ticket = ticket
        with self.assertRaises(HTTP) as ctx:
            self.auth.cas_validate(version=2)
        body = ctx.exception.body
        if isinstance(body, bytes):
            body = body.decode("utf8")
        return body

    def test_cas_validate_requires_matching_service(self):
        # A ticket issued for one relying party must not validate for another,
        # otherwise whoever receives it can replay it to log in elsewhere.
        user_id = self.db.auth_user.insert(
            username="alice", email="alice@example.com", password="x"
        )
        table = self.auth.table_cas()
        ticket = "ST-test-ticket-service-a"
        table.insert(
            service="https://cas.example.com/a/default/user/login",
            user_id=user_id,
            ticket=ticket,
            created_on=self.request.now,
            renew=False,
        )
        self.db.commit()
        body = self._cas_validate_ticket(
            "https://cas.example.com/b/default/user/login", ticket
        )
        self.assertIn("authenticationFailure", body)
        self.assertNotIn("alice", body)
        self.assertIsNone(table(ticket=ticket))

        table.insert(
            service="https://cas.example.com/a/default/user/login",
            user_id=user_id,
            ticket=ticket,
            created_on=self.request.now,
            renew=False,
        )
        self.db.commit()
        body = self._cas_validate_ticket(
            "https://cas.example.com/a/default/user/login", ticket
        )
        self.assertIn("authenticationSuccess", body)
        self.assertIn("alice", body)


class TestFetch(unittest.TestCase):
    def setUp(self):
        # fetch() has an import inside, and web2py's importer uses the request
        current.request = Request(env={})
        current.request.folder = "applications/admin"

    def test_post_data_is_sent_as_bytes(self):
        with mock.patch("gluon.tools.urlopen") as urlopen:
            urlopen.return_value.read.return_value = b"ok"
            self.assertEqual(
                tools.fetch("http://example.com/", data={"a": "1", "b": "é"}), b"ok"
            )
            request = urlopen.call_args[0][0]
            self.assertEqual(request.data, b"a=1&b=%C3%A9")
            self.assertEqual(request.get_method(), "POST")
            tools.fetch("http://example.com/")
            request = urlopen.call_args[0][0]
            self.assertIsNone(request.data)
            self.assertEqual(request.get_method(), "GET")
