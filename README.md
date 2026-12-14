# Roamwell

Roamwell is a Flask travel platform for discovering stays and vehicle rentals, planning trips, managing bookings, and using practical travel tools.

## What the app does

### Discover and book

- Search and filter approved hotels and vehicle rentals.
- Compare up to three options in the current browser.
- View hotel, room type, rental company, and vehicle details.
- Save hotels to an account wishlist.
- Check room or vehicle availability when booking.
- Review bookings, cancel where allowed, and leave eligible reviews.
- Hotel bookings use the app's current confirmation flow. Vehicle bookings are requests that remain pending until the rental partner responds.

Roamwell does not process payments or issue refunds. Displayed totals are booking estimates; travelers arrange payment and refund terms with the property or rental company.

### Plan and save trips

- Build and edit a day-by-day trip outline.
- Adjust itinerary pace with Roam Rhythm, reorder stops, and save up to ten drafts on the current device.
- Add hotel stays to a trip outline.
- Create signed, read-only itinerary share links that expire after seven days. Anyone with a share link can view that itinerary, so do not include sensitive information.
- Saved itinerary drafts and utility data stay in the browser. The account wishlist is stored in the app database.

### Traveler, partner, and admin workspaces

- Traveler dashboards show account and booking activity.
- Hotel partners manage profiles, room types, inventory, and reservations.
- Vehicle rental partners manage company profiles, vehicles, and reservation requests.
- Administrators review listings and traveler complaints.
- Role checks protect the corresponding dashboards and actions.

### Travel tools

| Tool | What it does | Data and provider notes |
| --- | --- | --- |
| Currency converter | Converts using a published reference rate | Fetches a rate from Frankfurter; requires an internet connection |
| Weather forecast | Shows current conditions and a five-day forecast | Uses Open-Meteo geocoding and forecast services |
| Time zone converter | Compares a local time across destinations | Uses browser time-zone data |
| Distance calculator | Estimates straight-line distance between places | Geocodes places with Open-Meteo; this is not a road-distance estimate |
| Trip budget planner | Totals the costs entered by the traveler | Calculated in the browser |
| Packing checklist | Adds and checks packing items | Saved in the current browser |
| Travel expense tracker | Records trip expenses and totals by currency | Saved in the current browser |
| Flight information | Prepares a FlightAware search for a flight number | Opens an external site; Roamwell does not provide a live flight-status feed |
| Travel documents checklist | Keeps a custom document reminder list | Saved in the current browser; requirements vary by route and traveler |
| Emergency contacts | Saves trusted contacts for quick access | Saved in the current browser |
| Travel phrase translator | Translates phrases and can produce speech | Uses server-side translation and speech providers; availability depends on those providers |
| Trip cost splitter | Divides an amount evenly among travelers | Calculated in the browser |
| Insurance checklist | Helps review common policy details | Informational checklist, not an insurance quote or policy |
| Visa information | Prepares a web search for entry guidance | Verify requirements with the destination government or embassy |
| Unit converter | Converts common travel measurements | Calculated in the browser |

Food suggestions and destination guides are also available. AI-generated location guides require the optional Gemini configuration described below.

## Routes

| Area | Routes |
| --- | --- |
| Public information | /, /about, /contact, /help-center, /guides, /terms, /privacy |
| Account | /register, /login, /logout |
| Discovery | /hotels, /hotel/&lt;hotel_id&gt;, /vehicle-rentals, /vehicle-rental/&lt;rental_id&gt; |
| Traveler | /user/dashboard, /manage-bookings, /manage-vehicle-bookings, /wishlist, /itinerary-generator |
| Booking | /book/&lt;hotel_id&gt;, /book-room/&lt;room_type_id&gt;, /book-vehicle/&lt;vehicle_id&gt;, confirmations, availability, and cancellation routes |
| Itinerary sharing | /itinerary/share (create a link), /itinerary/share/&lt;token&gt; (view a shared trip) |
| Hotel partner | /complete-hotel-profile, /hotel/dashboard, /hotel/profile/view, /hotel/profile/edit, /hotel/room-types/&lt;hotel_id&gt; |
| Rental partner | /complete-vehicle-owner-profile, /vehicle-rental-dashboard, /vehicle-rental-profile, /view-vehicles |
| Administration | /admin/dashboard, /superadmin/dashboard, /admin/complaints |
| Travel tools | /travel-tools and /travel-tools/&lt;tool_slug&gt; |
| Guides and translation | /food-recommendations, /location-blog, /translator |
| API | Availability, chatbot booking, translation, food, location guide, complaints, reverse geocoding, and VAPI webhook endpoints under /api |

Travel tool slugs are currency, weather, time-zone, distance, budget, packing, expenses, flights, documents, emergency, phrases, splitter, insurance, visa, and units. The phrases page redirects to /translator.

The main application and route handlers are in app.py. SQLAlchemy models are in models.py. Jinja templates are in templates/. Shared styling is in static/css/style.css; browser behavior is in static/js/main.js, static/js/itinerary.js, and static/js/travel-tools.js. The Roamwell mark is static/roamwell-mark.svg. Drawings shown for stays without a photo are in static/art/.

## Run locally

Use Python 3.12, as specified in runtime.txt.

### Windows PowerShell

    python -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    $env:SUPERADMIN_PASSWORD = "choose-a-strong-local-password"
    python init_db.py
    python app.py

### macOS or Linux

    python3.12 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    export SUPERADMIN_PASSWORD="choose-a-strong-local-password"
    python init_db.py
    python app.py

Open http://127.0.0.1:5000.

If SUPERADMIN_PASSWORD is omitted in local development, database initialization creates the initial superadmin with the development password admin123. Set SUPERADMIN_PASSWORD before initializing a database you intend to share. Setting the variable later does not change a superadmin account that already exists; rotate that account's password before exposing the app.

init_db.py creates missing tables and required service accounts. It does not migrate existing tables. Review the migration notes below before pointing newer code at an older database.

## Configuration

Set secrets in the process or hosting environment. Do not commit them to source control.

| Variable | Purpose |
| --- | --- |
| SECRET_KEY | Flask session signing. Required when FLASK_ENV is production. |
| DATABASE_URL | SQLAlchemy connection string. Defaults to instance/tourism.db (SQLite). |
| FLASK_ENV | Set to production to require SECRET_KEY and SUPERADMIN_PASSWORD during first admin creation and to enable secure session cookies. |
| SUPERADMIN_PASSWORD | Password for a newly created initial superadmin. It does not update an existing account. |
| BOOTSTRAP_KEY | Protects POST /api/bootstrap-superadmin when configured; send it with the X-Bootstrap-Key header or supported form field. |
| OPENROUTESERVICE_API_KEY | Optional server-side address lookup on the vehicle booking form. |
| GEMINI_API_KEY | Enables AI location guide generation through the google-genai package. |
| VAPI_WEBHOOK_SECRET | Required for voice booking. Without it, POST /api/vapi/webhook returns 503. Send it as X-VAPI-Secret or a Bearer token. |

Currency and weather tools call their public providers from the browser and do not use these environment keys. Translation and speech use the installed provider libraries and may fail when those providers are unavailable.

## Production notes

- Configure FLASK_ENV=production, a unique SECRET_KEY, and SUPERADMIN_PASSWORD before initializing a production database.
- If the initial superadmin was created earlier with the development default, change that account's password before deployment; setting SUPERADMIN_PASSWORD does not rotate it.
- Run python init_db.py once against the intended database, then serve app:app with a production WSGI server such as Gunicorn.
- Configure HTTPS at the hosting layer. Keep FLASK_DEBUG unset or set to 0.
- Configure BOOTSTRAP_KEY before using the superadmin bootstrap endpoint in production.
- Login, translation, speech, location guide, and complaint requests are rate limited per client address. Counts are kept in memory for each server process; behind a reverse proxy, configure the real client address or all visitors share one limit.
- Image uploads must be JPG, PNG, GIF, or WebP, with a 5 MB request limit.
- /test-gemini is restricted to the superadmin.
- Run python init_db.py after upgrading to replace the old published password on an existing vapi_guest account.
- No payment gateway is connected. The app does not charge cards, settle payments, or issue refunds.
- A Gemini credential embedded in an earlier source version was removed. Rotate it in the provider console if it was ever active.

## Data and migration notes

- Passwords are stored as Werkzeug hashes. Existing plaintext password values are upgraded after a successful login. Databases with strict column-width enforcement may need user.password_hash widened to 255 characters.
- Existing databases created before vehicle booking quantities were added may need vehicle_booking.quantity INTEGER NOT NULL DEFAULT 1. Apply this through a reviewed migration before deploying code that uses the field.
- The app does not alter an existing schema when imported, and no migration runs automatically. Back up the database and apply reviewed migrations before deployment.
- Wishlist entries use the existing database table. Room inventory summaries are synchronized from active room types; this change does not add columns.
- Itinerary drafts, packing lists, expenses, document checklists, and emergency contacts are kept in browser storage. They are not synced between devices. Shared itinerary links contain signed itinerary data and are readable by anyone who has the link until it expires.

## Verification snapshot

Review performed on 2026-12-08:

- Inventoried 94 Flask route rules and smoke-checked 44 page URLs, including all 15 travel tools; no 404 or server errors were returned. Signed-out account and role pages redirected to sign-in as expected.
- Compiled all 66 Jinja templates without errors.
- Checked static/js/main.js, static/js/itinerary.js, and static/js/travel-tools.js with Node's syntax checker.
- A broad feature-flow sweep passed 102 checks and exposed one stale hotel price/inventory summary after room-type changes. The summary synchronization was fixed and its add, edit, delete, search, and booking calculations were verified against an isolated in-memory database.
- The browser could not reach the isolated preview server, so desktop and mobile visual review and live browser interaction checks remain unverified. Translation and speech provider responses were mocked; live provider behavior still needs review.

These were review checks, not a maintained automated test suite.
