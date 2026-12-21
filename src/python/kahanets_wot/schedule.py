"""Validated schedules and Europe/Kyiv civil time (EU DST rules)."""
import calendar
import datetime as dt
import re


def _date(value):
    # Parse the collector's numeric dates independently of the game's LC_TIME.
    if not re.match(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}\Z', value):
        raise ValueError('Invalid date')
    return dt.date(int(value[:4]), int(value[5:7]), int(value[8:]))


def _utc(value):
    match = re.match(r'^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?'
                     r'(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)\Z', value)
    if not match:
        raise ValueError('Invalid timestamp')
    day = _date(match.group(1))
    clock = dt.time(*map(int, match.group(2, 3, 4)))
    stamp = calendar.timegm((day.year, day.month, day.day, clock.hour, clock.minute, clock.second))
    zone = match.group(5)
    if zone != 'Z':
        stamp -= (1 if zone[0] == '+' else -1) * (int(zone[1:3]) * 3600 + int(zone[4:]) * 60)
    return stamp


def _offset(epoch):
    year = dt.datetime.utcfromtimestamp(epoch).year

    def boundary(month):
        day = calendar.monthrange(year, month)[1]
        day -= (dt.date(year, month, day).weekday() + 1) % 7
        return calendar.timegm((year, month, day, 1, 0, 0))

    return 10800 if boundary(3) <= epoch < boundary(10) else 7200


def _local(epoch):
    return dt.datetime.utcfromtimestamp(epoch + _offset(epoch))


def _wall(date, clock):
    base = _date(date)
    hour, minute = map(int, clock.split(':'))
    wall = calendar.timegm((base.year, base.month, base.day, hour, minute, 0))
    # In autumn take the first occurrence. In the spring gap advance by an hour.
    candidates = [wall - offset for offset in (10800, 7200)]
    valid = [x for x in candidates if x + _offset(x) == wall]
    return min(valid) if valid else wall - 7200


def _require(condition):
    if not condition:
        raise ValueError('Invalid queue schedule')


def validate(document, supplier, queue):
    """Reject malformed or mismatched payloads before replacing cached data."""
    try:
        _require(document['schema'] == 'kahanets.queue/1')
        _require(document['supplier'] == supplier and document['queue'] == queue)
        _require(re.match(r'^[a-z][a-z0-9-]*$', supplier))
        _require(queue != 'emergency' and re.match(r'^[0-9A-Za-z]+(\.[0-9A-Za-z]+)*$', queue))
        _require(type(document['version']) in (int, long) and document['version'] >= 1)
        _require(re.match(r'^sha256:[0-9a-f]{64}$', document['hash']))
        _require(document['status'] in ('ok', 'stale'))
        _require(isinstance(document['source'], basestring))
        for key in ('checkedAt', 'changedAt', 'lastSuccessAt'):
            _utc(document[key])
        emergency = document['emergency']
        _require(type(emergency['active']) is bool)
        _require(emergency['text'] is None or isinstance(emergency['text'], basestring))
        if emergency['since'] is not None:
            _utc(emergency['since'])
        _require(isinstance(document['days'], list))
        previous = ''
        for day in document['days']:
            date = day['date']
            _date(date)
            _require(date > previous)
            previous = date
            _require(day['state'] in ('planned', 'none', 'unknown'))
            _require(isinstance(day['outages'], list))
            _require(bool(day['outages']) == (day['state'] == 'planned'))
            end = '00:00'
            for outage in day['outages']:
                _require(re.match(r'^([01][0-9]|2[0-3]):[0-5][0-9]$', outage['from']))
                _require(re.match(r'^(([01][0-9]|2[0-3]):[0-5][0-9]|24:00)$', outage['to']))
                _require(end <= outage['from'] < outage['to'])
                _require(isinstance(outage['kind'], basestring))
                end = outage['to']
    except (KeyError, TypeError, AttributeError, OverflowError, ValueError):
        raise ValueError('Invalid queue schedule')
    return document


def stale_at(document):
    return _utc(document['lastSuccessAt']) + 20 * 60


def _clock(value):
    return '%02d:%02d' % (value.hour, value.minute)


def evaluate(document, now_epoch_seconds):
    now = now_epoch_seconds
    local = _local(now)
    date = local.date().isoformat()
    days = dict((day['date'], day) for day in document['days'])
    today = days.get(date, {'state': 'unknown', 'outages': []})
    view = dict(state='unknown', minutes=None, time='', tomorrow=False,
                start='', end='', target=None, today=today['outages'], now=_clock(local))
    intervals = []
    for day in document['days']:
        for outage in day['outages']:
            start, end = _wall(day['date'], outage['from']), _wall(day['date'], outage['to'])
            kind = 'possible' if outage['kind'] == 'possible' else 'planned'
            if intervals and intervals[-1][1] == start and intervals[-1][2] == kind:
                intervals[-1][1] = end
            else:
                intervals.append([start, end, kind])
    if today['state'] != 'unknown':
        view['state'] = 'none'
        for start, end, kind in intervals:
            if end <= now:
                continue
            end_local = _local(end)
            end_day = days.get(end_local.date().isoformat(), {})
            if (start <= now and end_local.hour == 0 and end_local.minute == 0 and
                    end_day.get('state', 'unknown') == 'unknown'):
                view.update(state='unknown', start=_clock(_local(start)))
                break
            target = end if start <= now else start
            view.update(state=('possible' if kind == 'possible' else 'onSoon' if start <= now else 'offSoon'),
                        minutes=max(0, int(target // 60 - now // 60)),
                        time=_clock(_local(target)), target=target,
                        tomorrow=_local(target).date() > local.date(),
                        start=_clock(_local(start)), end=_clock(end_local))
            break
    if document['status'] == 'stale' or now >= stale_at(document):
        view['state'] = 'stale'
    if document['emergency']['active']:
        view['state'] = 'emergency'
    return view


def reminder(view, leads):
    if view['state'] in ('offSoon', 'onSoon') and view['minutes'] in leads:
        return view['minutes']
    return None
