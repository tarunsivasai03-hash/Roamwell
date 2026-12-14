"""Partner tools: photos, availability calendar, cancellation policy, review replies, earnings."""
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

import booking_service
from models import (db, Booking, BookingTerms, CancellationPolicy, DateBlock, Hotel, ListingPhoto,
                    Review, ReviewReply, RoomType, Vehicle, VehicleBooking, VehicleRental, VehicleReview)
from uploads import delete_upload, store_image
from validation import form_number, form_text

partner = Blueprint('partner', __name__)

MAX_PHOTOS = 10
CALENDAR_DAYS = 28
PHOTO_FOLDERS = {'hotel': 'hotels', 'vehicle': 'vehicles'}


def owned(kind, listing_id):
    """The listing, if the signed-in partner owns it. kind is hotel, rental, or vehicle."""
    model = {'hotel': Hotel, 'rental': VehicleRental, 'vehicle': Vehicle}.get(kind)
    if model is None:
        abort(404)
    listing = db.get_or_404(model, listing_id)
    owner_id = listing.rental_company.owner_id if kind == 'vehicle' else listing.owner_id
    role = 'hotel' if kind == 'hotel' else 'vehicle_rental'
    if current_user.role != role or owner_id != current_user.id:
        abort(403)
    return listing


def listing_title(kind, listing):
    return f'{listing.make} {listing.model}' if kind == 'vehicle' else listing.name


def workspace(kind):
    return url_for({'hotel': 'hotel_dashboard', 'rental': 'vehicle_rental_dashboard',
                    'vehicle': 'view_vehicles'}[kind])


# ----- Things shown on public pages -----

def listing_photos(kind, listing_id):
    return ListingPhoto.query.filter_by(kind=kind, listing_id=listing_id).order_by(ListingPhoto.id).all()


def review_reply(kind, review_id):
    return db.session.get(ReviewReply, (kind, review_id))


def policy_text(days):
    day = 'day' if days == 1 else 'days'
    return (f'Confirmed bookings can be cancelled online until {days} {day} before they start. '
            'Requests still waiting for a reply can be cancelled until the day before.')


def cancel_deadline(booking):
    """Last day the traveler can cancel online."""
    starts = booking.pickup_date if isinstance(booking, VehicleBooking) else booking.check_in
    days = booking_service.booking_cancel_days(booking) if booking.status == 'confirmed' else 1
    return starts - timedelta(days=days)


@partner.app_context_processor
def helpers():
    return dict(listing_photos=listing_photos, review_reply=review_reply, policy_text=policy_text,
                cancel_days=booking_service.cancel_days, booking_cancel_days=booking_service.booking_cancel_days,
                cancel_deadline=cancel_deadline,
                can_cancel=lambda booking: booking_service.traveler_cancel_problem(booking) is None)


def purge_listing(kind, listing_id):
    """Remove everything attached to a listing that is being deleted, so a reused id starts clean."""
    for photo in listing_photos(kind, listing_id):
        delete_upload(photo.path, PHOTO_FOLDERS[kind])
        db.session.delete(photo)
    if kind == 'hotel':
        DateBlock.query.filter_by(hotel_id=listing_id).delete()
        CancellationPolicy.query.filter_by(kind='hotel', listing_id=listing_id).delete()
    else:
        DateBlock.query.filter_by(vehicle_id=listing_id).delete()


# ----- Photos -----

@partner.route('/partner/<kind>/<int:listing_id>/photos', methods=['GET', 'POST'])
@login_required
def photos(kind, listing_id):
    if kind not in PHOTO_FOLDERS:
        abort(404)
    listing = owned(kind, listing_id)
    if request.method == 'POST':
        files = [f for f in request.files.getlist('photos') if f and f.filename]
        room = MAX_PHOTOS - len(listing_photos(kind, listing_id))
        if not files:
            flash('Choose at least one photo.', 'error')
        elif len(files) > room:
            flash(f'Each listing can have {MAX_PHOTOS} extra photos. You can add {max(room, 0)} more.', 'error')
        else:
            saved = []
            try:
                for file in files:
                    saved.append(store_image(file, PHOTO_FOLDERS[kind], f'{kind}_{listing_id}'))
            except ValueError as error:
                for path in saved:
                    delete_upload(path, PHOTO_FOLDERS[kind])
                flash(str(error), 'error')
            else:
                db.session.add_all([ListingPhoto(kind=kind, listing_id=listing_id, path=p) for p in saved])
                db.session.commit()
                flash('Photo added.' if len(saved) == 1 else f'{len(saved)} photos added.', 'success')
        return redirect(request.path)
    return render_template('partner_photos.html', kind=kind, listing=listing,
                           title=listing_title(kind, listing), photos=listing_photos(kind, listing_id),
                           maximum=MAX_PHOTOS, back=workspace(kind))


@partner.route('/partner/photos/<int:photo_id>/delete', methods=['POST'])
@login_required
def delete_photo(photo_id):
    photo = db.get_or_404(ListingPhoto, photo_id)
    owned(photo.kind, photo.listing_id)
    kind, listing_id, path = photo.kind, photo.listing_id, photo.path
    db.session.delete(photo)
    db.session.commit()
    delete_upload(path, PHOTO_FOLDERS[kind])
    flash('Photo removed.', 'success')
    return redirect(url_for('partner.photos', kind=kind, listing_id=listing_id))


# ----- Availability calendar -----

def _units(spans, day):
    """Units used on a day by (first, last, units) spans."""
    return sum(units for first, last, units in spans
               if first <= day < max(last, first + timedelta(days=1)))


def _calendar_rows(kind, listing, start):
    """Column names, and for each day a (booked, blocked, free) cell per column."""
    end = start + timedelta(days=CALENDAR_DAYS)
    days = [start + timedelta(days=i) for i in range(CALENDAR_DAYS)]
    if kind == 'vehicle':
        bookings = VehicleBooking.query.filter(
            VehicleBooking.vehicle_id == listing.id,
            VehicleBooking.status.in_(booking_service.ACTIVE_STATUSES),
            VehicleBooking.pickup_date < end, VehicleBooking.return_date >= start).all()
        booked = [(b.pickup_date, b.return_date, b.quantity or 1) for b in bookings]
        blocked = [(b.start_date, b.end_date, b.units) for b in DateBlock.query.filter(
            DateBlock.vehicle_id == listing.id, DateBlock.start_date < end, DateBlock.end_date > start)]
        total = listing.total_vehicles or 0
        rows = []
        for day in days:
            taken, closed = _units(booked, day), _units(blocked, day)
            rows.append((day, [(taken, closed, max(0, total - taken - closed))]))
        return [f'{listing.make} {listing.model}'], rows

    bookings = booking_service._overlapping([listing.id], start, end)
    blocks = booking_service._hotel_blocks([listing.id], start, end)
    types = booking_service.active_room_types(listing)
    inactive = {t.id for t in RoomType.query.filter_by(hotel_id=listing.id, is_active=False)}
    columns = types or [None]
    rows = []
    for day in days:
        cells = []
        for room_type in columns:
            type_id = room_type.id if room_type else None
            taken = _units([(b.check_in, b.check_out, b.rooms) for b in bookings
                            if room_type is None or b.room_type_id == type_id], day)
            closed = _units([(b.start_date, b.end_date, b.units) for b in blocks
                             if room_type is None or b.room_type_id == type_id], day)
            free = booking_service._rooms_left(listing, bookings, inactive, day, day + timedelta(days=1),
                                               room_type, blocks)
            cells.append((taken, closed, free))
        rows.append((day, cells))
    return [t.name if t else 'All rooms' for t in columns], rows


@partner.route('/partner/<kind>/<int:listing_id>/calendar', methods=['GET', 'POST'])
@login_required
def calendar(kind, listing_id):
    if kind not in PHOTO_FOLDERS:
        abort(404)
    listing = owned(kind, listing_id)
    types = booking_service.active_room_types(listing) if kind == 'hotel' else []

    if request.method == 'POST':
        room_type = None
        if types:
            chosen = request.form.get('room_type_id', '')
            room_type = next((t for t in types if str(t.id) == chosen), None)
        capacity = (listing.total_vehicles if kind == 'vehicle'
                    else room_type.total_rooms if room_type else listing.total_rooms) or 0
        units = form_number('units', 'Number to block', minimum=1, maximum=max(capacity, 1))
        note = form_text('note', 'Note', 200, required=False)
        try:
            first, last = booking_service.parse_date_range(
                request.form.get('start_date', ''), request.form.get('end_date', ''))
        except booking_service.BookingError as error:
            flash(error.message, 'error')
            return redirect(request.path)
        block = DateBlock(start_date=first, end_date=last, units=units, note=note or None)
        if kind == 'vehicle':
            block.vehicle_id = listing.id
        else:
            block.hotel_id, block.room_type_id = listing.id, room_type.id if room_type else None
        db.session.add(block)
        db.session.commit()
        flash('Dates blocked. Existing bookings are not cancelled.', 'success')
        return redirect(request.path)

    try:
        start = datetime.strptime(request.args.get('from', ''), '%Y-%m-%d').date()
    except ValueError:
        start = date.today()
    start = max(min(start, date.today() + timedelta(days=730)), date.today() - timedelta(days=365))
    columns, rows = _calendar_rows(kind, listing, start)
    filters = {'vehicle_id': listing.id} if kind == 'vehicle' else {'hotel_id': listing.id}
    blocks = (DateBlock.query.filter_by(**filters).filter(DateBlock.end_date > date.today())
              .order_by(DateBlock.start_date).all())
    return render_template('partner_calendar.html', kind=kind, listing=listing,
                           title=listing_title(kind, listing), columns=columns, rows=rows, blocks=blocks,
                           types=types, type_names={t.id: t.name for t in types}, start=start,
                           earlier=start - timedelta(days=CALENDAR_DAYS),
                           later=start + timedelta(days=CALENDAR_DAYS), back=workspace(kind))


@partner.route('/partner/blocks/<int:block_id>/delete', methods=['POST'])
@login_required
def delete_block(block_id):
    block = db.get_or_404(DateBlock, block_id)
    kind, listing_id = ('vehicle', block.vehicle_id) if block.vehicle_id else ('hotel', block.hotel_id)
    owned(kind, listing_id)
    db.session.delete(block)
    db.session.commit()
    flash('Dates are open for booking again.', 'success')
    return redirect(url_for('partner.calendar', kind=kind, listing_id=listing_id))


# ----- Cancellation policy -----

@partner.route('/partner/<kind>/<int:listing_id>/policy', methods=['GET', 'POST'])
@login_required
def policy(kind, listing_id):
    if kind not in ('hotel', 'rental'):
        abort(404)
    listing = owned(kind, listing_id)
    if request.method == 'POST':
        days = request.form.get('days_before', type=int)
        if days not in booking_service.CANCEL_CHOICES:
            abort(400)
        current = db.session.get(CancellationPolicy, (kind, listing_id))
        if current:
            current.days_before = days
        else:
            db.session.add(CancellationPolicy(kind=kind, listing_id=listing_id, days_before=days))
        db.session.commit()
        flash('Cancellation policy saved. It applies to new bookings.', 'success')
        return redirect(request.path)
    return render_template('partner_policy.html', kind=kind, listing=listing,
                           current=booking_service.cancel_days(kind, listing_id),
                           choices=booking_service.CANCEL_CHOICES, back=workspace(kind))


# ----- Review replies -----

@partner.route('/reviews/<kind>/<int:review_id>/reply', methods=['POST'])
@login_required
def reply(kind, review_id):
    if kind == 'hotel':
        review = db.get_or_404(Review, review_id)
        owned('hotel', review.hotel_id)
        target = url_for('hotel_detail', hotel_id=review.hotel_id, _anchor='reviews')
        name = review.hotel.name
    elif kind == 'vehicle':
        review = db.get_or_404(VehicleReview, review_id)
        owned('rental', review.rental_company_id)
        target = url_for('vehicle_rental_detail', rental_id=review.rental_company_id, _anchor='reviews')
        name = review.rental_company.name
    else:
        abort(404)
    text = form_text('reply', 'Reply', 1000, required=False)
    existing = db.session.get(ReviewReply, (kind, review_id))
    if not text:
        if existing:
            db.session.delete(existing)
            db.session.commit()
            flash('Reply removed.', 'success')
        return redirect(target)
    if existing:
        existing.text = text
    else:
        db.session.add(ReviewReply(kind=kind, review_id=review_id, text=text))
        booking_service.notify(review.user_id, f'{name} replied to your review.', target)
    db.session.commit()
    flash('Reply published.', 'success')
    return redirect(target)


# ----- Earnings -----

@partner.route('/partner/earnings')
@login_required
def earnings():
    if current_user.role == 'hotel':
        bookings = Booking.query.join(Hotel).filter(Hotel.owner_id == current_user.id).all()
        month_of, back = (lambda b: b.check_in), url_for('hotel_dashboard')
    elif current_user.role == 'vehicle_rental':
        bookings = (VehicleBooking.query.join(VehicleRental)
                    .filter(VehicleRental.owner_id == current_user.id).all())
        month_of, back = (lambda b: b.pickup_date), url_for('vehicle_rental_dashboard')
    else:
        abort(403)

    months = {}
    for booking in bookings:
        key = month_of(booking).replace(day=1)
        row = months.setdefault(key, {'count': 0, 'earned': 0, 'pending': 0, 'cancelled': 0})
        if booking.status == 'cancelled':
            row['cancelled'] += 1
            continue
        row['count'] += 1
        row['pending' if booking.status == 'pending' else 'earned'] += booking.total_amount
    rows = sorted(months.items(), reverse=True)
    totals = {key: sum(row[key] for _, row in rows) for key in ('count', 'earned', 'pending', 'cancelled')}
    highest = max((row['earned'] + row['pending'] for _, row in rows), default=0)
    return render_template('partner_earnings.html', rows=rows, totals=totals, highest=highest, back=back)
