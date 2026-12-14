# Roamwell

A travel booking platform built with Flask. Travelers find stays and car rentals and plan their trips, partners manage their listings, and an administrator keeps the site in order.

![Roamwell home page](docs/screenshots/home.png)

Roamwell takes booking **requests**: the property or rental company confirms or declines each one. It does not process payments, so prices shown are estimates that travelers settle with the provider.

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [Tests](#tests)
- [Deploying](#deploying)
- [Upgrading an existing database](#upgrading-an-existing-database)
- [Voice booking API](#voice-booking-api)
- [Known limitations](#known-limitations)

## Features

### For travelers

- **Search by dates and guests.** Only stays with space for every night are listed, with the total for your dates.
- **Book stays and vehicles** from the website, the on-page assistant, or a voice assistant.
- **Manage bookings:** cancel within the listing's policy, add a booking to your calendar (.ics), and review completed stays and rentals.
- **Plan trips:** build a day-by-day outline, reorder stops, save it to your account, or share a read-only link that expires after seven days.
- **Group a journey:** put stays, car rentals, and an itinerary together in a named trip.
- **Stay informed:** in-app notifications when a request is confirmed, declined, or completed.
- Save favorite stays and compare up to three listings side by side.

### For hotel and rental partners

- Manage property or company details, room types, and vehicles.
- Add up to ten extra photos to a listing.
- See an availability calendar and take dates off sale.
- Choose how late a confirmed booking can be cancelled (1 to 30 days before). Each booking keeps the terms it was made under.
- Accept, decline, and complete requests.
- Reply to reviews and see booking estimates by month.

### For administrators

- The **superadmin** approves or rejects new listings, handles traveler reports, appoints administrators, and suspends or restores accounts.
- **Administrators** have an overview of approved stays and booking activity.

<details>
<summary><strong>Travel tools</strong> (15 small utilities)</summary>

| Tool | What it does | Notes |
| --- | --- | --- |
| Currency converter | Converts at a published reference rate | Uses Frankfurter |
| Weather forecast | Current conditions and five days ahead | Uses Open-Meteo |
| Time zone converter | Compares a local time across places | Browser time-zone data |
| Distance calculator | Straight-line distance between places | Geocoded with Open-Meteo; not road distance |
| Trip budget planner | Totals the costs you enter | Runs in the browser |
| Packing checklist | Items to pack | Saved in the browser |
| Expense tracker | Expenses and totals by currency | Saved in the browser |
| Flight information | Searches a flight number on FlightAware | Opens an external site |
| Documents checklist | Reminder list of travel documents | Saved in the browser |
| Emergency contacts | Your trusted contacts | Saved in the browser |
| Phrase translator | Translates and speaks phrases | Depends on external translation and speech services |
| Cost splitter | Splits an amount evenly | Runs in the browser |
| Insurance checklist | Common policy details to check | Not a quote or a policy |
| Visa information | Searches for entry guidance | Verify with the embassy |
| Unit converter | Common travel measurements | Runs in the browser |

Local food suggestions and destination guides are also included. Destination guides need a Gemini API key.

</details>

## Screenshots

**Search by dates and guests**

![Stay search results for chosen dates](docs/screenshots/search.png)

**A stay page with photos, availability, and reviews**

![Stay page showing room types and availability](docs/screenshots/stay.png)

The screenshots use sample data. Listings without a photo show a drawing.

## Quick start

You need Python 3.11 or 3.12.

**Windows PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SUPERADMIN_PASSWORD = "choose-a-strong-password"
python init_db.py
python app.py
```

**macOS or Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SUPERADMIN_PASSWORD="choose-a-strong-password"
python init_db.py
python app.py
```

Then open http://127.0.0.1:5000.

`init_db.py` creates the tables and the `superadmin` account. If `SUPERADMIN_PASSWORD` is not set during local development, that account gets the password `admin123`; never use this on a shared or public site.

### Try it out

A new install has no listings. To see a full booking:

1. Register a **Hotel partner** account, complete the property profile, and add a room type.
2. Sign in as `superadmin` and approve the property.
3. Register a **Traveler** account, search for the stay, and request a room.
4. Sign back in as the partner and confirm the request.

Car rentals work the same way with a **Vehicle rental partner** account and at least one vehicle.

## Configuration

Set these as environment variables. Keep secrets out of source control.

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Signs sessions and links. **Required in production.** |
| `FLASK_ENV` | Set to `production` for secure cookies and to require the secrets above. |
| `DATABASE_URL` | SQLAlchemy connection string. Default: SQLite at `instance/tourism.db`. |
| `SUPERADMIN_PASSWORD` | Password for the superadmin when it is first created. Changing it later has no effect. |
| `PUBLIC_URL` | The site's address, used in email links. Required for email in production. |
| `MAIL_SERVER` | SMTP server. Without it, no email is sent and password reset is off. |
| `MAIL_PORT` | SMTP port. Default: 587. |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | SMTP sign-in, if required. |
| `MAIL_FROM` | Sender address. |
| `MAIL_USE_TLS` | STARTTLS is on unless set to `0`. |
| `VAPI_WEBHOOK_SECRET` | Turns on [voice booking](#voice-booking-api). |
| `GEMINI_API_KEY` | Turns on AI destination guides. |
| `OPENROUTESERVICE_API_KEY` | Turns on address lookup in the vehicle booking form. |
| `BOOTSTRAP_KEY` | Protects `POST /api/bootstrap-superadmin`; send it as the `X-Bootstrap-Key` header. |
| `FLASK_DEBUG` | Set to `1` only on your own machine. |

## Project layout

| File | Contents |
| --- | --- |
| `app.py` | Application setup and most routes |
| `models.py` | Database tables (SQLAlchemy) |
| `booking_service.py` | Availability, prices, booking status, cancellation terms, notifications |
| `features.py` | Accounts, password reset, notifications, saved itineraries, calendar files |
| `partner.py` | Photos, availability calendar, policies, review replies, earnings |
| `journeys.py` | Trip pages |
| `admin_users.py` | Account search and suspension |
| `security.py`, `validation.py` | Rate limits, password checks, form checks |
| `uploads.py`, `mailer.py`, `trips.py` | Image uploads, email, itinerary format |
| `templates/`, `static/` | Jinja pages, styles, scripts, and drawings |
| `tests/` | Automated tests |

The front end is server-rendered with Jinja, Bootstrap, and plain JavaScript. There is no build step.

<details>
<summary><strong>Main routes</strong></summary>

| Area | Routes |
| --- | --- |
| Information | `/`, `/about`, `/contact`, `/help-center`, `/guides`, `/terms`, `/privacy` |
| Account | `/register`, `/login`, `/logout`, `/account`, `/notifications`, `/forgot-password`, `/reset-password/<token>` |
| Discovery | `/hotels`, `/hotel/<id>`, `/vehicle-rentals`, `/vehicle-rental/<id>` |
| Booking | `/book/<hotel_id>`, `/book-room/<room_type_id>`, `/book-vehicle/<vehicle_id>` |
| Traveler | `/user/dashboard`, `/manage-bookings`, `/manage-vehicle-bookings`, `/wishlist`, `/trips`, `/my-itineraries` |
| Planning | `/itinerary-generator`, `/itinerary/share/<token>`, `/travel-tools`, `/travel-tools/<tool>`, `/translator`, `/food-recommendations`, `/location-blog` |
| Hotel partner | `/hotel/dashboard`, `/hotel/profile/view`, `/hotel/profile/edit`, `/hotel/room-types/<hotel_id>` |
| Rental partner | `/vehicle-rental-dashboard`, `/vehicle-rental-profile`, `/view-vehicles` |
| Partner tools | `/partner/<kind>/<id>/photos`, `/partner/<kind>/<id>/calendar`, `/partner/<kind>/<id>/policy`, `/partner/earnings` |
| Administration | `/admin/dashboard`, `/admin/complaints`, `/superadmin/dashboard`, `/superadmin/users` |
| Calendar files | `/booking/<id>/calendar.ics`, `/vehicle-booking/<id>/calendar.ics` |
| API | Availability, chat booking, translation, food, guides, complaints, geocoding, and voice endpoints under `/api` |

</details>

## Tests

```bash
python -m unittest discover tests
```

The tests use a temporary database and upload folder, never your own data. They cover booking rules (including two people booking the last room at once), permissions, the chat and voice channels, partner and admin tools, password reset, and page loading for each role.

## Deploying

1. Set `FLASK_ENV=production`, `SECRET_KEY`, and `SUPERADMIN_PASSWORD`.
2. Run `python init_db.py` once against the production database.
3. Serve with a WSGI server, for example `gunicorn app:app` on Linux, behind HTTPS.

Also check:

- **Rate limits** on login, translation, speech, guides, and complaints are counted in memory, per server process. Behind a reverse proxy, pass through the real client address, or all visitors share one limit.
- **Uploads** are stored in `static/uploads/`, so that folder needs to persist between deployments. JPG, PNG, GIF, and WebP are accepted, up to 5 MB per request.
- **Superadmin password:** if the account was ever created with the development default, change it under Account settings.
- **Old Gemini key:** a key embedded in an earlier version of the source was removed. Revoke it in the provider console if it was ever active.

## Upgrading an existing database

1. Back up the database.
2. Run `python init_db.py`. It adds any missing tables and replaces the old published password on the built-in `vapi_guest` account.
3. Sign in again. Sessions are now tied to the password, so older ones end.

`init_db.py` does **not** change existing tables. Very old databases may need these changes applied by hand:

- `vehicle_booking.quantity INTEGER NOT NULL DEFAULT 1`
- `user.password_hash` widened to 255 characters, if your database enforces column widths

Old plaintext passwords are converted to hashes the next time each user signs in.

## Voice booking API

`POST /api/vapi/webhook` lets a voice assistant search and request bookings. It is off (returns 503) until `VAPI_WEBHOOK_SECRET` is set. Send the secret as an `X-VAPI-Secret` header or a Bearer token.

| `action` | Fields |
| --- | --- |
| `ping` | none |
| `list_hotels` | `city` (optional) |
| `list_vehicles` | `city`, `vehicle_type` (both optional) |
| `create_hotel_booking` | `username`, `hotel_name`, `check_in`, `check_out`; optional `city`, `rooms`, `guests` |
| `create_vehicle_booking` | `username`, `vehicle_id`, `rental_company_id`, `pickup_date`, `return_date`; optional `num_vehicles` |
| `get_booking_status` | `booking_reference`, `type` (`hotel` or `vehicle`) |

Dates are `YYYY-MM-DD`.

```json
{
  "action": "create_hotel_booking",
  "username": "traveler1",
  "hotel_name": "Harbour House",
  "check_in": "2027-02-12",
  "check_out": "2027-02-15",
  "guests": 2
}
```

The secret allows requests on behalf of any traveler by username, so share it only with your voice service.

## Known limitations

- No online payments, map view, or live flight status.
- A group is placed in rooms of one type; room types are not mixed to fit a party.
- Car rentals are not filtered by date in search; availability is checked when booking.
- `list_vehicles` in the voice API does not return the IDs that `create_vehicle_booking` needs.
- No database migration tool is set up.
- Email, translation, and speech have not been verified against live providers.
- Development and testing used Python 3.11 with Flask 3.0 on SQLite, which differs from the pinned versions in [requirements.txt](requirements.txt).
