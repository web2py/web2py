#!/bin/python
# -*- coding: utf-8 -*-

"""
    Unit tests for gluon.sqlhtml
"""
import datetime
import io
import itertools
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

from gluon.html import FORM, _issue_formkey
from gluon.sqlhtml import (SQLFORM, SQLTABLE, ExporterCSV, ExporterCSV_hidden,
                           ExporterTSV, ExporterTSV_hidden, UploadWidget, safe_int)

DEFAULT_URI = os.getenv("DB", "sqlite:memory")

from pydal.objects import Table

from gluon.dal import DAL, Field
from gluon.globals import Request, Response, Session
from gluon.http import HTTP
from gluon.languages import TranslatorFactory
from gluon.storage import Storage
from gluon.tools import Auth, Mail
from gluon.validators import *

# TODO: Create these test...

# class Test_add_class(unittest.TestCase):
#     def test_add_class(self):
#         pass


# class Test_represent(unittest.TestCase):
#     def test_represent(self):
#         pass


# class TestCacheRepresenter(unittest.TestCase):
#     def test___call__(self):
#         pass

#     def test___init__(self):
#         pass


class Test_safe_int(unittest.TestCase):
    def test_safe_int(self):
        # safe int
        self.assertEqual(safe_int(1), 1)
        # not safe int
        self.assertEqual(safe_int("1x"), 0)
        # not safe int (alternate default)
        self.assertEqual(safe_int("1x", 1), 1)


class TestGridExportFormulaInjection(unittest.TestCase):
    # The grid's CSV/TSV "export" buttons serve attacker-storable DB values to
    # spreadsheet software. A cell starting with =, +, -, @, TAB or CR is run as
    # a formula when opened (CSV/formula injection, CWE-1236); the exporters
    # must neutralize it while leaving genuine numbers and structure intact.
    def setUp(self):
        self.db = DAL("sqlite:memory")
        self.db.define_table("t", Field("name"), Field("score", "integer"))
        self.db.t.insert(name="=cmd|'/C calc'!A0", score=-5)
        self.db.t.insert(name="@SUM(1+1)", score=10)
        self.db.t.insert(name="plain, comma", score=3)
        self.rows = self.db(self.db.t).select()

    def tearDown(self):
        self.db.close()

    def test_csv_exporters_neutralize_formulas(self):
        for cls in (ExporterCSV, ExporterCSV_hidden):
            out = cls(self.rows).export()
            self.assertIn("'=cmd|'/C calc'!A0", out)
            self.assertIn("'@SUM(1+1)", out)
            self.assertNotIn(",=cmd", out)
            # genuine negative number is preserved (not quoted as text)
            self.assertIn(",-5", out)
            # value containing the delimiter still round-trips
            self.assertIn('"plain, comma"', out)

    def test_tsv_exporters_neutralize_formulas(self):
        for cls in (ExporterTSV, ExporterTSV_hidden):
            out = cls(self.rows).export()
            self.assertIn("\t'=cmd|'/C calc'!A0", out)
            self.assertIn("\t'@SUM(1+1)", out)
            self.assertNotIn("\t=cmd", out)
            self.assertIn("\t-5", out)


# class Test_safe_float(unittest.TestCase):
#     def test_safe_float(self):
#         pass


# class Test_show_if(unittest.TestCase):
#     def test_show_if(self):
#         pass


# class TestFormWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestStringWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestIntegerWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestDoubleWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestDecimalWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestDateWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestDatetimeWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestTextWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestJSONWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestBooleanWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestListWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestMultipleOptionsWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestRadioWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestCheckboxesWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


# class TestPasswordWidget(unittest.TestCase):
#     def test__attributes(self):
#         pass

#     def test_widget(self):
#         pass


class TestUploadWidget(unittest.TestCase):
    STORED = "doc.attachment.abc.txt"
    # Every requires that accepts an empty value, so a stored file may be removed; None turns validation off.
    DELETABLE = (None, [], IS_EMPTY_OR(IS_LENGTH(1000)))

    def setUp(self):
        from gluon.globals import current

        self.current = current
        self.saved = {k: getattr(current, k) for k in ("request", "response", "session", "T") if hasattr(current, k)}
        self.uploads = tempfile.mkdtemp()
        current.request = Request(env={})
        current.response = Response()
        current.session = Session()
        current.T = TranslatorFactory("", "en")
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.db.define_table(
            "doc",
            Field("name"),
            Field("attachment", "upload", uploadfolder=self.uploads),
        )

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.uploads)
        for k in ("request", "response", "session", "T"):
            if k in self.saved:
                setattr(self.current, k, self.saved[k])
            elif hasattr(self.current, k):
                delattr(self.current, k)

    def has_delete_checkbox(self, requires):
        self.db.doc.attachment.requires = requires
        html = UploadWidget.widget(self.db.doc.attachment, self.STORED, download_url="/a/default/download")
        return 'name="attachment__delete"' in html.xml()

    def test_widget_offers_delete_when_field_may_be_empty(self):
        for requires in self.DELETABLE:
            with self.subTest(requires=requires):
                self.assertTrue(self.has_delete_checkbox(requires))
        # A required file cannot be removed, only replaced.
        self.assertFalse(self.has_delete_checkbox(IS_NOT_EMPTY()))
        self.assertFalse(self.has_delete_checkbox([IS_LENGTH(1000)]))

    def post(self, rid, **fields):
        """Build the request a browser sends for this update form; a file input left empty sends no file."""
        boundary = "XyZboundary"
        parts = []
        for name, value in fields.items():
            if value is None:
                parts.append(
                    '--%s\r\nContent-Disposition: form-data; name="%s"; filename=""\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n\r\n" % (boundary, name)
                )
            else:
                parts.append('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, name, value))
        body = ("".join(parts) + "--%s--\r\n" % boundary).encode("utf8")
        # main.wsgibase adds the lowercase copy of each key that rewrite.url_in reads.
        request = Request(
            env={
                "REQUEST_METHOD": "POST",
                "request_method": "POST",
                "CONTENT_TYPE": "multipart/form-data; boundary=%s" % boundary,
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
        )
        request.application, request.controller, request.function = "a", "c", "f"
        request.folder = self.uploads
        # main.wsgibase closes the body's temporary file after each request.
        self.addCleanup(lambda: request.body.close())
        self.current.request = request

    def submit(self, delete, requires):
        """Save the edit form of a row holding a file, leaving the file input empty; returns the stored value."""
        rid = self.db.doc.insert(name="n", attachment=self.STORED)
        self.db.doc.attachment.requires = requires
        formkey = _issue_formkey(self.current.session, "doc/%s" % rid)
        fields = dict(_formname="doc/%s" % rid, _formkey=formkey, id=rid, name="n", attachment=None)
        if delete:
            fields["attachment__delete"] = "on"
        self.post(rid, **fields)
        form = SQLFORM(self.db.doc, rid, upload="/a/default/download")
        self.assertTrue(form.process().accepted, form.errors)
        return self.db.doc[rid].attachment

    def test_delete_checkbox_clears_the_stored_file(self):
        for requires in self.DELETABLE:
            with self.subTest(requires=requires):
                self.assertEqual(self.submit(delete=True, requires=requires), "")

    def test_untouched_file_input_keeps_the_stored_file(self):
        # Control: without the checkbox ticked, an empty file input keeps the file.
        for requires in self.DELETABLE:
            with self.subTest(requires=requires):
                self.assertEqual(self.submit(delete=False, requires=requires), self.STORED)


# class TestAutocompleteWidget(unittest.TestCase):
#     def test___call__(self):
#         pass

#     def test___init__(self):
#         pass

#     def test_callback(self):
#         pass


# class Test_formstyle_table3cols(unittest.TestCase):
#     def test_formstyle_table3cols(self):
#         pass


# class Test_formstyle_table2cols(unittest.TestCase):
#     def test_formstyle_table2cols(self):
#         pass


# class Test_formstyle_divs(unittest.TestCase):
#     def test_formstyle_divs(self):
#         pass


# class Test_formstyle_inline(unittest.TestCase):
#     def test_formstyle_inline(self):
#         pass


# class Test_formstyle_ul(unittest.TestCase):
#     def test_formstyle_ul(self):
#         pass


# class Test_formstyle_bootstrap(unittest.TestCase):
#     def test_formstyle_bootstrap(self):
#         pass


# class Test_formstyle_bootstrap3_stacked(unittest.TestCase):
#     def test_formstyle_bootstrap3_stacked(self):
#         pass


# class Test_formstyle_bootstrap3_inline_factory(unittest.TestCase):
#     def test_formstyle_bootstrap3_inline_factory(self):
#         pass


class TestSQLFORM(unittest.TestCase):
    def setUp(self):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        response = Response()
        session = Session()
        T = TranslatorFactory("", "en")
        session.connect(request, response)
        from gluon.globals import current

        current.request = request
        current.response = response
        current.session = session
        current.T = T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.db.define_table("t0", Field("tt", default="web2py"), self.auth.signature)
        self.auth.enable_record_versioning(self.db)
        # Create a user
        self.db.auth_user.insert(
            first_name="Bart",
            last_name="Simpson",
            username="user1",
            email="user1@test.com",
            password="password_123",
            registration_key=None,
            registration_id=None,
        )

        self.db.commit()

    def test_SQLFORM(self):
        form = SQLFORM(self.db.auth_user)
        self.assertEqual(form.xml()[:5], "<form")

    def test_represent_SQLFORM(self):
        id = self.db.t0.insert()
        self.db.t0.tt.represent = lambda value: value.capitalize()
        self.db.t0.tt.writable = False
        self.db.t0.tt.readable = True
        form = SQLFORM(self.db.t0, id)
        self.assertTrue("Web2py" in form.xml())
        self.db.t0.tt.represent = lambda value, row: value.capitalize()
        form = SQLFORM(self.db.t0, id)
        self.assertTrue("Web2py" in form.xml())

    def test_forged_formkey_with_onfailure_changes_nothing(self):
        from gluon import current

        self.db.define_table(
            "doc", Field("name", requires=IS_NOT_EMPTY()), Field("done", "boolean")
        )

        def nothing(form):
            pass

        def add_error(form):
            form.errors.name = "bad"

        def submit(rid, formkey, onfailure, **fields):
            name = "doc/%s" % (rid or "create")
            session = {}
            good_key = _issue_formkey(session, name)
            post_vars = Storage(fields, _formname=name, _formkey=good_key if formkey == "good" else formkey)
            if rid:
                post_vars.id = str(rid)
            form = SQLFORM(self.db.doc, rid, deletable=True)
            return form.process(
                request_vars=post_vars,
                session=session,
                onvalidation={"onfailure": onfailure},
            ).accepted

        rid = self.db.doc.insert(name="Ann", done=True)
        for onfailure in (nothing, add_error):
            for fields in (dict(name="x"), dict(name="x", delete_this_record="on")):
                with self.subTest(onfailure=onfailure.__name__, fields=fields):
                    self.assertFalse(submit(rid, "forged", onfailure, **fields))
                    row = self.db.doc[rid]
                    self.assertTrue(row and row.name == "Ann" and row.done)
            self.assertFalse(submit(None, "forged", onfailure, name="x"))
            self.assertEqual(self.db(self.db.doc).count(), 1)
        # a record that is not valid can still be deleted with a good key
        self.assertTrue(submit(rid, "good", nothing, name="", delete_this_record="on"))
        self.assertIsNone(self.db.doc[rid])

    def test_edit_passes_unchanged_fields_to_update(self):
        from gluon import current

        self.db.define_table(
            "item",
            Field("price", "integer"),
            Field("qty", "integer"),
            Field("total", "integer", compute=lambda row: row.price * row.qty),
        )
        updates = []
        self.db.item._before_update.append(lambda s, fields: updates.append(set(fields)))
        rid = self.db.item.insert(price=10, qty=3)

        def edit(**post_vars):
            name = "item/%s" % rid
            current.request.post_vars.clear()
            key = _issue_formkey(current.session, name)
            current.request.post_vars.update(post_vars, id=str(rid), _formname=name, _formkey=key)
            self.assertTrue(SQLFORM(self.db.item, rid).process().accepted)

        # A computed field may also need the fields that stay the same.
        edit(price="20", qty="3")
        self.assertEqual(self.db.item[rid].total, 60)
        self.assertEqual(len(updates), 1)
        self.assertLessEqual({"price", "qty"}, updates[0])

        # Nothing changed, so nothing is written.
        edit(price="20", qty="3")
        self.assertEqual(len(updates), 1)

    # def test_assert_status(self):
    #     pass

    #  def test_createform(self):
    #     pass

    #  def test_accepts(self):
    #     pass

    #  def test_dictform(self):
    #     pass

    #  def test_smartdictform(self):
    #     pass

    def test_factory(self):
        factory_form = SQLFORM.factory(
            Field("field_one", "string", IS_NOT_EMPTY()), Field("field_two", "string")
        )
        self.assertEqual(factory_form.xml()[:5], "<form")

    def test_factory_applies_default_validators(self):
        from gluon import current

        factory_form = SQLFORM.factory(
            Field("a_date", type="date"),
        )
        # Fake user input
        current.request.post_vars.update(
            {
                "_formname": "no_table/create",
                "a_date": "2018-09-14",
                "_formkey": _issue_formkey(current.session, "no_table/create"),
            }
        )

        self.assertTrue(factory_form.process().accepted)
        self.assertIsInstance(factory_form.vars.a_date, datetime.date)

    #  def test_build_query(self):
    #     pass

    #  def test_search_menu(self):
    #     pass

    def test_grid(self):
        grid_form = SQLFORM.grid(self.db.auth_user)
        self.assertEqual(grid_form.xml()[:4], "<div")

    def test_grid_order_limited_to_sortable_columns(self):
        # request.vars.order must be constrained to the grid's sortable
        # columns. A crafted value must not sort by an undisplayed column
        # (which leaks its ordering) nor reference an unrelated table (which
        # raised an unhandled 500).
        from gluon.globals import current

        self.db.define_table(
            "gitem",
            Field("name"),
            Field("secret", readable=False, writable=False),
        )
        self.db.gitem.insert(name="alpha", secret="zzz")
        self.db.gitem.insert(name="bravo", secret="aaa")
        self.db.commit()

        def name_order(order):
            current.request.vars.order = order
            xml = SQLFORM.grid(self.db.gitem, sortable=True).xml()
            return "alpha,bravo" if xml.find(">alpha<") < xml.find(">bravo<") else "bravo,alpha"

        default = name_order("")
        # sorting by the hidden readable=False column is refused
        self.assertEqual(name_order("gitem.secret"), default)
        # malformed and foreign-table order values are ignored, not fatal
        self.assertEqual(name_order("boom"), default)
        self.assertEqual(name_order("nosuchtable.x"), default)
        # a real displayed column can still be sorted
        self.assertEqual(name_order("~gitem.name"), "bravo,alpha")
        current.request.vars.order = ""

    def test_grid_order_sent_twice(self):
        # issue 2472: a search after sorting, inside LOAD, repeats the order
        from gluon.globals import current

        self.db.define_table("gitem2", Field("name"))
        self.db.gitem2.insert(name="alpha")
        self.db.gitem2.insert(name="bravo")
        request = current.request
        try:
            for request_vars in (request.get_vars, request.vars):
                request_vars.order = ["gitem2.name", "~gitem2.name"]
            xml = SQLFORM.grid(self.db.gitem2).xml()
        finally:
            for request_vars in (request.get_vars, request.vars):
                request_vars.pop("order", None)
        self.assertLess(xml.find(">bravo<"), xml.find(">alpha<"))
        self.assertIn('name="order" type="hidden" value="~gitem2.name"', xml)

    def test_bootstrap4_inline_offset(self):
        # issues 2308 and 1891: bootstrap 4 renamed the offset classes
        def submit_row(formstyle):
            return SQLFORM.factory(Field("a"), formstyle=formstyle).xml()

        xml = submit_row("bootstrap4_inline")
        self.assertIn("offset-sm-3", xml)
        self.assertNotIn("col-sm-offset", xml)
        self.assertIn("col-sm-offset-3", submit_row("bootstrap3_inline"))

    def test_grid_view_limited_to_own_tables(self):
        # The view/edit/delete/new action must only reference a table the grid
        # was built on. The table name is taken from the URL (request.args), and
        # the "view" action is reachable without a signature for anonymous
        # visitors, so an unchecked name lets anyone read a record of an
        # unrelated table (e.g. auth_user) through a grid on a public table.
        from gluon.globals import current
        from gluon.storage import List

        self.db.define_table("product", Field("name"))
        self.db.product.insert(name="widget")
        self.db.commit()

        # anonymous visitor requesting /f/view/auth_user/1 on a grid over product
        current.request.args = List(["view", "auth_user", "1"])
        try:
            xml = SQLFORM.grid(self.db.product).xml()
        except HTTP as e:
            self.assertEqual(e.status, 303)
        else:
            self.assertNotIn("user1@test.com", xml)

        # a legitimate view of the grid's own table still renders
        current.request.args = List(["view", "product", "1"])
        xml = SQLFORM.grid(self.db.product).xml()
        self.assertIn("widget", xml)
        current.request.args = List([])

    def test_grid_actions_limited_to_grid_query(self):
        # view/edit/delete resolve the record by primary key from request.args
        # but must also honour the grid's own constraining query. A grid built
        # on a filtered query (e.g. only the visible rows) otherwise lets anyone
        # read, edit or delete a row the filter excludes by changing the id in
        # the URL. user_signature=False (as the wiki's own grids use) so that
        # all three actions are reachable without a logged in user and the
        # query scoping is the only thing refusing the out-of-filter record.
        from gluon.globals import current
        from gluon.storage import List

        self.db.define_table(
            "article", Field("title"), Field("visible", "boolean")
        )
        public_id = self.db.article.insert(title="public", visible=True)
        draft_id = self.db.article.insert(title="SECRET-draft", visible=False)
        self.db.commit()
        public_grid = self.db.article.visible == True

        def action(name, record_id):
            current.request.args = List([name, "article", str(record_id)])
            return SQLFORM.grid(public_grid, user_signature=False).xml()

        # viewing a filtered-out record is refused and does not leak it
        try:
            xml = action("view", draft_id)
        except HTTP as e:
            self.assertEqual(e.status, 303)
        else:
            self.assertNotIn("SECRET-draft", xml)

        # a record inside the grid's query is still viewable
        self.assertIn("public", action("view", public_id))

        # editing a filtered-out record is refused and does not leak it
        try:
            xml = action("edit", draft_id)
        except HTTP as e:
            self.assertEqual(e.status, 303)
        else:
            self.assertNotIn("SECRET-draft", xml)

        # a record inside the grid's query is still editable
        self.assertIn("public", action("edit", public_id))

        # deleting a filtered-out record is refused and leaves the row in place
        try:
            action("delete", draft_id)
        except HTTP as e:
            self.assertEqual(e.status, 303)
        self.assertTrue(self.db.article(draft_id) is not None)

        # deleting a record inside the grid's query still goes through
        try:
            action("delete", public_id)
        except HTTP as e:
            self.assertEqual(e.status, 303)
        self.assertTrue(self.db.article(public_id) is None)
        current.request.args = List([])

    def test_smartgrid(self):
        smartgrid_form = SQLFORM.smartgrid(self.db.auth_user)
        self.assertEqual(smartgrid_form.xml()[:4], "<div")

    def _grid_export_disposition(self, export_filename):
        # SQLFORM.grid raises HTTP(200, body, **headers) when an export is
        # triggered via `_export_type`. Drive that path and return the
        # Content-Disposition header that would be emitted.
        from gluon.globals import current

        current.request.vars._export_type = "csv"
        if export_filename is not None:
            current.request.vars._export_filename = export_filename
        with self.assertRaises(HTTP) as cm:
            SQLFORM.grid(self.db.auth_user)
        # Cleanup so the next test sees a clean request.vars
        del current.request.vars._export_type
        if "_export_filename" in current.request.vars:
            del current.request.vars._export_filename
        return cm.exception.headers["Content-Disposition"]

    def test_grid_export_filename_encodes_quote(self):
        # Pre-fix: `_export_filename=a"b` produced
        #   attachment;filename=a"b.csv;
        # which is a broken-out quoted-string and lets the attacker close
        # the quote and append directives. Must be percent-encoded.
        disposition = self._grid_export_disposition('a"b')
        self.assertEqual(disposition, 'attachment; filename="a%22b.csv"')

    def test_grid_export_filename_encodes_semicolon(self):
        # Pre-fix: `_export_filename=a; filename=evil.exe` produced
        #   attachment;filename=a; filename=evil.exe.csv;
        # which browsers parse as two directives -- a classic filename
        # spoof / RFD primitive. The injected directive must not survive.
        disposition = self._grid_export_disposition("a; filename=evil.exe")
        self.assertEqual(
            disposition,
            'attachment; filename="a%3B%20filename%3Devil.exe.csv"',
        )
        # exactly one ";" separator between "attachment" and "filename="
        self.assertEqual(disposition.count(";"), 1)
        self.assertNotIn("filename=evil.exe", disposition)

    def test_grid_export_filename_encodes_crlf(self):
        # The http layer already strips CR/LF from header values, but the
        # filename must also lose them before that happens so the header
        # stays well-formed (defense in depth, matches Response.stream).
        disposition = self._grid_export_disposition("a\r\nX-Evil: yes")
        self.assertEqual(
            disposition,
            'attachment; filename="a%0D%0AX-Evil%3A%20yes.csv"',
        )
        self.assertNotIn("\r", disposition)
        self.assertNotIn("\n", disposition)

    def test_grid_export_filename_safe_values_compatibility(self):
        # Plain values keep working; only unsafe characters are encoded.
        # The default ("rows", no _export_filename) must still produce the
        # historical filename, just now in canonical quoted form.
        cases = [
            (None, 'attachment; filename="rows.csv"'),
            ("report", 'attachment; filename="report.csv"'),
            ("my report", 'attachment; filename="my%20report.csv"'),
            ("café", 'attachment; filename="caf%C3%A9.csv"'),
            ("100%done", 'attachment; filename="100%25done.csv"'),
        ]
        for export_filename, expected in cases:
            self.assertEqual(
                self._grid_export_disposition(export_filename), expected
            )


class TestExpiredForm(unittest.TestCase):
    """An expired form saves and deletes nothing, and one more Submit saves what was typed."""

    def setUp(self):
        from gluon.globals import current

        # a user takes longer between saves than a step of a Windows clock, which can be 15 ms
        clock = mock.patch("gluon.html.time.time_ns", side_effect=itertools.count(time.time_ns(), 10**6))
        clock.start()
        self.addCleanup(clock.stop)
        self.current = current
        self.saved = {k: getattr(current, k) for k in ("request", "response", "session", "T") if hasattr(current, k)}
        current.request = Request(env={})
        current.request.application, current.request.controller, current.request.function = "a", "c", "f"
        current.response = Response()
        current.session = Session()
        current.T = TranslatorFactory("", "en")
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.db.define_table(
            "driver",
            Field("name", requires=IS_NOT_EMPTY()),
            Field("notes", "text"),
            Field("insured", "boolean"),
            Field("team", requires=IS_IN_SET(["red", "blue"])),
        )

    def tearDown(self):
        self.db.close()
        for k in ("request", "response", "session", "T"):
            if k in self.saved:
                setattr(self.current, k, self.saved[k])
            elif hasattr(self.current, k):
                delattr(self.current, k)

    def submit(self, formkey, rid=None, **fields):
        form = SQLFORM(self.db.driver, rid, deletable=True)
        post_vars = Storage(fields, _formname="driver/%s" % (rid or "create"), _formkey=formkey)
        if rid:
            post_vars.id = str(rid)
        return form.process(request_vars=post_vars)

    def expired_key(self, formname):
        """The key of a page left open while 21 other forms, opened later, were saved."""
        session = self.current.session
        key = _issue_formkey(session, formname)
        for _ in range(21):
            post_vars = dict(_formname="other", _formkey=_issue_formkey(session, "other"))
            self.assertTrue(FORM().accepts(post_vars, session, formname="other"))
        return key

    def test_new_record_is_saved_once_by_a_second_submit(self):
        typed = dict(name="Ana", notes="wet tyres", insured="on", team="blue")
        form = self.submit(self.expired_key("driver/create"), **typed)
        self.assertFalse(form.accepted)
        self.assertEqual(self.db(self.db.driver).count(), 0)
        self.assertEqual(str(self.current.response.flash), "Form expired. Try again.")

        self.assertTrue(self.submit(form.formkey, **typed).accepted)
        (row,) = self.db(self.db.driver).select()
        self.assertEqual((row.name, row.notes, row.insured, row.team), ("Ana", "wet tyres", True, "blue"))

    def test_invalid_values_say_expired_first(self):
        # the validation errors show on the next Submit, so the user reads one message at a time
        form = self.submit(self.expired_key("driver/create"), name="", team="blue")
        self.assertEqual(str(self.current.response.flash), "Form expired. Try again.")
        self.assertFalse(form.errors)
        self.assertIn("name", self.submit(form.formkey, name="", team="blue").errors)

    def test_edit_and_delete_change_nothing(self):
        rid = self.db.driver.insert(name="Ana", team="red")
        for case, fields in {
            "edit": dict(name="Eva", team="blue"),
            "delete": dict(name="Ana", team="red", delete_this_record="on"),
            "delete, with a value that is not valid": dict(name="", team="red", delete_this_record="on"),
        }.items():
            with self.subTest(case=case):
                form = self.submit(self.expired_key("driver/%s" % rid), rid, **fields)
                self.assertFalse(form.accepted)
                self.assertEqual((self.db.driver[rid].name, self.db.driver[rid].team), ("Ana", "red"))
        # control: with a good key the same delete goes through
        key = _issue_formkey(self.current.session, "driver/%s" % rid)
        self.assertTrue(self.submit(key, rid, name="Ana", team="red", delete_this_record="on").accepted)
        self.assertIsNone(self.db.driver[rid])


class TestSQLTABLE(unittest.TestCase):
    def setUp(self):
        request = Request(env={})
        request.application = "a"
        request.controller = "c"
        request.function = "f"
        request.folder = "applications/admin"
        response = Response()
        session = Session()
        T = TranslatorFactory("", "en")
        session.connect(request, response)
        from gluon.globals import current

        current.request = request
        current.response = response
        current.session = session
        current.T = T
        self.db = DAL(DEFAULT_URI, check_reserved=["all"])
        self.auth = Auth(self.db)
        self.auth.define_tables(username=True, signature=False)
        self.db.define_table("t0", Field("tt"), self.auth.signature)
        self.auth.enable_record_versioning(self.db)
        # Create a user
        self.db.auth_user.insert(
            first_name="Bart",
            last_name="Simpson",
            username="user1",
            email="user1@test.com",
            password="password_123",
            registration_key=None,
            registration_id=None,
        )

        self.db.commit()

    def test_SQLTABLE(self):
        rows = self.db(self.db.auth_user.id > 0).select(self.db.auth_user.ALL)
        sqltable = SQLTABLE(rows)
        self.assertEqual(sqltable.xml()[:7], "<table>")

    def test_SQLTABLE_default_sorting(self):
        rows = self.db(self.db.auth_user.id > 0).select(self.db.auth_user.ALL)
        query = "db.auth_user.id>0"

        default_html = SQLTABLE(rows, orderby=True, query=query).xml()
        self.assertIn("?orderby=auth_user.id&amp;query=db.auth_user.id&gt;0", default_html)


# class TestExportClass(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass


# class TestExporterTSV(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass


# class TestExporterCSV(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass


# class TestExporterCSV_hidden(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass


# class TestExporterHTML(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass


# class TestExporterXML(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass


# class TestExporterJSON(unittest.TestCase):
#     def test___init__(self):
#         pass

#     def test_export(self):
#         pass

#     def test_represented(self):
#         pass
