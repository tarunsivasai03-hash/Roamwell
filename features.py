"""Account settings, notifications, saved itineraries, and calendar downloads."""
import json
import re
from datetime import datetime, timedelta

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request,
                   session, url_for)
from flask_login import current_user, login_required, login_user
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

import booking_service
import mailer
from models import db, Booking, Notification, SavedTrip, TripItem, User, VehicleBooking
from security import rate_limit, verify_password_and_upgrade
from trips import normalize_trip_plan

features = Blueprint('features', __name__)

MAX_SAVED_TRIPS = 20
RESET_LINK_SECONDS = 3600
EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


@features.app_context_processor
def unread_count():
    count = 0
    if current_user.is_authenticated:
        count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return {'unread_notifications': count}


# ----- Account -----

@features.route('/account', methods=['GET', 'POST'])
@login_required
def account():
    if request.method == 'POST':
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        taken = User.query.filter(User.email == email, User.id != current_user.id).first()
        if not first_name or not last_name or len(first_name) > 50 or len(last_name) > 50:
            flash('Enter your first and last name (up to 50 characters each).', 'error')
        elif not EMAIL_PATTERN.match(email) or len(email) > 120:
            flash('Enter a valid email address.', 'error')
        elif len(phone) > 20:
            flash('Phone numbers can be up to 20 characters.', 'error')
        elif taken:
            flash('Another account already uses that email address.', 'error')
        else:
            current_user.first_name, current_user.last_name = first_name, last_name
            current_user.email, current_user.phone = email, phone or None
            db.session.commit()
            flash('Your details are saved.', 'success')
        return redirect(url_for('features.account'))
    return render_template('account.html')


@features.route('/account/password', methods=['POST'])
@login_required
@rate_limit('password', 8, 300)
def change_password():
    current = request.form.get('current_password', '')
    new = request.form.get('new_password', '')
    if not verify_password_and_upgrade(current_user, current):
        flash('Your current password is not correct.', 'error')
    elif len(new) < 8:
        flash('Use a password with at least 8 characters.', 'error')
    elif new != request.form.get('confirm_password', ''):
        flash('The new passwords do not match.', 'error')
    else:
        current_user.password_hash = generate_password_hash(new)
        db.session.commit()
        # The session is tied to the password, so renew it here. Other devices are signed out.
        login_user(current_user._get_current_object())
        flash('Password changed. Other signed-in devices have been signed out.', 'success')
    return redirect(url_for('features.account'))


# ----- Forgotten password -----

def _reset_serializer():
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='roamwell-password-reset')


def reset_token(user):
    # The mark changes with the password, so a link works only once.
    return _reset_serializer().dumps([user.id, user.session_mark()])


def _user_for_token(token):
    try:
        user_id, mark = _reset_serializer().loads(token, max_age=RESET_LINK_SECONDS)
    except (BadSignature, ValueError, TypeError):
        return None
    user = db.session.get(User, user_id)
    if not user or user.session_mark() != mark or booking_service.is_suspended(user.id):
        return None
    return user


@features.route('/forgot-password', methods=['GET', 'POST'])
@rate_limit('forgot', 5, 900)
def forgot_password():
    available = mailer.configured() and bool(mailer.public_url())
    if request.method == 'POST' and available:
        email = request.form.get('email', '').strip()
        user = User.query.filter(db.func.lower(User.email) == email.lower()).first() if email else None
        if user and not booking_service.is_suspended(user.id):
            link = mailer.public_url() + url_for('features.reset_password', token=reset_token(user))
            mailer.send(user.email, 'Reset your Roamwell password',
                        f'Hello {user.first_name},\n\nChoose a new password here. The link works once, '
                        f'for one hour:\n{link}\n\nIf you did not ask for this, you can ignore it.')
        # The same answer either way, so nobody can find out which addresses have accounts.
        flash('If that address has an account, a reset link is on its way.', 'success')
        return redirect(url_for('login'))
    return render_template('forgot_password.html', available=available)


@features.route('/reset-password/<token>', methods=['GET', 'POST'])
@rate_limit('reset', 10, 900)
def reset_password(token):
    user = _user_for_token(token)
    if not user:
        flash('That reset link has expired or was already used. Ask for a new one.', 'error')
        return redirect(url_for('features.forgot_password'))
    if request.method == 'POST':
        new = request.form.get('new_password', '')
        if len(new) < 8:
            flash('Use a password with at least 8 characters.', 'error')
        elif new != request.form.get('confirm_password', ''):
            flash('The passwords do not match.', 'error')
        else:
            user.password_hash = generate_password_hash(new)
            db.session.commit()
            flash('Password changed. Sign in with the new one.', 'success')
            return redirect(url_for('login'))
        return redirect(request.path)
    return render_template('reset_password.html', username=user.username)


# ----- Notifications -----

@features.route('/notifications')
@login_required
def notifications():
    items = (Notification.query.filter_by(user_id=current_user.id)
             .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(50).all())
    return render_template('notifications.html', items=items)


@features.route('/notifications/<int:notification_id>/open', methods=['POST'])
@login_required
def open_notification(notification_id):
    item = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first_or_404()
    item.is_read = True
    db.session.commit()
    link = item.link or ''
    if link.startswith('/') and not link.startswith('//'):
        return redirect(link)
    return redirect(url_for('features.notifications'))


@features.route('/notifications/read', methods=['POST'])
@login_required
def read_all_notifications():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    return redirect(url_for('features.notifications'))


# ----- Saved itineraries -----

@features.route('/my-itineraries')
@login_required
def my_itineraries():
    trips = []
    for trip in (SavedTrip.query.filter_by(user_id=current_user.id)
                 .order_by(SavedTrip.created_at.desc(), SavedTrip.id.desc())):
        plan = normalize_trip_plan(json.loads(trip.plan_json))
        if plan:
            trips.append((trip, plan))
    return render_template('my_itineraries.html', trips=trips, limit=MAX_SAVED_TRIPS)


@features.route('/my-itineraries/save', methods=['POST'])
@login_required
def save_itinerary():
    plan = normalize_trip_plan(session.get('trip_plan'))
    if not plan:
        flash('Build a trip outline before saving it.', 'warning')
        return redirect(url_for('itinerary_generator'))
    if SavedTrip.query.filter_by(user_id=current_user.id).count() >= MAX_SAVED_TRIPS:
        flash(f'You can keep up to {MAX_SAVED_TRIPS} itineraries. Delete one to save another.', 'warning')
        return redirect(url_for('features.my_itineraries'))
    title = f"{plan['destination']}, {len(plan['days'])} days"
    db.session.add(SavedTrip(user_id=current_user.id, title=title[:120], plan_json=json.dumps(plan)))
    db.session.commit()
    flash('Itinerary saved to your account.', 'success')
    return redirect(url_for('features.my_itineraries'))


@features.route('/my-itineraries/<int:trip_id>/open', methods=['POST'])
@login_required
def open_itinerary(trip_id):
    trip = SavedTrip.query.filter_by(id=trip_id, user_id=current_user.id).first_or_404()
    plan = normalize_trip_plan(json.loads(trip.plan_json))
    if not plan:
        abort(404)
    session['trip_plan'] = plan
    return redirect(url_for('itinerary_generator'))


@features.route('/my-itineraries/<int:trip_id>/delete', methods=['POST'])
@login_required
def delete_itinerary(trip_id):
    trip = SavedTrip.query.filter_by(id=trip_id, user_id=current_user.id).first_or_404()
    TripItem.query.filter_by(kind='plan', ref_id=trip.id).delete()
    db.session.delete(trip)
    db.session.commit()
    flash('Itinerary deleted.', 'success')
    return redirect(url_for('features.my_itineraries'))


# ----- Calendar downloads -----

def _calendar_text(value):
    value = str(value or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
    return value.replace('\r\n', '\\n').replace('\n', '\\n').replace('\r', '\\n')


def _calendar_file(uid, first_day, last_day, title, place, details):
    lines = [
        'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Roamwell//Bookings//EN', 'BEGIN:VEVENT',
        f'UID:{uid}@roamwell', f'DTSTAMP:{datetime.utcnow():%Y%m%dT%H%M%SZ}',
        f'DTSTART;VALUE=DATE:{first_day:%Y%m%d}',
        # All-day events end on the day after the last one shown.
        f'DTEND;VALUE=DATE:{last_day + timedelta(days=1):%Y%m%d}',
        f'SUMMARY:{_calendar_text(title)}', f'LOCATION:{_calendar_text(place)}',
        f'DESCRIPTION:{_calendar_text(details)}', 'END:VEVENT', 'END:VCALENDAR', '',
    ]
    return Response('\r\n'.join(lines), mimetype='text/calendar',
                    headers={'Content-Disposition': f'attachment; filename="roamwell-{uid}.ics"'})


@features.route('/booking/<int:booking_id>/calendar.ics')
@login_required
def stay_calendar(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    if booking.status not in {'pending', 'confirmed'}:
        abort(404)
    hotel = booking.hotel
    suffix = ' (awaiting confirmation)' if booking.status == 'pending' else ''
    return _calendar_file(
        booking.booking_reference or f'stay-{booking.id}', booking.check_in, booking.check_out,
        f'Stay at {hotel.name}{suffix}', f'{hotel.address}, {hotel.city}',
        f'Booking {booking.booking_reference}. {booking.rooms} room(s), {booking.guests} guest(s).')


@features.route('/vehicle-booking/<int:booking_id>/calendar.ics')
@login_required
def vehicle_calendar(booking_id):
    booking = VehicleBooking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    if booking.status not in {'pending', 'confirmed'}:
        abort(404)
    vehicle = booking.vehicle
    suffix = ' (awaiting confirmation)' if booking.status == 'pending' else ''
    return _calendar_file(
        booking.booking_reference or f'rental-{booking.id}', booking.pickup_date, booking.return_date,
        f'{vehicle.make} {vehicle.model} rental{suffix}', booking.pickup_location,
        f'Booking {booking.booking_reference}. Pickup {booking.pickup_time:%H:%M}, '
        f'return {booking.return_time:%H:%M} at {booking.return_location}.')
