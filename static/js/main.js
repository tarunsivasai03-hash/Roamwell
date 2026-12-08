/* Roamwell front-end behavior: navigation polish, form safety, and comparison. */
(function () {
    const safeMethods = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE']);
    const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content || '';

    const header = document.querySelector('.site-header');
    if (header) {
        let framePending = false;
        const updateHeader = () => {
            if (framePending) return;
            framePending = true;
            window.requestAnimationFrame(() => {
                header.classList.toggle('has-scrolled', window.scrollY > 12);
                framePending = false;
            });
        };
        window.addEventListener('scroll', updateHeader, { passive: true });
        updateHeader();
    }

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!reducedMotion && 'IntersectionObserver' in window) {
        const revealSelector = [
            '.page-wrap > .page-intro', '.page-wrap > .workspace-head', '.page-wrap > .surface',
            '.page-wrap > .section-block', '.page-wrap > .two-column > *', '.page-wrap > .three-column > *',
            '.page-wrap > .listing-layout > *', '.page-wrap > .detail-hero > *', '.page-wrap .metric-grid > *',
            '.page-wrap > .auth-layout > *', '.page-wrap > .tool-layout > *', '.page-wrap > .tool-page-hero',
            '.page-wrap > .support-hero', '.page-wrap .card-grid > *', '.home-hero-copy',
            '.home-hero-photo', '.home-search', '.home-content > section', '.home-entry-grid > *',
            '.home-stay-grid > *', '.home-tool-grid > *', '.tool-directory-grid > *',
            '.support-hero', '.support-card-grid > *', '.trip-day-card', '.faq-item'
        ].join(',');
        const revealTargets = Array.from(document.querySelectorAll(revealSelector)).filter(element => element.getClientRects().length);
        const groupPositions = new Map();
        revealTargets.forEach(element => {
            const group = element.parentElement;
            const position = groupPositions.get(group) || 0;
            groupPositions.set(group, position + 1);
            element.style.setProperty('--reveal-delay', `${Math.min(position, 4) * 65}ms`);
            element.classList.add('motion-reveal');
        });
        if (revealTargets.length) {
            document.documentElement.classList.add('has-scroll-reveal');
            const observer = new IntersectionObserver(entries => entries.forEach(entry => {
                if (!entry.isIntersecting) return;
                entry.target.classList.add('is-visible');
                observer.unobserve(entry.target);
            }), { threshold: 0, rootMargin: '0px 0px -5% 0px' });
            revealTargets.forEach(element => observer.observe(element));
        }
    }

    const addFormToken = form => {
        if (!(form instanceof HTMLFormElement) || safeMethods.has((form.method || 'GET').toUpperCase())) return;
        const token = csrfToken();
        if (!token || form.querySelector('input[name="csrf_token"]')) return;
        const input = document.createElement('input');
        input.type = 'hidden'; input.name = 'csrf_token'; input.value = token;
        form.append(input);
    };

    document.querySelectorAll('form').forEach(addFormToken);
    document.addEventListener('submit', event => addFormToken(event.target), true);

    const nativeFetch = window.fetch.bind(window);
    window.fetch = (resource, options = {}) => {
        const method = (options.method || (resource instanceof Request ? resource.method : 'GET')).toUpperCase();
        const token = csrfToken();
        if (!safeMethods.has(method) && token) {
            const headers = new Headers(options.headers || (resource instanceof Request ? resource.headers : undefined));
            if (!headers.has('X-CSRFToken')) headers.set('X-CSRFToken', token);
            options = { ...options, headers };
        }
        return nativeFetch(resource, options);
    };

    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('[data-dismiss-alert]').forEach(button => {
            button.addEventListener('click', () => button.closest('.flash')?.remove());
        });

        const backToTop = document.querySelector('[data-back-to-top]');
        if (backToTop) {
            const syncBackToTop = () => backToTop.classList.toggle('is-visible', window.scrollY > 420);
            window.addEventListener('scroll', syncBackToTop, { passive: true });
            syncBackToTop();
            backToTop.addEventListener('click', () => window.scrollTo({ top: 0, behavior: reducedMotion ? 'auto' : 'smooth' }));
        }

        document.querySelectorAll('form[data-confirm]').forEach(form => {
            form.addEventListener('submit', event => {
                if (!window.confirm(form.dataset.confirm)) event.preventDefault();
            });
        });

        document.querySelectorAll('form[data-loading]').forEach(form => {
            form.addEventListener('submit', () => {
                if (!form.checkValidity()) return;
                const button = form.querySelector('[type="submit"]');
                if (!button || button.disabled) return;
                button.dataset.label = button.innerHTML;
                button.setAttribute('aria-busy', 'true');
                button.disabled = true;
                button.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> <span>Working…</span>';
            });
        });

        const searchForm = document.querySelector('[data-home-search-form]');
        const searchTabs = Array.from(document.querySelectorAll('[data-home-search-mode]'));
        if (searchForm && searchTabs.length) {
            const searchInput = searchForm.querySelector('#home-search');
            const searchLabel = searchForm.querySelector('[data-search-label]');
            const eyebrow = searchForm.querySelector('[data-search-eyebrow]');
            const title = searchForm.querySelector('[data-search-title]');
            const submitLabel = searchForm.querySelector('[data-search-submit-label]');
            const secondary = searchForm.querySelector('[data-search-secondary]');
            const tripDefaults = Array.from(searchForm.querySelectorAll('[data-trip-default]'));
            const modes = {
                stays: { action: searchForm.dataset.staysAction, method: 'get', name: 'search', label: 'City, area, or property', placeholder: 'Try Jaipur or a hotel name', eyebrow: 'Find your next stay', title: 'Where to?', submit: 'Search stays' },
                rentals: { action: searchForm.dataset.rentalsAction, method: 'get', name: 'search', label: 'Pickup city or rental provider', placeholder: 'Try Goa or a rental company', eyebrow: 'Find a rental', title: 'Where are you driving?', submit: 'Search rentals' },
                trip: { action: searchForm.dataset.tripAction, method: 'post', name: 'destination', label: 'Where would you like to go?', placeholder: 'Try Kyoto, Japan', eyebrow: 'Make a first outline', title: 'Where to next?', submit: 'Build an outline' }
            };
            const selectMode = mode => {
                const details = modes[mode];
                if (!details) return;
                searchTabs.forEach(tab => {
                    const active = tab.dataset.homeSearchMode === mode;
                    tab.classList.toggle('is-active', active);
                    tab.setAttribute('aria-selected', String(active));
                    tab.tabIndex = active ? 0 : -1;
                });
                searchForm.action = details.action;
                searchForm.method = details.method;
                searchForm.setAttribute('aria-labelledby', `home-tab-${mode}`);
                searchInput.name = details.name;
                searchInput.type = mode === 'trip' ? 'text' : 'search';
                searchInput.placeholder = details.placeholder;
                searchLabel.textContent = details.label;
                eyebrow.textContent = details.eyebrow;
                title.textContent = details.title;
                submitLabel.textContent = details.submit;
                secondary.hidden = mode === 'trip';
                tripDefaults.forEach(input => { input.disabled = mode !== 'trip'; });
            };
            searchTabs.forEach((tab, index) => {
                tab.addEventListener('click', () => selectMode(tab.dataset.homeSearchMode));
                tab.addEventListener('keydown', event => {
                    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
                    event.preventDefault();
                    const next = event.key === 'Home' ? 0 : event.key === 'End' ? searchTabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + searchTabs.length) % searchTabs.length;
                    searchTabs[next].focus();
                    selectMode(searchTabs[next].dataset.homeSearchMode);
                });
            });
        }

        const checkIn = document.getElementById('check_in');
        const checkOut = document.getElementById('check_out');
        const roomCount = document.getElementById('rooms');
        const nightRate = document.getElementById('price_per_night');
        const totalOutput = document.getElementById('total_price');
        const localDate = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
        if (checkIn && checkOut) {
            checkIn.min = localDate(new Date());
            const updateCheckoutLimit = () => {
                if (!checkIn.value) return;
                const next = new Date(`${checkIn.value}T00:00:00`);
                next.setDate(next.getDate() + 1);
                checkOut.min = localDate(next);
                if (checkOut.value && checkOut.value < checkOut.min) checkOut.value = checkOut.min;
                updateHotelTotal();
            };
            const updateHotelTotal = () => {
                if (!totalOutput || !nightRate) return;
                const start = new Date(`${checkIn.value}T00:00:00`);
                const end = new Date(`${checkOut.value}T00:00:00`);
                const rooms = Math.max(0, Number(roomCount?.value || 1));
                const rate = Number(nightRate.dataset.rate || nightRate.textContent || 0);
                const nights = checkIn.value && checkOut.value && end > start ? Math.round((end - start) / 86400000) : 0;
                totalOutput.textContent = new Intl.NumberFormat(undefined, { style: 'currency', currency: totalOutput.dataset.currency || 'INR', maximumFractionDigits: 0 }).format(nights * rooms * rate);
            };
            checkIn.addEventListener('change', updateCheckoutLimit);
            checkOut.addEventListener('change', updateHotelTotal);
            roomCount?.addEventListener('change', updateHotelTotal);
            updateCheckoutLimit();
        }

        const pickupDate = document.getElementById('pickup_date');
        const returnDate = document.getElementById('return_date');
        const vehicleCount = document.getElementById('num_vehicles');
        const vehicleRate = document.getElementById('vehicle_rate');
        const vehicleTotal = document.getElementById('vehicle_total');
        if (pickupDate && returnDate && vehicleRate && vehicleTotal) {
            pickupDate.min = localDate(new Date());
            const updateVehicleEstimate = () => {
                const start = pickupDate.value ? new Date(`${pickupDate.value}T00:00:00`) : null;
                const end = returnDate.value ? new Date(`${returnDate.value}T00:00:00`) : null;
                const expiry = document.getElementById('drivers_license_expiry');
                if (start) {
                    const next = new Date(start);
                    next.setDate(next.getDate() + 1);
                    returnDate.min = localDate(next);
                    if (returnDate.value && returnDate.value < returnDate.min) returnDate.value = returnDate.min;
                }
                if (expiry) expiry.min = returnDate.value || pickupDate.value || '';
                const finalEnd = returnDate.value ? new Date(`${returnDate.value}T00:00:00`) : null;
                if (!start || !finalEnd || finalEnd <= start) {
                    vehicleTotal.textContent = '—';
                    return;
                }
                const days = Math.max(1, Math.round((finalEnd - start) / 86400000));
                const vehicles = Math.max(1, Number(vehicleCount?.value || 1));
                const rate = Number(vehicleRate.dataset.rate || 0);
                vehicleTotal.textContent = new Intl.NumberFormat(undefined, { style: 'currency', currency: vehicleTotal.dataset.currency || 'INR', maximumFractionDigits: 0 }).format(days * vehicles * rate);
            };
            [pickupDate, returnDate, vehicleCount].filter(Boolean).forEach(input => input.addEventListener('change', updateVehicleEstimate));
            updateVehicleEstimate();
        }

        document.querySelectorAll('[data-print]').forEach(button => button.addEventListener('click', () => window.print()));

        document.querySelectorAll('form[data-async-form]').forEach(form => form.addEventListener('submit', async event => {
            event.preventDefault();
            const feedback = form.querySelector('[data-form-feedback]');
            const submit = form.querySelector('[type="submit"]');
            const original = submit?.innerHTML;
            if (submit) { submit.disabled = true; submit.setAttribute('aria-busy', 'true'); }
            if (feedback) { feedback.textContent = 'Saving…'; feedback.classList.remove('error'); }
            try {
                const response = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' } });
                const result = await response.json();
                if (!response.ok || !result.success) throw new Error(result.error || 'The update could not be saved.');
                if (feedback) feedback.textContent = 'Update saved.';
                const status = form.closest('article')?.querySelector('.status');
                const selected = form.elements.namedItem('status')?.value;
                if (status && selected) {
                    status.className = `status status-${selected}`;
                    status.textContent = selected;
                }
            } catch (error) {
                if (feedback) { feedback.textContent = error.message || 'The update could not be saved.'; feedback.classList.add('error'); }
            } finally {
                if (submit) { submit.disabled = false; submit.removeAttribute('aria-busy'); submit.innerHTML = original; }
            }
        }));

        const compareButtons = Array.from(document.querySelectorAll('[data-compare-item]'));
        const compareTray = document.querySelector('[data-compare-tray]');
        const compareCount = document.querySelector('[data-compare-count]');
        const compareOpen = document.querySelector('[data-compare-open]');
        const compareDialog = document.querySelector('[data-compare-dialog]');
        if (compareButtons.length && compareTray) {
            const kind = compareButtons[0].dataset.compareKind || 'stay';
            const key = `voyagerkit:compare:v2:${kind}`;
            let selected = [];
            try {
                const stored = JSON.parse(localStorage.getItem(key) || '[]');
                selected = Array.isArray(stored) ? stored.filter(item => item && item.kind === kind).slice(0, 3) : [];
            } catch (_) { selected = []; }

            const save = () => {
                try { localStorage.setItem(key, JSON.stringify(selected)); } catch (_) { /* Keep the current page selection in memory. */ }
                compareTray.hidden = selected.length < 2;
                if (compareCount) compareCount.textContent = `${selected.length} selected`;
                compareButtons.forEach(button => {
                    const id = String(button.dataset.compareId);
                    const isSelected = selected.some(item => String(item.id) === id);
                    button.setAttribute('aria-pressed', String(isSelected));
                    button.querySelector('[data-compare-label]')?.replaceChildren(document.createTextNode(isSelected ? 'Added to compare' : 'Compare'));
                });
            };

            compareButtons.forEach(button => button.addEventListener('click', () => {
                const id = String(button.dataset.compareId);
                if (selected.some(item => String(item.id) === id)) selected = selected.filter(item => String(item.id) !== id);
                else if (selected.length < 3) selected.push({
                    kind, id,
                    name: button.dataset.compareName || 'Option',
                    location: button.dataset.compareLocation || '—',
                    price: button.dataset.comparePrice || '—',
                    rating: button.dataset.compareRating || '—',
                    detail: button.dataset.compareDetail || '—',
                    href: button.dataset.compareHref || '#'
                });
                else window.alert('Compare up to three options at a time.');
                save();
            }));

            compareOpen?.addEventListener('click', () => {
                if (!compareDialog) return;
                const columns = selected.map(item => `<article class="compare-choice"><h3>${escapeText(item.name)}</h3><p>${escapeText(item.location)}</p><dl><div><dt>From</dt><dd>${escapeText(item.price)}</dd></div><div><dt>Rating</dt><dd>${escapeText(item.rating)}</dd></div><div><dt>Details</dt><dd>${escapeText(item.detail)}</dd></div></dl><a class="button button-small" href="${escapeAttribute(item.href)}">View option</a></article>`).join('');
                const body = compareDialog.querySelector('[data-compare-results]');
                if (body) body.innerHTML = columns;
                if (typeof compareDialog.showModal === 'function') compareDialog.showModal();
                else compareDialog.setAttribute('open', '');
            });

            compareDialog?.querySelectorAll('[data-compare-close]').forEach(button => button.addEventListener('click', () => compareDialog.close?.()));
            document.querySelector('[data-compare-clear]')?.addEventListener('click', () => { selected = []; save(); });
            save();
        }

        document.querySelectorAll('[data-sort-control]').forEach(select => {
            select.addEventListener('change', () => select.form?.requestSubmit());
        });
    });

    function escapeText(value) {
        const node = document.createElement('span');
        node.textContent = String(value ?? '');
        return node.innerHTML;
    }
    function escapeAttribute(value) { return escapeText(value).replace(/"/g, '&quot;'); }
})();
