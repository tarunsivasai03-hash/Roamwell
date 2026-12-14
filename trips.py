"""The shape of a trip outline, shared by the planner, share links, and saved itineraries."""

TRIP_PACES = {
    'slow': {
        'label': 'Relaxed rhythm',
        'note': 'Two anchor ideas per day leave generous room for breaks and spontaneous detours.',
    },
    'balanced': {
        'label': 'Balanced rhythm',
        'note': 'Three anchor ideas give each day shape. Keep travel and meal time between stops.',
    },
    'full': {
        'label': 'Full days',
        'note': 'Three anchors plus one optional idea. Skip the extra if the day feels full.',
    },
}


def normalize_trip_plan(value):
    """Keep session, shared, and saved plans small, plain-text, and backward compatible."""
    if not isinstance(value, dict):
        return None
    destination = str(value.get('destination', '')).strip()[:100]
    raw_days = value.get('days')
    if not destination or not isinstance(raw_days, list) or not raw_days:
        return None
    interest = value.get('interest') if value.get('interest') in {'culture', 'outdoors', 'food', 'slow'} else 'culture'
    pace = value.get('pace') if value.get('pace') in TRIP_PACES else 'balanced'
    days = []
    for index, raw_day in enumerate(raw_days[:7]):
        if not isinstance(raw_day, dict):
            continue
        raw_activities = raw_day.get('activities', [])
        if not isinstance(raw_activities, (list, tuple)):
            raw_activities = []
        activities = []
        for activity in raw_activities[:4]:
            if isinstance(activity, dict):
                activity = activity.get('text', '')
            text = str(activity).strip()[:100]
            if text:
                activities.append(text)
        days.append({'number': index + 1, 'activities': activities})
    if not days:
        return None
    return {
        'destination': destination,
        'interest': interest,
        'pace': pace,
        'pace_label': TRIP_PACES[pace]['label'],
        'pace_note': TRIP_PACES[pace]['note'],
        'days': days,
    }
