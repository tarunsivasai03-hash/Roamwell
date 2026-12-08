/* Functional travel utilities. Live figures use named providers; private planning data stays in this browser. */
(function () {
    const one = (selector, root = document) => root.querySelector(selector);
    const all = (selector, root = document) => Array.from(root.querySelectorAll(selector));
    const resultBox = one('[data-tool-result]');
    const showResult = (message, type = 'info') => {
        if (!resultBox) return;
        resultBox.replaceChildren();
        resultBox.hidden = false;
        resultBox.className = `tool-result tool-result-${type}`;
        if (typeof message === 'string') resultBox.textContent = message;
        else resultBox.append(message);
    };
    const errorMessage = (error, fallback) => error instanceof Error && error.message ? error.message : fallback;
    const fetchJson = async url => {
        const response = await fetch(url, { headers: { Accept: 'application/json' } });
        if (!response.ok) throw new Error(`The provider returned an error (${response.status}). Please try again.`);
        return response.json();
    };
    const cityLookup = async city => {
        const url = new URL('https://geocoding-api.open-meteo.com/v1/search');
        url.search = new URLSearchParams({ name: city, count: '1', language: 'en', format: 'json' });
        const data = await fetchJson(url);
        if (!data.results?.length) throw new Error(`We couldn't find “${city}”. Try a nearby city name.`);
        return data.results[0];
    };
    const formatMoney = (amount, currency) => new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: 2 }).format(amount);

    const hubSearch = one('[data-tool-search]');
    if (hubSearch) {
        const cards = all('[data-tool-card]');
        const count = one('[data-tool-count]');
        const noResults = document.createElement('p');
        noResults.className = 'tool-no-results';
        noResults.textContent = 'No tools match that search. Try a shorter word.';
        noResults.hidden = true;
        cards[0]?.closest('.tool-directory-grid')?.parentElement?.after(noResults);
        hubSearch.addEventListener('input', () => {
            const query = hubSearch.value.trim().toLocaleLowerCase();
            let visible = 0;
            cards.forEach(card => {
                const match = card.dataset.toolSearchText.includes(query);
                card.hidden = !match;
                if (match) visible += 1;
            });
            all('.tool-category').forEach(section => { section.hidden = !section.querySelector('[data-tool-card]:not([hidden])'); });
            noResults.hidden = visible !== 0;
            if (count) count.textContent = `${visible} ${visible === 1 ? 'tool' : 'tools'}`;
        });
    }

    one('[data-currency-form]')?.addEventListener('submit', async event => {
        event.preventDefault();
        const form = event.currentTarget;
        const amount = Number(form.elements.amount.value);
        const from = form.elements.from.value;
        const to = form.elements.to.value;
        if (!(amount > 0)) return showResult('Enter an amount greater than zero.', 'error');
        if (from === to) return showResult(`${formatMoney(amount, to)} is the same amount in both currencies.`);
        showResult('Getting the latest published reference rate…');
        try {
            const rate = await fetchJson(`https://api.frankfurter.dev/v2/rate/${encodeURIComponent(from)}/${encodeURIComponent(to)}`);
            const output = document.createElement('div');
            output.innerHTML = `<span class="eyebrow">Reference conversion · ${rate.date}</span><strong class="tool-result-value">${formatMoney(amount * rate.rate, to)}</strong><span class="small-copy">1 ${from} = ${Number(rate.rate).toPrecision(6)} ${to}</span>`;
            showResult(output);
        } catch (error) { showResult(errorMessage(error, 'Could not load a reference rate. Check your connection and try again.'), 'error'); }
    });

    const weatherLabels = { 0: 'Clear sky', 1: 'Mainly clear', 2: 'Partly cloudy', 3: 'Overcast', 45: 'Fog', 48: 'Depositing rime fog', 51: 'Light drizzle', 53: 'Drizzle', 55: 'Dense drizzle', 61: 'Light rain', 63: 'Rain', 65: 'Heavy rain', 71: 'Light snow', 73: 'Snow', 75: 'Heavy snow', 80: 'Rain showers', 81: 'Rain showers', 82: 'Heavy rain showers', 95: 'Thunderstorm', 96: 'Thunderstorm with hail', 99: 'Thunderstorm with hail' };
    one('[data-weather-form]')?.addEventListener('submit', async event => {
        event.preventDefault();
        const city = event.currentTarget.elements.city.value.trim();
        showResult('Finding the destination and loading the forecast…');
        try {
            const place = await cityLookup(city);
            const url = new URL('https://api.open-meteo.com/v1/forecast');
            url.search = new URLSearchParams({ latitude: String(place.latitude), longitude: String(place.longitude), current: 'temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code', daily: 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max', forecast_days: '5', timezone: 'auto' });
            const forecast = await fetchJson(url);
            const wrapper = document.createElement('div');
            const heading = document.createElement('div');
            heading.className = 'weather-current';
            const placeLabel = [place.name, place.admin1, place.country].filter(Boolean).join(', ');
            heading.innerHTML = `<div><span class="eyebrow">${placeLabel.replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))}</span><strong class="weather-temperature">${Math.round(forecast.current.temperature_2m)}°</strong><span>${weatherLabels[forecast.current.weather_code] || 'Current conditions'}</span></div><div class="weather-facts"><span>Feels like <strong>${Math.round(forecast.current.apparent_temperature)}°</strong></span><span>Humidity <strong>${forecast.current.relative_humidity_2m}%</strong></span><span>Wind <strong>${Math.round(forecast.current.wind_speed_10m)} km/h</strong></span></div>`;
            const days = document.createElement('div');
            days.className = 'weather-days';
            forecast.daily.time.forEach((day, index) => {
                const item = document.createElement('div');
                item.className = 'weather-day';
                const date = new Date(`${day}T12:00:00`);
                const label = new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' }).format(date);
                item.innerHTML = `<strong>${label}</strong><span>${weatherLabels[forecast.daily.weather_code[index]] || 'Conditions'}</span><span>${Math.round(forecast.daily.temperature_2m_max[index])}° / ${Math.round(forecast.daily.temperature_2m_min[index])}°</span><small>${forecast.daily.precipitation_probability_max?.[index] ?? '—'}% rain chance</small>`;
                days.append(item);
            });
            wrapper.append(heading, days);
            showResult(wrapper);
        } catch (error) { showResult(errorMessage(error, 'Could not load this forecast. Check your connection and try again.'), 'error'); }
    });

    const radians = degrees => degrees * Math.PI / 180;
    one('[data-distance-form]')?.addEventListener('submit', async event => {
        event.preventDefault();
        const [fromName, toName] = [event.currentTarget.elements.from.value.trim(), event.currentTarget.elements.to.value.trim()];
        showResult('Finding both places…');
        try {
            const [from, to] = await Promise.all([cityLookup(fromName), cityLookup(toName)]);
            const latitudeDelta = radians(to.latitude - from.latitude);
            const longitudeDelta = radians(to.longitude - from.longitude);
            const a = Math.sin(latitudeDelta / 2) ** 2 + Math.cos(radians(from.latitude)) * Math.cos(radians(to.latitude)) * Math.sin(longitudeDelta / 2) ** 2;
            const km = 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
            const output = document.createElement('div');
            output.innerHTML = `<span class="eyebrow">Straight-line estimate</span><strong class="tool-result-value">${Math.round(km).toLocaleString()} km</strong><span>${(km * 0.621371).toLocaleString(undefined, { maximumFractionDigits: 0 })} miles · ${from.name} to ${to.name}</span>`;
            showResult(output);
        } catch (error) { showResult(errorMessage(error, 'Could not find those places. Try another city name.'), 'error'); }
    });

    one('[data-time-form]')?.addEventListener('submit', event => {
        event.preventDefault();
        const localValue = one('#time-local').value;
        if (!localValue) return showResult('Choose a date and time.', 'error');
        const fromZone = one('#time-zone-from').value;
        const toZone = one('#time-zone-to').value;
        try {
            const [date, time] = localValue.split('T');
            const [year, month, day] = date.split('-').map(Number);
            const [hour, minute] = time.split(':').map(Number);
            const desired = Date.UTC(year, month - 1, day, hour, minute);
            let utcGuess = desired;
            for (let iteration = 0; iteration < 3; iteration += 1) {
                const parts = new Intl.DateTimeFormat('en-US', { timeZone: fromZone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date(utcGuess));
                const values = Object.fromEntries(parts.map(part => [part.type, Number(part.value)]));
                const represented = Date.UTC(values.year, values.month - 1, values.day, values.hour, values.minute);
                utcGuess += desired - represented;
            }
            const instant = new Date(utcGuess);
            const output = document.createElement('div');
            const inFrom = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeStyle: 'short', timeZone: fromZone }).format(instant);
            const inTo = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeStyle: 'short', timeZone: toZone }).format(instant);
            output.innerHTML = `<span class="time-comparison"><small>${fromZone.replaceAll('_', ' ')}</small><strong>${inFrom}</strong></span><i class="fa-solid fa-arrow-right" aria-hidden="true"></i><span class="time-comparison"><small>${toZone.replaceAll('_', ' ')}</small><strong>${inTo}</strong></span>`;
            showResult(output);
        } catch (_) { showResult('This browser could not interpret that time zone. Please select another location.', 'error'); }
    });

    one('[data-budget-form]')?.addEventListener('submit', event => {
        event.preventDefault();
        const number = id => Math.max(0, Number(one(id).value) || 0);
        const people = Math.max(1, number('#budget-travelers'));
        const nights = number('#budget-nights');
        const currency = one('#budget-currency').value;
        const stay = number('#budget-stay') * nights;
        const food = number('#budget-food') * people * (nights + 1);
        const transport = number('#budget-transport');
        const activities = number('#budget-activities');
        const total = stay + food + transport + activities;
        const wrapper = document.createElement('div');
        wrapper.innerHTML = `<span class="eyebrow">Your estimate · ${people} ${people === 1 ? 'traveler' : 'travelers'} · ${nights} ${nights === 1 ? 'night' : 'nights'}</span><strong class="tool-result-value">${formatMoney(total, currency)}</strong><div class="budget-breakdown"><span>Stay <strong>${formatMoney(stay, currency)}</strong></span><span>Food <strong>${formatMoney(food, currency)}</strong></span><span>Transport <strong>${formatMoney(transport, currency)}</strong></span><span>Activities and other <strong>${formatMoney(activities, currency)}</strong></span></div>`;
        showResult(wrapper);
    });

    const storage = {
        read(key, fallback) { try { const value = JSON.parse(localStorage.getItem(`voyagerkit:${key}`)); return value ?? fallback; } catch (_) { return fallback; } },
        write(key, value) { try { localStorage.setItem(`voyagerkit:${key}`, JSON.stringify(value)); return true; } catch (_) { return false; } }
    };
    const starters = {
        packing: ['Passport or ID', 'Travel tickets', 'Wallet and payment cards', 'Phone and charger', 'Medication', 'Weather-appropriate layers', 'Toiletries'],
        documents: ['Passport validity checked', 'Travel booking details', 'Accommodation details', 'Travel insurance details', 'Copies of key documents'],
        insurance: ['Emergency medical and evacuation limits', 'Pre-existing condition rules', 'Trip cancellation and interruption', 'Baggage and valuables limits', 'Activity and rental exclusions', '24-hour assistance contact']
    };
    all('[data-checklist]').forEach(widget => {
        const name = widget.dataset.checklist;
        const key = `checklist:${name}`;
        let items = storage.read(key, starters[name].map((label, index) => ({ id: `starter-${index}`, label, checked: false, custom: false })));
        const draw = () => {
            const list = one('[data-checklist-items]', widget);
            list.replaceChildren();
            if (!items.length) { const empty = document.createElement('p'); empty.className = 'empty-copy'; empty.textContent = 'Your list is clear. Add an item to get started.'; list.append(empty); }
            items.forEach(item => {
                const row = document.createElement('div'); row.className = 'checklist-row';
                const label = document.createElement('label'); label.className = 'checklist-label';
                const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = Boolean(item.checked); checkbox.addEventListener('change', () => { item.checked = checkbox.checked; storage.write(key, items); draw(); });
                const text = document.createElement('span'); text.textContent = item.label; if (item.checked) text.classList.add('is-checked');
                label.append(checkbox, text); row.append(label);
                if (item.custom) { const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'icon-button'; remove.setAttribute('aria-label', `Remove ${item.label}`); remove.innerHTML = '<i class="fa-solid fa-trash" aria-hidden="true"></i>'; remove.addEventListener('click', () => { items = items.filter(entry => entry.id !== item.id); storage.write(key, items); draw(); }); row.append(remove); }
                list.append(row);
            });
        };
        widget.querySelector('[data-checklist-add]')?.addEventListener('submit', event => { event.preventDefault(); const input = event.currentTarget.querySelector('input'); const label = input.value.trim(); if (!label) return; items.push({ id: `custom-${Date.now()}`, label, checked: false, custom: true }); storage.write(key, items); input.value = ''; draw(); input.focus(); });
        widget.querySelector('[data-checklist-reset]')?.addEventListener('click', () => { items = starters[name].map((label, index) => ({ id: `starter-${index}`, label, checked: false, custom: false })); storage.write(key, items); draw(); });
        draw();
    });

    const expenseForm = one('[data-expense-form]');
    if (expenseForm) {
        const key = 'expenses';
        let expenses = storage.read(key, []);
        const dateInput = one('#expense-date');
        if (dateInput && !dateInput.value) dateInput.value = new Date().toISOString().slice(0, 10);
        const draw = () => {
            const list = one('[data-expense-list]'); list.replaceChildren();
            const summary = one('[data-expense-summary]'); summary.replaceChildren();
            const totals = expenses.reduce((acc, expense) => { acc[expense.currency] = (acc[expense.currency] || 0) + expense.amount; return acc; }, {});
            const title = document.createElement('strong'); title.textContent = 'Trip spending'; summary.append(title);
            const totalsLine = document.createElement('div'); totalsLine.className = 'expense-totals';
            const currencies = Object.keys(totals);
            totalsLine.textContent = currencies.length ? currencies.map(currency => formatMoney(totals[currency], currency)).join(' · ') : 'No expenses yet'; summary.append(totalsLine);
            if (!expenses.length) { const empty = document.createElement('p'); empty.className = 'empty-copy'; empty.textContent = 'Your expenses will appear here.'; list.append(empty); return; }
            expenses.slice().reverse().forEach(expense => {
                const row = document.createElement('div'); row.className = 'expense-row';
                const details = document.createElement('span'); details.innerHTML = `<strong></strong><small></small>`; details.querySelector('strong').textContent = expense.name; details.querySelector('small').textContent = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(`${expense.date}T12:00:00`));
                const value = document.createElement('strong'); value.textContent = formatMoney(expense.amount, expense.currency);
                const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'icon-button'; remove.setAttribute('aria-label', `Delete ${expense.name}`); remove.innerHTML = '<i class="fa-solid fa-trash" aria-hidden="true"></i>'; remove.addEventListener('click', () => { expenses = expenses.filter(item => item.id !== expense.id); storage.write(key, expenses); draw(); });
                row.append(details, value, remove); list.append(row);
            });
        };
        expenseForm.addEventListener('submit', event => { event.preventDefault(); const name = one('#expense-name').value.trim(); const amount = Number(one('#expense-amount').value); if (!name || !(amount > 0)) return; expenses.push({ id: `${Date.now()}-${Math.random()}`, name, amount, currency: one('#expense-currency').value, date: dateInput.value }); storage.write(key, expenses); expenseForm.reset(); dateInput.value = new Date().toISOString().slice(0, 10); draw(); one('#expense-name').focus(); });
        draw();
    }

    one('[data-flight-form]')?.addEventListener('submit', event => {
        event.preventDefault();
        const raw = one('#flight-number').value.trim().toUpperCase();
        const flight = raw.replace(/[^A-Z0-9]/g, '');
        const date = one('#flight-date').value;
        if (!/^[A-Z0-9]{2,8}$/.test(flight)) return showResult('Enter a valid airline and flight number, such as BA 117.', 'error');
        const link = document.createElement('a'); link.className = 'button button-ink'; link.href = `https://www.flightaware.com/live/flight/${encodeURIComponent(flight)}`; link.target = '_blank'; link.rel = 'noopener'; link.textContent = `Continue to FlightAware for ${raw}`;
        const note = document.createElement('p'); note.className = 'small-copy'; note.textContent = `Selected date: ${new Intl.DateTimeFormat(undefined, { dateStyle: 'long' }).format(new Date(`${date}T12:00:00`))}. The external site may show current and recent flight activity.`;
        const wrapper = document.createElement('div'); wrapper.append(link, note); showResult(wrapper);
    });

    const emergencyForm = one('[data-emergency-form]');
    if (emergencyForm) {
        const key = 'emergency-contacts'; let contacts = storage.read(key, []);
        const draw = () => {
            const list = one('[data-emergency-list]'); list.replaceChildren();
            if (!contacts.length) { const empty = document.createElement('p'); empty.className = 'empty-copy'; empty.textContent = 'Add a trusted person or useful local contact.'; list.append(empty); return; }
            contacts.forEach(contact => {
                const row = document.createElement('article'); row.className = 'emergency-contact'; const title = document.createElement('strong'); title.textContent = contact.name; const phone = document.createElement('a'); phone.href = `tel:${contact.phone.replace(/[^+\d]/g, '')}`; phone.textContent = contact.phone; const note = document.createElement('small'); note.textContent = contact.note || '';
                const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'icon-button'; remove.setAttribute('aria-label', `Remove ${contact.name}`); remove.innerHTML = '<i class="fa-solid fa-trash" aria-hidden="true"></i>'; remove.addEventListener('click', () => { contacts = contacts.filter(entry => entry.id !== contact.id); storage.write(key, contacts); draw(); });
                row.append(title, phone, note, remove); list.append(row);
            });
        };
        emergencyForm.addEventListener('submit', event => { event.preventDefault(); const phone = one('#contact-phone').value.trim(); if (!phone) return; contacts.push({ id: Date.now(), name: one('#contact-name').value.trim(), phone, note: one('#contact-note').value.trim() }); storage.write(key, contacts); emergencyForm.reset(); draw(); }); draw();
    }

    one('[data-split-form]')?.addEventListener('submit', event => {
        event.preventDefault(); const amount = Number(one('#split-amount').value); const people = Math.floor(Number(one('#split-people').value)); const currency = one('#split-currency').value;
        if (!(amount > 0) || !(people > 0)) return showResult('Enter a total and at least one person.', 'error');
        const wrapper = document.createElement('div'); wrapper.innerHTML = `<span class="eyebrow">${people} ${people === 1 ? 'person' : 'people'} · equal shares</span><strong class="tool-result-value">${formatMoney(amount / people, currency)}</strong><span>per person</span>`; showResult(wrapper);
    });

    one('[data-visa-form]')?.addEventListener('submit', event => {
        event.preventDefault(); const nationality = one('#visa-nationality').value.trim(); const destination = one('#visa-destination').value.trim();
        const query = `official government visa entry requirements ${destination} passport holder ${nationality}`;
        const link = document.createElement('a'); link.className = 'button button-ink'; link.href = `https://www.google.com/search?q=${encodeURIComponent(query)}`; link.target = '_blank'; link.rel = 'noopener'; link.textContent = 'Search the web for official guidance';
        const text = document.createElement('p'); text.className = 'small-copy'; text.textContent = `Search prepared for a ${nationality} passport holder visiting ${destination}. Confirm the result on the destination government or embassy website.`;
        const wrapper = document.createElement('div'); wrapper.append(link, text); showResult(wrapper);
    });

    one('[data-unit-form]')?.addEventListener('submit', event => {
        event.preventDefault(); const kind = one('#unit-kind').value; const value = Number(one('#unit-value').value); const reverse = one('#unit-direction').value === 'reverse';
        const conversions = {
            distance: { factor: 0.621371, from: reverse ? 'mi' : 'km', to: reverse ? 'km' : 'mi', precision: 2 },
            temperature: { formula: reverse ? n => (n - 32) * 5 / 9 : n => n * 9 / 5 + 32, from: reverse ? '°F' : '°C', to: reverse ? '°C' : '°F', precision: 1 },
            weight: { factor: 2.20462, from: reverse ? 'lb' : 'kg', to: reverse ? 'kg' : 'lb', precision: 2 },
            volume: { factor: 0.264172, from: reverse ? 'US gal' : 'L', to: reverse ? 'L' : 'US gal', precision: 2 }
        };
        const conversion = conversions[kind]; const output = conversion.formula ? conversion.formula(value) : value * (reverse ? 1 / conversion.factor : conversion.factor);
        const wrapper = document.createElement('div'); wrapper.innerHTML = `<span class="eyebrow">Conversion</span><strong class="tool-result-value">${value.toLocaleString()} ${conversion.from} = ${output.toLocaleString(undefined, { maximumFractionDigits: conversion.precision })} ${conversion.to}</strong>`; showResult(wrapper);
    });
})();
