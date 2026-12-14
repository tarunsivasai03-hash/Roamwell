"""Photos, partner calendar, cancellation terms, reviews, earnings, accounts, trips, and email."""
import io
import os
import re
import unittest
from datetime import date, timedelta
from unittest import mock

from test_app import PASSWORD, RoamwellTest, app, day, roamwell

import mailer
from models import (db, Booking, DateBlock, Hotel, ListingPhoto, Notification, Review, ReviewReply,
                    Suspension, Trip, TripItem, User, Vehicle, VehicleBooking, VehicleReview)

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 20


def soon(offset):
    return date.today() + timedelta(days=offset)


class PhotoTests(RoamwellTest):
    def upload(self, client, *files, listing=None):
        return client.post(f"/partner/hotel/{listing or self.ids['typed']}/photos",
                           data={'photos': [(io.BytesIO(content), name) for content, name in files]})

    def test_owner_adds_and_removes_photos(self):
        host = self.client('host')
        self.upload(host, (PNG, 'a.png'), (PNG, 'b.png'))
        self.assertEqual(self.count(ListingPhoto), 2)
        photo = self.first(ListingPhoto)
        page = self.client().get(f"/hotel/{self.ids['typed']}").get_data(as_text=True)
        self.assertIn(photo.path, page)
        host.post(f'/partner/photos/{photo.id}/delete')
        self.assertEqual(self.count(ListingPhoto), 1)
        self.assertFalse(os.path.exists(os.path.join(app.static_folder, photo.path)))

    def test_one_bad_file_saves_nothing(self):
        self.upload(self.client('host'), (PNG, 'a.png'), (b'<script>', 'b.png'))
        self.assertEqual(self.count(ListingPhoto), 0)

    def test_only_the_owner(self):
        self.assertEqual(self.upload(self.client('renter'), (PNG, 'a.png')).status_code, 403)
        self.assertEqual(self.upload(self.client('traveler'), (PNG, 'a.png')).status_code, 403)

    def test_photo_limit(self):
        self.upload(self.client('host'), *[(PNG, f'{n}.png') for n in range(11)])
        self.assertEqual(self.count(ListingPhoto), 0)


class CalendarTests(RoamwellTest):
    def block(self, client, kind='hotel', listing=None, **data):
        values = dict(start_date=day(0).isoformat(), end_date=day(3).isoformat(), units=2,
                      room_type_id=self.ids['room'])
        values.update(data)
        return client.post(f"/partner/{kind}/{listing or self.ids['typed']}/calendar", data=values)

    def test_blocked_rooms_cannot_be_booked_or_found(self):
        self.block(self.client('host'))
        traveler = self.client('traveler')
        self.stay(traveler, 1, 2)
        self.assertEqual(self.count(Booking), 0)
        page = self.client().get('/hotels', query_string=dict(
            check_in=day(1).isoformat(), check_out=day(2).isoformat())).get_data(as_text=True)
        self.assertNotIn(f'class="stay-image" href="/hotel/{self.ids["typed"]}', page)
        self.stay(traveler, 3, 5)  # the blocked rooms are free again that day
        self.assertEqual(self.count(Booking), 1)

    def test_blocked_vehicle_and_reopening(self):
        renter = self.client('renter')
        self.block(renter, 'vehicle', self.ids['car'], units=1, room_type_id='')
        traveler = self.client('traveler')
        self.rent(traveler)
        self.assertEqual(self.count(VehicleBooking), 0)
        renter.post(f'/partner/blocks/{self.first(DateBlock).id}/delete')
        self.rent(traveler)
        self.assertEqual(self.count(VehicleBooking), 1)

    def test_calendar_shows_counts_to_the_owner_only(self):
        host = self.client('host')
        self.block(host, units=1)
        url = f"/partner/hotel/{self.ids['typed']}/calendar?from={day(0).isoformat()}"
        page = host.get(url).get_data(as_text=True)
        self.assertIn('1 blocked', page)
        self.assertIn('1 free', page)
        self.assertEqual(self.client('renter').get(url).status_code, 403)

    def test_cannot_block_more_than_exists(self):
        self.block(self.client('host'), units=9)
        self.assertEqual(self.count(DateBlock), 0)


class CancellationTests(RoamwellTest):
    def policy(self, days):
        self.client('host').post(f"/partner/hotel/{self.ids['typed']}/policy", data={'days_before': days})

    def book_and_confirm(self):
        traveler = self.client('traveler')
        self.stay(traveler)  # starts in ten days
        booking = self.first(Booking).id
        self.client('host').post(f'/hotel/booking/{booking}/accept')
        return traveler, booking

    def test_strict_policy_blocks_late_cancellation(self):
        self.policy(14)
        traveler, booking = self.book_and_confirm()
        traveler.post(f'/cancel_booking/{booking}')
        self.assertEqual(self.first(Booking).status, 'confirmed')
        page = traveler.get('/manage-bookings').get_data(as_text=True)
        self.assertNotIn(f'/cancel_booking/{booking}', page)

    def test_terms_are_fixed_at_booking_time(self):
        self.policy(7)
        traveler, booking = self.book_and_confirm()
        self.policy(30)
        traveler.post(f'/cancel_booking/{booking}')
        self.assertEqual(self.first(Booking).status, 'cancelled')

    def test_pending_requests_can_still_be_withdrawn(self):
        self.policy(30)
        traveler = self.client('traveler')
        self.stay(traveler)
        traveler.post(f'/cancel_booking/{self.first(Booking).id}')
        self.assertEqual(self.first(Booking).status, 'cancelled')


class ReviewAndEarningsTests(RoamwellTest):
    def add_reviews(self):
        with app.app_context():
            db.session.add(Review(user_id=self.ids['traveler'], hotel_id=self.ids['typed'], rating=4,
                                  comment='Quiet', is_verified=True))
            db.session.add(VehicleReview(user_id=self.ids['traveler'], rental_company_id=self.ids['company'],
                                         vehicle_id=self.ids['car'], rating=5, comment='Clean',
                                         is_verified=True))
            db.session.commit()

    def test_owner_replies_and_traveler_is_told(self):
        self.add_reviews()
        review = self.first(Review).id
        self.client('host').post(f'/reviews/hotel/{review}/reply', data={'reply': 'Thank you!'})
        self.assertIn('Thank you!', self.client().get(f"/hotel/{self.ids['typed']}").get_data(as_text=True))
        self.assertEqual(self.count(Notification, user_id=self.ids['traveler']), 1)
        self.assertEqual(self.client('renter').post(f'/reviews/hotel/{review}/reply',
                                                    data={'reply': 'x'}).status_code, 403)
        self.client('host').post(f'/reviews/hotel/{review}/reply', data={'reply': ''})
        self.assertEqual(self.count(ReviewReply), 0)

    def test_rental_reviews_are_shown_with_replies(self):
        self.add_reviews()
        review = self.first(VehicleReview).id
        self.client('renter').post(f'/reviews/vehicle/{review}/reply', data={'reply': 'Drive again'})
        page = self.client().get(f"/vehicle-rental/{self.ids['company']}").get_data(as_text=True)
        self.assertIn('Clean', page)
        self.assertIn('Drive again', page)

    def test_earnings_add_up(self):
        traveler = self.client('traveler')
        self.stay(traveler)
        host = self.client('host')
        page = host.get('/partner/earnings').get_data(as_text=True)
        self.assertIn(f'{day(0):%b %Y}', page)
        self.assertIn('₹360', page)
        self.assertEqual(traveler.get('/partner/earnings').status_code, 403)


class AccountAdminTests(RoamwellTest):
    def admin(self):
        return self.client('superadmin', 'admin123')

    def suspend(self, name):
        return self.admin().post(f'/superadmin/users/{self.ids[name]}/suspend', data={'reason': 'Spam'})

    def test_suspending_a_partner_hides_listings_and_restoring_brings_them_back(self):
        traveler = self.client('traveler')
        self.stay(traveler)
        host = self.client('host')
        self.suspend('host')
        self.assertEqual(self.count(Hotel, is_approved=True), 0)
        self.assertEqual(host.get('/hotel/dashboard').status_code, 302)  # signed out
        response = self.client().post('/login', data={'username': 'host', 'password': PASSWORD})
        self.assertIn('suspended', response.get_data(as_text=True))
        self.assertGreaterEqual(self.count(Notification, user_id=self.ids['traveler']), 1)
        pending = self.admin().get('/superadmin/dashboard').get_data(as_text=True)
        self.assertNotIn(f"/approve_hotel/{self.ids['typed']}", pending)
        self.admin().post(f"/superadmin/users/{self.ids['host']}/restore")
        self.assertEqual(self.count(Hotel, is_approved=True), 2)  # the unapproved one stays unapproved
        self.assertEqual(self.count(Suspension), 0)

    def test_suspended_traveler_cannot_book_by_voice(self):
        self.suspend('traveler')
        os.environ['VAPI_WEBHOOK_SECRET'] = 's'
        self.addCleanup(os.environ.pop, 'VAPI_WEBHOOK_SECRET', None)
        response = self.client().post('/api/vapi/webhook', headers={'X-VAPI-Secret': 's'}, json=dict(
            action='create_hotel_booking', username='traveler', hotel_name='Plain',
            check_in=day(0).isoformat(), check_out=day(1).isoformat()))
        self.assertEqual(response.status_code, 404)

    def test_only_the_superadmin_manages_accounts(self):
        self.assertEqual(self.client('host').get('/superadmin/users').status_code, 403)
        page = self.admin().get('/superadmin/users?q=traveler').get_data(as_text=True)
        self.assertIn('traveler@example.com', page)
        self.assertNotIn('host@example.com', page)


class TripTests(RoamwellTest):
    def test_build_a_trip(self):
        traveler = self.client('traveler')
        self.stay(traveler)
        self.rent(traveler)
        traveler.post('/trips', data={'name': 'Kerala'})
        trip = self.first(Trip).id
        for item in (f'stay:{self.first(Booking).id}', f'rental:{self.first(VehicleBooking).id}'):
            traveler.post(f'/trips/{trip}/add', data={'item': item})
        page = traveler.get(f'/trips/{trip}').get_data(as_text=True)
        self.assertIn('Typed', page)
        self.assertIn('Maruti Swift', page)
        self.assertIn('₹510', page)
        traveler.post(f'/trips/{trip}/delete')
        self.assertEqual((self.count(Trip), self.count(TripItem), self.count(Booking)), (0, 0, 1))

    def test_trips_are_private(self):
        traveler, other = self.client('traveler'), self.client('other')
        self.stay(traveler)
        traveler.post('/trips', data={'name': 'Mine'})
        other.post('/trips', data={'name': 'Theirs'})
        mine, theirs = self.first(Trip).id, self.first(Trip).id + 1
        self.assertEqual(other.get(f'/trips/{mine}').status_code, 404)
        response = other.post(f'/trips/{theirs}/add', data={'item': f'stay:{self.first(Booking).id}'})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client('host').get('/trips').status_code, 403)


class MailTests(RoamwellTest):
    def setUp(self):
        super().setUp()
        self.sent = []
        patches = [mock.patch.dict(os.environ, {'MAIL_SERVER': 'mail.invalid', 'PUBLIC_URL': 'https://trips.example'}),
                   mock.patch.object(mailer, 'send', lambda *message: self.sent.append(message))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def reset_link(self):
        self.client().post('/forgot-password', data={'email': 'TRAVELER@example.com'})
        return re.search(r'https://trips\.example(/reset-password/\S+)', self.sent[-1][2]).group(1)

    def test_reset_link_works_once(self):
        link = self.reset_link()
        client = self.client()
        client.post(link, data={'new_password': 'fresh-pass-1', 'confirm_password': 'fresh-pass-1'})
        self.client('traveler', 'fresh-pass-1')
        response = client.get(link)
        self.assertEqual(response.status_code, 302)
        self.assertIn('forgot-password', response.location)

    def test_unknown_address_gets_the_same_answer_and_no_mail(self):
        response = self.client().post('/forgot-password', data={'email': 'nobody@example.com'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.sent, [])

    def test_booking_updates_are_emailed_after_saving(self):
        self.stay(self.client('traveler'))
        self.assertEqual([message[0] for message in self.sent], ['host@example.com'])
        self.assertIn('https://trips.example/hotel/dashboard', self.sent[0][2])
        self.stay(self.client('traveler'), rooms=9, guests=18)  # refused, so nothing is sent
        self.assertEqual(len(self.sent), 1)


class NoMailTests(RoamwellTest):
    def test_forgot_page_says_reset_is_not_set_up(self):
        with mock.patch.dict(os.environ, {'MAIL_SERVER': ''}):
            page = self.client().get('/forgot-password').get_data(as_text=True)
        self.assertIn('not set up', page)


class NewPagesTests(RoamwellTest):
    def test_new_pages_load(self):
        traveler = self.client('traveler')
        self.stay(traveler)
        self.rent(traveler)
        traveler.post('/trips', data={'name': 'T'})
        i = self.ids
        pages = {
            traveler: ['/trips', '/trips/1', '/booking/confirmation/1', '/vehicle-booking-confirmation/1',
                       '/manage-bookings', '/manage-vehicle-bookings', f"/book-room/{i['room']}",
                       f"/book/{i['plain']}", f"/book-vehicle/{i['car']}"],
            self.client('host'): [f"/partner/hotel/{i['typed']}/{page}" for page in ('photos', 'calendar', 'policy')]
                + [f"/partner/hotel/{i['plain']}/calendar", '/partner/earnings', '/hotel/dashboard'],
            self.client('renter'): [f"/partner/vehicle/{i['car']}/photos", f"/partner/vehicle/{i['car']}/calendar",
                                    f"/partner/rental/{i['company']}/policy", '/partner/earnings',
                                    '/vehicle-rental-dashboard', '/view-vehicles'],
            self.client('superadmin', 'admin123'): ['/superadmin/users', '/superadmin/dashboard'],
            self.client(): ['/login', '/forgot-password'],
        }
        for client, urls in pages.items():
            for url in urls:
                with self.subTest(url=url):
                    self.assertEqual(client.get(url).status_code, 200)


if __name__ == '__main__':
    unittest.main()
