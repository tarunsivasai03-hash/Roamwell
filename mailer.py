"""Optional email. Nothing is sent unless MAIL_SERVER is set."""
import logging
import os
import smtplib
import ssl
import threading
from email.message import EmailMessage

from flask import has_request_context, request

log = logging.getLogger(__name__)


def configured():
    return bool(os.environ.get('MAIL_SERVER'))


def public_url():
    """Address to put in email links. In production it must be configured, never taken from a request."""
    url = os.environ.get('PUBLIC_URL', '').rstrip('/')
    if url:
        return url
    if os.environ.get('FLASK_ENV') != 'production' and has_request_context():
        return request.url_root.rstrip('/')
    return ''


def deliver(to, subject, body):
    message = EmailMessage()
    message['From'] = os.environ.get('MAIL_FROM') or os.environ.get('MAIL_USERNAME') or 'no-reply@localhost'
    message['To'] = to
    message['Subject'] = subject
    message.set_content(body)
    with smtplib.SMTP(os.environ['MAIL_SERVER'], int(os.environ.get('MAIL_PORT', 587)), timeout=10) as server:
        if os.environ.get('MAIL_USE_TLS', '1') == '1':
            server.starttls(context=ssl.create_default_context())
        username = os.environ.get('MAIL_USERNAME')
        if username:
            server.login(username, os.environ.get('MAIL_PASSWORD', ''))
        server.send_message(message)


def _deliver_and_log(to, subject, body):
    try:
        deliver(to, subject, body)
    except Exception:
        log.exception('Could not send email')


def send(to, subject, body):
    """Send in the background so a slow mail server never holds up a page."""
    if configured():
        threading.Thread(target=_deliver_and_log, args=(to, subject, body), daemon=True).start()
