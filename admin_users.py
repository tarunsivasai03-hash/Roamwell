"""Superadmin tools for finding, suspending, and restoring accounts."""
import json
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

import booking_service
from models import db, Booking, Hotel, Suspension, User, VehicleBooking, VehicleRental

admin_users = Blueprint('admin_users', __name__)

PER_PAGE = 25


def require_superadmin():
    if current_user.role != 'superadmin':
        abort(403)


@admin_users.route('/superadmin/users')
@login_required
def users():
    require_superadmin()
    search = request.args.get('q', '').strip()
    query = User.query
    if search:
        like = f'%{search}%'
        query = query.filter(or_(User.username.ilike(like), User.email.ilike(like),
                                 User.first_name.ilike(like), User.last_name.ilike(like)))
    page = db.paginate(query.order_by(User.id), page=request.args.get('page', 1, type=int),
                       per_page=PER_PAGE, error_out=False)
    ids = [user.id for user in page.items]
    suspensions = {s.user_id: s for s in Suspension.query.filter(Suspension.user_id.in_(ids))}
    return render_template('admin_users.html', page=page, search=search, suspensions=suspensions)


@admin_users.route('/superadmin/users/<int:user_id>/suspend', methods=['POST'])
@login_required
def suspend(user_id):
    require_superadmin()
    user = db.get_or_404(User, user_id)
    reason = request.form.get('reason', '').strip()[:200]
    if user.id == current_user.id or user.role == 'superadmin':
        flash('Superadmin accounts cannot be suspended.', 'error')
    elif booking_service.is_suspended(user.id):
        flash('That account is already suspended.', 'info')
    elif not reason:
        flash('Give a reason for the suspension.', 'error')
    else:
        hotels = Hotel.query.filter_by(owner_id=user.id, is_approved=True).all()
        rentals = VehicleRental.query.filter_by(owner_id=user.id, is_approved=True).all()
        # Taking listings off sale hides them everywhere the public looks.
        for listing in hotels + rentals:
            listing.is_approved = False
        hidden = {'hotels': [h.id for h in hotels], 'rentals': [r.id for r in rentals]}
        db.session.add(Suspension(user_id=user.id, reason=reason, hidden_listings=json.dumps(hidden)))

        active = booking_service.ACTIVE_STATUSES
        affected = []
        if hotels:
            affected += Booking.query.filter(Booking.hotel_id.in_(hidden['hotels']),
                                             Booking.status.in_(active), Booking.check_out >= date.today()).all()
        if rentals:
            affected += VehicleBooking.query.filter(
                VehicleBooking.rental_company_id.in_(hidden['rentals']),
                VehicleBooking.status.in_(active), VehicleBooking.return_date >= date.today()).all()
        for booking in affected:
            booking_service.notify(
                booking.user_id,
                f'The provider for booking {booking.booking_reference} is no longer listed. '
                'You can cancel it and book elsewhere.', url_for('manage_bookings'))
        db.session.commit()
        flash(f'{user.username} is suspended.', 'success')
    return redirect(url_for('admin_users.users', q=request.form.get('q', '')))


@admin_users.route('/superadmin/users/<int:user_id>/restore', methods=['POST'])
@login_required
def restore(user_id):
    require_superadmin()
    suspension = db.get_or_404(Suspension, user_id)
    hidden = json.loads(suspension.hidden_listings)
    for model, key in ((Hotel, 'hotels'), (VehicleRental, 'rentals')):
        for listing_id in hidden.get(key, []):
            listing = db.session.get(model, listing_id)
            if listing and listing.owner_id == user_id:
                listing.is_approved = True
    db.session.delete(suspension)
    db.session.commit()
    flash('Account restored, along with the listings that were live before.', 'success')
    return redirect(url_for('admin_users.users', q=request.form.get('q', '')))
