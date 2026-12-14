"""Gmail transport. The web API never returns the stored credential."""

import base64
import ctypes as ct
import os
import smtplib
import ssl
from contextlib import closing
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import make_msgid

from ..store import decode


def settings(conn):
    row = conn.execute("SELECT value FROM web_meta WHERE key='gmail'").fetchone()
    return (
        decode(row[0])
        if row
        else {
            "enabled": False,
            "sender": "",
            "name": "NSMO - Lịch trực vận hành",
            "secret": "",
        }
    )


def protect(value, decrypt=False):
    """Windows DPAPI, scoped to the account running AutoShift."""
    if os.name != "nt":
        raise ValueError("Cần cấu hình AUTOSHIFT_GMAIL_PASSWORD trên máy chủ.")

    class Blob(ct.Structure):
        _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]

    raw = base64.b64decode(value) if decrypt else value.encode()
    buf = ct.create_string_buffer(raw)
    src, dst = Blob(len(raw), ct.addressof(buf)), Blob()
    crypt = ct.windll.crypt32
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise ValueError("Không đọc hoặc lưu được mật khẩu. Hãy nhập lại trên máy chủ.")
    try:
        result = ct.string_at(dst.data, dst.size)
        return result.decode() if decrypt else base64.b64encode(result).decode()
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))


def send(config, recipients, subject, body):
    """Return only rejected addresses, and a sanitized diagnostic."""
    try:
        password = os.getenv("AUTOSHIFT_GMAIL_PASSWORD") or protect(
            config["secret"], True
        )
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = Address(config["name"], addr_spec=config["sender"])
        msg["To"] = "undisclosed-recipients:;"
        msg["Message-ID"] = make_msgid(domain="gmail.com")
        msg.set_content(body)
        with closing(
            smtplib.SMTP_SSL(
                "smtp.gmail.com", 465, timeout=12, context=ssl.create_default_context()
            )
        ) as smtp:
            smtp.login(config["sender"], password.replace(" ", ""))
            refused = smtp.send_message(msg, to_addrs=recipients)
        return list(refused), "Một số địa chỉ bị từ chối." if refused else ""
    except smtplib.SMTPAuthenticationError:
        error = "Gmail từ chối đăng nhập. Kiểm tra tài khoản và mật khẩu ứng dụng."
    except smtplib.SMTPRecipientsRefused:
        error = "Máy chủ từ chối địa chỉ nhận."
    except ValueError:
        error = "Kiểm tra lại tên gửi và mật khẩu ứng dụng trên máy chủ."
    except OSError:
        error = "Không gửi được qua Gmail. Kiểm tra kết nối và cấu hình."
    return recipients, error
