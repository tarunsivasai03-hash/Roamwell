"""Run with:  python -m unittest discover tests

Uses a throwaway database and upload folder, never your own data.
"""
import atexit
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TEMP = tempfile.mkdtemp(prefix='roamwell-test-')
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(TEMP, 'test.db').replace('\\', '/')
for name in ('FLASK_ENV', 'SECRET_KEY', 'GEMINI_API_KEY', 'VAPI_WEBHOOK_SECRET', 'SUPERADMIN_PASSWORD'):
    os.environ.pop(name, None)

from werkzeug.security import check_password_hash, generate_password_hash  # noqa: E402

import app as roamwell  # noqa: E402
import booking_service  # noqa: E402
from booking_service import BookingError  # noqa: E402
from models import (db, Booking, Complaint, Hotel, Notification, RoomType, SavedTrip, User,  # noqa: E402
                    Vehicle, VehicleBooking, VehicleRental)

app = roamwell.app
app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
app.static_folder = os.path.join(TEMP, 'static')
PASSWORD = 'test-pass-123'
START = date.today() + timedelta(days=10)


def remove_temp():
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    shutil.rmtree(TEMP, ignore_errors=True)


atexit.register(remove_temp)  # after every test module has finished


def day(offset):
    return START + timedelta(days=offset)


class RoamwellTest(unittest.TestCase):
    def setUp(self):
        roamwell._rate_hits.clear()
        with app.app_context():
            db.drop_all()
            db.create_all()
        roamwell.init_db()
        with app.app_context():
            users = {}
            for name, role in [('traveler', 'user'), ('other', 'user'), ('host', 'hotel'), ('renter', 'vehicle_rental')]:
                users[name] = User(username=name, email=f'{name}@example.com', first_name=name.title(),
                                   last_name='Test', role=role, profile_completed=True,
                                   password_hash=generate_password_hash(PASSWORD))
                db.session.add(users[name])
            db.session.flush()

            def hotel(name, approved, rooms):
                item = Hotel(name=name, address='1 Road', city='Kochi', state='Kerala', country='India',
                             phone='1', email='stay@example.com', price_per_night=100, total_rooms=rooms,
                             available_rooms=rooms, is_approved=approved, owner_id=users['host'].id)
                db.session.add(item)
                db.session.flush()
                return item

            typed, plain, hidden = hotel('Typed', True, 2), hotel('Plain', True, 2), hotel('Hidden', False, 2)
            room = RoomType(hotel_id=typed.id, name='Double', price_per_night=120, total_rooms=2, max_occupancy=2)
            company = VehicleRental(name='Wheels', address='1 Road', city='Kochi', state='Kerala', country='India',
                                    phone='1', email='cars@example.com', is_approved=True,
                                    owner_id=users['renter'].id)
            db.session.add_all([room, company])
            db.session.flush()
            car = Vehicle(rental_company_id=company.id, make='Maruti', model='Swift', year=2024,
                          vehicle_type='hatchback', transmission='manual', fuel_type='petrol',
                          seating_capacity=5, price_per_day=50, total_vehicles=1, available_vehicles=1)
            db.session.add(car)
            db.session.commit()
            self.ids = dict(typed=typed.id, plain=plain.id, hidden=hidden.id, room=room.id,
                            company=company.id, car=car.id,
                            **{name: user.id for name, user in users.items()})

    # ----- helpers -----
    def client(self, username=None, password=PASSWORD):
        roamwell._rate_hits.clear()
        client = app.test_client()
        if username:
            response = client.post('/login', data={'username': username, 'password': password})
            self.assertEqual(response.status_code, 302, f'{username} could not sign in')
        return client

    def stay(self, client, first=0, last=3, rooms=1, guests=2, **extra):
        data = dict(check_in=day(first).isoformat(), check_out=day(last).isoformat(),
                    rooms=rooms, guests=guests, **extra)
        return client.post(f"/book-room/{self.ids['room']}", data=data)

    def rent(self, client, first=0, last=3):
        return client.post(f"/book-vehicle/{self.ids['car']}", data=dict(
            pickup_date=day(first).isoformat(), return_date=day(last).isoformat(), pickup_time='10:00',
            return_time='18:00', pickup_location='Airport', return_location='Airport',
            drivers_license='KL-TEST', drivers_license_expiry=day(400).isoformat()))

    def count(self, model, **filters):
        with app.app_context():
            return model.query.filter_by(**filters).count()

    def first(self, model):
        with app.app_context():
            return model.query.order_by(model.id).first()


class BookingTests(RoamwellTest):
    def test_request_is_pending_priced_by_server_and_owner_is_told(self):
        self.stay(self.client('traveler'), total_amount=1)
        booking = self.first(Booking)
        self.assertEqual((booking.status, booking.total_amount), ('pending', 360))
        self.assertEqual(self.count(Notification, user_id=self.ids['host']), 1)

    def test_cannot_take_more_rooms_than_exist(self):
        client = self.client('traveler')
        self.stay(client, rooms=2, guests=4)
        self.stay(client, first=1, last=2)
        self.assertEqual(self.count(Booking), 1)

    def test_back_to_back_stays_leave_room_for_a_longer_one(self):
        client = self.client('traveler')
        self.stay(client, 0, 2)
        self.stay(client, 2, 4)
        self.stay(client, 0, 4)  # only one of the earlier two is staying on any night
        self.assertEqual(self.count(Booking), 3)

    def test_last_room_cannot_be_booked_twice_at_once(self):
        results = []
        barrier = threading.Barrier(4)

        def attempt():
            with app.test_request_context():
                user = db.session.get(User, self.ids['traveler'])
                hotel = db.session.get(Hotel, self.ids['typed'])
                room = db.session.get(RoomType, self.ids['room'])
                barrier.wait()
                try:
                    booking_service.book_stay(user, hotel, day(0), day(2), 2, 4, room_type=room)
                    results.append('booked')
                except BookingError:
                    results.append('refused')

        threads = [threading.Thread(target=attempt) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ['booked', 'refused', 'refused', 'refused'])
        self.assertEqual(self.count(Booking), 1)

    def test_property_with_room_types_is_booked_by_room(self):
        response = self.client('traveler').get(f"/book/{self.ids['typed']}")
        self.assertIn('#room-types', response.location)

    def test_property_without_room_types_is_also_pending(self):
        self.client('traveler').post(f"/book/{self.ids['plain']}", data=dict(
            check_in=day(0).isoformat(), check_out=day(2).isoformat(), rooms=1, guests=2))
        self.assertEqual(self.first(Booking).status, 'pending')

    def test_vehicle_cannot_be_double_booked(self):
        client = self.client('traveler')
        self.rent(client)
        self.rent(client, 1, 2)
        self.assertEqual(self.count(VehicleBooking), 1)
        self.assertEqual(self.first(VehicleBooking).total_amount, 150)

    def test_past_and_very_long_stays_are_refused(self):
        client = self.client('traveler')
        self.stay(client, first=-30, last=-28)
        self.stay(client, first=0, last=200)
        self.assertEqual(self.count(Booking), 0)


class SearchTests(RoamwellTest):
    def search(self, path='/hotels', **query):
        response = self.client().get(path, query_string=query)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def listed(self, **query):
        page = self.search(**query)
        return {name for name in ('typed', 'plain', 'hidden')
                if f'class="stay-image" href="/hotel/{self.ids[name]}' in page}

    def dates(self, first=0, last=3):
        return dict(check_in=day(first).isoformat(), check_out=day(last).isoformat())

    def fill_typed(self):
        self.stay(self.client('traveler'), rooms=2, guests=4)

    def test_full_stays_are_left_out_only_for_those_nights(self):
        self.fill_typed()
        self.assertEqual(self.listed(**self.dates(1, 2)), {'plain'})
        self.assertEqual(self.listed(**self.dates(3, 5)), {'typed', 'plain'})  # starts as the others leave
        self.assertEqual(self.listed(), {'typed', 'plain'})

    def test_party_must_fit(self):
        self.assertEqual(self.listed(guests=4), {'typed', 'plain'})
        self.assertEqual(self.listed(guests=5), {'plain'})  # would need three doubles, there are two
        self.assertEqual(self.listed(rooms=3), set())

    def test_total_and_price_filter_use_the_offered_room(self):
        page = self.search(guests=2, **self.dates())
        self.assertIn('₹360 <small>for 3 nights', page)
        self.assertIn('1 × Double', page)
        self.assertIn(f"/hotel/{self.ids['typed']}?check_in={day(0).isoformat()}", page)
        # The double costs 120 although the listing says from 100.
        self.assertEqual(self.listed(max_price=110, **self.dates()), {'plain'})

    def test_unusable_dates_explain_themselves(self):
        for query, message in [(dict(check_in=day(0).isoformat()), 'Choose both'),
                               (dict(check_in='2020-01-01', check_out='2020-01-03'), 'cannot be in the past'),
                               (dict(check_in='soon', check_out='later'), 'YYYY-MM-DD')]:
            page = self.search(**query)
            self.assertIn(message, page)
            self.assertIn('not filtered by date', page)
        self.assertEqual(self.listed(check_in='soon', check_out='later'), {'typed', 'plain'})

    def test_stay_page_shows_what_is_free_and_carries_the_search_on(self):
        path = f"/hotel/{self.ids['typed']}"
        page = self.search(path, guests=3, **self.dates())
        self.assertIn('Book 2 rooms, ₹720', page)
        self.assertIn(f"/book-room/{self.ids['room']}?check_in={day(0).isoformat()}", page)
        self.fill_typed()
        page = self.search(path, **self.dates())
        self.assertIn('Not available for your search', page)
        self.assertNotIn(f"/book-room/{self.ids['room']}", page)

    def test_home_offers_the_fields(self):
        page = self.search('/')
        for name in ('check_in', 'check_out', 'guests', 'rooms'):
            self.assertIn(f'name="{name}"', page)


class StatusTests(RoamwellTest):
    def setUp(self):
        super().setUp()
        self.traveler = self.client('traveler')
        self.stay(self.traveler)
        self.booking = self.first(Booking).id
        self.host = self.client('host')

    def status(self):
        return self.first(Booking).status

    def test_accept_tells_the_traveler(self):
        self.host.post(f'/hotel/booking/{self.booking}/accept')
        self.assertEqual(self.status(), 'confirmed')
        self.assertEqual(self.count(Notification, user_id=self.ids['traveler']), 1)

    def test_cancelled_booking_cannot_be_revived(self):
        self.traveler.post(f'/cancel_booking/{self.booking}')
        self.host.post(f'/hotel/booking/{self.booking}/accept')
        self.host.post(f'/hotel/booking/{self.booking}/complete')
        self.assertEqual(self.status(), 'cancelled')

    def test_future_stay_cannot_be_completed(self):
        self.host.post(f'/hotel/booking/{self.booking}/accept')
        self.host.post(f'/hotel/booking/{self.booking}/complete')
        self.assertEqual(self.status(), 'confirmed')

    def test_only_the_owner_can_decide(self):
        self.client('other').post(f'/hotel/booking/{self.booking}/accept')
        self.assertEqual(self.status(), 'pending')

    def test_rental_partner_can_decline(self):
        self.rent(self.traveler)
        self.client('renter').post(f'/vehicle-rental/booking/{self.first(VehicleBooking).id}/reject')
        self.assertEqual(self.first(VehicleBooking).status, 'cancelled')


class ChannelTests(RoamwellTest):
    def chatbot(self, client, **changes):
        data = dict(hotel_id=self.ids['typed'], room_type_id=self.ids['room'], guests=2, rooms=1,
                    check_in=day(0).isoformat(), check_out=day(3).isoformat(), total_amount=1)
        data.update(changes)
        return client.post('/api/chatbot/create-hotel-booking', json=data)

    def test_chatbot_prices_and_validates(self):
        client = self.client('traveler')
        response = self.chatbot(client)
        self.assertEqual((response.status_code, response.json['total_amount']), (200, 360))
        self.assertEqual(self.chatbot(client, rooms=2, guests=4).status_code, 400)
        self.assertEqual(self.chatbot(client, hotel_id=self.ids['hidden']).status_code, 404)
        self.assertEqual(self.chatbot(client, guests=9).status_code, 400)
        self.assertEqual(self.chatbot(client, rooms='x').status_code, 400)
        self.assertEqual(self.chatbot(client, check_in='2020-01-01').status_code, 400)

    def test_chatbot_lists_only_approved(self):
        names = [h['name'] for h in self.client().get('/api/chatbot/hotels?location=Kochi').json['hotels']]
        self.assertEqual(sorted(names), ['Plain', 'Typed'])

    def test_voice_webhook_needs_secret_and_sends_requests(self):
        client = self.client()
        booking = dict(action='create_hotel_booking', username='traveler', hotel_name='Typed',
                       check_in=day(0).isoformat(), check_out=day(2).isoformat())
        self.assertEqual(client.post('/api/vapi/webhook', json=booking).status_code, 503)
        os.environ['VAPI_WEBHOOK_SECRET'] = 'test-secret'
        self.addCleanup(os.environ.pop, 'VAPI_WEBHOOK_SECRET', None)
        self.assertEqual(client.post('/api/vapi/webhook', json=booking,
                                     headers={'X-VAPI-Secret': 'wrong'}).status_code, 401)
        response = client.post('/api/vapi/webhook', json=booking, headers={'X-VAPI-Secret': 'test-secret'})
        self.assertEqual(response.status_code, 200, response.get_data())
        saved = self.first(Booking)
        self.assertEqual((saved.status, saved.room_type_id), ('pending', self.ids['room']))


class AccountTests(RoamwellTest):
    def change(self, client, current=PASSWORD, new='brand-new-pass'):
        return client.post('/account/password', data=dict(
            current_password=current, new_password=new, confirm_password=new))

    def password_hash(self):
        with app.app_context():
            return db.session.get(User, self.ids['traveler']).password_hash

    def test_password_change_signs_out_other_devices(self):
        here, elsewhere = self.client('traveler'), self.client('traveler')
        self.change(here)
        self.assertTrue(check_password_hash(self.password_hash(), 'brand-new-pass'))
        self.assertEqual(here.get('/account').status_code, 200)
        self.assertEqual(elsewhere.get('/account').status_code, 302)

    def test_wrong_current_password_changes_nothing(self):
        self.change(self.client('traveler'), current='nope-nope')
        self.assertTrue(check_password_hash(self.password_hash(), PASSWORD))

    def test_cannot_take_another_email(self):
        self.client('traveler').post('/account', data=dict(
            first_name='A', last_name='B', email='other@example.com'))
        self.assertEqual(self.count(User, email='other@example.com'), 1)

    def test_published_guest_password_is_replaced(self):
        with app.app_context():
            guest = User.query.filter_by(username='vapi_guest').first()
            guest.password_hash = generate_password_hash('vapi_voice_booking')
            db.session.commit()
        roamwell.init_db()
        with app.app_context():
            guest = User.query.filter_by(username='vapi_guest').first()
            self.assertFalse(check_password_hash(guest.password_hash, 'vapi_voice_booking'))


class FeatureTests(RoamwellTest):
    def test_notifications_are_private(self):
        self.stay(self.client('traveler'))
        note = self.first(Notification).id
        self.assertEqual(self.client('other').post(f'/notifications/{note}/open').status_code, 404)
        host = self.client('host')
        self.assertIn('New booking request', host.get('/notifications').get_data(as_text=True))
        self.assertIn('/hotel/dashboard', host.post(f'/notifications/{note}/open').location)
        self.assertEqual(self.count(Notification, is_read=False), 0)

    def test_save_open_and_delete_itinerary(self):
        client = self.client('traveler')
        client.post('/itinerary-generator', data=dict(destination='Goa', days=2))
        client.post('/my-itineraries/save')
        trip = self.first(SavedTrip).id
        client.post('/itinerary-generator', data=dict(action='clear'))
        client.post(f'/my-itineraries/{trip}/open')
        self.assertIn('current-trip-plan', client.get('/itinerary-generator').get_data(as_text=True))
        self.assertEqual(self.client('other').post(f'/my-itineraries/{trip}/delete').status_code, 404)
        client.post(f'/my-itineraries/{trip}/delete')
        self.assertEqual(self.count(SavedTrip), 0)

    def test_calendar_download(self):
        client = self.client('traveler')
        self.stay(client)
        booking = self.first(Booking).id
        response = client.get(f'/booking/{booking}/calendar.ics')
        text = response.get_data(as_text=True)
        self.assertEqual(response.mimetype, 'text/calendar')
        self.assertIn(f'DTSTART;VALUE=DATE:{day(0):%Y%m%d}', text)
        self.assertIn('awaiting confirmation', text)
        self.assertEqual(self.client('other').get(f'/booking/{booking}/calendar.ics').status_code, 404)
        client.post(f'/cancel_booking/{booking}')
        self.assertEqual(client.get(f'/booking/{booking}/calendar.ics').status_code, 404)


class SafetyTests(RoamwellTest):
    def vehicle_form(self, **changes):
        data = dict(make='A', model='B', year='2024', vehicle_type='suv', transmission='manual',
                    fuel_type='petrol', seating_capacity='4', price_per_day='10', total_vehicles='1')
        data.update(changes)
        return data

    def test_bad_partner_numbers_are_refused(self):
        client = self.client('renter')
        for changes in (dict(price_per_day='-5'), dict(price_per_day='nan'), dict(year='soon'),
                        dict(total_vehicles='')):
            response = client.post(f"/add-vehicle/{self.ids['company']}", data=self.vehicle_form(**changes))
            self.assertEqual(response.status_code, 302, changes)
        self.assertEqual(self.count(Vehicle), 1)

    def test_only_real_images_are_saved(self):
        client = self.client('renter')
        url = f"/add-vehicle/{self.ids['company']}"
        client.post(url, data=self.vehicle_form(vehicle_image=(io.BytesIO(b'<script>'), 'x.png')))
        self.assertEqual(self.count(Vehicle), 1)
        png = b'\x89PNG\r\n\x1a\n' + b'0' * 20
        client.post(url, data=self.vehicle_form(vehicle_image=(io.BytesIO(png), '../../evil.png')))
        with app.app_context():
            path = json.loads(Vehicle.query.order_by(Vehicle.id.desc()).first().images)[0]
        self.assertRegex(path, r'^uploads/vehicles/vehicle_\d+_[0-9a-f]{16}\.png$')

    def test_listing_with_bookings_cannot_be_deleted(self):
        self.stay(self.client('traveler'))
        admin = self.client('superadmin', 'admin123')
        admin.post(f"/reject_hotel/{self.ids['typed']}")
        self.assertEqual(self.count(Hotel, id=self.ids['typed']), 1)
        admin.post(f"/reject_hotel/{self.ids['hidden']}")
        self.assertEqual(self.count(Hotel, id=self.ids['hidden']), 0)

    def test_reports_sort_by_urgency(self):
        with app.app_context():
            for level in ('medium', 'critical', 'low', 'high'):
                db.session.add(Complaint(title=level, description='d', complaint_type='safety',
                                         location='Goa', severity=level))
            db.session.commit()
        items = self.client().get('/api/complaints?sort=severity').json['complaints']
        self.assertEqual([item['severity'] for item in items], ['critical', 'high', 'medium', 'low'])

    def test_login_is_rate_limited(self):
        client = self.client()
        codes = [client.post('/login', data={'username': 'traveler', 'password': 'bad'}).status_code
                 for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [302])

    def test_every_page_loads_for_every_role(self):
        traveler = self.client('traveler')
        self.stay(traveler)
        self.rent(traveler)
        traveler.post('/itinerary-generator', data=dict(destination='Goa', days=2))
        traveler.post('/my-itineraries/save')
        stay, rental = self.first(Booking).id, self.first(VehicleBooking).id
        i = self.ids
        urls = ['/', '/hotels', f"/hotel/{i['typed']}", f"/hotel/{i['plain']}", '/vehicle-rentals',
                f"/vehicle-rental/{i['company']}", f"/book-room/{i['room']}", f"/book/{i['plain']}",
                f"/book-vehicle/{i['car']}", '/user/dashboard', '/manage-bookings', '/manage-vehicle-bookings',
                '/wishlist', '/itinerary-generator', '/travel-tools', '/travel-tools/budget', '/translator',
                '/account', '/notifications', '/my-itineraries', f'/booking/confirmation/{stay}',
                f'/vehicle-booking-confirmation/{rental}', '/hotel/dashboard', f"/hotel/room-types/{i['typed']}",
                f"/hotel/add-room-type/{i['typed']}", f"/hotel/edit-room-type/{i['room']}",
                '/hotel/profile/view', '/hotel/profile/edit', '/vehicle-rental-dashboard',
                '/vehicle-rental-profile', '/edit-vehicle-rental-profile', '/view-vehicles',
                f"/add-vehicle/{i['company']}", f"/edit-vehicle/{i['car']}", '/superadmin/dashboard',
                '/admin/dashboard', '/admin/complaints']
        for client in (self.client(), traveler, self.client('host'), self.client('renter'),
                       self.client('superadmin', 'admin123')):
            for url in urls:
                with self.subTest(url=url):
                    self.assertLess(client.get(url).status_code, 500)


if __name__ == '__main__':
    unittest.main()
