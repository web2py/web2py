# -*- coding: utf-8 -*-
"""
    Unit tests for running web2py
"""

import asyncio
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, call, patch
from urllib import request as urllib2
from wsgiref.util import setup_testing_defaults

from gluon.contrib.webclient import WebClient
from gluon.fileutils import create_app
from gluon.main import wsgibase

test_app_name = "_test_web"

webserverprocess = None


def startwebserver():
    global webserverprocess
    path = path = os.path.dirname(os.path.abspath(__file__))
    if not os.path.isfile(os.path.join(path, "web2py.py")):
        i = 0
        while i < 10:
            i += 1
            if os.path.exists(os.path.join(path, "web2py.py")):
                break
            path = os.path.abspath(os.path.join(path, ".."))
    web2py_exec = os.path.join(path, "web2py.py")
    webserverprocess = subprocess.Popen([sys.executable, web2py_exec, "-a", "testpass"])
    print("Sleeping before web2py starts...")
    for a in range(1, 11):
        time.sleep(1)
        print("%d..." % a)
        try:
            c = WebClient("http://127.0.0.1:8000/")
            c.get(test_app_name)
            break
        except:
            continue
    print("")


def stopwebserver():
    global webserverprocess
    print("Killing webserver")
    webserverprocess.kill()


class Cookie(unittest.TestCase):
    def testParseMultipleEquals(self):
        """Test for issue #1500.
        Ensure that a cookie containing one or more '=' is correctly parsed
        """
        client = WebClient()
        client.headers["set-cookie"] = "key = value with one =;"
        client._parse_headers_in_cookies()
        self.assertIn("key", client.cookies)
        self.assertEqual(client.cookies["key"], "value with one =")

        client.headers["set-cookie"] = "key = value with one = and another one =;"
        client._parse_headers_in_cookies()
        client._parse_headers_in_cookies()
        self.assertIn("key", client.cookies)
        self.assertEqual(client.cookies["key"], "value with one = and another one =")


class TestWSGI(unittest.TestCase):
    @patch("gluon.main.RestrictedError.log", return_value="test-ticket")
    def test_worker_shutdown_attempts_rollback_without_a_ticket(self, log):
        signals = [signal.SIGABRT, signal.SIGINT]
        if hasattr(signal, "SIGQUIT"):
            signals.append(signal.SIGQUIT)

        for signum in signals:
            worker_exit = SystemExit(1 if signum == signal.SIGABRT else 0)

            def stop_worker(signum, frame):
                raise worker_exit

            previous_handler = signal.signal(signum, stop_worker)
            try:
                for rollback_error in (None, RuntimeError("rollback failed")):
                    with self.subTest(signum=signum, rollback_error=rollback_error):
                        self.assert_request_interrupted(
                            worker_exit,
                            lambda *args: signal.raise_signal(signum),
                            rollback_error,
                        )
            finally:
                signal.signal(signum, previous_handler)

        log.assert_not_called()

    @patch("gluon.main.RestrictedError.log", return_value="test-ticket")
    def test_keyboard_interrupt_attempts_rollback_without_a_ticket(self, log):
        interrupt = KeyboardInterrupt()

        def interrupt_request(*args):
            raise interrupt

        self.assert_request_interrupted(interrupt, interrupt_request)
        # also when it comes during the rollback
        self.assert_request_interrupted(interrupt, ValueError(), interrupt)
        log.assert_not_called()

    @patch("gluon.main.RestrictedError.log", return_value="test-ticket")
    def test_greenlet_exit_attempts_rollback_without_a_ticket(self, log):
        # Same name as the exception gevent uses to stop a request.
        class GreenletExit(BaseException):
            pass

        error = GreenletExit()
        self.assert_request_interrupted(error, error)
        log.assert_not_called()

    def assert_request_interrupted(self, error, controller, rollback_error=None):
        environ = {"PATH_INFO": "/welcome/default/index"}
        setup_testing_defaults(environ)
        respond = Mock()
        with patch(
            "gluon.main.BaseAdapter.close_all_instances", side_effect=rollback_error
        ) as close_instances, patch("gluon.main.serve_controller", side_effect=controller):
            with self.assertRaises(type(error)) as caught:
                wsgibase(environ, respond)

        self.assertIs(caught.exception, error)
        close_instances.assert_called_once_with("rollback")
        respond.assert_not_called()

    @patch("gluon.main.RestrictedError.log", return_value="test-ticket")
    @patch("gluon.main.BaseAdapter.close_all_instances")
    def test_app_error_rolls_back_and_creates_ticket(self, close_instances, log):
        class AppError(BaseException):
            pass

        def request():
            environ = {"PATH_INFO": "/welcome/default/index"}
            setup_testing_defaults(environ)
            respond = Mock()
            wsgibase(environ, respond)
            status, headers = respond.call_args.args
            self.assertEqual(status.split()[0], "500")
            self.assertEqual(dict(headers)["web2py_error"], "ticket test-ticket")

        for error in (SystemExit(1), asyncio.CancelledError(), AppError()):
            for rollback_error in (None, error):
                close_instances.reset_mock()
                close_instances.side_effect = rollback_error
                log.reset_mock()
                with self.subTest(error=error, rollback_error=rollback_error), patch(
                    "gluon.main.serve_controller", side_effect=error
                ):
                    request()
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        pool.submit(request).result(timeout=5)

                    self.assertEqual(
                        close_instances.call_args_list, [call("rollback")] * 2
                    )
                    self.assertEqual(log.call_count, 2)


class LiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        appdir = os.path.join("applications", test_app_name)
        if not os.path.exists(appdir):
            os.mkdir(appdir)
            create_app(appdir)
        startwebserver()

    @classmethod
    def tearDownClass(cls):
        stopwebserver()
        appdir = os.path.join("applications", test_app_name)
        if os.path.exists(appdir):
            shutil.rmtree(appdir)


@unittest.skipIf(
    "datastore" in os.getenv("DB", ""), "TODO: setup web test for app engine"
)
class TestWeb(LiveTest):
    def testRegisterAndLogin(self):
        client = WebClient("http://127.0.0.1:8000/%s/default/" % test_app_name)

        client.get("index")

        # register
        data = dict(
            first_name="Homer",
            last_name="Simpson",
            email="homer@web2py.com",
            password="test",
            password_two="test",
            _formname="register",
        )
        client.post("user/register", data=data)

        # logout
        client.get("user/logout")

        # login again
        data = dict(email="homer@web2py.com", password="test", _formname="login")
        client.post("user/login", data=data)
        self.assertIn("Homer", client.text)

        # check registration and login were successful
        client.get("index")

        self.assertIn("Homer", client.text)

        client = WebClient("http://127.0.0.1:8000/admin/default/")
        client.post("index", data=dict(password="testpass"))
        client.get("site")
        client.get("design/" + test_app_name)

    def testStaticCache(self):
        s = WebClient("http://127.0.0.1:8000/%s/" % test_app_name)
        s.get("static/js/web2py.js")
        self.assertNotIn("expires", s.headers)
        self.assertFalse(s.headers["cache-control"].startswith("max-age"))
        text = s.text
        s.get("static/_1.2.3/js/web2py.js")
        self.assertEqual(text, s.text)
        self.assertIn("expires", s.headers)
        self.assertTrue(s.headers["cache-control"].startswith("max-age"))

    """
    def testSoap(self):
        # test soap server implementation
        from gluon.contrib.pysimplesoap.client import SoapClient, SoapFault

        url = "http://127.0.0.1:8000/examples/soap_examples/call/soap?WSDL"
        client = SoapClient(wsdl=url)
        ret = client.SubIntegers(a=3, b=2)
        # check that the value returned is ok
        self.assertIn("SubResult", ret)
        self.assertEqual(ret["SubResult"], 1)

        try:
            ret = client.Division(a=3, b=0)
        except SoapFault as sf:
            # verify the exception value is ok
            # self.assertEqual(sf.faultstring, "float division by zero") # true only in 2.7
            self.assertEqual(sf.faultcode, "Server.ZeroDivisionError")

        # store sent and received xml for low level test
        xml_request = client.xml_request
        xml_response = client.xml_response

        # do a low level raw soap request (using
        s = WebClient("http://127.0.0.1:8000/")
        try:
            s.post("examples/soap_examples/call/soap", data=xml_request, method="POST")
        except urllib2.HTTPError as e:
            self.assertEqual(e.msg, "INTERNAL SERVER ERROR")
        # check internal server error returned (issue 153)
        self.assertEqual(s.status, 500)
        self.assertEqual(s.text, xml_response)
    """
