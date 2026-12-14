"""Booking rules shared by the website, the chatbot, and the voice assistant.

Every booking starts as a pending request. Only the partner confirms or declines it.
"""
import math
import random
import string
from collections import namedtuple
from datetime import date, datetime, timedelta

from flask import url_for
from sqlalchemy import event

import mailer
from models import (db, Booking, BookingTerms, CancellationPolicy, DateBlock, Hotel, Notification,
                    RoomType, Suspension, User, Vehicle, VehicleBooking)

ACTIVE_STATUSES = ('pending', 'confirmed')
MAX_NIGHTS = 90
# Days before the start that a confirmed booking can still be cancelled online.
DEFAULT_CANCEL_DAYS = 1
CANCEL_CHOICES = (1, 2, 3, 7, 14, 30)

# action: (statuses it can start from, status it leads to)
TRANSITIONS = {
    'accept': (('pending',), 'confirmed'),
    'decline': (('pending',), 'cancelled'),
    'cancel': (('pending', 'confirmed'), 'cancelled'),
    'complete': (('confirmed',), 'completed'),
}


class BookingError(Exception):
    """A booking request that breaks a rule. The message is safe to show to the user."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def notify(user_id, message, link=None):
    """Queue an in-app notification, and an email if mail is set up. The caller commits."""
    if not user_id:
        return
    db.session.add(Notification(user_id=user_id, message=message[:300], link=link))
    if mailer.configured():
        user = db.session.get(User, user_id)
        base = mailer.public_url()
        if user and user.email and base:
            body = message + (f'\n\n{base}{link}' if link else '')
            db.session.info.setdefault('emails', []).append((user.email, 'Roamwell update', body))


@event.listens_for(db.session, 'after_commit')
def _send_queued_mail(session):
    # Only mail about changes that were really saved.
    for message in session.info.pop('emails', []):
        mailer.send(*message)


@event.listens_for(db.session, 'after_rollback')
def _drop_queued_mail(session):
    session.info.pop('emails', None)


def is_suspended(user_id):
    return db.session.get(Suspension, user_id) is not None


def cancel_days(kind, listing_id):
    """The current policy of a property ('hotel') or rental company ('rental')."""
    policy = db.session.get(CancellationPolicy, (kind, listing_id))
    return policy.days_before if policy else DEFAULT_CANCEL_DAYS


def booking_cancel_days(booking):
    """The terms this booking was made under."""
    kind = 'rental' if isinstance(booking, VehicleBooking) else 'stay'
    terms = db.session.get(BookingTerms, (kind, booking.id))
    return terms.days_before if terms else DEFAULT_CANCEL_DAYS


def traveler_cancel_problem(booking):
    """Why the traveler cannot cancel online, or None if they can."""
    if booking.status not in TRANSITIONS['cancel'][0]:
        return f'This booking is already {booking.status}, so it cannot be changed that way.'
    starts = booking.pickup_date if isinstance(booking, VehicleBooking) else booking.check_in
    if starts <= date.today():
        return 'Bookings that have started cannot be cancelled online. Contact the provider for help.'
    days = booking_cancel_days(booking)
    if booking.status == 'confirmed' and (starts - date.today()).days < days:
        return (f'This booking could be cancelled online until {days} days before it starts. '
                'Contact the provider for help.')
    return None


def parse_date_range(start, end, same_day=False):
    """Parse YYYY-MM-DD strings into a range that starts today or later."""
    try:
        first = datetime.strptime(str(start).strip(), '%Y-%m-%d').date()
        last = datetime.strptime(str(end).strip(), '%Y-%m-%d').date()
    except ValueError:
        raise BookingError('Enter dates as YYYY-MM-DD.')
    if first < date.today():
        raise BookingError('The start date cannot be in the past.')
    if last < first or (last == first and not same_day):
        raise BookingError('The end date must be after the start date.')
    if (last - first).days > MAX_NIGHTS or first > date.today() + timedelta(days=730):
        raise BookingError(f'Bookings can be up to {MAX_NIGHTS} days long and two years ahead.')
    return first, last


def peak_units(spans, start, end):
    """Most units in use on any one day of [start, end). spans holds (first, last, units)."""
    peak = 0
    day = start
    while day < end:
        used = sum(units for first, last, units in spans
                   if first <= day < max(last, first + timedelta(days=1)))
        peak = max(peak, used)
        day += timedelta(days=1)
    return peak


def rooms_free(hotel, start, end, room_type=None):
    """Rooms still available for every night of the stay."""
    bookings = _overlapping([hotel.id], start, end)
    inactive = {r.id for r in RoomType.query.filter_by(hotel_id=hotel.id, is_active=False)}
    blocks = _hotel_blocks([hotel.id], start, end)
    return _rooms_left(hotel, bookings, inactive, start, end, room_type, blocks)


def _hotel_blocks(hotel_ids, start, end):
    return DateBlock.query.filter(
        DateBlock.hotel_id.in_(hotel_ids), DateBlock.start_date < end, DateBlock.end_date > start,
    ).all()


def _overlapping(hotel_ids, start, end):
    return Booking.query.filter(
        Booking.hotel_id.in_(hotel_ids),
        Booking.status.in_(ACTIVE_STATUSES),
        Booking.check_in < end,
        Booking.check_out > start,
    ).all()


def _rooms_left(hotel, bookings, inactive, start, end, room_type=None, blocks=()):
    """bookings and blocks hold what overlaps the dates for this hotel."""
    taken = [(b.check_in, b.check_out, b.rooms, b.room_type_id) for b in bookings]
    taken += [(b.start_date, b.end_date, b.units, b.room_type_id) for b in blocks]
    spans = [(first, last, units) for first, last, units, type_id in taken if type_id not in inactive]
    free = (hotel.total_rooms or 0) - peak_units(spans, start, end)
    if room_type is not None:
        typed = [(first, last, units) for first, last, units, type_id in taken if type_id == room_type.id]
        free = min(free, (room_type.total_rooms or 0) - peak_units(typed, start, end))
    return max(0, free)


class Offer(namedtuple('Offer', 'room_type rooms room_rate free')):
    """One way a property can take a party. room_type is None for properties without room types."""

    @property
    def nightly(self):
        return self.rooms * self.room_rate


def stay_options(hotels, check_in=None, check_out=None, guests=1, rooms=1):
    """{hotel id: offers that fit, cheapest first}. Without dates only capacity is checked.

    A party is placed in rooms of one type; types are not mixed.
    """
    ids = [hotel.id for hotel in hotels]
    if check_in and check_out:
        start, end, bookings = check_in, check_out, _overlapping(ids, check_in, check_out)
        blocks = _hotel_blocks(ids, check_in, check_out)
    else:
        start, end, bookings, blocks = date.today(), date.today(), [], []
    types, booked, blocked = {}, {}, {}
    for block in blocks:
        blocked.setdefault(block.hotel_id, []).append(block)
    for room_type in RoomType.query.filter(RoomType.hotel_id.in_(ids)):
        types.setdefault(room_type.hotel_id, []).append(room_type)
    for booking in bookings:
        booked.setdefault(booking.hotel_id, []).append(booking)

    options = {}
    for hotel in hotels:
        own = types.get(hotel.id, [])
        inactive = {t.id for t in own if not t.is_active}
        here = booked.get(hotel.id, [])
        closed = blocked.get(hotel.id, [])
        offers = []
        if own:
            for room_type in own:
                if not room_type.is_active or not room_type.max_occupancy:
                    continue
                needed = max(rooms, math.ceil(guests / room_type.max_occupancy))
                free = _rooms_left(hotel, here, inactive, start, end, room_type, closed)
                if free >= needed:
                    offers.append(Offer(room_type, needed, room_type.price_per_night, free))
        elif guests <= 20:
            free = _rooms_left(hotel, here, inactive, start, end, blocks=closed)
            if free >= rooms:
                offers.append(Offer(None, rooms, hotel.price_per_night, free))
        if offers:
            options[hotel.id] = sorted(offers, key=lambda offer: offer.nightly)
    return options


def vehicles_free(vehicle, start, end):
    """Units of a vehicle still available for every day of the rental."""
    end = max(end, start + timedelta(days=1))
    bookings = VehicleBooking.query.filter(
        VehicleBooking.vehicle_id == vehicle.id,
        VehicleBooking.status.in_(ACTIVE_STATUSES),
        VehicleBooking.pickup_date < end,
        VehicleBooking.return_date >= start,
    ).all()
    spans = [(b.pickup_date, b.return_date, b.quantity or 1) for b in bookings]
    spans += [(b.start_date, b.end_date, b.units) for b in DateBlock.query.filter(
        DateBlock.vehicle_id == vehicle.id, DateBlock.start_date < end, DateBlock.end_date > start)]
    return max(0, (vehicle.total_vehicles or 0) - peak_units(spans, start, end))


def active_room_types(hotel):
    return RoomType.query.filter_by(hotel_id=hotel.id, is_active=True).order_by(RoomType.price_per_night).all()


def cheapest_room_type(hotel, start, end, rooms, guests):
    """Pick a room type for channels that only name the hotel. None if the hotel has no room types."""
    types = active_room_types(hotel)
    if not types:
        return None
    for room_type in types:
        if guests <= room_type.max_occupancy * rooms and rooms_free(hotel, start, end, room_type) >= rooms:
            return room_type
    raise BookingError('No room type can take that many rooms and guests on those dates.')


def _lock(model, row_id):
    """Take a write lock on the listing until commit, so two requests cannot take the last unit."""
    db.session.execute(
        db.update(model).where(model.id == row_id).values(id=model.id)
        .execution_options(synchronize_session=False)
    )


def _reference(prefix, model):
    while True:
        reference = prefix + ''.join(random.choices(string.digits, k=8))
        if not model.query.filter_by(booking_reference=reference).first():
            return reference


def book_stay(user, hotel, check_in, check_out, rooms, guests, room_type=None, special_requests=''):
    """Create a pending stay request and tell the property."""
    try:
        _lock(Hotel, hotel.id)
        if not hotel.is_approved:
            raise BookingError('That property is not available to book.', 404)
        if room_type is not None:
            if room_type.hotel_id != hotel.id or not room_type.is_active:
                raise BookingError('That room is not available to book.', 404)
        elif active_room_types(hotel):
            raise BookingError('Choose a room type for this property.')
        if rooms < 1 or guests < 1:
            raise BookingError('Choose at least one room and one guest.')
        if room_type is not None and guests > room_type.max_occupancy * rooms:
            raise BookingError(f'Each room holds up to {room_type.max_occupancy} guests.')
        if room_type is None and guests > 20:
            raise BookingError('Choose between 1 and 20 guests.')
        free = rooms_free(hotel, check_in, check_out, room_type)
        if rooms > free:
            raise BookingError(f'Only {free} rooms are available for those dates.')

        rate = room_type.price_per_night if room_type is not None else hotel.price_per_night
        booking = Booking(
            user_id=user.id, hotel_id=hotel.id,
            room_type_id=room_type.id if room_type is not None else None,
            check_in=check_in, check_out=check_out, rooms=rooms, guests=guests,
            total_amount=(check_out - check_in).days * rooms * rate,
            special_requests=special_requests, status='pending', payment_status='pending',
            booking_reference=_reference('BK', Booking),
        )
        db.session.add(booking)
        db.session.flush()
        db.session.add(BookingTerms(kind='stay', booking_id=booking.id,
                                    days_before=cancel_days('hotel', hotel.id)))
        notify(hotel.owner_id,
               f'New booking request {booking.booking_reference} for {hotel.name}, {check_in:%d %b} to {check_out:%d %b}.',
               url_for('hotel_dashboard'))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return booking


def book_vehicle(user, vehicle, pickup_date, return_date, quantity, pickup_time, return_time,
                 pickup_location, return_location, drivers_license, drivers_license_expiry,
                 special_requests=''):
    """Create a pending vehicle request and tell the rental partner."""
    try:
        _lock(Vehicle, vehicle.id)
        company = vehicle.rental_company
        if not vehicle.is_active or not company.is_approved:
            raise BookingError('That vehicle is not available to book.', 404)
        if quantity < 1 or quantity > (vehicle.total_vehicles or 0):
            raise BookingError('Choose a valid number of vehicles.')
        if quantity > vehicles_free(vehicle, pickup_date, return_date):
            raise BookingError('Not enough vehicles are available for those dates.')

        days = max(1, (return_date - pickup_date).days)
        booking = VehicleBooking(
            user_id=user.id, rental_company_id=vehicle.rental_company_id, vehicle_id=vehicle.id,
            quantity=quantity, pickup_date=pickup_date, return_date=return_date,
            pickup_time=pickup_time, return_time=return_time,
            pickup_location=pickup_location, return_location=return_location,
            drivers_license=drivers_license, drivers_license_expiry=drivers_license_expiry,
            total_amount=vehicle.price_per_day * days * quantity,
            special_requests=special_requests, status='pending', payment_status='pending',
            booking_reference=_reference('VB', VehicleBooking),
        )
        db.session.add(booking)
        db.session.flush()
        db.session.add(BookingTerms(kind='rental', booking_id=booking.id,
                                    days_before=cancel_days('rental', company.id)))
        notify(company.owner_id,
               f'New rental request {booking.booking_reference} for {vehicle.make} {vehicle.model}, '
               f'{pickup_date:%d %b} to {return_date:%d %b}.',
               url_for('vehicle_rental_dashboard'))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return booking


def change_status(booking, action, by_traveler=False):
    """Move a booking along its life cycle and tell the other side."""
    is_vehicle = isinstance(booking, VehicleBooking)
    model = VehicleBooking if is_vehicle else Booking
    allowed, new_status = TRANSITIONS[action]
    starts = booking.pickup_date if is_vehicle else booking.check_in
    if booking.status not in allowed:
        raise BookingError(f'This booking is already {booking.status}, so it cannot be changed that way.')
    if action == 'complete' and starts > date.today():
        raise BookingError('You can mark a booking complete once it has started.')
    if by_traveler:
        problem = traveler_cancel_problem(booking)
        if problem:
            raise BookingError(problem)

    # The status condition stops two people changing the same booking at once.
    changed = db.session.execute(
        db.update(model).where(model.id == booking.id, model.status.in_(allowed))
        .values(status=new_status).execution_options(synchronize_session=False)
    ).rowcount
    if not changed:
        db.session.rollback()
        raise BookingError('This booking was just updated. Reload the page and try again.', 409)

    name = booking.vehicle.rental_company.name if is_vehicle else booking.hotel.name
    words = {'accept': 'confirmed', 'decline': 'declined', 'cancel': 'cancelled', 'complete': 'marked complete'}
    reference = booking.booking_reference or booking.id
    if by_traveler:
        owner = booking.vehicle.rental_company.owner_id if is_vehicle else booking.hotel.owner_id
        notify(owner, f'Booking {reference} for {name} was cancelled by the traveler.',
               url_for('vehicle_rental_dashboard' if is_vehicle else 'hotel_dashboard'))
    else:
        endpoint = 'vehicle_booking_confirmation' if is_vehicle else 'booking_confirmation'
        notify(booking.user_id, f'Your booking {reference} with {name} was {words[action]}.',
               url_for(endpoint, booking_id=booking.id))
    db.session.commit()
    db.session.refresh(booking)
    return booking
