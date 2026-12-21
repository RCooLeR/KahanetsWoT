"""Asynchronous collector reads. Only the active request may publish its result."""
import json
import logging
import time

from kahanets_wot import schedule, settings
from kahanets_wot.alerts import Alerts


BASE_URL = 'https://api.kahanets.org/v1/'
CLIENT = 'Kahanets (WoT)'
LOG = logging.getLogger('Kahanets')
REFRESH_SECONDS = 60
TIMEOUT_SECONDS = 12


def response_tag(headers):
    if not isinstance(headers, (dict, list, tuple)):
        return None
    pairs = headers.items() if isinstance(headers, dict) else headers
    for pair in pairs:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            continue
        name, value = pair
        if (isinstance(name, basestring) and name.lower() == 'etag' and isinstance(value, basestring) and
                0 < len(value) < 256 and all(32 <= ord(c) < 127 for c in value)):
            return str(value)
    return None


class Controller(object):
    def __init__(self, store, fetch, publish, notify, clock=time.time, client_language='en'):
        self.store = store
        self.client_language = settings.client_language(client_language)
        self.config = store.read()
        self.fetch = fetch
        self.publish = publish
        self.notify = notify
        self.clock = clock
        self.alerts = Alerts()
        self.requests = {}
        self.providers = []
        self.document = None
        self.tag = None
        self.next_fetch = 0
        self.failures = 0
        self.error = ''
        self.problem = ''
        self.context = None
        self.online = False
        self.last_snapshot = None
        self.confirmation = 0
        self._view = None
        self._evaluated_at = 0
        self._stale_at = 0

    def enter(self, context):
        self.online = True
        self.context = context
        self.tick()

    def leave(self):
        self.context = None

    def disconnect(self):
        self.requests.clear()
        self.context = None
        self.online = False
        self.next_fetch = 0
        self.providers = []
        self.error = ''
        self.last_snapshot = None

    def _request(self, kind, selected=None):
        if kind in self.requests or not self.online:
            return
        path = 'index.json'
        if selected:
            path = '%s/%s.json' % (selected['supplier'], selected['queue'])
        token = object()
        self.requests[kind] = (token, self.clock() + TIMEOUT_SECONDS + 3)
        # Native client request, matching Kahanets Desktop. No browser Origin.
        headers = [('User-Agent', CLIENT), ('X-Kahanets-Client', CLIENT),
                   ('Accept', 'application/json'), ('Accept-Encoding', 'identity')]
        if kind == 'queue' and self.tag:
            headers.append(('If-None-Match', self.tag))

        def receive(response):
            if self.requests.get(kind, (None,))[0] is not token:
                return
            self.requests.pop(kind)
            try:
                self._received(kind, selected, response)
            except Exception as error:
                self._failed(kind, 'processing', error)
            self._render()

        try:
            self.fetch(url=str(BASE_URL + path), callback=receive, headers=headers,
                       timeout=TIMEOUT_SECONDS, method='GET')
        except Exception as error:
            if self.requests.get(kind, (None,))[0] is token:
                self.requests.pop(kind)
                self._failed(kind, 'request', error)

    def _received(self, kind, selected, response):
        code = getattr(response, 'responseCode', 0)
        # The native cache can revalidate even when its ETag is not exposed to Python.
        if code == 304 and kind == 'queue' and self.document:
            self._success()
            return
        if code != 200:
            failure = 'offline'
            if code == 404 and kind != 'index':
                failure = 'removed'
            elif isinstance(code, (int, long)) and 100 <= code <= 599:
                failure = 'http%d' % code
            self._failed(kind, failure)
            return
        body = response.body
        if not isinstance(body, basestring) or len(body) > (2097152 if kind == 'index' else 262144):
            self._failed(kind, 'response')
            return
        try:
            data = json.loads(body)
        except (TypeError, ValueError, RuntimeError) as error:
            self._failed(kind, 'json', error)
            return
        if kind == 'index':
            try:
                self.providers = settings.catalog(data)
            except (KeyError, TypeError, AttributeError, ValueError) as error:
                self._failed(kind, 'catalog', error)
                return
            self.error = ''
            return
        try:
            validated = schedule.validate(data, selected['supplier'], selected['queue'])
        except ValueError as error:
            self._failed(kind, 'schedule', error)
            return
        try:
            tag = response_tag(getattr(response, 'headers', None))
        except Exception:
            # An optional native headers object must never block a valid schedule.
            tag = None
        now = self.clock()
        view = schedule.evaluate(validated, now)
        stale_at = schedule.stale_at(validated)
        if kind == 'select':
            if not self._save(selected=selected):
                return
            self.requests.pop('queue', None)
            self.alerts = Alerts()
            self.document = None
            self.confirmation += 1
        self.alerts.revision(self.document, validated, now)
        self.document = validated
        self._view = view
        self._evaluated_at = now
        self._stale_at = stale_at
        self.tag = tag
        self._success()

    def _success(self):
        self.problem = ''
        self.failures = 0
        self.next_fetch = self.clock() + REFRESH_SECONDS

    def _failed(self, kind, reason, error=None):
        # Never log URLs, queue identifiers, payloads or exception text.
        LOG.warning('Read failed (%s, %s, %s)', kind, reason,
                    type(error).__name__ if error else 'no exception')
        if kind == 'queue':
            self.problem = reason
            self.failures = min(self.failures + 1, 5)
            self.next_fetch = self.clock() + min(600, 30 * (2 ** self.failures))
        else:
            self.error = reason

    def tick(self):
        if not self.online:
            return
        now = self.clock()
        for name, (_, deadline) in list(self.requests.items()):
            if deadline <= now:
                self.requests.pop(name)
                self._failed(name, 'timeout')
        if self.context and self.config['selected'] and now >= self.next_fetch:
            self._request('queue', self.config['selected'])
        self._render()

    def _render(self):
        now = self.clock()
        # Do not rebuild the day timeline on every three-second game callback.
        if self.document and (not self._view or self._evaluated_at // 60 != now // 60 or
                              self._evaluated_at < self._stale_at <= now):
            self._view = schedule.evaluate(self.document, now)
            self._evaluated_at = now
        view = self._view
        if self.problem == 'removed':
            view = None
        language = self.config['language']
        if language == 'auto':
            language = self.client_language
        if view:
            self.alerts.dispatch(view, now, self.context, self.config, language, self.notify)
        snapshot = json.dumps(dict(config=self.config, offeredLeads=settings.OFFERED_LEADS,
                                   language=language, clientLanguage=self.client_language,
                                   view=view, problem=self.problem,
                                   loading='index' in self.requests, saving='select' in self.requests,
                                   error=self.error, confirmation=self.confirmation),
                              separators=(',', ':'))
        if snapshot != self.last_snapshot:
            self.publish(snapshot, self.providers)
            self.last_snapshot = snapshot

    def _save(self, **changes):
        candidate = dict(self.config, **changes)
        try:
            self.store.write(candidate)
        except (IOError, OSError, ValueError):
            self.error = 'write'
            return False
        self.config = candidate
        self.error = ''
        return True

    def command(self, args):
        if not self.online or self.context != 'hangar':
            return
        action = args.get('action')
        value = args.get('value')
        self.error = ''
        if action == 'index':
            if not self.providers or value == 'reload':
                self._request('index')
        elif action == 'select' and 'select' not in self.requests:
            item = settings.select(self.providers, args['supplier'], args['queue'])
            self._request('select', item)
        elif action == 'cancel':
            self.requests.pop('select', None)
        elif action == 'placement' and value in settings.PLACEMENTS:
            self._save(placement=value)
        elif action == 'language' and value in settings.LANGUAGES:
            self._save(language=value)
        elif action in ('hangar', 'battle'):
            self._save(**{action: not self.config[action]})
        elif action == 'leadMinutes' and type(value) in (int, long, float) and value in settings.OFFERED_LEADS:
            leads = set(self.config['leadMinutes']) ^ {int(value)}
            self._save(leadMinutes=sorted(leads, reverse=True))
        elif action in ('move', 'reset') and value == self.config['placement']:
            positions = dict(self.config['positions'])
            if action == 'move':
                positions[value] = settings.position(args['x'], args['y'])
            else:
                positions.pop(value, None)
            self._save(positions=positions)
        elif action == 'refresh' and self.config['selected']:
            self._request('queue', self.config['selected'])
        self._render()
