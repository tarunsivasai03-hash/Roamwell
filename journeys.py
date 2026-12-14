"""Trip pages: a traveler's stays, rentals, and itinerary for one journey in one place."""
import json

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from models import db, Booking, SavedTrip, Trip, TripItem, VehicleBooking
from trips import normalize_trip_plan

journeys = Blueprint('journeys', __name__)

MAX_TRIPS = 50
KINDS = {'stay': Booking, 'rental': VehicleBooking, 'plan': SavedTrip}


@journeys.before_request
def travelers_only():
    if current_user.is_authenticated and current_user.role != 'user':
        abort(403)


def own_trip(trip_id):
    return Trip.query.filter_by(id=trip_id, user_id=current_user.id).first_or_404()


def label(kind, record):
    if kind == 'stay':
        return f'{record.hotel.name}, {record.check_in:%d %b} to {record.check_out:%d %b}'
    if kind == 'rental':
        return f'{record.vehicle.make} {record.vehicle.model}, {record.pickup_date:%d %b} to {record.return_date:%d %b}'
    return f'Itinerary: {record.title}'


@journeys.route('/trips', methods=['GET', 'POST'])
@login_required
def index():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()[:100]
        if not name:
            flash('Give the trip a name.', 'error')
        elif Trip.query.filter_by(user_id=current_user.id).count() >= MAX_TRIPS:
            flash(f'You can keep up to {MAX_TRIPS} trips.', 'warning')
        else:
            trip = Trip(user_id=current_user.id, name=name)
            db.session.add(trip)
            db.session.commit()
            return redirect(url_for('journeys.detail', trip_id=trip.id))
        return redirect(url_for('journeys.index'))
    trips = Trip.query.filter_by(user_id=current_user.id).order_by(Trip.id.desc()).all()
    counts = {trip.id: TripItem.query.filter_by(trip_id=trip.id).count() for trip in trips}
    return render_template('trips.html', trips=trips, counts=counts)


@journeys.route('/trips/<int:trip_id>')
@login_required
def detail(trip_id):
    trip = own_trip(trip_id)
    bookings, plans = [], []
    for item in TripItem.query.filter_by(trip_id=trip.id).all():
        record = db.session.get(KINDS[item.kind], item.ref_id)
        if not record or record.user_id != current_user.id:
            continue
        if item.kind == 'plan':
            plan = normalize_trip_plan(json.loads(record.plan_json))
            if plan:
                plans.append((item, record, plan))
        else:
            starts = record.check_in if item.kind == 'stay' else record.pickup_date
            ends = record.check_out if item.kind == 'stay' else record.return_date
            bookings.append((starts, ends, item, record))
    bookings.sort(key=lambda entry: (entry[0], entry[2].id))

    used = {(item.kind, item.ref_id) for item in TripItem.query.join(Trip).filter(Trip.user_id == current_user.id)}
    choices = []
    for kind, model in KINDS.items():
        for record in model.query.filter_by(user_id=current_user.id).order_by(model.id.desc()).limit(100):
            if (kind, record.id) not in used and getattr(record, 'status', None) != 'cancelled':
                choices.append((f'{kind}:{record.id}', label(kind, record)))

    live = [b for _, _, _, b in bookings if b.status != 'cancelled']
    return render_template(
        'trip_detail.html', trip=trip, bookings=bookings, plans=plans, choices=choices,
        total=sum(b.total_amount for b in live),
        first=min((e[0] for e in bookings if e[3].status != 'cancelled'), default=None),
        last=max((e[1] for e in bookings if e[3].status != 'cancelled'), default=None))


@journeys.route('/trips/<int:trip_id>/add', methods=['POST'])
@login_required
def add_item(trip_id):
    trip = own_trip(trip_id)
    kind, _, raw_id = request.form.get('item', '').partition(':')
    if kind not in KINDS or not raw_id.isdigit():
        flash('Choose something to add.', 'error')
    else:
        record = db.session.get(KINDS[kind], int(raw_id))
        if not record or record.user_id != current_user.id:
            abort(404)
        if TripItem.query.filter_by(kind=kind, ref_id=record.id).first():
            flash('That is already part of a trip.', 'info')
        else:
            db.session.add(TripItem(trip_id=trip.id, kind=kind, ref_id=record.id))
            db.session.commit()
    return redirect(url_for('journeys.detail', trip_id=trip.id))


@journeys.route('/trips/<int:trip_id>/remove/<int:item_id>', methods=['POST'])
@login_required
def remove_item(trip_id, item_id):
    trip = own_trip(trip_id)
    item = TripItem.query.filter_by(id=item_id, trip_id=trip.id).first_or_404()
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for('journeys.detail', trip_id=trip.id))


@journeys.route('/trips/<int:trip_id>/delete', methods=['POST'])
@login_required
def delete(trip_id):
    trip = own_trip(trip_id)
    TripItem.query.filter_by(trip_id=trip.id).delete()
    db.session.delete(trip)
    db.session.commit()
    flash('Trip deleted. Your bookings and itineraries are unchanged.', 'success')
    return redirect(url_for('journeys.index'))
