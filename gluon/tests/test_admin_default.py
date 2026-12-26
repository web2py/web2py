#!/bin/python
# -*- coding: utf-8 -*-

"""
    Unit tests for the admin default controller
"""

import os
import shutil
import tempfile
import unittest

from gluon.compileapp import build_environment
from gluon.fileutils import read_file
from gluon.globals import Request, Response, Session
from gluon.http import HTTP
from gluon.languages import read_plural_dict_aux
from gluon.restricted import compile2, restricted
from gluon.storage import List, Storage

ADMIN = os.path.abspath(os.path.join("applications", "admin"))


class TestAdminEditPlurals(unittest.TestCase):
    def setUp(self):
        # admin finds the applications next to its own folder
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        languages = os.path.join(self.root, "applications", "shop", "languages")
        os.makedirs(languages)
        self.path = os.path.join(languages, "plural-es.py")
        with open(self.path, "w", encoding="utf8") as f:
            f.write("{'Zorro': ['zorros'], 'árbol': ['árboles'], 'Ñu': ['ñus'], 'banco': ['bancos']}")

    def run_page(self, session, **post_vars):
        request = Request(env={})
        request.application = "admin"
        request.controller = "default"
        request.function = "edit_plurals"
        request.folder = os.path.join(self.root, "applications", "admin")
        request.args = List(["shop", "languages", "plural-es.py"])
        # nplurals counts the singular too
        request._vars = request._post_vars = Storage(post_vars, nplurals="2")
        env = build_environment(request, Response(), session)
        env.update(is_mobile=False, is_gae=False, is_manager=lambda: True, restricted=restricted)
        for source in ("models/0_imports.py", "models/0.py", "controllers/default.py"):
            filename = os.path.join(ADMIN, *source.split("/"))
            restricted(compile2(read_file(filename), filename), env, layer=filename)
        return env["edit_plurals"]()["form"]

    def test_words_are_listed_in_order_whatever_their_case(self):
        form = self.run_page(Session())
        words = [b[0] for b in form.elements("b.fake-input")]
        self.assertEqual(words, ["banco", "Zorro", "árbol", "Ñu"])

    def test_edited_plurals_are_saved(self):
        session = Session()
        form = self.run_page(session)
        fields = {i["_name"]: i["_value"] for i in form.elements("input[type=text]")}
        name = next(k for k, v in fields.items() if v == "árboles")
        fields.update({name: "arbolitos", "_formname": form.formname})
        with self.assertRaises(HTTP) as ctx:
            self.run_page(session, **fields)
        self.assertEqual(ctx.exception.status, 303)
        self.assertEqual(
            read_plural_dict_aux(self.path),
            {"banco": ["bancos"], "Zorro": ["zorros"], "árbol": ["arbolitos"], "Ñu": ["ñus"]},
        )


if __name__ == "__main__":
    unittest.main()
