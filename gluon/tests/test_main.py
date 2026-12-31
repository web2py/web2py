import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from gluon import main

from wsgiref.util import setup_testing_defaults

from gluon.settings import global_settings

class TestMain(unittest.TestCase):
    def test_save_password_random(self):
        port = 19879
        with tempfile.TemporaryDirectory() as temporary_directory:
            password_file = os.path.join(temporary_directory, "parameters_%i.py" % port)
            output = io.StringIO()
            with mock.patch.object(main, "abspath", return_value=password_file):
                with contextlib.redirect_stdout(output):
                    main.save_password("<random>", port)

            password_match = re.search(
                r'admin password is "([A-Za-z0-9]{8})"', output.getvalue()
            )
            self.assertIsNotNone(password_match)
            with open(password_file, encoding="utf-8") as parameter_file:
                stored_password = re.fullmatch(
                    r'password="([^"]+)"\n', parameter_file.read()
                ).group(1)
            self.assertNotEqual(stored_password, password_match.group(1))

    def test_multipart_part_limit_configured_in_model(self):
        with tempfile.TemporaryDirectory() as root:
            app = os.path.join(root, "applications", "multipart_test")

            for folder in ("models", "controllers", "views", "private"):
                os.makedirs(os.path.join(app, folder))

            model = os.path.join(app, "models", "00_config.py")
            with open(model, "w", encoding="utf-8") as f:
                f.write("request.multipart_part_limit = 256\n")

            controller = os.path.join(app, "controllers", "default.py")
            with open(controller, "w", encoding="utf-8") as f:
                f.write(
                    "def index():\n"
                    "    return '%s:%s' % ("
                    "len(request.post_vars), "
                    "request.post_vars.get('_formname'))\n"
                )

            fields = {"f%d" % i: "v" for i in range(128)}
            fields["_formname"] = "test_form"

            boundary = "testboundary"
            body = b"".join(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{name}"\r\n'
                    f"\r\n{value}\r\n"
                ).encode("utf-8")
                for name, value in fields.items()
            )
            body += f"--{boundary}--\r\n".encode("utf-8")

            environ = {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/multipart_test/default/index",
                "CONTENT_TYPE": (
                    f"multipart/form-data; boundary={boundary}"
                ),
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
            setup_testing_defaults(environ)

            respond = mock.Mock()

            with mock.patch.dict(
                global_settings, {"applications_parent": root}
            ):
                result = b"".join(main.wsgibase(environ, respond))

            status, headers = respond.call_args.args
            self.assertEqual(status.split()[0], "200")
            self.assertEqual(result, b"129:test_form")

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs the C.UTF-8 locale")
    def test_loading_web2py_keeps_the_utf8_locale(self):
        # A process started in UTF-8 writes its text files as UTF-8.
        script = (
            "import sys\n"
            "import gluon.main\n"
            "with open(sys.argv[1], 'w') as f:\n"
            "    f.write('Pe\\u00f1\\u00f3n')\n"
        )
        # Python's UTF-8 mode ignores the locale, so it is off here.
        env = dict(os.environ, LC_ALL="C.UTF-8", PYTHONUTF8="0")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "name.txt")
            proc = subprocess.run(
                [sys.executable, "-c", script, path],
                cwd=os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), "Pe\u00f1\u00f3n".encode("utf-8"))


if __name__ == "__main__":
    unittest.main()