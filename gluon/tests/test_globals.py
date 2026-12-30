#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
    Unit tests for gluon.globals
"""


import re
import os
import shutil
import tempfile
import unittest
from http.cookies import SimpleCookie
from io import BytesIO

from pydal import DAL

from gluon.html import XML, URL, SCRIPT
from gluon.globals import current, Request, Response, Session
from gluon.settings import global_settings
from gluon.http import HTTP
from gluon.rewrite import regex_url_in
from gluon.streamer import stream_file_or_304_or_206


def setup_clean_session():
    request = Request(env={})
    request.application = "a"
    request.controller = "c"
    request.function = "f"
    request.folder = "applications/admin"
    response = Response()
    session = Session()
    session.connect(request, response)
    from gluon.globals import current

    current.request = request
    current.response = response
    current.session = session
    return current


def setup_clean_cookie_session():
    request = Request(env={})
    request.application = "a"
    request.controller = "c"
    request.function = "f"
    request.folder = "applications/admin"
    response = Response()
    session = Session()

    from gluon.globals import current

    current.request = request
    current.response = response
    current.session = session
    session.connect(request, response, cookie_key="secret")
    return current


class testRequest(unittest.TestCase):
    def setUp(self):
        from gluon.globals import current

        current.response = Response()

    def test_restful_simple(self):
        env = {"request_method": "GET", "PATH_INFO": "/welcome/default/index/1.pdf"}
        r = Request(env)
        regex_url_in(r, env)

        @r.restful()
        def simple_rest():
            def GET(*args, **vars):
                return args[0]

            return locals()

        self.assertEqual(simple_rest(), "1")

    def test_restful_calls_post(self):
        env = {"request_method": "POST", "PATH_INFO": "/welcome/default/index"}
        r = Request(env)
        regex_url_in(r, env)

        @r.restful()
        def post_rest():
            def POST(*args, **vars):
                return "I posted"

            return locals()

        self.assertEqual(post_rest(), "I posted")

    def test_restful_ignore_extension(self):
        env = {"request_method": "GET", "PATH_INFO": "/welcome/default/index/127.0.0.1"}
        r = Request(env)
        regex_url_in(r, env)

        @r.restful(ignore_extension=True)
        def ignore_rest():
            def GET(*args, **vars):
                return args[0]

            return locals()

        self.assertEqual(ignore_rest(), "127.0.0.1")

    def test_vars_does_not_change_get_vars(self):
        body = b"a=3&b=4&c=5&c=6"
        r = Request(
            {
                "request_method": "POST",
                "query_string": "a=1&a=2&b=1",
                "CONTENT_TYPE": "application/x-www-form-urlencoded",
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": BytesIO(body),
            }
        )
        self.assertEqual(r.vars, {"a": ["1", "2", "3"], "b": ["1", "4"], "c": ["5", "6"]})
        self.assertEqual(r.get_vars, {"a": ["1", "2"], "b": "1"})
        self.assertEqual(r.post_vars, {"a": "3", "b": "4", "c": ["5", "6"]})
        r.body.close()


class testResponse(unittest.TestCase):
    # port from python 2.7, needed for 2.5 and 2.6 tests
    def assertRegexpMatches(self, text, expected_regexp, msg=None):
        """Fail the test unless the text matches the regular expression."""
        if isinstance(expected_regexp, str):
            expected_regexp = re.compile(expected_regexp)
        if not expected_regexp.search(text):
            msg = msg or "Regexp didn't match"
            msg = "%s: %r not found in %r" % (msg, expected_regexp.pattern, text)
            raise self.failureException(msg)

    def test_include_files(self):
        setup_clean_session()

        def return_includes(response, extensions=None):
            response.include_files(extensions)
            return response.body.getvalue()

        response = Response()
        response.files.append(URL("a", "static", "css/file.css"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<link href="/a/static/css/file.css" rel="stylesheet" type="text/css" />',
        )

        response = Response()
        response.files.append(URL("a", "static", "css/file.js"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="/a/static/css/file.js" type="text/javascript"></script>',
        )

        response = Response()
        response.files.append(URL("a", "static", "css/file.coffee"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="/a/static/css/file.coffee" type="text/coffee"></script>',
        )

        response = Response()
        response.files.append(URL("a", "static", "css/file.ts"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="/a/static/css/file.ts" type="text/typescript"></script>',
        )

        response = Response()
        response.files.append(URL("a", "static", "css/file.less"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<link href="/a/static/css/file.less" rel="stylesheet/less" type="text/css" />',
        )

        response = Response()
        response.files.append(("css:inline", "background-color; white;"))
        content = return_includes(response)
        self.assertEqual(
            content, '<style type="text/css">\nbackground-color; white;\n</style>'
        )

        response = Response()
        response.files.append(("js:inline", 'alert("hello")'))
        content = return_includes(response)
        self.assertEqual(
            content, '<script type="text/javascript">\nalert("hello")\n</script>'
        )

        response = Response()
        response.files.append("https://code.jquery.com/jquery-1.11.3.min.js")
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="https://code.jquery.com/jquery-1.11.3.min.js" type="text/javascript"></script>',
        )

        response = Response()
        response.files.append("https://code.jquery.com/jquery-1.11.3.min.js?var=0")
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="https://code.jquery.com/jquery-1.11.3.min.js?var=0" type="text/javascript"></script>',
        )

        response = Response()
        response.files.append("https://code.jquery.com/jquery-1.11.3.min.js?var=0")
        response.files.append("https://code.jquery.com/jquery-1.11.3.min.js?var=0")
        response.files.append(URL("a", "static", "css/file.css"))
        response.files.append(URL("a", "static", "css/file.css"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="https://code.jquery.com/jquery-1.11.3.min.js?var=0" type="text/javascript"></script>'
            + '<link href="/a/static/css/file.css" rel="stylesheet" type="text/css" />',
        )

        response = Response()
        response.files.append(("js", "http://maps.google.com/maps/api/js?sensor=false"))
        response.files.append("https://code.jquery.com/jquery-1.11.3.min.js?var=0")
        response.files.append(URL("a", "static", "css/file.css"))
        response.files.append(URL("a", "static", "css/file.ts"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="http://maps.google.com/maps/api/js?sensor=false" type="text/javascript"></script>'
            + '<script src="https://code.jquery.com/jquery-1.11.3.min.js?var=0" type="text/javascript"></script>'
            + '<link href="/a/static/css/file.css" rel="stylesheet" type="text/css" />'
            + '<script src="/a/static/css/file.ts" type="text/typescript"></script>',
        )

        response = Response()
        response.files.append(URL("a", "static", "css/file.js"))
        response.files.append(URL("a", "static", "css/file.css"))
        content = return_includes(response, extensions=["css"])
        self.assertEqual(
            content,
            '<link href="/a/static/css/file.css" rel="stylesheet" type="text/css" />',
        )

        # regr test for #628
        response = Response()
        response.files.append("http://maps.google.com/maps/api/js?sensor=false")
        content = return_includes(response)
        self.assertEqual(content, "")

        # regr test for #628
        response = Response()
        response.files.append(("js", "http://maps.google.com/maps/api/js?sensor=false"))
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="http://maps.google.com/maps/api/js?sensor=false" type="text/javascript"></script>',
        )

        response = Response()
        response.files.append(["js", "http://maps.google.com/maps/api/js?sensor=false"])
        content = return_includes(response)
        self.assertEqual(
            content,
            '<script src="http://maps.google.com/maps/api/js?sensor=false" type="text/javascript"></script>',
        )

    def test_include_files_escapes_url_attributes(self):
        setup_clean_session()

        def return_includes(response):
            response.include_files()
            return response.body.getvalue()

        malicious = 'https://cdn.example.com/app.js?x=" onerror="alert(1)'

        response = Response()
        response.files.append(malicious)
        content = return_includes(response)
        self.assertIn(
            "https://cdn.example.com/app.js?x=&quot; onerror=&quot;alert(1)", content
        )
        self.assertNotIn('onerror="alert(1)', content)

        response = Response()
        response.files.append(("js", malicious))
        content = return_includes(response)
        self.assertIn(
            "https://cdn.example.com/app.js?x=&quot; onerror=&quot;alert(1)", content
        )
        self.assertNotIn('onerror="alert(1)', content)

        response = Response()
        response.enable_csp()
        response.files.append(("js", malicious))
        content = return_includes(response)
        self.assertIn('nonce="%s"' % response.nonce, content)
        self.assertIn(
            "https://cdn.example.com/app.js?x=&quot; onerror=&quot;alert(1)", content
        )
        self.assertNotIn('onerror="alert(1)', content)

        response = Response()
        response.files.append(("js", (malicious,)))
        content = return_includes(response)
        self.assertIn(
            "https://cdn.example.com/app.js?x=&quot; onerror=&quot;alert(1)", content
        )
        self.assertNotIn('onerror="alert(1)', content)

        response = Response()
        response.enable_csp()
        response.files.append(("js", (malicious,)))
        content = return_includes(response)
        self.assertIn('nonce="%s"' % response.nonce, content)
        self.assertIn(
            "https://cdn.example.com/app.js?x=&quot; onerror=&quot;alert(1)", content
        )
        self.assertNotIn('onerror="alert(1)', content)

        response = Response()
        response.files.append(
            ("js1", "http://maps.google.com/maps/api/js?sensor=false")
        )
        content = return_includes(response)
        self.assertEqual(content, "")

    def test_enable_csp_rejects_injected_policy_tokens(self):
        response = Response()
        with self.assertRaises(ValueError):
            response.enable_csp(script_src="'self'; img-src *")

        response = Response()
        response.headers["Content-Security-Policy"] = "script>src 'self'"
        with self.assertRaises(ValueError):
            response.enable_csp()

        response = Response()
        response.headers["Content-Security-Policy"] = "report-to group,name"
        with self.assertRaises(ValueError):
            response.enable_csp()

        response = Response()
        with self.assertRaises(ValueError):
            response.enable_csp(report_to="group,name")

        response = Response()
        response.headers["Content-Security-Policy"] = "report-to group,name"
        with self.assertRaises(ValueError):
            response.enable_csp()

        response = Response()
        with self.assertRaises(ValueError):
            response.enable_csp(script_src="https://good.example/\x00evil")

        response = Response()
        response.headers["Content-Security-Policy"] = "default-src 'self'; report-to group,name"
        with self.assertRaises(ValueError):
            response.enable_csp()

    def test_enable_csp_rejects_non_string_iterable_tokens(self):
        for invalid in ([None], [123], [b"foo"]):
            response = Response()
            with self.assertRaises(TypeError):
                response.enable_csp(script_src=invalid)

    def test_enable_csp_accepts_valid_policy_tokens(self):
        response = Response()
        response.enable_csp(
            script_src=(
                "'self' 'none' 'unsafe-inline' 'unsafe-eval' "
                "'nonce-abcDEF0123+/_=' "
                "'sha256-abcDEF0123+/_=' "
                "*.example.com https://cdn.example.com blob: data: ws: wss:"
            ),
            report_uri="https://example.com/report",
            report_to="csp-endpoint",
            sandbox="allow-scripts allow-same-origin",
            upgrade_insecure_requests="",
        )
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("'self'", csp)
        self.assertIn("'unsafe-inline'", csp)
        self.assertIn("'nonce-abcDEF0123+/_='", csp)
        self.assertIn("'sha256-abcDEF0123+/_='", csp)
        self.assertIn("*.example.com", csp)
        self.assertIn("blob:", csp)
        self.assertIn("data:", csp)
        self.assertIn("ws:", csp)
        self.assertIn("wss:", csp)
        self.assertIn("report-uri https://example.com/report", csp)
        self.assertIn("report-to csp-endpoint", csp)
        self.assertIn("sandbox allow-scripts allow-same-origin", csp)
        self.assertIn("upgrade-insecure-requests", csp)

    def test_enable_csp_report_only_uses_the_report_only_header(self):
        response = Response()
        response.enable_csp(report_only=True)
        self.assertIn("Content-Security-Policy-Report-Only", response.headers)
        self.assertNotIn("Content-Security-Policy", response.headers)
        csp = response.headers["Content-Security-Policy-Report-Only"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("'nonce-%s'" % response.nonce, csp)

    def test_enable_csp_report_only_still_emits_nonces(self):
        # report-only is only useful if the page renders the same nonces it
        # would render under enforcement, otherwise the report describes a
        # policy nobody intends to ship.
        response = Response()
        current.response = response
        response.enable_csp(report_only=True)
        rendered = SCRIPT("var x = 1;").xml()
        self.assertIn('nonce="%s"' % response.nonce, rendered)
        self.assertIn(
            "'nonce-%s'" % response.nonce,
            response.headers["Content-Security-Policy-Report-Only"],
        )

    def test_enable_csp_report_only_reads_its_own_existing_header(self):
        response = Response()
        response.headers["Content-Security-Policy-Report-Only"] = "img-src 'self'"
        response.enable_csp(report_only=True)
        csp = response.headers["Content-Security-Policy-Report-Only"]
        self.assertIn("img-src 'self'", csp)
        self.assertIn("script-src", csp)
        self.assertNotIn("Content-Security-Policy", response.headers)

    def test_enable_csp_enforcing_is_unchanged_by_default(self):
        response = Response()
        response.enable_csp()
        self.assertIn("Content-Security-Policy", response.headers)
        self.assertNotIn("Content-Security-Policy-Report-Only", response.headers)

    @staticmethod
    def _csp_directive(csp, name):
        for directive in csp.split(";"):
            bits = directive.split()
            if bits and bits[0] == name:
                return " ".join(bits[1:])
        return None

    def test_enable_csp_sets_directives_without_default_src_fallback(self):
        # base-uri and form-action do not fall back to default-src, so a nonce
        # policy that omits them still permits an injected <base> to retarget
        # every relative URL, including a form's action.
        response = Response()
        response.enable_csp()
        csp = response.headers["Content-Security-Policy"]
        self.assertEqual("'self'", self._csp_directive(csp, "base-uri"))
        self.assertEqual("'self'", self._csp_directive(csp, "form-action"))
        self.assertEqual("'none'", self._csp_directive(csp, "object-src"))
        self.assertEqual("'self'", self._csp_directive(csp, "default-src"))
        self.assertEqual(
            "'self' 'nonce-%s'" % response.nonce,
            self._csp_directive(csp, "script-src"),
        )

    def test_enable_csp_defaults_do_not_override_caller(self):
        response = Response()
        response.enable_csp(base_uri="'none'", form_action="https://pay.example")
        csp = response.headers["Content-Security-Policy"]
        self.assertEqual("'none'", self._csp_directive(csp, "base-uri"))
        self.assertEqual(
            "https://pay.example", self._csp_directive(csp, "form-action")
        )
        # a directive the caller did not mention still gets its default
        self.assertEqual("'none'", self._csp_directive(csp, "object-src"))

    def test_enable_csp_defaults_do_not_override_existing_header(self):
        response = Response()
        response.headers["Content-Security-Policy"] = "base-uri https://cdn.example"
        response.enable_csp()
        csp = response.headers["Content-Security-Policy"]
        # merge() appends, so a missing guard shows up as the default tacked on
        # the end of the caller's value, not in front of it.
        self.assertEqual(
            "https://cdn.example", self._csp_directive(csp, "base-uri")
        )
        self.assertEqual("'self'", self._csp_directive(csp, "form-action"))

    def test_enable_csp_directives_are_case_insensitive(self):
        response = Response()
        response.enable_csp(
            **{
                "BASE_URI": "https://cdn.example",
                "Form_Action": "https://pay.example",
                "OBJECT_SRC": "'self'",
            }
        )
        csp = response.headers["Content-Security-Policy"]
        self.assertEqual(
            "https://cdn.example", self._csp_directive(csp, "base-uri")
        )
        self.assertEqual(
            "https://pay.example", self._csp_directive(csp, "form-action")
        )
        self.assertEqual("'self'", self._csp_directive(csp, "object-src"))

        response = Response()
        response.headers["Content-Security-Policy"] = (
            "BASE-URI https://cdn.example; Form-Action https://pay.example; "
            "OBJECT-SRC 'self'"
        )
        response.enable_csp()
        csp = response.headers["Content-Security-Policy"]
        self.assertEqual(
            "https://cdn.example", self._csp_directive(csp, "base-uri")
        )
        self.assertEqual(
            "https://pay.example", self._csp_directive(csp, "form-action")
        )
        self.assertEqual("'self'", self._csp_directive(csp, "object-src"))

        response = Response()
        response.headers["Content-Security-Policy"] = "BASE_URI https://cdn.example"
        with self.assertRaises(ValueError):
            response.enable_csp()

    def test_enable_csp_accepts_existing_policy_lists(self):
        response = Response()
        response.headers["Content-Security-Policy"] = (
            "default-src 'self', report-uri https://example.com/report"
        )
        response.enable_csp(report_to="csp-endpoint")
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("report-uri https://example.com/report", csp)
        self.assertIn("report-to csp-endpoint", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertIn("style-src 'self'", csp)

        response = Response()
        response.headers["Content-Security-Policy"] = (
            "default-src 'self',report-uri https://example.com/report"
        )
        response.enable_csp(report_to="csp-endpoint")
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("report-uri https://example.com/report", csp)
        self.assertIn("report-to csp-endpoint", csp)

        response = Response()
        response.headers["Content-Security-Policy"] = (
            "default-src 'self',x-foo bar"
        )
        response.enable_csp()
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("x-foo bar", csp)

    def test_cookies(self):
        current = setup_clean_session()
        cookie = str(current.response.cookies)
        session_key = "%s=%s" % (
            current.response.session_id_name,
            current.response.session_id,
        )
        self.assertRegexpMatches(cookie, r"^Set-Cookie: ")
        self.assertTrue(session_key in cookie)
        self.assertTrue("Path=/" in cookie)

    def test_cookies_secure(self):
        current = setup_clean_session()
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("secure" not in cookie.lower())

        current = setup_clean_session()
        current.session.secure()
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("secure" in cookie.lower())

    def test_cookies_secure_over_https(self):
        # Over HTTPS the session cookie is marked Secure automatically, even
        # without an explicit session.secure() call.
        current = setup_clean_session()
        current.request.is_https = True
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("secure" in cookie.lower())

        # Over plain HTTP it is not, so http:// development is unaffected.
        current = setup_clean_session()
        current.request.is_https = False
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("secure" not in cookie.lower())

    def test_cookie_session_data_cookie_gets_secure_over_https(self):
        # The session-data cookie (cookie-backed sessions) is likewise marked
        # Secure over HTTPS without an explicit session.secure() call.
        current = setup_clean_cookie_session()
        current.request.is_https = True
        current.session.user_id = 1
        current.session._try_store_in_cookie_or_file(current.request, current.response)
        current.session._fixup_before_save()
        cookie = str(
            current.response.cookies[current.response.session_data_name]
        ).lower()
        self.assertIn("secure", cookie)

    def test_cookies_httponly(self):
        current = setup_clean_session()
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        # cookies in PY3 have capital letters
        self.assertTrue("httponly" in cookie.lower())

        current = setup_clean_session()
        current.session.httponly_cookies = True
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("httponly" in cookie.lower())

        current = setup_clean_session()
        current.session.httponly_cookies = False
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("httponly" not in cookie.lower())

    def test_cookies_samesite(self):
        # Test Lax is the default mode
        current = setup_clean_session()
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("samesite=lax" in cookie.lower())
        # Test you can disable samesite
        current = setup_clean_session()
        current.session.samesite(False)
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("samesite" not in cookie.lower())
        # Test you can change mode
        current = setup_clean_session()
        current.session.samesite("Strict")
        current.session._fixup_before_save()
        cookie = str(current.response.cookies)
        self.assertTrue("samesite=strict" in cookie.lower())

    def test_cookie_session_data_cookie_gets_security_attributes(self):
        current = setup_clean_cookie_session()
        current.session.user_id = 1

        self.assertTrue(
            current.session._try_store_in_cookie_or_file(
                current.request, current.response
            )
        )
        current.session._fixup_before_save()

        cookie = str(
            current.response.cookies[current.response.session_data_name]
        ).lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=lax", cookie)

    def test_cookie_session_survives_the_next_request(self):
        # The browser sends back the Set-Cookie value; the next request must rebuild the session from it.
        current = setup_clean_cookie_session()
        current.session.user_id = 7
        current.session._try_store_in_cookie_or_file(current.request, current.response)
        header = current.response.cookies.output(header="").strip()

        request = Request(env={})
        request.application, request.controller, request.function = "a", "c", "f"
        request.folder = "applications/admin"
        request.cookies.load(header.split(";")[0])
        session = Session()
        session.connect(request, Response(), cookie_key="secret")
        self.assertEqual(session.user_id, 7)

    def test_cookie_session_data_cookie_gets_secure_attribute(self):
        current = setup_clean_cookie_session()
        current.session.user_id = 1
        current.session.secure()

        current.session._try_store_in_cookie_or_file(current.request, current.response)
        current.session._fixup_before_save()

        cookie = str(
            current.response.cookies[current.response.session_data_name]
        ).lower()
        self.assertIn("secure", cookie)

    def test_forget_deletes_session_id_cookie(self):
        current = setup_clean_session()
        current.session._fixup_before_save()
        self.assertIn(
            current.response.session_id_name, current.response.cookies
        )

        current.session.forget()
        current.session._fixup_before_save()
        self.assertNotIn(
            current.response.session_id_name, current.response.cookies
        )

    def test_stream_attachment_filename_encodes_quote(self):
        response = Response()
        request = Request(env={})
        payload = BytesIO(b"hello")
        filename = 'a"b.txt'

        response.stream(payload, request=request, attachment=True, filename=filename)

        disposition = response.headers["Content-Disposition"]
        self.assertEqual(
            disposition,
            'attachment; filename="a%22b.txt"',
        )

    def test_stream_attachment_filename_encodes_semicolon(self):
        response = Response()
        request = Request(env={})
        payload = BytesIO(b"hello")
        filename = "a; filename=evil.txt"

        response.stream(payload, request=request, attachment=True, filename=filename)

        disposition = response.headers["Content-Disposition"]
        self.assertEqual(
            disposition,
            'attachment; filename="a%3B%20filename%3Devil.txt"',
        )
        self.assertEqual(disposition.count(";"), 1)
        self.assertNotIn("filename=evil.txt", disposition)

    def test_stream_attachment_filename_encodes_crlf(self):
        response = Response()
        request = Request(env={})
        payload = BytesIO(b"hello")
        filename = "a.txt\r\nX-Evil: yes"

        response.stream(payload, request=request, attachment=True, filename=filename)

        disposition = response.headers["Content-Disposition"]
        self.assertEqual(
            disposition,
            'attachment; filename="a.txt%0D%0AX-Evil%3A%20yes"',
        )
        self.assertNotIn("\r", disposition)
        self.assertNotIn("\n", disposition)

    def test_stream_attachment_safe_filenames_compatibility(self):
        request = Request(env={})
        payload = BytesIO(b"hello")
        cases = [
            ("report.csv", 'attachment; filename="report.csv"'),
            ("my report.txt", 'attachment; filename="my%20report.txt"'),
            ("caf\u00e9.txt", 'attachment; filename="caf%C3%A9.txt"'),
            ("100%done.txt", 'attachment; filename="100%25done.txt"'),
        ]
        for filename, expected in cases:
            response = Response()
            response.stream(payload, request=request, attachment=True, filename=filename)
            self.assertEqual(response.headers["Content-Disposition"], expected)

    def test_stream_attachment_bytes_filename_compatibility(self):
        response = Response()
        request = Request(env={})
        payload = BytesIO(b"hello")

        response.stream(payload, request=request, attachment=True, filename=b"caf\xc3\xa9.txt")

        self.assertEqual(
            response.headers["Content-Disposition"],
            'attachment; filename="caf%C3%A9.txt"',
        )

    def test_stream_file_range(self):
        fd, path = tempfile.mkstemp()
        try:
            os.write(fd, b"0123456789")
            os.close(fd)
            request = Request(env={})
            request.env.http_if_modified_since = None
            request.env.http_accept_encoding = ""
            request.env.web2py_use_wsgi_file_wrapper = False

            # Invalid ranges -> 416
            for r in ["bytes=8-3", "bytes=999-", "bytes=10-10"]:
                request.env.http_range = r
                with self.assertRaises(HTTP) as ctx:
                    stream_file_or_304_or_206(path, request=request, headers={})
                self.assertEqual(ctx.exception.status, 416)
                self.assertEqual(ctx.exception.headers.get("Content-Range"), "bytes */10")

            # Valid range -> 206
            request.env.http_range = "bytes=0-4"
            with self.assertRaises(HTTP) as ctx:
                stream_file_or_304_or_206(path, request=request, headers={})
            self.assertEqual(ctx.exception.status, 206)
            self.assertEqual(ctx.exception.headers.get("Content-Range"), "bytes 0-4/10")
            self.assertEqual(ctx.exception.headers.get("Content-Length"), "5")
            b"".join(ctx.exception.body)  # exhaust the streamer so its finally: stream.close() runs cleanly

            # Suffix byte ranges request the last N bytes.
            request.env.http_range = "bytes=-4"
            with self.assertRaises(HTTP) as ctx:
                stream_file_or_304_or_206(path, request=request, headers={})
            self.assertEqual(ctx.exception.status, 206)
            self.assertEqual(ctx.exception.headers.get("Content-Range"), "bytes 6-9/10")
            self.assertEqual(ctx.exception.headers.get("Content-Length"), "4")
            self.assertEqual(b"".join(ctx.exception.body), b"6789")

            # A suffix larger than the file is clamped to the whole file.
            request.env.http_range = "bytes=-9999"
            with self.assertRaises(HTTP) as ctx:
                stream_file_or_304_or_206(path, request=request, headers={})
            self.assertEqual(ctx.exception.status, 206)
            self.assertEqual(ctx.exception.headers.get("Content-Range"), "bytes 0-9/10")
            self.assertEqual(ctx.exception.headers.get("Content-Length"), "10")
            self.assertEqual(b"".join(ctx.exception.body), b"0123456789")

        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            if os.path.exists(path):
                os.remove(path)

    def test_stream_file_range_wsgi_file_wrapper(self):
        # A 206 must not exceed the advertised Content-Length even when a
        # wsgi.file_wrapper is used: the wrapper streams the seeked file to EOF,
        # so the callee has to bound the body itself for partial responses.
        class FileWrapper(object):
            def __init__(self, filelike, blksize=8192):
                self.filelike = filelike
                self.blksize = blksize

            def __iter__(self):
                return self

            def __next__(self):
                data = self.filelike.read(self.blksize)
                if data:
                    return data
                self.filelike.close()
                raise StopIteration

        fd, path = tempfile.mkstemp()
        try:
            os.write(fd, b"0123456789")
            os.close(fd)
            request = Request(env={})
            request.env.http_if_modified_since = None
            request.env.http_accept_encoding = ""
            request.env.web2py_use_wsgi_file_wrapper = True
            request.env.wsgi_file_wrapper = FileWrapper

            request.env.http_range = "bytes=0-4"
            with self.assertRaises(HTTP) as ctx:
                stream_file_or_304_or_206(path, request=request, headers={})
            self.assertEqual(ctx.exception.status, 206)
            self.assertEqual(ctx.exception.headers.get("Content-Length"), "5")
            self.assertEqual(b"".join(ctx.exception.body), b"01234")

            # A full-content (200) response still goes through the wrapper.
            request.env.http_range = None
            with self.assertRaises(HTTP) as ctx:
                stream_file_or_304_or_206(path, request=request, headers={})
            self.assertEqual(ctx.exception.status, 200)
            self.assertEqual(ctx.exception.headers.get("Content-Length"), "10")
            self.assertEqual(b"".join(ctx.exception.body), b"0123456789")
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            if os.path.exists(path):
                os.remove(path)

    def test_include_meta(self):
        response = Response()
        response.meta["web2py"] = "web2py"
        response.include_meta()
        self.assertEqual(
            response.body.getvalue(), '\n<meta name="web2py" content="web2py" />\n'
        )
        response = Response()
        response.meta['description" onload="alert(1)'] = "<x>"
        response.include_meta()
        self.assertEqual(
            response.body.getvalue(),
            '\n<meta name="description&quot; onload=&quot;alert(1)" content="&lt;x&gt;" />\n',
        )
        response = Response()
        response.meta["meta_dict"] = {"tag_name": "tag_value"}
        response.include_meta()
        self.assertEqual(response.body.getvalue(), '\n<meta tag_name="tag_value" />\n')

        # regression test for XML object support (preserves trusted HTML)
        response = Response()
        response.meta["description"] = XML("<b>bold</b>")
        response.include_meta()
        self.assertEqual(
            response.body.getvalue(), '\n<meta name="description" content="<b>bold</b>" />\n'
        )


class testSessionCheckClient(unittest.TestCase):
    """check_client=True must reject a session replayed from another client."""

    def _request(self, client):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = self.folder
        request.client = client
        request.is_local = False
        return request

    def _connect(self, client, session_id=None, db=None):
        from gluon.globals import current

        request = self._request(client)
        if session_id:
            cookie = SimpleCookie()
            cookie["session_id_a"] = session_id
            request.cookies = cookie
        response = Response()
        session = Session()
        current.request = request
        current.response = response
        current.session = session
        session.connect(request, response, db=db, check_client=True)
        return request, response, session

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmpdir, "applications", "a")
        os.makedirs(os.path.join(self.folder, "sessions"))
        # connect() registers db-backed apps here; a leftover entry would make
        # the file-based tests take the db branch
        global_settings.db_sessions.discard("a")

    def tearDown(self):
        # Windows can't unlink an open/locked session file; ignore cleanup errors.
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        global_settings.db_sessions.discard("a")

    def test_file_session_from_other_client_is_not_loaded(self):
        request, response, session = self._connect("1.1.1.1")
        session.auth = "victim"
        session._try_store_in_cookie_or_file(request, response)

        _, response2, session2 = self._connect(
            "9.9.9.9", session_id=response.session_id
        )
        self.assertIsNone(session2.get("auth"))
        self.assertTrue(response2.session_new)

    def test_file_session_from_same_client_is_loaded(self):
        request, response, session = self._connect("1.1.1.1")
        session.auth = "victim"
        session._try_store_in_cookie_or_file(request, response)

        _, _, session2 = self._connect("1.1.1.1", session_id=response.session_id)
        self.assertEqual(session2.get("auth"), "victim")

    def test_db_session_from_other_client_is_not_loaded(self):
        db = DAL("sqlite:memory")
        request, response, session = self._connect("1.1.1.1", db=db)
        session.auth = "victim"
        session._try_store_in_db(request, response)

        _, response2, session2 = self._connect(
            "9.9.9.9", session_id=response.session_id, db=db
        )
        self.assertIsNone(session2.get("auth"))
        self.assertTrue(response2.session_new)

    def test_db_session_from_same_client_is_loaded(self):
        db = DAL("sqlite:memory")
        request, response, session = self._connect("1.1.1.1", db=db)
        session.auth = "victim"
        session._try_store_in_db(request, response)

        _, _, session2 = self._connect(
            "1.1.1.1", session_id=response.session_id, db=db
        )
        self.assertEqual(session2.get("auth"), "victim")


class testFileUpload(unittest.TestCase):
    BOUNDARY = b"testboundary"

    def _build_multipart(self, fields=None, files=None):
        body = b""
        for name, value in (fields or {}).items():
            body += b"--" + self.BOUNDARY + b"\r\n"
            body += b'Content-Disposition: form-data; name="' + name.encode() + b'"\r\n'
            body += b"\r\n"
            body += value.encode("utf-8") + b"\r\n"
        for name, (filename, content) in (files or {}).items():
            body += b"--" + self.BOUNDARY + b"\r\n"
            body += (
                b'Content-Disposition: form-data; name="'
                + name.encode()
                + b'"; filename="'
                + filename.encode()
                + b'"\r\n'
            )
            body += b"Content-Type: application/octet-stream\r\n"
            body += b"\r\n"
            body += content + b"\r\n"
        body += b"--" + self.BOUNDARY + b"--\r\n"
        return body

    def _make_request(self, body):
        boundary = self.BOUNDARY.decode()
        env = {
            "request_method": "POST",
            "CONTENT_TYPE": "multipart/form-data; boundary=" + boundary,
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": BytesIO(body),
        }
        r = Request(env)
        self.addCleanup(lambda: r._body.close() if r._body is not None else None)
        return r

    def test_file_upload_filename(self):
        body = self._build_multipart(files={"upload": ("hello.txt", b"hello world")})
        r = self._make_request(body)
        self.assertEqual(r.post_vars["upload"].filename, "hello.txt")

    def test_file_upload_content(self):
        body = self._build_multipart(files={"upload": ("data.bin", b"binary\x00content")})
        r = self._make_request(body)
        self.assertEqual(r.post_vars["upload"].file.read(), b"binary\x00content")

    def _upload_with_type(self, header):
        # One file part whose Content-Type header line is `header` (None: the part has no such header).
        body = b"--" + self.BOUNDARY + b'\r\nContent-Disposition: form-data; name="f"; filename="x"\r\n'
        if header is not None:
            body += b"Content-Type: " + header.encode() + b"\r\n"
        body += b"\r\ndata\r\n--" + self.BOUNDARY + b"--\r\n"
        return self._make_request(body).post_vars["f"]

    def test_file_upload_type_is_the_media_type(self):
        # Apps tell a CSV from an Excel by `.type == "text/csv"` and refuse non-images by `.type.startswith("image/")`.
        cases = {
            "text/csv": "text/csv",
            "text/csv; charset=UTF-8": "text/csv",  # parameters are not part of the type
            "Text/CSV": "text/csv",  # media types are case-insensitive, and apps compare them in lowercase
            "image/png": "image/png",
            "application/vnd.ms-excel": "application/vnd.ms-excel",
            None: "text/plain",  # cgi's default for a part that names no type
        }
        for header, expected in cases.items():
            with self.subTest(header=header):
                self.assertEqual(self._upload_with_type(header).type, expected)

    def test_file_upload_name_is_the_field_name(self):
        self.assertEqual(self._upload_with_type("text/csv").name, "f")

    def test_file_upload_with_text_field(self):
        body = self._build_multipart(
            fields={"description": "my description"},
            files={"upload": ("report.pdf", b"%PDF content")},
        )
        r = self._make_request(body)
        self.assertEqual(r.post_vars["description"], "my description")
        self.assertEqual(r.post_vars["upload"].filename, "report.pdf")

    def test_duplicate_field_names_become_list(self):
        boundary = self.BOUNDARY
        body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="tag"\r\n\r\nfoo\r\n'
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="tag"\r\n\r\nbar\r\n'
            b"--" + boundary + b"--\r\n"
        )
        r = self._make_request(body)
        tags = r.post_vars["tag"]
        self.assertIsInstance(tags, list)
        self.assertIn("foo", tags)
        self.assertIn("bar", tags)

    def test_multiple_file_input(self):
        boundary = self.BOUNDARY
        body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="files"; filename="a.txt"\r\n'
            b"Content-Type: text/plain\r\n\r\nfile a content\r\n"
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="files"; filename="b.txt"\r\n'
            b"Content-Type: text/plain\r\n\r\nfile b content\r\n"
            b"--" + boundary + b"--\r\n"
        )
        r = self._make_request(body)
        uploads = r.post_vars["files"]
        self.assertIsInstance(uploads, list)
        filenames = [u.filename for u in uploads]
        self.assertIn("a.txt", filenames)
        self.assertIn("b.txt", filenames)

    def _make_request_with_content_type(self, body, content_type):
        env = {
            "request_method": "POST",
            "CONTENT_TYPE": content_type,
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": BytesIO(body),
        }
        r = Request(env)
        self.addCleanup(lambda: r._body.close() if r._body is not None else None)
        return r

    def test_missing_boundary_does_not_raise(self):
        # A multipart/form-data Content-Type with no boundary parameter must not
        # blow up the request parser (previously raised TypeError -> HTTP 500).
        r = self._make_request_with_content_type(
            b"whatever", "multipart/form-data"
        )
        self.assertEqual(dict(r.post_vars), {})

    def test_invalid_part_charset_does_not_raise(self):
        # An attacker-controlled, unknown charset in a part header must not
        # escape as a LookupError -> HTTP 500. Parsing degrades gracefully.
        boundary = self.BOUNDARY
        body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="a"\r\n'
            b"Content-Type: text/plain; charset=bogus-enc\r\n\r\nhello\r\n"
            b"--" + boundary + b"--\r\n"
        )
        r = self._make_request(body)
        # access must not raise; the undecodable part is simply dropped
        self.assertNotIn("a", r.post_vars)

    def test_too_many_parts_does_not_raise(self):
        # Exceeding the parser's part limit raises ParserLimitReached (a sibling
        # of ParserError), which previously escaped as HTTP 500. The request now
        # degrades to the parts decoded before the limit was hit.
        boundary = self.BOUNDARY
        body = b""
        for i in range(200):
            body += (
                b"--" + boundary + b"\r\n"
                b'Content-Disposition: form-data; name="f' + str(i).encode() + b'"\r\n'
                b"\r\nv\r\n"
            )
        body += b"--" + boundary + b"--\r\n"
        r = self._make_request(body)
        # no exception; some fields were captured before the limit was reached
        self.assertTrue(len(r.post_vars) > 0)

    def test_truncated_body_keeps_partial_fields(self):
        # A body that ends before the closing boundary raises a ParserError on
        # close; the historical lenient behaviour (keep what was parsed) must be
        # preserved.
        boundary = self.BOUNDARY
        body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="ok"\r\n\r\ngood\r\n'
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="truncated"\r\n\r\nincomp'
        )
        r = self._make_request(body)
        self.assertEqual(r.post_vars.get("ok"), "good")

    def test_malicious_content_type_does_not_redos(self):
        # The Content-Type header is parsed (parse_options_header) on every
        # multipart POST before any authentication. An unterminated quoted
        # boundary value made of backslashes used to backtrack exponentially
        # in the option-value regex, so a tiny header could burn minutes of
        # CPU. Parsing such a header must now stay fast.
        import time

        content_type = "multipart/form-data; boundary=" + '"' + "\\" * 64
        start = time.time()
        r = self._make_request_with_content_type(b"whatever", content_type)
        self.assertEqual(dict(r.post_vars), {})
        self.assertLess(time.time() - start, 5)

    def test_large_multipart_form_preserves_all_fields(self):
        original_limit = global_settings.multipart_part_limit
        self.addCleanup(
            setattr,
            global_settings,
            "multipart_part_limit",
            original_limit,
        )

        global_settings.multipart_part_limit = 256

        fields = {"f%d" % i: "v" for i in range(128)}
        fields["_formname"] = "test_form"

        body = self._build_multipart(fields=fields)
        r = self._make_request(body)

        self.assertEqual(len(r.post_vars), 129)
        self.assertEqual(r.post_vars["_formname"], "test_form")

    def test_default_multipart_part_limit(self):
        fields = {"f%d" % i: "v" for i in range(129)}
        r = self._make_request(self._build_multipart(fields=fields))

        self.assertEqual(r.multipart_part_limit, 128)
        self.assertEqual(len(r.post_vars), 128)
        self.assertIn("f127", r.post_vars)
        self.assertNotIn("f128", r.post_vars)

    def test_request_multipart_part_limit(self):
        fields = {"f%d" % i: "v" for i in range(128)}
        fields["_formname"] = "test_form"

        r = self._make_request(self._build_multipart(fields=fields))
        r.multipart_part_limit = 256

        self.assertEqual(len(r.post_vars), 129)
        self.assertEqual(r.post_vars["_formname"], "test_form")

    def test_multipart_part_limit_request_isolation(self):
        fields = {"f%d" % i: "v" for i in range(129)}
        body = self._build_multipart(fields=fields)

        r1 = self._make_request(body)
        r1.multipart_part_limit = 256

        r2 = self._make_request(body)

        self.assertEqual(len(r1.post_vars), 129)
        self.assertEqual(len(r2.post_vars), 128)
        self.assertEqual(global_settings.multipart_part_limit, 128)