#!/usr/bin/env python
# -*- coding: utf-8 -*-
# pylint: disable=invalid-name,redefined-builtin

"""
| This file is part of the web2py Web Framework
| Copyrighted by Massimo Di Pierro <mdipierro@cs.depaul.edu>
| License: LGPLv3 (http://www.gnu.org/licenses/lgpl.html)

This file specifically includes utilities for security.
--------------------------------------------------------
"""

import ast
import base64
import csv
import hashlib
import hmac
import inspect
import io
import logging
import os
import pickle
import random
import re
import socket
import struct
import sys
import threading
import time
import uuid
import zlib

_struct_2_long_long = struct.Struct("=QQ")

try:
    from Crypto.Cipher import AES

    HAVE_AES = True
except ImportError:
    import gluon.contrib.pyaes as PYAES

    HAVE_AES = False


HAVE_COMPARE_DIGEST = False
if hasattr(hmac, "compare_digest"):
    HAVE_COMPARE_DIGEST = True

logger = logging.getLogger("web2py")


def AES_new(key, IV=None):
    """Return an AES cipher object and random IV if None specified."""
    if IV is None:
        IV = fast_urandom16()
    if HAVE_AES:
        return AES.new(key, AES.MODE_CBC, IV), IV
    else:
        return PYAES.AESModeOfOperationCBC(key, iv=IV), IV


def AES_enc(cipher, data):
    """Encrypt data with the cipher."""
    if HAVE_AES:
        return cipher.encrypt(data)
    else:
        encrypter = PYAES.Encrypter(cipher)
        enc = encrypter.feed(data)
        enc += encrypter.feed()
        return enc


def AES_dec(cipher, data):
    """Decrypt data with the cipher."""
    if HAVE_AES:
        return cipher.decrypt(data)
    else:
        decrypter = PYAES.Decrypter(cipher)
        dec = decrypter.feed(data)
        dec += decrypter.feed()
        return dec


def compare(a, b):
    """Compares two strings and not vulnerable to timing attacks"""
    try:
        if HAVE_COMPARE_DIGEST:
            return hmac.compare_digest(a, b)
        result = len(a) ^ len(b)
        for i in range(len(b)):
            result |= ord(a[i % len(a)]) ^ ord(b[i])
        return result == 0
    except:
        return False


def md5_hash(text):
    """Generate an md5 hash with the given text."""
    return hashlib.md5(text.encode("utf8")).hexdigest()


# Leading characters that make spreadsheet software (Excel, LibreOffice,
# Google Sheets, ...) treat a CSV/TSV cell as a formula. A value beginning
# with one of these can execute arbitrary spreadsheet expressions when the
# exported file is opened -- this is "CSV/formula injection" (CWE-1236).
CSV_INJECTION_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value):
    """Neutralize a single CSV/TSV cell against formula injection.

    A string cell that starts with a formula-triggering character is prefixed
    with a single quote so spreadsheet software renders it as literal text.
    Non-string values (numbers, dates, ...) are returned unchanged, so genuine
    numeric cells such as ``-5`` keep their type and meaning.
    """
    if isinstance(value, str) and value.startswith(CSV_INJECTION_PREFIXES):
        return "'" + value
    return value


def _csv_safe_cell_text(cell):
    """:func:`csv_safe` for a cell that has already been stringified.

    At the text level every cell is a string, so :func:`csv_safe` could no
    longer tell a genuine negative/positive number (``-5``, ``+3.14``) from a
    formula and would wrongly quote it. Numeric literals can never be formulas,
    so they are left untouched; anything else starting with a formula-triggering
    character is prefixed with a single quote.
    """
    if cell.startswith(CSV_INJECTION_PREFIXES):
        try:
            float(cell)
        except ValueError:
            return "'" + cell
    return cell


def csv_safe_text(text, delimiter=","):
    """Neutralize already-serialized CSV/TSV text against formula injection.

    Some export paths hand the row data to a writer we do not control (e.g.
    pydal's ``Rows.export_to_csv_file``), so the cells cannot be passed through
    :func:`csv_safe` individually. Re-parsing the produced text and re-emitting
    every cell keeps the exact CSV structure (same delimiter, quoting and line
    endings) while making dangerous cells render as literal text. ``text`` may be
    empty/None, in which case it is returned as-is.
    """
    if not text:
        return text
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter)
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        writer.writerow([_csv_safe_cell_text(cell) for cell in row])
    return out.getvalue()


def get_callable_argspec(fn):
    if inspect.isfunction(fn) or inspect.ismethod(fn):
        inspectable = fn
    elif inspect.isclass(fn):
        inspectable = fn.__init__
    elif hasattr(fn, "__call__"):
        inspectable = fn.__call__
    else:
        inspectable = fn
    return inspect.getargspec(inspectable)


def safe_eval_dict(s):
    """Parse keyword-style arguments into a dict.

    Example: 'foo="hello, world", bar=1'
    """
    if not s:
        return {}
    source = "f(%s)" % s
    try:
        node = ast.parse(source, mode="eval")
    except SyntaxError:
        return {}
    if not isinstance(node, ast.Expression) or not isinstance(node.body, ast.Call):
        return {}
    result = {}
    for kw in node.body.keywords:
        if kw.arg is None:
            continue
        try:
            result[kw.arg] = ast.literal_eval(kw.value)
        except (ValueError, SyntaxError):
            if hasattr(ast, "get_source_segment"):
                result[kw.arg] = ast.get_source_segment(source, kw.value)
            elif isinstance(kw.value, ast.Name):
                result[kw.arg] = kw.value.id
            elif isinstance(kw.value, ast.Constant):
                result[kw.arg] = kw.value.value
            else:
                result[kw.arg] = None
    return result


def pad(s, n=32):
    """does padding according to PKCS7v1.5 https://www.ietf.org/rfc/rfc2315.txt"""
    padlen = n - len(s) % n
    return s + bytes(bytearray(padlen * [padlen]))


def unpad(s, n=32):
    """removed padding"""
    padlen = s[-1]
    if isinstance(padlen, str):
        padlen = ord(padlen)  # python2
    if (padlen < 1) | (padlen > n):  # avoid short-circuit
        # return garbage to minimize side channels
        return bytes(bytearray(len(s) * [0]))
    return s[:-padlen]


def secure_dumps(data, encryption_key, hash_key=None, compression_level=None):
    """dumps data, followed by a signature"""
    dump = pickle.dumps(data, pickle.HIGHEST_PROTOCOL)
    if compression_level:
        dump = zlib.compress(dump, compression_level)
    encryption_key = encryption_key.encode("utf8")
    if not hash_key:
        hash_key = hashlib.sha256(encryption_key).digest()
    elif isinstance(hash_key, str):
        hash_key = hash_key.encode("utf8")
    cipher, IV = AES_new(pad(encryption_key)[:32])
    encrypted_data = base64.urlsafe_b64encode(IV + AES_enc(cipher, pad(dump)))
    signature = (
        hmac.new(hash_key, encrypted_data, hashlib.sha256).hexdigest().encode("utf8")
    )
    return b"hmac256:" + signature + b":" + encrypted_data


def secure_loads(
    data,
    encryption_key,
    hash_key=None,
    compression_level=None,
    safe_unpickle=True,
    allowed_classes=None,
):
    """loads a signed data dump"""
    # A cookie's value arrives as str.
    if isinstance(data, str):
        data = data.encode("utf8")
    components = data.count(b":")
    if components == 1:
        return secure_loads_deprecated(
            data,
            encryption_key,
            hash_key,
            compression_level,
            safe_unpickle=safe_unpickle,
            allowed_classes=allowed_classes,
        )
    if components != 2:
        return None
    version, signature, encrypted_data = data.split(b":", 2)
    if version != b"hmac256":
        return None
    encryption_key = encryption_key.encode("utf8")
    if not hash_key:
        hash_key = hashlib.sha256(encryption_key).digest()
    elif isinstance(hash_key, str):
        hash_key = hash_key.encode("utf8")
    actual_signature = hmac.new(hash_key, encrypted_data, hashlib.sha256).hexdigest()
    if not compare(signature.decode("utf8"), actual_signature):
        return None
    encrypted_data = base64.urlsafe_b64decode(encrypted_data)
    IV, encrypted_data = encrypted_data[:16], encrypted_data[16:]
    cipher, _ = AES_new(pad(encryption_key)[:32], IV=IV)
    try:
        data = unpad(AES_dec(cipher, encrypted_data))
        if compression_level:
            data = zlib.decompress(data)
        if safe_unpickle:
            from gluon.restricted import safe_loads as safe_loads_restricted

            return safe_loads_restricted(data, allowed_classes=allowed_classes)
        return pickle.loads(data)
    except Exception:
        return None


def __pad_deprecated(s, n=32, padchar=b" "):
    """reprecated data, here for backward compatibility"""
    return s + (n - len(s) % n) * padchar


def secure_dumps_deprecated(
    data, encryption_key, hash_key=None, compression_level=None
):
    """dumps data with a signature (deprecated because of incorrect padding)"""
    encryption_key = encryption_key.encode("utf8")
    if not hash_key:
        hash_key = hashlib.sha1(encryption_key).hexdigest()
    elif isinstance(hash_key, str):
        hash_key = hash_key.encode("utf8")
    dump = pickle.dumps(data, pickle.HIGHEST_PROTOCOL)
    if compression_level:
        dump = zlib.compress(dump, compression_level)
    key = __pad_deprecated(encryption_key)[:32]
    cipher, IV = AES_new(key)
    encrypted_data = base64.urlsafe_b64encode(IV + AES_enc(cipher, pad(dump)))
    signature = (
        hmac.new(hash_key.encode("utf8"), encrypted_data, hashlib.md5)
        .hexdigest()
        .encode("utf8")
    )
    return signature + b":" + encrypted_data


def secure_loads_deprecated(
    data,
    encryption_key,
    hash_key=None,
    compression_level=None,
    safe_unpickle=True,
    allowed_classes=None,
):
    """loads signed data (deprecated because of incorrect padding)"""
    encryption_key = encryption_key.encode("utf8")
    if isinstance(data, bytes):
        data = data.decode("utf8")
    if ":" not in data:
        return None
    if not hash_key:
        hash_key = hashlib.sha1(encryption_key).hexdigest()
    signature, encrypted_data = data.split(":", 1)
    encrypted_data = encrypted_data.encode("utf8")
    actual_signature = hmac.new(
        hash_key.encode("utf8"), encrypted_data, hashlib.md5
    ).hexdigest()
    if not compare(signature, actual_signature):
        return None
    key = __pad_deprecated(encryption_key)[:32]
    encrypted_data = base64.urlsafe_b64decode(encrypted_data)
    IV, encrypted_data = encrypted_data[:16], encrypted_data[16:]
    cipher, _ = AES_new(key, IV=IV)
    try:
        data = AES_dec(cipher, encrypted_data)
        data = data.rstrip(b" ")
        if compression_level:
            data = zlib.decompress(data)
        if safe_unpickle:
            from gluon.restricted import safe_loads as safe_loads_restricted

            return safe_loads_restricted(data, allowed_classes=allowed_classes)
        return pickle.loads(data)
    except Exception:
        return None


### compute constant CTOKENS


def initialize_urandom():
    """
    This function and the web2py_uuid follow from the following discussion:
    `http://groups.google.com/group/web2py-developers/browse_thread/thread/7fd5789a7da3f09`

    At startup web2py compute a unique ID that identifies the machine by adding
    uuid.getnode() + int(time.time() * 1e3)

    This is a 48-bit number. It converts the number into 16 8-bit tokens.
    It uses this value to initialize the entropy source ('/dev/urandom') and to seed random.

    If os.random() is not supported, it falls back to using random and issues a warning.
    """
    node_id = uuid.getnode()
    microseconds = int(time.time() * 1e6)
    ctokens = [((node_id + microseconds) >> ((i % 6) * 8)) % 256 for i in range(16)]
    random.seed(node_id + microseconds)
    try:
        os.urandom(1)
        have_urandom = True
        if sys.platform != "win32":
            try:
                # try to add process-specific entropy
                frandom = open("/dev/urandom", "wb")
                try:
                    frandom.write(bytes([]).join(bytes([t]) for t in ctokens))
                finally:
                    frandom.close()
            except IOError:
                # works anyway
                pass
    except NotImplementedError:
        have_urandom = False
        logger.warning(
            """Cryptographically secure session management is not possible on your system because
your system does not provide a cryptographically secure entropy source.
This is not specific to web2py; consider deploying on a different operating system."""
        )
    packed = bytes([]).join(bytes([x]) for x in ctokens)
    unpacked_ctokens = _struct_2_long_long.unpack(packed)
    return unpacked_ctokens, have_urandom


UNPACKED_CTOKENS, HAVE_URANDOM = initialize_urandom()


def fast_urandom16(urandom=[], locker=threading.RLock()):
    """
    This is 4x faster than calling os.urandom(16) and prevents
    the "too many files open" issue with concurrent access to os.urandom()
    """
    try:
        return urandom.pop()
    except IndexError:
        try:
            locker.acquire()
            ur = os.urandom(16 * 1024)
            urandom += [ur[i : i + 16] for i in range(16, 1024 * 16, 16)]
            return ur[0:16]
        finally:
            locker.release()


def web2py_uuid(ctokens=UNPACKED_CTOKENS):
    """
    This function follows from the following discussion:
    `http://groups.google.com/group/web2py-developers/browse_thread/thread/7fd5789a7da3f09`

    It works like uuid.uuid4 except that tries to use os.urandom() if possible
    and it XORs the output with the tokens uniquely associated with this machine.
    """
    rand_longs = (random.getrandbits(64), random.getrandbits(64))
    if HAVE_URANDOM:
        urand_longs = _struct_2_long_long.unpack(fast_urandom16())
        byte_s = _struct_2_long_long.pack(
            rand_longs[0] ^ urand_longs[0] ^ ctokens[0],
            rand_longs[1] ^ urand_longs[1] ^ ctokens[1],
        )
    else:
        byte_s = _struct_2_long_long.pack(
            rand_longs[0] ^ ctokens[0], rand_longs[1] ^ ctokens[1]
        )
    return str(uuid.UUID(bytes=byte_s, version=4))


REGEX_IPv4 = re.compile(r"(\d+)\.(\d+)\.(\d+)\.(\d+)")


def is_valid_ip_address(address):
    """
    Examples:
        Better than a thousand words::

            >>> is_valid_ip_address('127.0')
            False
            >>> is_valid_ip_address('127.0.0.1')
            True
            >>> is_valid_ip_address('2001:660::1')
            True
    """
    # deal with special cases
    if address.lower() in ("127.0.0.1", "localhost", "::1", "::ffff:127.0.0.1"):
        return True
    elif address.lower() in ("unknown", ""):
        return False
    elif address.count(".") == 3:  # assume IPv4
        if address.startswith("::ffff:"):
            address = address[7:]
        if hasattr(socket, "inet_aton"):  # try validate using the OS
            try:
                socket.inet_aton(address)
                return True
            except socket.error:  # invalid address
                return False
        else:  # try validate using Regex
            match = REGEX_IPv4.match(address)
            if match and all(0 <= int(match.group(i)) < 256 for i in (1, 2, 3, 4)):
                return True
            return False
    elif hasattr(socket, "inet_pton"):  # assume IPv6, try using the OS
        try:
            socket.inet_pton(socket.AF_INET6, address)
            return True
        except socket.error:  # invalid address
            return False
    else:  # do not know what to do? assume it is a valid address
        return True


def is_loopback_ip_address(ip=None, addrinfo=None):
    """
    Determines whether the address appears to be a loopback address.
    This assumes that the IP is valid.
    """
    if addrinfo:  # see socket.getaddrinfo() for layout of addrinfo tuple
        if addrinfo[0] == socket.AF_INET or addrinfo[0] == socket.AF_INET6:
            ip = addrinfo[4]
    if not isinstance(ip, str):
        return False
    # IPv4 or IPv6-embedded IPv4 or IPv4-compatible IPv6
    if ip.count(".") == 3:
        return ip.lower().startswith(
            ("127", "::127", "0:0:0:0:0:0:127", "::ffff:127", "0:0:0:0:0:ffff:127")
        )
    return ip == "::1" or ip == "0:0:0:0:0:0:0:1"  # IPv6 loopback


def getipaddrinfo(host):
    """
    Filter out non-IP and bad IP addresses from getaddrinfo
    """
    try:
        return [
            addrinfo
            for addrinfo in socket.getaddrinfo(host, None)
            if (addrinfo[0] == socket.AF_INET or addrinfo[0] == socket.AF_INET6)
            and isinstance(addrinfo[4][0], str)
        ]
    except Exception:
        return []


def unlocalised_http_header_date(data):
    """
    Converts input datetime to format defined by RFC 7231, section 7.1.1.1

    Previously, %a and %b formats were used for weekday and month names, but
    those are not locale-safe. uWSGI requires latin1-encodable headers and
    for example in cs_CS locale, fourth day in week is not encodable in latin1,
    as it's "Čt".

    Example output: Sun, 06 Nov 1994 08:49:37 GMT
    """

    short_weekday = {
        "0": "Sun",
        "1": "Mon",
        "2": "Tue",
        "3": "Wed",
        "4": "Thu",
        "5": "Fri",
        "6": "Sat",
    }.get(time.strftime("%w", data))

    day_of_month = time.strftime("%d", data)

    short_month = {
        "01": "Jan",
        "02": "Feb",
        "03": "Mar",
        "04": "Apr",
        "05": "May",
        "06": "Jun",
        "07": "Jul",
        "08": "Aug",
        "09": "Sep",
        "10": "Oct",
        "11": "Nov",
        "12": "Dec",
    }.get(time.strftime("%m", data))

    year_and_time = time.strftime("%Y %H:%M:%S GMT", data)

    return "{}, {} {} {}".format(
        short_weekday, day_of_month, short_month, year_and_time
    )


def safe_path_join(*paths):
    """Joins root and path and ensures the result is inside root.

    Raises:
        ValueError: if the resulting path is not a subfolder of root.
    """
    root = os.path.realpath(os.path.join(*paths[:-1]))
    path = paths[-1]
    result = os.path.realpath(os.path.join(root, path))
    if not (result == root or result.startswith(root + os.sep)):
        raise ValueError("Unsafe path: %s is not inside %s" % (result, root))
    return result

def safe_eval_expression(text, allowed_names=None):
    """Security utilities for web2py.

    This module provides a shared, hardened expression evaluator used by
    appadmin to safely evaluate user-supplied query and orderby expressions.

    Safely evaluate a Python expression with strict AST validation.

    Blocks dangerous operations (function calls, comprehensions, imports,
    dunder/private attributes, subscripting, and all statement nodes).

    Args:
        text (str): expression to evaluate
        allowed_names (iterable|dict|set): names allowed in the expression

    Returns:
        The result of evaluating the expression in a tightly restricted namespace.

    Raises:
        ValueError: on unsafe constructs or evaluation failure
    """
    # Normalize allowed_names. If caller passed a mapping (e.g. databases)
    # keep a reference to it (allowed_mapping) so we can populate the
    # evaluation namespace only with explicitly allowed entries.
    allowed_mapping = None
    if allowed_names is None:
        allowed_names = set()
    elif isinstance(allowed_names, dict):
        allowed_mapping = allowed_names
        allowed_names = set(allowed_names.keys())
    else:
        allowed_names = set(allowed_names)

    SAFE_FIELD_METHODS = frozenset({
        "belongs", "like", "ilike", "startswith", "endswith",
        "contains", "upper", "lower", "year", "month", "day",
        "hour", "minutes", "seconds", "regexp",
    })
    # DAL Set methods (underscore-prefixed) allowed only when called on a chain
    # rooted in a name from allowed_names (e.g. db()._select(...) is fine;
    # untrusted_obj._select(...) is not).
    SAFE_SET_METHODS = frozenset({"_select"})

    def ast_root_name(node):
        while True:
            if isinstance(node, ast.Name):
                return node.id
            elif isinstance(node, ast.Attribute):
                node = node.value
            elif isinstance(node, ast.Call):
                node = node.func
            else:
                return None

    DANGEROUS_NODES = (
        ast.Lambda,
        ast.Subscript,
        ast.ListComp,
        ast.SetComp,
        ast.DictComp,
        ast.GeneratorExp,
        ast.Import,
        ast.ImportFrom,
        ast.For,
        ast.While,
        ast.If,
        ast.Try,
        ast.With,
        ast.Raise,
        ast.Assert,
        ast.Delete,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
        ast.ClassDef,
        ast.Assign,
        ast.AugAssign,
        ast.AnnAssign,
        ast.Global,
        ast.Nonlocal,
        ast.Return,
        ast.Yield,
        ast.YieldFrom,
        ast.Await,
        ast.FormattedValue,
        ast.JoinedStr,
        ast.IfExp,            # ternary: a if b else c
        ast.NamedExpr,        # walrus :=
    )

    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as e:
        raise ValueError("Invalid expression: %s" % str(e))

    for node in ast.walk(tree):
        if isinstance(node, DANGEROUS_NODES):
            raise ValueError("unsafe appadmin expression")
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                if not (node.attr in SAFE_SET_METHODS
                        and ast_root_name(node.value) in allowed_names):
                    raise ValueError("unsafe appadmin expression")
        if isinstance(node, ast.Name):
            if node.id not in allowed_names:
                raise ValueError("unsafe appadmin expression")
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                # e.g. db() — calling a trusted object directly
                if func.id not in allowed_names:
                    raise ValueError("unsafe appadmin expression")
            elif isinstance(func, ast.Attribute):
                if func.attr in SAFE_FIELD_METHODS:
                    pass  # safe DAL query method
                elif (func.attr in SAFE_SET_METHODS
                      and ast_root_name(func.value) in allowed_names):
                    pass  # _select on a trusted Set chain
                else:
                    raise ValueError("unsafe appadmin expression")
            else:
                raise ValueError("unsafe appadmin expression")


    # Build restricted namespace containing only the allowed names from the
    # provided mapping (if any). This ensures we only expose the database
    # objects that the caller explicitly allowed.
    namespace = {"__builtins__": None}
    if allowed_mapping is not None:
        namespace.update({k: allowed_mapping[k] for k in allowed_names if k in allowed_mapping})

    # Evaluate in the restricted namespace
    try:
        return eval(compile(tree, "<appadmin>", "eval"), namespace)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Expression evaluation failed: %s" % str(e))
