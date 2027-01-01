#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Unit tests for gluon.custom_import"""

import os
import shutil
import sys
import tempfile
import unittest
import xml.sax
from unittest import mock

from gluon.custom_import import custom_importer
from gluon.globals import Request, current

MISSING = "a_module_that_does_not_exist"


class TestCustomImporter(unittest.TestCase):
    def setUp(self):
        missing = object()
        request = getattr(current, "request", missing)

        def restore():
            if request is not missing:
                current.request = request
            elif hasattr(current, "request"):
                del current.request

        self.addCleanup(restore)

    def test_missing_module_without_a_folder(self):
        for request in (Request(env={}), None, {}):
            with self.subTest(request=type(request)):
                current.request = request
                with self.assertRaises(ImportError):
                    custom_importer(MISSING)
                with self.assertRaises(ImportError):
                    custom_importer(MISSING, fromlist=("x",))
                self.assertIs(custom_importer("json"), sys.modules["json"])

    def test_sax_tries_the_next_parser_without_a_folder(self):
        current.request = Request(env={})
        with mock.patch("builtins.__import__", custom_importer):
            self.assertTrue(xml.sax.make_parser([MISSING]))

    def test_module_of_the_application(self):
        name = "module_for_test_custom_import"
        folder = tempfile.mkdtemp(prefix="custom_import_", dir="applications")
        self.addCleanup(shutil.rmtree, folder)
        os.mkdir(os.path.join(folder, "modules"))
        for path in (folder, os.path.join(folder, "modules")):
            open(os.path.join(path, "__init__.py"), "w").close()
        with open(os.path.join(folder, "modules", name + ".py"), "w") as stream:
            stream.write("x = 1\n")
        current.request = Request(env={})
        current.request.folder = folder + os.sep
        self.assertEqual(custom_importer(name).x, 1)
        self.assertEqual(custom_importer(name, fromlist=("x",)).x, 1)
        with self.assertRaises(ImportError):
            custom_importer(MISSING)


if __name__ == "__main__":
    unittest.main()
