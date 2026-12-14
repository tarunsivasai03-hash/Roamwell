"""Request limits and password checks."""
import hmac
import time
from collections import deque
from functools import wraps

from flask import flash, jsonify, redirect, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from models import db

_rate_hits = {}


def rate_limit(name, limit, window):
    """Allow `limit` POSTs per client address in `window` seconds (counted per server process)."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if request.method == 'POST':
                now = time.monotonic()
                if len(_rate_hits) > 10000:
                    _rate_hits.clear()
                hits = _rate_hits.setdefault((name, request.remote_addr), deque())
                while hits and now - hits[0] >= window:
                    hits.popleft()
                if len(hits) >= limit:
                    message = 'Too many requests. Please wait a few minutes and try again.'
                    if request.path.startswith('/api/'):
                        return jsonify({'ok': False, 'success': False, 'error': message}), 429
                    flash(message, 'error')
                    return redirect(request.path if request.endpoint != 'submit_complaint' else url_for('user_dashboard'))
                hits.append(now)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def verify_password_and_upgrade(user, submitted_password):
    """Accept existing legacy passwords once, then store a Werkzeug hash."""
    stored_password = user.password_hash or ''
    if stored_password.startswith(('scrypt:', 'pbkdf2:')):
        try:
            return check_password_hash(stored_password, submitted_password)
        except (TypeError, ValueError):
            return False

    if hmac.compare_digest(stored_password.encode('utf-8'), submitted_password.encode('utf-8')):
        user.password_hash = generate_password_hash(submitted_password)
        db.session.commit()
        return True
    return False
