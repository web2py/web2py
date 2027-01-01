#!/bin/python
# -*- coding: utf-8 -*-

"""
    Unit tests for gluon.html
"""

import copy
import io
import itertools
import os
import re
import tempfile
import time
import unittest
from html.parser import HTMLParser
from unittest import mock

from gluon.decoder import decoder
from gluon.html import (ASSIGNJS, BEAUTIFY, BODY, BR, BUTTON, CAT, CENTER,
                        CODE, COL, COLGROUP, DIV, EM, EMBED, FIELDSET, FORM,
                        H1, H2, H3, H4, H5, H6, HEAD, HR, HTML, IFRAME, IMG,
                        INPUT, LABEL, LEGEND, LI, LINK, MARKMIN, MENU, META,
                        OBJECT, OL, OPTGROUP, OPTION, PRE, SCRIPT, SELECT,
                        SPAN, STRONG, STYLE, TABLE, TAG, TBODY, TD, TEXTAREA,
                        TFOOT, TH, THEAD, TITLE, TR, TT, UL, URL, XHTML, XML,
                        A, B, I, P, SAFEJSON, SafeString, TAG_pickler, TAG_unpickler, XML_pickle,
                        XML_unpickle, embed64, truncate_string, verifyURL,
                        web2pyHTMLParser, xmlescape)
from gluon.storage import Storage
from gluon.validators import IS_NOT_EMPTY
from gluon.globals import current, Request, Response, Session
from gluon.http import HTTP


class TestBareHelpers(unittest.TestCase):
    # xmlescape() = covered by other tests

    # TODO: def test_call_as_list(self):

    def test_truncate_string(self):
        # Ascii text
        self.assertEqual(
            truncate_string(
                "Lorem ipsum dolor sit amet, consectetur adipiscing elit, "
                "sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.",
                length=30,
            ),
            "Lorem ipsum dolor sit amet,...",
        )
        self.assertEqual(
            truncate_string(
                "Short text shorter than the length parameter.", length=100
            ),
            "Short text shorter than the length parameter.",
        )
        # French text
        self.assertEqual(
            truncate_string(
                "Un texte en français avec des accents et des caractères bizarre.",
                length=30,
            ),
            "Un texte en français avec d...",
        )

    def test_StaticURL(self):
        # test response.static_version coupled with response.static_version_urls
        self.assertEqual(URL("a", "c", "f"), "/a/c/f")
        self.assertEqual(URL("a", "static", "design.css"), "/a/static/design.css")
        response = Storage()
        response.static_version = "1.2.3"
        from gluon.globals import current

        current.response = response
        self.assertEqual(URL("a", "static", "design.css"), "/a/static/design.css")
        response.static_version_urls = True
        self.assertEqual(
            URL("a", "static", "design.css"), "/a/static/_1.2.3/design.css"
        )

    def test_URL(self):
        self.assertEqual(URL("a", "c", "f", args="1"), "/a/c/f/1")
        self.assertEqual(URL("a", "c", "f", args=("1", "2")), "/a/c/f/1/2")
        self.assertEqual(URL("a", "c", "f", args=["1", "2"]), "/a/c/f/1/2")
        self.assertEqual(URL("a", "c", "/f"), "/a/c/f")
        self.assertEqual(URL("a", "c", "f.json"), "/a/c/f.json")
        from gluon.globals import current

        current.request = None
        self.assertRaises(SyntaxError, URL, *["a"])

        request = Storage()
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.env = {}

        from gluon.globals import current  # Can't be moved with other import

        current.request = request

        must_return = "/a/c/f"
        self.assertEqual(URL(), must_return)
        self.assertEqual(URL("f"), must_return)
        self.assertEqual(URL("c", "f"), must_return)
        self.assertEqual(URL("a", "c", "f"), must_return)
        self.assertEqual(URL("a", "c", "f", extension="json"), "/a/c/f.json")

        def weird():
            pass

        self.assertEqual(URL("a", "c", weird), "/a/c/weird")
        self.assertRaises(SyntaxError, URL, *["a", "c", 1])
        # test signature
        rtn = URL(
            a="a",
            c="c",
            f="f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2},
            anchor="1",
            hmac_key="key",
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=a32530f0d0caa80964bb92aad2bedf8a4486a31f#1",
        )
        # test _signature exclusion
        rtn = URL(
            a="a",
            c="c",
            f="f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2, "_signature": "abc"},
            anchor="1",
            hmac_key="key",
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=a32530f0d0caa80964bb92aad2bedf8a4486a31f#1",
        )
        # emulate user_signature
        current.session = Storage(auth=Storage(hmac_key="key"))
        self.assertEqual(
            URL(user_signature=True),
            "/a/c/f?_signature=c4aed53c08cff08f369dbf8b5ba51889430cf2c2",
        )
        # hash_vars combination
        rtn = URL(
            "a",
            "c",
            "f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2},
            hmac_key="key",
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=a32530f0d0caa80964bb92aad2bedf8a4486a31f",
        )
        rtn = URL(
            "a",
            "c",
            "f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2},
            hmac_key="key",
            hash_vars=True,
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=a32530f0d0caa80964bb92aad2bedf8a4486a31f",
        )
        rtn = URL(
            "a",
            "c",
            "f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2},
            hmac_key="key",
            hash_vars=False,
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=0b5a0702039992aad23c82794b8496e5dcd59a5b",
        )
        rtn = URL(
            "a",
            "c",
            "f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2},
            hmac_key="key",
            hash_vars=["p"],
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=5d01b982fd72b39674b012e0288071034e156d7a",
        )
        rtn = URL(
            "a",
            "c",
            "f",
            args=["x", "y", "z"],
            vars={"p": (1, 3), "q": 2},
            hmac_key="key",
            hash_vars="p",
        )
        self.assertEqual(
            rtn,
            "/a/c/f/x/y/z?p=1&p=3&q=2&_signature=5d01b982fd72b39674b012e0288071034e156d7a",
        )
        # test CRLF detection
        self.assertRaises(SyntaxError, URL, *["a\n", "c", "f"])
        self.assertRaises(SyntaxError, URL, *["a\r", "c", "f"])
        # test url_encode
        rtn = URL(
            "a",
            "c",
            "f",
            args=["x", "y", "z"],
            vars={"maï": (1, 3), "lié": 2},
            url_encode=True,
        )
        self.assertEqual(rtn, "/a/c/f/x/y/z?li%C3%A9=2&ma%C3%AF=1&ma%C3%AF=3")
        # Test you don't sanitize URL vars &
        self.assertEqual(rtn, xmlescape(rtn))

    def test_verifyURL(self):
        r = Storage()
        r.application = "a"
        r.controller = "c"
        r.function = "f"
        r.extension = "html"
        r.env = {}
        r.get_vars = Storage()
        # missing signature as request.get_vars returns False
        rtn = verifyURL(r, "key")
        self.assertEqual(rtn, False)
        # reverse tests from previous testcase with hash_vars combinations
        r.args = ["x", "y", "z"]
        r.get_vars = Storage(p=(1, 3), q=2)
        # add signature
        r.get_vars["_signature"] = "a32530f0d0caa80964bb92aad2bedf8a4486a31f"
        rtn = verifyURL(r, "key")
        self.assertEqual(rtn, True)
        r.get_vars["_signature"] = "a32530f0d0caa80964bb92aad2bedf8a4486a31f"
        rtn = verifyURL(r, "key", hash_vars=True)
        self.assertEqual(rtn, True)
        r.get_vars["_signature"] = "0b5a0702039992aad23c82794b8496e5dcd59a5b"
        rtn = verifyURL(r, "key", hash_vars=False)
        self.assertEqual(rtn, True)
        r.get_vars["_signature"] = "5d01b982fd72b39674b012e0288071034e156d7a"
        rtn = verifyURL(r, "key", hash_vars=["p"])
        self.assertEqual(rtn, True)
        r.get_vars["_signature"] = "5d01b982fd72b39674b012e0288071034e156d7a"
        rtn = verifyURL(r, "key", hash_vars="p")
        self.assertEqual(rtn, True)
        # without session, user_signature returns always False
        rtn = verifyURL(r, user_signature=True)
        self.assertEqual(rtn, False)
        # same goes if you don't use an hmac_key
        rtn = verifyURL(r)
        self.assertEqual(rtn, False)
        # emulate user signature
        from gluon.globals import current

        current.session = Storage(auth=Storage(hmac_key="key"))
        r.get_vars["_signature"] = "a32530f0d0caa80964bb92aad2bedf8a4486a31f"
        rtn = verifyURL(r, user_signature=True)
        self.assertEqual(rtn, True)

    # TODO: def test_XmlComponent(self):

    def test_XML(self):
        # comparison with string
        self.assertEqual(XML('<div>foo</div>'), '<div>foo</div>')
        self.assertNotEqual(XML('<div>foo</div>'), '<div>bar</div>')
        # comparison with another XML instance
        self.assertEqual(XML('a'), XML('a'))
        self.assertNotEqual(XML('a'), XML('b'))
        # sanitization process
        self.assertEqual(
            XML('<h1>Hello<a data-hello="world">World</a></h1>').xml(),
            '<h1>Hello<a data-hello="world">World</a></h1>',
        )
        # with sanitize, data-attributes are not permitted
        self.assertEqual(
            XML('<h1>Hello<a data-hello="world">World</a></h1>', sanitize=True).xml(),
            "<h1>HelloWorld</h1>",
        )
        # stringify by default
        # FIXME PY3
        # seams that __repr__ is no longer enough
        ##self.assertEqual(XML('1.3'), '1.3')
        self.assertEqual(XML("<div>è</div>").xml(), "<div>è</div>")
        # make sure unicode works with sanitize
        self.assertEqual(XML("<div>è</div>", sanitize=True).xml(), "<div>è</div>")
        # you can calc len on the class, that equals the xml() and the str()
        self.assertEqual(len(XML("1.3")), len("1.3"))
        self.assertEqual(len(XML("1.3").xml()), len("1.3"))
        self.assertEqual(len(str(XML("1.3"))), len("1.3"))
        # you can concatenate them to strings (check for __add__ and __radd__ methods)
        self.assertEqual(XML("a") + "b", "ab")
        self.assertEqual(XML("a") + XML("b"), "ab")
        self.assertEqual("a" + XML("b"), "ab")
        # you can compare them
        self.assertEqual(XML("a"), XML("a"))
        # beware that the comparison is made on the XML repr

        self.assertEqual(
            XML(
                '<h1>Hello<a data-hello="world">World</a></h1>', sanitize=True
            ).__repr__(),
            XML("<h1>HelloWorld</h1>").__repr__(),
        )
        # bug check for the sanitizer for closing no-close tags
        self.assertEqual(
            XML("<p>Test</p><br/><p>Test</p><br/>", sanitize=True).xml(),
            XML("<p>Test</p><br/><p>Test</p><br/>").xml(),
        )
        # sanitizer must not allow attribute-breakout XSS via
        # entity-encoded quotes inside href/src/background. HTMLParser
        # decodes &quot; into " in attribute values; the sanitizer must
        # re-escape (or otherwise contain) those quotes when emitting
        # the attribute, otherwise an attacker can inject extra
        # attributes such as event handlers.
        for raw in (
            '<a href="https://example.com/&quot; onclick=&quot;alert(1)">x</a>',
            '<a href="http://a.b/&quot; onmouseover=&quot;alert(1)">x</a>',
            '<img src="http://a.b/&quot; onerror=&quot;alert(1)" alt="x">',
            "<a href='http://a.b/&quot; onclick=&quot;alert(1)'>x</a>",
        ):
            cleaned = XML(raw, sanitize=True).xml()
            seen_attrs = []

            class _Spy(HTMLParser):
                def handle_starttag(self, tag, attrs):
                    seen_attrs.extend(name.lower() for name, _ in attrs)

                handle_startendtag = handle_starttag

            spy = _Spy()
            spy.feed(cleaned)
            for handler in (
                "onclick", "onerror", "onmouseover", "onload",
                "onfocus", "onmouseout",
            ):
                self.assertNotIn(handler, seen_attrs,
                    "sanitize() leaked %s via attribute-breakout: %r"
                    % (handler, cleaned))
        # basic flatten test
        self.assertEqual(XML("<p>Test</p>").flatten(), "<p>Test</p>")
        self.assertEqual(
            XML("<p>Test</p>").flatten(render=lambda text, tag, attr: text),
            "<p>Test</p>",
        )

    def test_XML_pickle_unpickle(self):
        self.assertEqual(
            str(XML_unpickle(XML_pickle("data to be pickle")[1][0])),
            "data to be pickle",
        )

    def test_XML_pickle_stores_plain_text_not_marshal(self):
        # XML must pickle its text directly. Marshalling it routed the pickled
        # bytes into marshal.loads inside XML_unpickle, which
        # gluon.restricted.TicketStorage whitelists in its SafeUnpickler
        # allow-list, exposing crafted ticket data to an unsafe deserializer.
        reducer, args = XML_pickle(XML("<b>hi</b>"))
        self.assertIs(reducer, XML_unpickle)
        self.assertIsInstance(args[0], str)
        self.assertEqual(args, ("<b>hi</b>",))
        self.assertEqual(str(XML_unpickle(args[0])), "<b>hi</b>")

    def test_DIV(self):
        # Empty DIV()
        self.assertEqual(DIV().xml(), "<div></div>")
        self.assertEqual(
            DIV("<>", _a="1", _b="2").xml(), '<div a="1" b="2">&lt;&gt;</div>'
        )
        # attributes can be updated like in a dict
        div = DIV("<>", _a="1")
        div["_b"] = "2"
        self.assertEqual(div.xml(), '<div a="1" b="2">&lt;&gt;</div>')
        # also with a mapping
        div.update(_b=2, _c=3)
        self.assertEqual(div.xml(), '<div a="1" b="2" c="3">&lt;&gt;</div>')
        # length of the DIV is the number of components
        self.assertEqual(len(DIV("a", "bc")), 2)
        # also if empty, DIV is True in a boolean evaluation
        self.assertTrue(True if DIV() else False)
        # parent and siblings
        a = DIV(SPAN("a"), DIV("b"))
        s = a.element("span")
        d = s.parent
        d["_class"] = "abc"
        self.assertEqual(a.xml(), '<div class="abc"><span>a</span><div>b</div></div>')
        self.assertEqual([el.xml() for el in s.siblings()], ["<div>b</div>"])
        self.assertEqual(s.sibling().xml(), "<div>b</div>")
        # siblings with wrong args
        self.assertEqual(s.siblings("a"), [])
        # siblings with good args
        self.assertEqual(s.siblings("div")[0].xml(), "<div>b</div>")
        # Check for siblings with wrong kargs and value
        self.assertEqual(s.siblings(a="d"), [])
        # Check for siblings with good kargs and value
        # Can't figure this one out what is a right value here??
        # Commented for now...
        # self.assertEqual(s.siblings(div='<div>b</div>'), ???)
        # No other sibling should return None
        self.assertEqual(DIV(P("First element")).element("p").sibling(), None)
        # --------------------------------------------------------------------------------------------------------------
        # This use unicode to hit xmlescape() line :
        #     """
        #     elif isinstance(data, unicode):
        #         data = data.encode('utf8', 'xmlcharrefreplace')
        #     """
        self.assertEqual(
            DIV("Texte en français avec des caractères accentués...").xml(),
            "<div>Texte en français avec des caractères accentués...</div>",
        )
        # --------------------------------------------------------------------------------------------------------------
        self.assertEqual(
            DIV("Test with an ID", _id="id-of-the-element").xml(),
            '<div id="id-of-the-element">Test with an ID</div>',
        )
        self.assertEqual(DIV().element("p"), None)

        # Corner case for raise coverage of one line
        # I think such assert fail cause of python 2.6
        # Work under python 2.7
        # with self.assertRaises(SyntaxError) as cm:
        #     DIV(BR('<>')).xml()
        # self.assertEqual(cm.exception[0], '<br/> tags cannot have components')

        # test .get('attrib')
        self.assertEqual(
            DIV("<p>Test</p>", _class="class_test").get("_class"), "class_test"
        )
        self.assertEqual(DIV("a").xml(), "<div>a</div>")

    def test_decoder(self):
        tag_html = '<div><span><a id="1-1" u:v="$">hello</a></span><p class="this is a test">world</p></div>'
        a = decoder(tag_html)
        self.assertEqual(a, tag_html)

    def test_CAT(self):
        # Empty CAT()
        self.assertEqual(CAT().xml(), "")
        # CAT('')
        self.assertEqual(CAT("").xml(), "")

    def test_csp_nonce_injection(self):
        # setup request/response
        current.request = Request(env={})
        current.request.application = "a"
        current.response = Response()

        # no nonce when CSP not enabled
        s = SCRIPT('alert(1)')
        self.assertNotIn('nonce="', s.xml())
        st = STYLE('body { color: red }')
        self.assertNotIn('nonce="', st.xml())

        # include_files without CSP shouldn't add nonce
        current.response.files = []
        current.response.body = Storage()
        # use existing pattern from other tests: append URL
        current.response.files.append(URL("a", "static", "css/file.css"))
        # clear body and call include_files
        current.response.body = io.StringIO()
        current.response.include_files()
        content = current.response.body.getvalue()
        self.assertNotIn('nonce="', content)

        # enable CSP and check nonce appears in SCRIPT and STYLE
        current.response = Response()
        current.request = Request(env={})
        current.request.application = "a"
        current.response.enable_csp()

        s = SCRIPT('console.log(1)')
        self.assertIn('nonce="%s"' % current.response.nonce, s.xml())
        st = STYLE('body { color: blue }')
        self.assertIn('nonce="%s"' % current.response.nonce, st.xml())

        # include_files should inject nonce into link when enabled
        current.response.files = []
        current.response.files.append(URL("a", "static", "css/file.css"))
        current.response.body = io.StringIO()
        current.response.include_files()
        content = current.response.body.getvalue()
        self.assertIn('nonce="%s"' % current.response.nonce, content)
        # nonce must appear as a proper attribute, not mangled into "/>"
        # e.g. '<link ... / nonce="x">' would be invalid HTML
        self.assertNotIn('/ nonce=', content)
        self.assertIn('/>', content)

        # same check for .less files
        current.response.files = []
        current.response.files.append(URL("a", "static", "css/file.less"))
        current.response.body = io.StringIO()
        current.response.include_files()
        less_content = current.response.body.getvalue()
        self.assertIn('nonce="%s"' % current.response.nonce, less_content)
        self.assertNotIn('/ nonce=', less_content)
        self.assertIn('/>', less_content)

        # .js files should also get a nonce
        current.response.files = []
        current.response.files.append(URL("a", "static", "js/file.js"))
        current.response.body = io.StringIO()
        current.response.include_files()
        js_content = current.response.body.getvalue()
        self.assertIn('nonce="%s"' % current.response.nonce, js_content)

        # extra policies are merged alongside the nonce
        current.response = Response()
        current.request = Request(env={})
        current.request.application = "a"
        current.response.enable_csp(script_src="'unsafe-inline'")
        csp = current.response.headers["Content-Security-Policy"]
        self.assertIn("'nonce-%s'" % current.response.nonce, csp)
        self.assertIn("'unsafe-inline'", csp)
        # nonce is still injected into SCRIPT tags
        self.assertIn('nonce="%s"' % current.response.nonce, SCRIPT('alert(1)').xml())

        # pre-existing CSP header is merged, not overwritten
        current.response = Response()
        current.request = Request(env={})
        current.request.application = "a"
        current.response.headers["Content-Security-Policy"] = "img-src 'self' https://cdn.example.com"
        current.response.enable_csp()
        csp = current.response.headers["Content-Security-Policy"]
        self.assertIn("img-src", csp)
        self.assertIn("https://cdn.example.com", csp)
        self.assertIn("'nonce-%s'" % current.response.nonce, csp)

        # CAT(' ')
        self.assertEqual(CAT(" ").xml(), " ")

    def test_TAG_pickler_unpickler(self):
        # weird test
        self.assertEqual(
            TAG_unpickler(TAG_pickler(TAG.div("data to be pickle"))[1][0]).xml(),
            "<div>data to be pickle</div>",
        )

    def test_TAG(self):
        self.assertEqual(
            TAG.first(TAG.second("test"), _key=3).xml(),
            '<first key="3"><second>test</second></first>',
        )
        # ending in underscore "triggers" <input /> style
        self.assertEqual(
            TAG.first_(TAG.second("test"), _key=3).xml(), '<first key="3" />'
        )
        # unicode test for TAG
        self.assertEqual(
            TAG.div("Texte en français avec des caractères accentués...").xml(),
            "<div>Texte en français avec des caractères accentués...</div>",
        )

    def test_HTML(self):
        self.assertEqual(
            HTML("<>", _a="1", _b="2").xml(),
            '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">\n<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )
        self.assertEqual(
            HTML("<>", _a="1", _b="2", doctype="strict").xml(),
            '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN" "http://www.w3.org/TR/html4/strict.dtd">\n<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )
        self.assertEqual(
            HTML("<>", _a="1", _b="2", doctype="transitional").xml(),
            '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">\n<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )
        self.assertEqual(
            HTML("<>", _a="1", _b="2", doctype="frameset").xml(),
            '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Frameset//EN" "http://www.w3.org/TR/html4/frameset.dtd">\n<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )
        self.assertEqual(
            HTML("<>", _a="1", _b="2", doctype="html5").xml(),
            '<!DOCTYPE HTML>\n<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )
        self.assertEqual(
            HTML("<>", _a="1", _b="2", doctype="").xml(),
            '<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )
        self.assertEqual(
            HTML("<>", _a="1", _b="2", doctype="CustomDocType").xml(),
            'CustomDocType\n<html a="1" b="2" lang="en">&lt;&gt;</html>',
        )

    def test_XHTML(self):
        # Empty XHTML test
        self.assertEqual(
            XHTML().xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\n<html lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml"></html>',
        )
        # Not Empty XHTML test
        self.assertEqual(
            XHTML("<>", _a="1", _b="2").xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )
        self.assertEqual(
            XHTML("<>", _a="1", _b="2", doctype="").xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )
        self.assertEqual(
            XHTML("<>", _a="1", _b="2", doctype="strict").xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )
        self.assertEqual(
            XHTML("<>", _a="1", _b="2", doctype="transitional").xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )
        self.assertEqual(
            XHTML("<>", _a="1", _b="2", doctype="frameset").xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Frameset//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-frameset.dtd">\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )
        self.assertEqual(
            XHTML("<>", _a="1", _b="2", doctype="xmlns").xml(),
            'xmlns\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )
        self.assertEqual(
            XHTML("<>", _a="1", _b="2", _xmlns="xmlns").xml(),
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\n<html a="1" b="2" lang="en" xml:lang="en" xmlns="http://www.w3.org/1999/xhtml">&lt;&gt;</html>',
        )

    def test_HEAD(self):
        self.assertEqual(
            HEAD("<>", _a="1", _b="2").xml(), '<head a="1" b="2">&lt;&gt;</head>'
        )

    def test_TITLE(self):
        self.assertEqual(
            TITLE("<>", _a="1", _b="2").xml(), '<title a="1" b="2">&lt;&gt;</title>'
        )

    def test_META(self):
        self.assertEqual(META(_a="1", _b="2").xml(), '<meta a="1" b="2" />')

    def test_LINK(self):
        self.assertEqual(LINK(_a="1", _b="2").xml(), '<link a="1" b="2" />')

    def test_SCRIPT(self):
        self.assertEqual(
            SCRIPT("<>", _a="1", _b="2").xml(),
            """<script a="1" b="2"><!--
<>
//--></script>""",
        )
        self.assertEqual(
            SCRIPT("<>").xml(),
            """<script><!--
<>
//--></script>""",
        )
        self.assertEqual(SCRIPT().xml(), "<script></script>")
        self.assertEqual(
            SCRIPT(";").xml() + DIV().xml(),
            "<script><!--\n;\n//--></script><div></div>",
        )

    def test_STYLE(self):
        self.assertEqual(
            STYLE("<>", _a="1", _b="2").xml(),
            '<style a="1" b="2"><!--/*--><![CDATA[/*><!--*/\n<>\n/*]]>*/--></style>',
        )
        # Try to hit : return DIV.xml(self)
        self.assertEqual(STYLE().xml(), "<style></style>")

    def test_IMG(self):
        self.assertEqual(IMG(_a="1", _b="2").xml(), '<img a="1" b="2" />')

    def test_SPAN(self):
        self.assertEqual(
            SPAN("<>", _a="1", _b="2").xml(), '<span a="1" b="2">&lt;&gt;</span>'
        )

    def test_BODY(self):
        self.assertEqual(
            BODY("<>", _a="1", _b="2").xml(), '<body a="1" b="2">&lt;&gt;</body>'
        )

    def test_H1(self):
        self.assertEqual(
            H1("<>", _a="1", _b="2").xml(), '<h1 a="1" b="2">&lt;&gt;</h1>'
        )

    def test_H2(self):
        self.assertEqual(
            H2("<>", _a="1", _b="2").xml(), '<h2 a="1" b="2">&lt;&gt;</h2>'
        )

    def test_H3(self):
        self.assertEqual(
            H3("<>", _a="1", _b="2").xml(), '<h3 a="1" b="2">&lt;&gt;</h3>'
        )

    def test_H4(self):
        self.assertEqual(
            H4("<>", _a="1", _b="2").xml(), '<h4 a="1" b="2">&lt;&gt;</h4>'
        )

    def test_H5(self):
        self.assertEqual(
            H5("<>", _a="1", _b="2").xml(), '<h5 a="1" b="2">&lt;&gt;</h5>'
        )

    def test_H6(self):
        self.assertEqual(
            H6("<>", _a="1", _b="2").xml(), '<h6 a="1" b="2">&lt;&gt;</h6>'
        )

    def test_P(self):
        self.assertEqual(P("<>", _a="1", _b="2").xml(), '<p a="1" b="2">&lt;&gt;</p>')
        # test cr2br
        self.assertEqual(P("a\nb").xml(), "<p>a\nb</p>")
        self.assertEqual(P("a\nb", cr2br=True).xml(), "<p>a<br />b</p>")

    def test_STRONG(self):
        self.assertEqual(
            STRONG("<>", _a="1", _b="2").xml(), '<strong a="1" b="2">&lt;&gt;</strong>'
        )

    def test_B(self):
        self.assertEqual(B("<>", _a="1", _b="2").xml(), '<b a="1" b="2">&lt;&gt;</b>')

    def test_BR(self):
        # empty BR()
        self.assertEqual(BR().xml(), "<br />")
        self.assertEqual(BR(_a="1", _b="2").xml(), '<br a="1" b="2" />')

    def test_HR(self):
        self.assertEqual(HR(_a="1", _b="2").xml(), '<hr a="1" b="2" />')

    def test_A(self):
        self.assertEqual(A("<>", _a="1", _b="2").xml(), '<a a="1" b="2">&lt;&gt;</a>')
        self.assertEqual(
            A("a", cid="b").xml(),
            '<a data-w2p_disable_with="default" data-w2p_method="GET" data-w2p_target="b">a</a>',
        )
        self.assertEqual(
            A("a", callback="b", _id="c").xml(),
            '<a data-w2p_disable_with="default" data-w2p_method="POST" href="b" id="c">a</a>',
        )
        # Callback with no id trigger web2py_uuid() call
        from gluon.html import web2pyHTMLParser

        # a = A('a', callback='b').xml()
        # for tag in web2pyHTMLParser(a).tree.elements('a'):
        #    uuid_generated = tag.attributes['_id']
        # self.assertEqual(a,
        #                 '<a data-w2p_disable_with="default" data-w2p_method="POST" href="b" id="{id}">a</a>'.format(id=uuid_generated))
        self.assertEqual(
            A("a", delete="tr").xml(),
            '<a data-w2p_disable_with="default" data-w2p_remove="tr">a</a>',
        )
        self.assertEqual(
            A("a", _id="b", target="<self>").xml(),
            '<a data-w2p_disable_with="default" data-w2p_target="b" id="b">a</a>',
        )
        self.assertEqual(
            A("a", component="b").xml(),
            '<a data-w2p_disable_with="default" data-w2p_method="GET" href="b">a</a>',
        )
        self.assertEqual(
            A("a", _id="b", callback="c", noconfirm=True).xml(),
            '<a data-w2p_disable_with="default" data-w2p_method="POST" href="c" id="b">a</a>',
        )
        self.assertEqual(
            A("a", cid="b").xml(),
            '<a data-w2p_disable_with="default" data-w2p_method="GET" data-w2p_target="b">a</a>',
        )
        self.assertEqual(
            A("a", cid="b", _disable_with="processing...").xml(),
            '<a data-w2p_disable_with="processing..." data-w2p_method="GET" data-w2p_target="b">a</a>',
        )
        self.assertEqual(
            A("a", callback="b", delete="tr", noconfirm=True, _id="c").xml(),
            '<a data-w2p_disable_with="default" data-w2p_method="POST" data-w2p_remove="tr" href="b" id="c">a</a>',
        )
        self.assertEqual(
            A("a", callback="b", delete="tr", confirm="Are you sure?", _id="c").xml(),
            '<a data-w2p_confirm="Are you sure?" data-w2p_disable_with="default" data-w2p_method="POST" data-w2p_remove="tr" href="b" id="c">a</a>',
        )

    def test_BUTTON(self):
        self.assertEqual(
            BUTTON("test", _type="button").xml(), '<button type="button">test</button>'
        )

    def test_EM(self):
        self.assertEqual(
            EM("<>", _a="1", _b="2").xml(), '<em a="1" b="2">&lt;&gt;</em>'
        )

    def test_EMBED(self):
        self.assertEqual(EMBED(_a="1", _b="2").xml(), '<embed a="1" b="2" />')

    def test_TT(self):
        self.assertEqual(
            TT("<>", _a="1", _b="2").xml(), '<tt a="1" b="2">&lt;&gt;</tt>'
        )

    def test_PRE(self):
        self.assertEqual(
            PRE("<>", _a="1", _b="2").xml(), '<pre a="1" b="2">&lt;&gt;</pre>'
        )

    def test_CENTER(self):
        self.assertEqual(
            CENTER("<>", _a="1", _b="2").xml(), '<center a="1" b="2">&lt;&gt;</center>'
        )

    def test_CODE(self):
        self.assertEqual(
            CODE(
                "print 'hello world'",
                language="python",
                link=None,
                counter=1,
                styles={},
                highlight_line=None,
            ).xml(),
            '<table><tr style="vertical-align:top;"><td style="min-width:40px; text-align: right;"><pre style="\nfont-size: 11px;\nfont-family: Bitstream Vera Sans Mono,monospace;\nbackground-color: transparent;\nmargin: 0;\npadding: 5px;\nborder: none;\ncolor: #A0A0A0;\n">1.</pre></td><td><pre style="\nfont-size: 11px;\nfont-family: Bitstream Vera Sans Mono,monospace;\nbackground-color: transparent;\nmargin: 0;\npadding: 5px;\nborder: none;\noverflow: auto;\nwhite-space: pre !important;\n"><span style="color:#185369; font-weight: bold">print </span><span style="color: #FF9966">\'hello world\'</span></pre></td></tr></table>',
        )

    def test_LABEL(self):
        self.assertEqual(
            LABEL("<>", _a="1", _b="2").xml(), '<label a="1" b="2">&lt;&gt;</label>'
        )

    def test_LI(self):
        self.assertEqual(
            LI("<>", _a="1", _b="2").xml(), '<li a="1" b="2">&lt;&gt;</li>'
        )

    def test_UL(self):
        self.assertEqual(
            UL("<>", _a="1", _b="2").xml(), '<ul a="1" b="2"><li>&lt;&gt;</li></ul>'
        )

    def test_OL(self):
        self.assertEqual(
            OL("<>", _a="1", _b="2").xml(), '<ol a="1" b="2"><li>&lt;&gt;</li></ol>'
        )

    def test_TD(self):
        self.assertEqual(
            TD("<>", _a="1", _b="2").xml(), '<td a="1" b="2">&lt;&gt;</td>'
        )

    def test_TH(self):
        self.assertEqual(
            TH("<>", _a="1", _b="2").xml(), '<th a="1" b="2">&lt;&gt;</th>'
        )

    def test_TR(self):
        self.assertEqual(
            TR("<>", _a="1", _b="2").xml(), '<tr a="1" b="2"><td>&lt;&gt;</td></tr>'
        )

    def test_THEAD(self):
        self.assertEqual(
            THEAD("<>", _a="1", _b="2").xml(),
            '<thead a="1" b="2"><tr><th>&lt;&gt;</th></tr></thead>',
        )
        # self.assertEqual(THEAD(TRHEAD('<>'), _a='1', _b='2').xml(),
        #                  '<thead a="1" b="2"><tr><th>&lt;&gt;</th></tr></thead>')
        self.assertEqual(
            THEAD(TR("<>"), _a="1", _b="2").xml(),
            '<thead a="1" b="2"><tr><td>&lt;&gt;</td></tr></thead>',
        )

    def test_TBODY(self):
        self.assertEqual(
            TBODY("<>", _a="1", _b="2").xml(),
            '<tbody a="1" b="2"><tr><td>&lt;&gt;</td></tr></tbody>',
        )

    def test_TFOOT(self):
        self.assertEqual(
            TFOOT("<>", _a="1", _b="2").xml(),
            '<tfoot a="1" b="2"><tr><td>&lt;&gt;</td></tr></tfoot>',
        )

    def test_COL(self):
        # Empty COL test
        self.assertEqual(COL().xml(), "<col />")
        # Not Empty COL test
        self.assertEqual(COL(_span="2").xml(), '<col span="2" />')
        # Commented for now not so sure how to make it pass properly was passing locally
        # I think this test is interesting and add value
        # This fail relate to python 2.6 limitation I think
        # Failing COL test
        # with self.assertRaises(SyntaxError) as cm:
        #     COL('<>').xml()
        # self.assertEqual(cm.exception[0], '<col/> tags cannot have components')
        # For now
        self.assertRaises(SyntaxError, COL, "<>")

    def test_COLGROUP(self):
        # Empty COLGROUP test
        self.assertEqual(COLGROUP().xml(), "<colgroup></colgroup>")
        # Not Empty COLGROUP test
        self.assertEqual(
            COLGROUP("<>", _a="1", _b="2").xml(),
            '<colgroup a="1" b="2">&lt;&gt;</colgroup>',
        )

    def test_TABLE(self):
        self.assertEqual(
            TABLE("<>", _a="1", _b="2").xml(),
            '<table a="1" b="2"><tr><td>&lt;&gt;</td></tr>' + "</table>",
        )

    def test_I(self):
        self.assertEqual(I("<>", _a="1", _b="2").xml(), '<i a="1" b="2">&lt;&gt;</i>')

    def test_IFRAME(self):
        self.assertEqual(
            IFRAME("<>", _a="1", _b="2").xml(), '<iframe a="1" b="2">&lt;&gt;</iframe>'
        )

    def test_INPUT(self):
        self.assertEqual(
            INPUT(_a="1", _b="2").xml(), '<input a="1" b="2" type="text" />'
        )
        # list value
        self.assertEqual(
            INPUT(_value=[1, 2, 3]).xml(), '<input type="text" value="[1, 2, 3]" />'
        )

    def test_TEXTAREA(self):
        self.assertEqual(
            TEXTAREA("<>", _a="1", _b="2").xml(),
            '<textarea a="1" b="2" cols="40" rows="10">&lt;&gt;' + "</textarea>",
        )
        # override _rows and _cols
        self.assertEqual(
            TEXTAREA("<>", _a="1", _b="2", _rows=5, _cols=20).xml(),
            '<textarea a="1" b="2" cols="20" rows="5">&lt;&gt;' + "</textarea>",
        )
        self.assertEqual(
            TEXTAREA("<>", value="bla bla bla...", _rows=10, _cols=40).xml(),
            '<textarea cols="40" rows="10">bla bla bla...</textarea>',
        )

    def test_OPTION(self):
        self.assertEqual(
            OPTION("<>", _a="1", _b="2").xml(),
            '<option a="1" b="2" value="&lt;&gt;">&lt;&gt;' + "</option>",
        )

    def test_OBJECT(self):
        self.assertEqual(
            OBJECT("<>", _a="1", _b="2").xml(), '<object a="1" b="2">&lt;&gt;</object>'
        )

    def test_OPTGROUP(self):
        # Empty OPTGROUP test
        self.assertEqual(OPTGROUP().xml(), "<optgroup></optgroup>")
        # Not Empty OPTGROUP test
        self.assertEqual(
            OPTGROUP("<>", _a="1", _b="2").xml(),
            '<optgroup a="1" b="2"><option value="&lt;&gt;">&lt;&gt;</option></optgroup>',
        )
        # With an OPTION
        self.assertEqual(
            OPTGROUP(OPTION("Option 1", _value="1"), _label="Group 1").xml(),
            '<optgroup label="Group 1"><option value="1">Option 1</option></optgroup>',
        )

    def test_SELECT(self):
        self.assertEqual(
            SELECT("<>", _a="1", _b="2").xml(),
            '<select a="1" b="2">'
            + '<option value="&lt;&gt;">&lt;&gt;</option></select>',
        )
        self.assertEqual(
            SELECT(
                OPTION("option 1", _value="1"), OPTION("option 2", _value="2")
            ).xml(),
            '<select><option value="1">option 1</option><option value="2">option 2</option></select>',
        )
        self.assertEqual(
            SELECT(
                OPTION("option 1", _value="1", _selected="selected"),
                OPTION("option 2", _value="2"),
                _multiple="multiple",
            ).xml(),
            '<select multiple="multiple"><option selected="selected" value="1">option 1</option><option value="2">option 2</option></select>',
        )
        # More then one select with mutilple
        self.assertEqual(
            SELECT(
                OPTION("option 1", _value="1", _selected="selected"),
                OPTION("option 2", _value="2", _selected="selected"),
                _multiple="multiple",
            ).xml(),
            '<select multiple="multiple"><option selected="selected" value="1">option 1</option><option selected="selected" value="2">option 2</option></select>',
        )
        # OPTGROUP
        self.assertEqual(
            SELECT(
                OPTGROUP(
                    OPTION("option 1", _value="1"),
                    OPTION("option 2", _value="2"),
                    _label="Group 1",
                )
            ).xml(),
            '<select><optgroup label="Group 1"><option value="1">option 1</option><option value="2">option 2</option></optgroup></select>',
        )
        # List
        self.assertEqual(
            SELECT([1, 2, 3, 4, 5]).xml(),
            '<select><option value="1">1</option><option value="2">2</option><option value="3">3</option><option value="4">4</option><option value="5">5</option></select>',
        )
        # Tuple
        self.assertEqual(
            SELECT((1, 2, 3, 4, 5)).xml(),
            '<select><option value="1">1</option><option value="2">2</option><option value="3">3</option><option value="4">4</option><option value="5">5</option></select>',
        )
        # String value
        self.assertEqual(
            SELECT("Option 1", "Option 2").xml(),
            '<select><option value="Option 1">Option 1</option><option value="Option 2">Option 2</option></select>',
        )
        # list as a value
        self.assertEqual(
            SELECT(
                OPTION("option 1", _value=[1, 2, 3]),
                OPTION("option 2", _value=[4, 5, 6], _selected="selected"),
                _multiple="multiple",
            ).xml(),
            '<select multiple="multiple"><option value="[1, 2, 3]">option 1</option><option selected="selected" value="[4, 5, 6]">option 2</option></select>',
        )

    def test_FIELDSET(self):
        self.assertEqual(
            FIELDSET("<>", _a="1", _b="2").xml(),
            '<fieldset a="1" b="2">&lt;&gt;</fieldset>',
        )

    def test_LEGEND(self):
        self.assertEqual(
            LEGEND("<>", _a="1", _b="2").xml(), '<legend a="1" b="2">&lt;&gt;</legend>'
        )

    def test_FORM(self):
        self.assertEqual(
            FORM("<>", _a="1", _b="2").xml(),
            '<form a="1" action="" b="2" enctype="multipart/form-data" method="post">&lt;&gt;</form>',
        )
        # These 2 crash AppVeyor and Travis with: "ImportError: No YAML serializer available"
        # self.assertEqual(FORM('<>', _a='1', _b='2').as_yaml(),
        #                  "accepted: null\nattributes: {_a: '1', _action: '', _b: '2', _enctype: multipart/form-data, _method: post}\ncomponents: [<>]\nerrors: {}\nlatest: {}\nparent: null\nvars: {}\n")
        # TODO check tags content
        self.assertEqual(len(FORM("<>", _a="1", _b="2").as_xml()), 325)

    def test_FORM_action_is_empty_unless_given(self):
        # When empty, browsers submit to the page itself, even if a GET form has not changed,
        # and the web2py.js of old apps still sends forms in components to the component.
        self.assertIn('action=""', FORM(INPUT(_name="q"), _method="get").xml())
        self.assertIn('action="#"', FORM(_action="#").xml())
        self.assertIn('action="/a/c/f"', FORM(_action="/a/c/f").xml())

    def test_FORM_add_button_escapes_redirect_url(self):
        form = FORM(INPUT(_type="submit", _value="Go"))
        form.add_button("Cancel", "/path?x=bar'")
        html = form.xml()
        self.assertIn('window.location=&quot;/path?x=bar&#x27;&quot;;return false', html)
        self.assertNotIn("window.location='", html)

    def test_BEAUTIFY(self):
        # self.assertEqual(BEAUTIFY(['a', 'b', {'hello': 'world'}]).xml(),
        #                 '<div><table><tr><td><div>a</div></td></tr><tr><td><div>b</div></td></tr><tr><td><div><table><tr><td style="font-weight:bold;vertical-align:top;">hello</td><td style="vertical-align:top;">:</td><td><div>world</div></td></tr></table></div></td></tr></table></div>')
        # unicode
        self.assertEqual(
            BEAUTIFY([P("àéèûôç"), "a", "b", {"hello": "world"}]).xml(),
            '<div><table><tr><td><div><p>àéèûôç</p></div></td></tr><tr><td><div>a</div></td></tr><tr><td><div>b</div></td></tr><tr><td><div><table><tr><td style="font-weight:bold;vertical-align:top;">hello</td><td style="vertical-align:top;">:</td><td><div>world</div></td></tr></table></div></td></tr></table></div>',
        )

    def test_MENU(self):
        self.assertEqual(
            MENU([("Home", False, "/welcome/default/index", [])]).xml(),
            '<ul class="web2py-menu web2py-menu-vertical"><li class="web2py-menu-first"><a href="/welcome/default/index">Home</a></li></ul>',
        )
        # Multiples entries menu
        self.assertEqual(
            MENU(
                [
                    ("Home", False, "/welcome/default/index", []),
                    ("Item 1", False, "/welcome/default/func_one", []),
                    ("Item 2", False, "/welcome/default/func_two", []),
                    ("Item 3", False, "/welcome/default/func_three", []),
                    ("Item 4", False, "/welcome/default/func_four", []),
                ]
            ).xml(),
            '<ul class="web2py-menu web2py-menu-vertical"><li class="web2py-menu-first"><a href="/welcome/default/index">Home</a></li><li><a href="/welcome/default/func_one">Item 1</a></li><li><a href="/welcome/default/func_two">Item 2</a></li><li><a href="/welcome/default/func_three">Item 3</a></li><li class="web2py-menu-last"><a href="/welcome/default/func_four">Item 4</a></li></ul>',
        )
        # mobile=True
        self.assertEqual(
            MENU([("Home", False, "/welcome/default/index", [])], mobile=True).xml(),
            '<select class="web2py-menu web2py-menu-vertical" onchange="window.location=this.value"><option value="/welcome/default/index">Home</option></select>',
        )
        # Multiples entries menu for mobile
        self.assertEqual(
            MENU(
                [
                    ("Home", False, "/welcome/default/index", []),
                    ("Item 1", False, "/welcome/default/func_one", []),
                    ("Item 2", False, "/welcome/default/func_two", []),
                    ("Item 3", False, "/welcome/default/func_three", []),
                    ("Item 4", False, "/welcome/default/func_four", []),
                ],
                mobile=True,
            ).xml(),
            '<select class="web2py-menu web2py-menu-vertical" onchange="window.location=this.value"><option value="/welcome/default/index">Home</option><option value="/welcome/default/func_one">Item 1</option><option value="/welcome/default/func_two">Item 2</option><option value="/welcome/default/func_three">Item 3</option><option value="/welcome/default/func_four">Item 4</option></select>',
        )

    def test_embed64(self):
        expected = "data:image/gif;base64,YWJj"
        self.assertEqual(embed64(data=b"abc"), expected)
        self.assertEqual(embed64(file=io.BytesIO(b"abc")), expected)
        fd, path = tempfile.mkstemp()
        try:
            os.write(fd, b"abc")
            os.close(fd)
            self.assertEqual(embed64(filename=path), expected)
        finally:
            os.remove(path)
        self.assertEqual(
            embed64(data=b"abc", extension="image/png"),
            "data:image/png;base64,YWJj",
        )

    def test_onfailure_cannot_accept_a_refused_form(self):
        def submit(formkey=None, formname="f", record_hash=None, name="", onfailure=None):
            session = Storage()
            form = FORM(INPUT(_name="name", requires=IS_NOT_EMPTY()))
            form.record_hash = "h1"
            form.accepts({}, session, formname="f")
            form.record_hash = record_hash or "h1"
            form.detect_record_change = True
            post_vars = {
                "name": name,
                "_formname": formname,
                "_formkey": formkey or form.formkey,
            }
            calls = []

            def callback(form):
                calls.append(form)
                if onfailure:
                    onfailure(form)

            accepted = form.accepts(
                post_vars, session, formname="f", onvalidation={"onfailure": callback}
            )
            self.assertEqual(accepted, form.accepted)
            return accepted, len(calls)

        self.assertEqual(submit(formkey="forged", name="x"), (False, 1))
        self.assertEqual(submit(formname="g", name="x"), (False, 1))
        self.assertEqual(submit(record_hash="h2", name="x"), (False, 1))
        # controls: a good form, an invalid one, and one whose errors are cleared
        self.assertEqual(submit(name="x"), (True, 0))
        self.assertEqual(submit(), (False, 1))
        self.assertEqual(submit(onfailure=lambda form: form.errors.clear()), (True, 1))

    def test_form_as_dict_removes_unsafe_keys(self):
        form = FORM(INPUT(_name="name"))
        form.vars = Storage(name="Ann", password="secret")
        form.crypt_key = "secret"
        self.assertNotIn("crypt_key", form.as_dict())
        self.assertEqual(form.as_dict(flat=True)["vars"], {"name": "Ann"})
        self.assertNotIn("secret", form.as_json())
        # the form itself keeps its values
        self.assertEqual(form.vars.password, "secret")

    def test_form_as_dict_flattens_keys(self):
        form = FORM(INPUT(_name="name"))
        form.vars = {b"k": "v", "name": "Ann"}
        self.assertEqual(form.as_dict(flat=True)["vars"], {"b'k'": "v", "name": "Ann"})

    def test_web2pyHTMLParser(self):
        # tag should not be a byte
        self.assertEqual(web2pyHTMLParser("<div></div>").tree.components[0].tag, "div")
        a = str(web2pyHTMLParser("<div>a<span>b</div>c").tree)
        self.assertEqual(a, "<div>a<span>b</span></div>c")

        tree = web2pyHTMLParser('hello<div a="b">world</div>').tree
        tree.element(_a="b")["_c"] = 5
        self.assertEqual(str(tree), 'hello<div a="b" c="5">world</div>')

        a = str(web2pyHTMLParser('<div><img class="img"/></div>', closed=["img"]).tree)
        self.assertEqual(a, '<div><img class="img" /></div>')

        # greater-than sign ( > )  --> decimal &#62; --> hexadecimal &#x3E;
        # Less-than sign    ( < )  --> decimal &#60; --> hexadecimal &#x3C;
        # test decimal
        a = str(web2pyHTMLParser("<div>&#60; &#62;</div>").tree)
        self.assertEqual(a, "<div>&lt; &gt;</div>")
        # test hexadecimal
        a = str(web2pyHTMLParser("<div>&#x3C; &#x3E;</div>").tree)
        self.assertEqual(a, "<div>&lt; &gt;</div>")

    def test_markdown(self):
        def markdown(text, tag=None, attributes={}):
            r = {
                None: re.sub(r"\s+", " ", text),
                "h1": "#" + text + "\\n\\n",
                "p": text + "\\n",
            }.get(tag, text)
            return r

        a = TAG("<h1>Header</h1><p>this is a     test</p>")
        ret = a.flatten(markdown)
        self.assertEqual(ret, "#Header\\n\\nthis is a test\\n")

    # TODO: def test_markdown_serializer(self):

    # TODO: def test_markmin_serializer(self):

    def test_MARKMIN(self):
        # This test pass with python 2.7 but expected to fail under 2.6
        # with self.assertRaises(TypeError) as cm:
        #     MARKMIN().xml()
        # self.assertEqual(cm.exception[0], '__init__() takes at least 2 arguments (1 given)')
        # For now
        self.assertRaises(TypeError, MARKMIN)
        self.assertEqual(MARKMIN("").xml(), "")
        self.assertEqual(MARKMIN("<>").xml(), "<p>&lt;&gt;</p>")
        self.assertEqual(
            MARKMIN("``hello_world = 'Hello World!'``:python").xml(),
            "<code class=\"python\">hello_world = 'Hello World!'</code>",
        )
        self.assertEqual(MARKMIN("<>").flatten(), "<>")
        
        # Test XSS protection: javascript: URLs must be blocked
        # Regression test for is_unsafe() function with HTML5 whitespace handling
        # Block basic javascript: URLs in MARKMIN syntax
        output = MARKMIN("[[link javascript:alert(1)]]").xml()
        self.assertIn("markmin_unsafe", output)
        self.assertNotIn("<a href=\"javascript:", output)

        # Block other active-content URL schemes in explicit links.
        output = MARKMIN("[[link data:text/html,<script>alert(1)</script>]]").xml()
        self.assertIn("markmin_unsafe", output)
        self.assertNotIn("<a href=\"data:", output)

        output = MARKMIN("[[link vbscript:msgbox(1)]]").xml()
        self.assertIn("markmin_unsafe", output)
        self.assertNotIn("<a href=\"vbscript:", output)
        
        # Allow safe HTTP URLs
        output = MARKMIN("[[link http://example.com]]").xml()
        self.assertIn('<a href="http://example.com"', output)
        self.assertNotIn("markmin_unsafe", output)
    
    def test_MARKMIN_is_unsafe_whitespace_bypass(self):
        # Test that the is_unsafe() function properly handles HTML5 whitespace
        # This tests the fix for whitespace bypass in javascript: protocol detection
        from gluon.contrib.markmin.markmin2html import is_unsafe
        
        # Basic javascript: should be detected
        self.assertTrue(is_unsafe("javascript:alert(1)"))
        
        # javascript: with newline should be detected (HTML5 whitespace bypass prevention)
        self.assertTrue(is_unsafe("java\nscript:alert(1)"))
        
        # javascript: with tab should be detected
        self.assertTrue(is_unsafe("java\tscript:alert(1)"))
        
        # javascript: with form feed should be detected
        self.assertTrue(is_unsafe("java\fscript:alert(1)"))
        
        # javascript: with carriage return should be detected
        self.assertTrue(is_unsafe("java\rscript:alert(1)"))

        # Other active-content schemes should be blocked too.
        self.assertTrue(is_unsafe("vbscript:msgbox(1)"))
        self.assertTrue(is_unsafe("data:text/html,<script>alert(1)</script>"))

        # C0 controls should not bypass the scheme check.
        self.assertTrue(is_unsafe("java\0script:alert(1)"))
        self.assertTrue(is_unsafe("vb\x7fscript:msgbox(1)"))
        
        # Safe URLs should not be detected as unsafe
        self.assertFalse(is_unsafe("http://example.com"))
        self.assertFalse(is_unsafe("https://example.com"))
        self.assertFalse(is_unsafe("mailto:test@example.com"))
        self.assertFalse(is_unsafe("/relative/path"))

    def test_MARKMIN_attribute_breakout_xss(self):
        # A double quote inside a link target/title/alt/anchor must be escaped,
        # otherwise it closes the surrounding "..." attribute and lets an
        # attacker inject an event handler (XSS) -- a bypass of the
        # javascript:-only is_unsafe() check. The quote belongs in markup, not
        # attribute syntax, so it must come out as &quot; everywhere.

        # image src: <img onerror=...> fires automatically (no user interaction)
        output = MARKMIN('[[alt http://x"onerror="alert(1) img]]').xml()
        self.assertNotIn('"onerror="alert(1)', output)
        self.assertIn("&quot;onerror=&quot;alert(1)", output)

        # link href
        output = MARKMIN('[[click http://x"onmouseover="alert(1)]]').xml()
        self.assertNotIn('"onmouseover="alert(1)', output)
        self.assertIn("&quot;onmouseover=&quot;alert(1)", output)

        # link title (the [extra] field)
        output = MARKMIN('[[click [t"onmouseover="alert(1)] http://x]]').xml()
        self.assertNotIn('"onmouseover="alert(1)', output)
        self.assertIn('href="http://x"', output)

        # anchor id
        output = MARKMIN('[[name"onmouseover="alert(1)]]').xml()
        self.assertNotIn('"onmouseover="alert(1)', output)

        # legitimate links keep working unchanged
        output = MARKMIN("[[web2py http://web2py.com]]").xml()
        self.assertIn('<a href="http://web2py.com">web2py</a>', output)

    def test_MARKMIN_media_autolink_title_xss(self):
        # When a media item's title is itself an auto-url, it is reused as the
        # target of a wrapping <a href="...">. The guard uses re.match (not
        # anchored at the end), so a value like http://x" onmouseover="alert(1)
        # still satisfies it; the title must be escaped so the double quote
        # cannot break out of href="..." and inject an event handler (XSS).
        output = MARKMIN(
            '[[http://x.com" onmouseover="alert(1) http://img.com/a.png img]]'
        ).xml()
        self.assertNotIn('" onmouseover="alert(1)', output)
        self.assertIn("&quot; onmouseover=&quot;alert(1)", output)

        # A javascript: pseudo-url title must not become a clickable link;
        # sub_media must reject it like sub_link does for the link target.
        output = MARKMIN(
            "[[javascript://%0aalert(1) http://img.com/a.png img]]"
        ).xml()
        self.assertNotIn('href="javascript:', output)

        # legitimate auto-url title still wraps the image in a link
        output = MARKMIN("[[http://example.com http://img.com/a.png img]]").xml()
        self.assertIn(
            '<a href="http://example.com"><img src="http://img.com/a.png" /></a>',
            output,
        )

    def test_MARKMIN_code_meta_attribute_breakout_xss(self):
        # The optional [id] part of a ``code``:cls[id] meta is captured as
        # [^\]]*, so it can contain a double quote. That value ends up inside
        # HTML attributes in three places of the meta/code rendering path
        # (the <code> id, the colour <span> style, and the cite <a> href), so
        # the quote must be escaped or it breaks out of the attribute and lets
        # an attacker inject an event handler (XSS), just like the link/media
        # paths already guard against.

        # code block id attribute
        output = MARKMIN('``hi``:cls[x" onmouseover="alert(1)]').xml()
        self.assertNotIn('" onmouseover="alert(1)', output)
        self.assertIn("&quot; onmouseover=&quot;alert(1)", output)

        # colour span style attribute
        output = MARKMIN('``hi``:c[red" onmouseover="alert(2)]').xml()
        self.assertNotIn('" onmouseover="alert(2)', output)
        self.assertIn("&quot; onmouseover=&quot;alert(2)", output)

        # cite href attribute
        output = MARKMIN('``x" onclick="alert(3)``:cite').xml()
        self.assertNotIn('" onclick="alert(3)', output)
        self.assertIn("&quot; onclick=&quot;alert(3)", output)

        # legitimate metas keep rendering unchanged
        self.assertIn(
            '<code class="python" id="markmin_myid">hello</code>',
            MARKMIN("``hello``:python[myid]").xml(),
        )
        self.assertIn(
            '<span style="color: red;">red text</span>',
            MARKMIN("``red text``:c[red]").xml(),
        )
        self.assertIn(
            '<a href="#markmin_a" class="cite">a</a>',
            MARKMIN("``a,b``:cite").xml(),
        )

    def test_ASSIGNJS(self):
        # empty assignation
        self.assertEqual(ASSIGNJS().xml(), "")
        # text assignation
        self.assertEqual(ASSIGNJS(var1="1").xml(), 'var var1 = "1";\n')
        # int assignation
        self.assertEqual(ASSIGNJS(var2=2).xml(), "var var2 = 2;\n")

    def test_SAFEJSON(self):
        obj = {"x": "</script><img src=x onerror=alert(1)>"}
        s = SAFEJSON(obj)
        assert isinstance(s, SafeString)
        xml = s.xml()
        # ensure raw '</' does not appear
        assert "</" not in xml
        # ensure we used the unicode-escaped form
        assert "\\u003c/" in xml


class TestFormKeys(unittest.TestCase):
    """A form key must come back from the page that issued it, whatever else the session went through."""

    EXPIRED = "Form expired. Try again."

    def setUp(self):
        # a user takes longer between saves than a step of a Windows clock, which can be 15 ms
        clock = mock.patch("gluon.html.time.time_ns", side_effect=itertools.count(time.time_ns(), 10**6))
        clock.start()
        self.addCleanup(clock.stop)
        self.session = Session()
        saved = {name: getattr(current, name) for name in ("response", "T") if hasattr(current, name)}
        self.addCleanup(self.restore_current, saved)
        current.response = Response()
        current.T = str

    def restore_current(self, saved):
        for name in ("response", "T"):
            if name in saved:
                setattr(current, name, saved[name])
            else:
                delattr(current, name)

    def form(self, record_hash=None):
        form = FORM(INPUT(_name="name"))
        if record_hash is not None:
            form.record_hash = record_hash
        return form

    def render(self, session=None, formname="f", record_hash=None):
        """Show the form as a GET does, returning the key the page carries."""
        form = self.form(record_hash)
        form.accepts({}, self.session if session is None else session, formname=formname)
        return form.formkey

    def post(self, formkey, session=None, formname="f", record_hash=None):
        """Submit the form as the browser does, returning the form after accepts."""
        form = self.form(record_hash)
        post_vars = {"name": "x", "_formname": formname}
        if formkey is not None:
            post_vars["_formkey"] = formkey
        form.accepts(post_vars, self.session if session is None else session, formname=formname)
        return form

    def restore(self, snapshot):
        # dict.clear: Session.clear() also resets the session cookie, which needs a request.
        dict.clear(self.session)
        self.session.update(copy.deepcopy(snapshot))

    def test_key_survives_later_renders_of_the_same_form(self):
        # A user may open many grids, all named web2py_grid, before submitting the first one.
        key = self.render()
        for _ in range(10):
            self.render()
        self.assertTrue(self.post(key).accepted)

    def test_key_survives_a_stale_session_overwrite(self):
        # Another tab's request saves the session it read before this page was shown.
        self.render()  # a session that has shown a form before, as after the login form
        stale = copy.deepcopy(dict(self.session))
        key = self.render()
        self.restore(stale)
        self.assertTrue(self.post(key).accepted)

    def save_later_forms(self, count):
        for _ in range(count):
            self.assertTrue(self.post(self.render()).accepted)

    def flash(self):
        return str(current.response.flash or "")

    def test_resent_post_is_refused_however_many_saves_later(self):
        # A browser resending the POST (F5) must never save twice, nor offer the same text to save it again.
        for later in (0, 1, 19, 20, 21, 45):
            with self.subTest(later_saves=later):
                self.session = Session()
                key = self.render()
                self.assertTrue(self.post(key).accepted)
                self.save_later_forms(later)
                form = self.post(key)
                self.assertFalse(form.accepted)
                self.assertFalse(form.element("input", _name="name")["_value"])

    def test_page_left_open_while_other_forms_are_saved(self):
        # A page never sent stays good for 20 later saves, and expires with a message after that.
        for later, accepted, flash in ((0, True, ""), (20, True, ""), (21, False, self.EXPIRED), (45, False, self.EXPIRED)):
            with self.subTest(later_saves=later):
                self.session = Session()
                current.response = Response()
                key = self.render()
                self.save_later_forms(later)
                self.assertEqual(self.post(key).accepted, accepted)
                self.assertEqual(self.flash(), flash)

    def test_clock_that_stands_still_or_goes_back(self):
        # Windows clocks may move in 15 ms steps, and a server's clock may be corrected: users must still save, once.
        now = time.time_ns()
        for case, tick, step in (("stands still", 0, 0), ("goes back a minute", 10**6, -60 * 10**9)):
            with self.subTest(case=case), mock.patch("gluon.html.time.time_ns") as clock:
                clock.side_effect = itertools.count(now, tick)
                self.session = Session()
                current.response = Response()
                self.save_later_forms(21)
                clock.side_effect = itertools.count(now + step, tick)
                other_tab, key = self.render(), self.render()
                self.assertTrue(self.post(key).accepted)
                self.assertFalse(self.post(key).accepted)
                self.assertEqual(self.flash(), "")  # a double click on a saved form is no reason to try again
                self.assertTrue(self.post(other_tab).accepted)
                for later in (1, 45):
                    self.save_later_forms(later)
                    self.assertFalse(self.post(key).accepted)

    def expired_key(self, record_hash=None):
        key = self.render(record_hash=record_hash)
        self.save_later_forms(21)
        return key

    def test_expired_form_can_be_sent_again(self):
        form = self.post(self.expired_key())
        self.assertFalse(form.accepted)
        # the application must not take a refused form for a saved or an invalid one
        self.assertEqual((dict(form.vars), dict(form.errors)), ({}, {}))
        self.assertTrue(self.post(form.formkey).accepted)

    def test_refused_forms_come_back_empty(self):
        # Another site could have sent the values, or they are already saved and would be saved twice.
        expired = self.expired_key(record_hash="h1")
        spent = self.render()
        self.assertTrue(self.post(spent).accepted)
        cases = {
            # already saved, so "try again" would invite a second record
            "spent": (dict(formkey=spent), ""),
            "expired": (dict(formkey=expired, record_hash="h1"), self.EXPIRED),
            "forged": (dict(formkey="abc"), self.EXPIRED),
            "missing": (dict(formkey=None), self.EXPIRED),
            "session lost": (dict(formkey=self.render(), session=Session()), self.EXPIRED),
        }
        for case, (kwargs, flash) in cases.items():
            with self.subTest(case=case):
                current.response = Response()
                form = self.post(**kwargs)
                self.assertFalse(form.accepted)
                self.assertFalse(form.element("input", _name="name")["_value"])
                self.assertEqual(self.flash(), flash)

    def test_no_message_unless_this_form_was_sent(self):
        self.render()
        self.assertEqual(self.flash(), "")
        # another form of the same page was sent
        self.form().accepts({"name": "x", "_formname": "g", "_formkey": "abc"}, self.session, formname="f")
        self.assertEqual(self.flash(), "")

    def test_forged_or_foreign_keys_are_refused(self):
        key = self.render(record_hash="h1")
        other = Session()
        self.render(session=other)
        refused = {
            "key of another form": dict(formkey=key, formname="g"),
            "altered last character": dict(formkey=key[:-1] + ("1" if key[-1] == "0" else "0")),
            "altered record hash": dict(formkey="h2" + key[len("h1"):], record_hash="h2"),
            "no key": dict(formkey=None),
            "empty key": dict(formkey=""),
            "malformed key": dict(formkey="abc"),
            "key that is not valid unicode": dict(formkey="\ud800:1:x"),
            "key sent twice": dict(formkey=[key, key]),
            "key from another session": dict(formkey=key, session=other),
            "session without a secret": dict(formkey=key, session=Session()),
        }
        for case, kwargs in refused.items():
            with self.subTest(case=case):
                kwargs.setdefault("record_hash", "h1")
                self.assertFalse(self.post(**kwargs).accepted)

    def test_key_is_spent_when_a_callback_redirects(self):
        # a callback may save and redirect, so accepts never returns
        saved = []

        def save_and_redirect(form):
            saved.append(form.vars.name)
            raise HTTP(303)

        key = self.render()
        post_vars = {"name": "x", "_formname": "f", "_formkey": key}
        with self.assertRaises(HTTP):
            self.form().accepts(post_vars, self.session, formname="f", onvalidation=save_and_redirect)
        form = self.form()
        self.assertFalse(form.accepts(post_vars, self.session, formname="f", onvalidation=save_and_redirect))
        self.assertEqual(saved, ["x"])

    def test_key_is_spent_when_onfailure_accepts_the_form(self):
        def accept(form):
            form.errors.clear()

        key = self.render()
        post_vars = {"name": "", "_formname": "f", "_formkey": key}
        for accepted in (True, False):
            form = FORM(INPUT(_name="name", requires=IS_NOT_EMPTY()))
            form.accepts(post_vars, self.session, formname="f", onvalidation={"onfailure": accept})
            self.assertEqual(form.accepted, accepted)

    def test_record_changed_since_render_is_reported(self):
        # Someone else saved the record after this page was shown.
        key = self.render(record_hash="h1")
        form = self.post(key, record_hash="h2")
        self.assertFalse(form.accepted)
        self.assertTrue(form.record_changed)

    def test_controls_are_accepted(self):
        with self.subTest(case="first render of a fresh session"):
            self.assertTrue(self.post(self.render()).accepted)
        with self.subTest(case="record unchanged"):
            form = self.post(self.render(record_hash="h1"), record_hash="h1")
            self.assertTrue(form.accepted)
            self.assertFalse(getattr(form, "record_changed", False))


class TestData(unittest.TestCase):
    def test_Adata(self):
        self.assertEqual(
            A("<>", data=dict(abc="<def?asd>", cde="standard"), _a="1", _b="2").xml(),
            '<a a="1" b="2" data-abc="&lt;def?asd&gt;" data-cde="standard">&lt;&gt;</a>',
        )
