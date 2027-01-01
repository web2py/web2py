#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
    Unit tests for gluon.contrib.feedparser
"""

import gzip
import threading
import unittest
import zlib
from html import escape
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, HTTPServer

from gluon.contrib import feedparser

RSS = """<?xml version="1.0"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:georss="http://www.georss.org/georss">
<channel><title>News &amp; more</title><link>http://example.com/</link><description>All the news</description>
<item><title>Caff\u00e8</title><link>http://example.com/1</link><guid>http://example.com/1</guid>
<description>%s</description><dc:creator>Ana</dc:creator><category>a</category><category>b</category>
<pubDate>Thu, 31 Dec 2026 23:30:00 -0800</pubDate><georss:point>45.5 -71.25</georss:point>
<enclosure url="http://example.com/a.mp3" length="10" type="audio/mpeg"/></item>
<item><title>Two</title></item></channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xml:base="http://example.com/blog/" xml:lang="en">
<title>Blog</title><id>urn:1</id><updated>2026-12-31T10:00:00Z</updated>
<entry><title type="html">&lt;b&gt;Bold&lt;/b&gt;</title><id>urn:2</id><link href="post/1"/>
<updated>2026-12-31T10:00:00+01:00</updated><author><name>Ana</name><email>ana@example.com</email></author>
<summary type="html">&lt;img src="i.png" onerror="alert(1)"&gt;</summary>
<content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>See <a href="post/2">this</a> &amp; &lt;that&gt;<br/></p></div></content></entry></feed>"""


def describe(html):
    """The summary of an item whose description is html"""
    return feedparser.parse(RSS % xmlescape(html)).entries[0].get("summary", "")


def xmlescape(html):
    # XML has no way to write a control character
    return escape(html, quote=False).replace("\x01", "")


class TestFeedParser(unittest.TestCase):
    def test_rss(self):
        d = feedparser.parse(RSS % "plain")
        self.assertEqual((d.bozo, d.version), (0, "rss20"))
        self.assertEqual((d.feed.title, d.channel.link, d.channel.description), ("News & more", "http://example.com/", "All the news"))
        self.assertEqual([e.title for e in d.entries], ["Caff\u00e8", "Two"])
        e = d["items"][0]
        self.assertEqual((e.link, e.id, e.author, e.description), ("http://example.com/1", "http://example.com/1", "Ana", "plain"))
        self.assertEqual([t.term for t in e.tags], ["a", "b"])
        self.assertEqual(tuple(e.published_parsed)[:6], (2027, 1, 1, 7, 30, 0))
        self.assertEqual(e.enclosures[0].href, "http://example.com/a.mp3")
        self.assertEqual(e.where, {"type": "Point", "coordinates": (-71.25, 45.5)})
        self.assertNotIn("nothing", e)

    def test_atom(self):
        d = feedparser.parse(ATOM)
        self.assertEqual((d.bozo, d.version, d.feed.language), (0, "atom10", "en"))
        (e,) = d.entries
        self.assertEqual((e.title, e.link), ("<b>Bold</b>", "http://example.com/blog/post/1"))
        self.assertEqual(e.author_detail.email, "ana@example.com")
        self.assertEqual(tuple(e.updated_parsed)[:6], (2026, 12, 31, 9, 0, 0))
        self.assertEqual(
            e.content[0].value, '<p>See <a href="http://example.com/blog/post/2">this</a> &amp; &lt;that&gt;<br /></p>'
        )
        self.assertEqual(e.summary, '<img src="http://example.com/blog/i.png" />')

    def test_encodings(self):
        # text is decoded already, whatever it declares; bytes follow their declaration or mark
        text = '<?xml version="1.0" encoding="%s"?><rss version="2.0"><channel><title>Caff\u00e8 \u2019</title></channel></rss>'
        for name in ("utf-8", "windows-1252", "utf-16", "utf-32"):
            for source in (text % name, (text % name).encode(name)):
                with self.subTest(encoding=name, type=type(source).__name__):
                    d = feedparser.parse(source)
                    self.assertEqual((d.feed.get("title"), d.bozo), ("Caff\u00e8 \u2019", 0))

    def test_declared_content_type(self):
        data = '<rss version="2.0"><channel><title>Caff\u00e8</title></channel></rss>'.encode("iso-8859-1")
        for value, bozo in (
            ("application/rss+xml; charset=iso-8859-1", 0),
            ('Text/XML; x=";"; Charset="ISO-8859-1"', 0),
            ("text/xml;charset='iso-8859-1'", 0),
            ("text/html; charset=iso-8859-1", 1),
            ("application/xml", 1),
            ("", 1),
            (";;=", 1),
        ):
            with self.subTest(content_type=value):
                d = feedparser.parse(data, response_headers={"Content-Type": value})
                self.assertEqual((d.feed.title, d.bozo), ("Caff\u00e8", bozo))

    def test_feeds_that_are_not_well_formed(self):
        for wrong, title in (("AT&T", "AT&T"), ("a&nbsp;b &eacute;", "a\u00a0b \u00e9"), ("&nope;", "&nope;")):
            with self.subTest(text=wrong):
                d = feedparser.parse(RSS.replace("News &amp; more", wrong) % "<![CDATA[x & y]]>")
                self.assertEqual((d.bozo, len(d.entries), d.entries[0].summary), (1, 2, "x &amp; y"))
                self.assertEqual(d.feed.title.replace("&amp;", "&"), title)
        for data in ("", "nothing", b"\xff\xfe\x00", "<rss", "<a:b/>", "\0", b"", "<html><body><p>x</body></html>"):
            with self.subTest(data=data):
                d = feedparser.parse(data)
                self.assertEqual((d.bozo, d.entries), (1, []))

    def test_entities_are_not_expanded(self):
        doctype = '<!DOCTYPE rss [<!ENTITY a SYSTEM "file:///etc/passwd"><!ENTITY b "&a;&a;">]>'
        d = feedparser.parse('<?xml version="1.0"?>%s<rss><channel><title>x&a;&b;</title></channel></rss>' % doctype)
        self.assertNotIn("root:", str(d.feed))

    def test_what_html_keeps(self):
        for html, expected in (
            ("<p>a <b>b</b></p>", "<p>a <b>b</b></p>"),
            ('<a href="http://a.b/?x=1&amp;y=2" title="&quot;">x</a>', '<a href="http://a.b/?x=1&amp;y=2" title="&quot;">x</a>'),
            ("x < y &amp;lt; &copy;", "x &lt; y &amp;lt; \u00a9"),
            ("<b>open <i>two", "<b>open <i>two</i></b>"),
            ("a</b></div>b", "ab"),
            ("AT&T", "AT&amp;T"),
            ("<form action='/x'>a<input name=b>c</form>", "ac"),
            ("<details open>x</details>", '<details open="open">x</details>'),
            ('<a href="#x">x</a>', '<a href="#x">x</a>'),
        ):
            with self.subTest(html=html):
                self.assertEqual(describe(html), expected)

    def test_html_is_sanitized(self):
        attacks = [
            "<script>alert(1)</script>",
            "<script>alert(1)",
            "<scr<script>ipt>alert(1)</script>",
            "<SCRIPT SRC=//evil.example/x.js></SCRIPT>",
            "<img src=x onerror=alert(1)>",
            "<img src=x onerror\n=\nalert(1)//",
            "<img/onerror=alert(1)/src=x>",
            "<a href='javascript:alert(1)'>x</a>",
            "<a href=' \x01JaVa\tScript:alert(1)'>x</a>",
            "<a href='&#1;javascript:alert(1)'>x</a>",
            "<a href='java&#10;script:alert(1)'>x</a>",
            "<a href='javascript&#58;alert(1)'>x</a>",
            "<a href='javascript&amp;#58;alert(1)'>x</a>",
            "<a href='javascript&colon;alert(1)'>x</a>",
            "<a href='ok' href='javascript:alert(1)'>x</a>",
            "<a href='data:text/html,<script>alert(1)</script>'>x</a>",
            "<a href='vbscript:x'>x</a>",
            "<form action='javascript:alert(1)'><button formaction='javascript:alert(1)'>x</button></form>",
            "<svg><a><animate attributeName=href values=javascript:alert(1) /><text>x</text></a></svg>",
            "<svg><style><img src=x onerror=alert(1)></style></svg>",
            "<math><mtext></p><style><img src onerror=alert(1)></style></mtext></math>",
            "<iframe src='javascript:alert(1)'></iframe>",
            "<object data='javascript:alert(1)'></object>",
            "<embed src='javascript:alert(1)'>",
            "<style>@import 'javascript:alert(1)'</style>",
            "<p style='background:url(javascript:alert(1))'>x</p>",
            "<base href='http://evil.example/'>",
            "<meta http-equiv=refresh content='0;url=javascript:alert(1)'>",
            "<!--><img src=x onerror=alert(1)>-->",
            "<!-- x --!><img src=x onerror=alert(1)>",
            "<![CDATA[<img src=x onerror=alert(1)>]]>",
            "<?x <img src=x onerror=alert(1)>?>",
            "<noscript><p title='</noscript><img src=x onerror=alert(1)>'></noscript>",
            "<textarea></textarea><img src=x onerror=alert(1)>",
            "<a title='\"><img src=x onerror=alert(1)>'>x</a>",
            "&lt;script>alert(1)&lt;/script>",
            "<video poster=javascript:alert(1) onplay=alert(1)></video>",
        ]
        found = []

        class Check(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag in "script style iframe object embed svg math form base meta link button noscript".split():
                    found.append(tag)
                for key, value in attrs:
                    if key.startswith("on") or key == "style":
                        found.append(key)
                    scheme = "".join(c for c in value or "" if c > " ").lower()
                    if key != "title" and scheme.startswith(("javascript:", "data:", "vbscript:")):
                        found.append(value)

        for attack in attacks:
            for name, source in (("rss", describe(attack)), ("atom", self.atom_summary(attack))):
                with self.subTest(attack=attack, feed=name):
                    del found[:]
                    check = Check()
                    check.feed(source)
                    check.close()
                    self.assertEqual(found, [], source)
        # what follows a dropped element is still there
        self.assertEqual(describe("<svg><svg></svg>a</svg>b<script>c</script>d"), "bd")

    def atom_summary(self, html):
        escaped = ATOM.replace('&lt;img src="i.png" onerror="alert(1)"&gt;', xmlescape(html))
        return feedparser.parse(escaped).entries[0].get("summary", "")


class TestFeedParserHTTP(unittest.TestCase):
    def setUp(self):
        requests = self.requests = []
        data = (RSS % "x").encode("utf8")
        raw = zlib.compressobj(wbits=-15)
        bodies = {
            "/plain": ("", data),
            "/gzip": ("gzip", gzip.compress(data)),
            "/deflate": ("deflate", zlib.compress(data)),
            "/raw": ("deflate", raw.compress(data) + raw.flush()),
            "/broken": ("gzip", gzip.compress(data)[:40]),
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers))
                if self.path in ("/moved", "/nowhere"):
                    self.send_response(301)
                    if self.path == "/moved":
                        self.send_header("Location", "/plain")
                    self.end_headers()
                elif self.headers.get("If-None-Match") == '"1"':
                    self.send_response(304)
                    self.end_headers()
                elif self.path == "/digest" and 'username="ana"' not in self.headers["Authorization"]:
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Digest realm="r", nonce="n", qop="auth"')
                    self.end_headers()
                else:
                    encoding, body = bodies.get(self.path, ("", data))
                    self.send_response(404 if self.path == "/missing" else 200)
                    self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
                    self.send_header("ETag", '"1"')
                    self.send_header("Last-Modified", "Thu, 31 Dec 2026 23:30:00 GMT")
                    if encoding:
                        self.send_header("Content-Encoding", encoding)
                    self.end_headers()
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.host = "127.0.0.1:%s" % server.server_port

    def get(self, path, login="", **kwargs):
        # no proxy, whatever the environment says
        from urllib.request import ProxyHandler

        return feedparser.parse("http://%s%s%s" % (login, self.host, path), handlers=[ProxyHandler({})], **kwargs)

    def test_bodies(self):
        for path in ("/plain", "/gzip", "/deflate", "/raw"):
            with self.subTest(path=path):
                d = self.get(path)
                self.assertEqual((d.status, d.bozo, len(d.entries), d.encoding), (200, 0, 2, "utf-8"))
                self.assertEqual((d.etag, d.modified_parsed[:3]), ('"1"', (2026, 12, 31)))
        self.assertEqual(self.get("/broken").bozo, 1)

    def test_status(self):
        d = self.get("/moved")
        self.assertEqual((d.status, d.href, len(d.entries)), (301, "http://%s/plain" % self.host, 2))
        self.assertEqual(self.get("/nowhere").status, 301)
        self.assertEqual(self.get("/missing").status, 404)
        d = self.get("/plain", etag='"1"', modified="Thu, 31 Dec 2026 23:30:00 GMT")
        self.assertEqual((d.status, d.entries), (304, []))
        self.assertEqual(self.requests[-1][1]["If-Modified-Since"], "Thu, 31 Dec 2026 23:30:00 GMT")

    def test_credentials(self):
        self.assertEqual(len(self.get("/plain", "ana:p%40s:s@").entries), 2)
        self.assertEqual(self.requests[-1][1]["Authorization"], "Basic YW5hOnBAczpz")
        d = self.get("/digest", "ana:secret@")
        self.assertEqual((d.status, len(d.entries)), (200, 2))
        self.assertTrue(self.requests[-1][1]["Authorization"].startswith("Digest "))
        # refused: asked with each scheme once
        del self.requests[:]
        self.assertEqual(self.get("/digest", "eva:secret@").status, 401)
        self.assertEqual(len(self.requests), 2)

    def test_server_that_does_not_answer(self):
        self.assertEqual(feedparser.parse("http://127.0.0.1:1/").bozo, 1)


if __name__ == "__main__":
    unittest.main()
