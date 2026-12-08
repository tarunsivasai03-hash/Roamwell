/* Device-local trip drafts and accessible sharing controls. */
(function () {
    const storageKey = 'roamwell:saved-trip-drafts:v1';
    const readDrafts = () => {
        try {
            const value = JSON.parse(localStorage.getItem(storageKey) || '[]');
            return Array.isArray(value) ? value.filter(item => item && item.plan && typeof item.plan.destination === 'string') : [];
        } catch (_) { return []; }
    };
    const writeDrafts = drafts => {
        try { localStorage.setItem(storageKey, JSON.stringify(drafts)); return true; }
        catch (_) { return false; }
    };
    const currentPlanNode = document.getElementById('current-trip-plan');
    const list = document.querySelector('[data-saved-trips]');
    if (list) {
        let drafts = readDrafts();
        const status = document.querySelector('[data-trip-status]');
        const setStatus = message => { if (status) status.textContent = message; };
        const renderDrafts = () => {
            list.replaceChildren();
            if (!drafts.length) {
                const empty = document.createElement('p');
                empty.className = 'small-copy';
                empty.textContent = 'Save an outline to keep it here for later.';
                list.append(empty);
                return;
            }
            drafts.forEach((draft, index) => {
                const card = document.createElement('article');
                card.className = 'saved-trip-card surface';
                const details = document.createElement('div');
                const title = document.createElement('h3');
                title.textContent = draft.plan.destination;
                const meta = document.createElement('p');
                const dayCount = Array.isArray(draft.plan.days) ? draft.plan.days.length : 0;
                const pace = draft.plan.pace_label || 'Balanced rhythm';
                const saved = draft.savedAt ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(draft.savedAt)) : '';
                meta.textContent = `${dayCount} ${dayCount === 1 ? 'day' : 'days'} · ${pace}${saved ? ` · Saved ${saved}` : ''}`;
                details.append(title, meta);
                const actions = document.createElement('div');
                actions.className = 'button-row';
                const restore = document.createElement('button');
                restore.type = 'button'; restore.className = 'button button-small button-outline'; restore.textContent = 'Open draft'; restore.dataset.restoreDraft = String(index);
                const remove = document.createElement('button');
                remove.type = 'button'; remove.className = 'button button-small button-quiet'; remove.textContent = 'Remove'; remove.dataset.removeDraft = String(index);
                actions.append(restore, remove);
                card.append(details, actions);
                list.append(card);
            });
        };

        document.querySelector('[data-save-trip]')?.addEventListener('click', () => {
            if (!currentPlanNode) return;
            let plan;
            try { plan = JSON.parse(currentPlanNode.textContent); }
            catch (_) { setStatus('This outline could not be saved. Refresh and try again.'); return; }
            if (drafts.length >= 10) { setStatus('You have ten saved drafts. Remove one before saving another.'); return; }
            drafts.unshift({ plan, savedAt: new Date().toISOString() });
            if (!writeDrafts(drafts)) { drafts.shift(); setStatus('This browser could not save the draft. Check its storage settings and try again.'); return; }
            renderDrafts();
            setStatus(`${plan.destination} saved on this device.`);
        });

        list.addEventListener('click', event => {
            const restoreButton = event.target.closest('[data-restore-draft]');
            if (restoreButton) {
                const draft = drafts[Number(restoreButton.dataset.restoreDraft)];
                const form = document.querySelector('[data-restore-trip-form]');
                const input = form?.querySelector('[data-restore-trip-json]');
                if (!draft || !form || !input) return;
                input.value = JSON.stringify(draft.plan);
                form.requestSubmit();
                return;
            }
            const removeButton = event.target.closest('[data-remove-draft]');
            if (removeButton) {
                if (!window.confirm('Remove this saved trip draft from this device?')) return;
                drafts.splice(Number(removeButton.dataset.removeDraft), 1);
                if (!writeDrafts(drafts)) { setStatus('This browser could not update its saved drafts.'); return; }
                renderDrafts();
                setStatus('Saved draft removed from this device.');
            }
        });
        renderDrafts();
    }

    document.querySelectorAll('[data-copy-share], [data-share-plan]').forEach(button => button.addEventListener('click', async () => {
        const linkInput = document.querySelector('[data-share-url]');
        const shareUrl = new URL(linkInput?.value || window.location.href, window.location.href).href;
        const status = document.querySelector('[data-share-status]');
        const setStatus = message => { if (status) status.textContent = message; };
        if (button.hasAttribute('data-share-plan') && navigator.share) {
            try { await navigator.share({ title: 'Roamwell trip plan', text: 'A trip outline to explore together.', url: shareUrl }); setStatus('Share sheet opened.'); return; }
            catch (error) { if (error?.name === 'AbortError') return; }
        }
        try {
            if (!navigator.clipboard?.writeText) throw new Error('Clipboard is unavailable');
            await navigator.clipboard.writeText(shareUrl);
            setStatus('Share link copied.');
        } catch (_) {
            linkInput?.focus(); linkInput?.select();
            setStatus('Select and copy the link above.');
        }
    }));
})();
