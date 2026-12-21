# -*- coding: utf-8 -*-
import calendar
import copy
import json
import unittest

from kahanets_wot import settings
from kahanets_wot.controller import Controller
from kahanets_wot.translations import ALERTS, UI


def index():
    suppliers = []
    for key in ['poe', 'other']:
        suppliers.append(dict(id=key, region=dict(uk=u'Область'), name=dict(uk=key.upper()),
                              queues=[dict(id='4.2', name='4-2'), dict(id='5.1', name='5.1')]))
    return {'schema': 'kahanets.index/1', 'suppliers': suppliers}


def document(supplier='poe', queue='4.2'):
    stamp = '2026-12-12T13:45:00Z'
    return dict(schema='kahanets.queue/1', supplier=supplier, queue=queue, version=1,
                hash='sha256:' + '0' * 64, status='ok', source='example.org',
                checkedAt=stamp, lastSuccessAt=stamp, changedAt=stamp,
                days=[dict(date='2026-12-12', state='planned',
                           outages=[{'from': '16:00', 'to': '20:00', 'kind': 'planned'}])],
                emergency=dict(active=False, since=None, text=None))


class Response(object):
    def __init__(self, data, code=200):
        self.responseCode = code
        self.headers = {'ETag': '"sample"'}
        self.body = json.dumps(data)


class Store(object):
    def __init__(self):
        self.data = settings.defaults()
        self.fail = False

    def read(self):
        return copy.deepcopy(self.data)

    def write(self, values):
        if self.fail:
            raise IOError('read only')
        self.data = settings.decode(json.loads(json.dumps(values)))


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.now = calendar.timegm((2026, 12, 12, 13, 45, 0))
        self.store = Store()
        self.calls, self.messages = [], []
        self.available = True
        self.app = Controller(self.store, self.fetch, self.publish, self.notify, lambda: self.now)
        self.app.enter('hangar')

    def fetch(self, **args):
        self.calls.append(args)

    def publish(self, snapshot, providers):
        self.current = json.loads(snapshot)
        self.providers = providers

    def notify(self, context, message):
        if self.available:
            self.messages.append((context, message))
        return self.available

    def respond(self, data, code=200):
        self.respond_raw(Response(data, code))

    def respond_raw(self, response):
        self.calls.pop(0)['callback'](response)

    def action(self, action, **args):
        self.app.command(dict(action=action, **args))

    def enroll(self):
        self.action('index')
        self.respond(index())
        self.action('select', supplier='poe', queue='4.2')
        self.respond(document())

    def test_first_use_validation_and_no_identifiers(self):
        self.assertEqual([], self.calls)
        self.assertEqual('underBattle', self.current['config']['placement'])
        self.action('index')
        request = self.calls[0]
        self.assertEqual('https://api.kahanets.org/v1/index.json', request['url'])
        self.assertEqual([('User-Agent', 'Kahanets (WoT)'), ('X-Kahanets-Client', 'Kahanets (WoT)'),
                          ('Accept', 'application/json'), ('Accept-Encoding', 'identity')],
                         request['headers'])
        self.respond(index())
        self.assertRaises(ValueError, self.action, 'select', supplier='other', queue='../../x')
        self.action('select', supplier='poe', queue='4.2')
        self.assertEqual('https://api.kahanets.org/v1/poe/4.2.json', self.calls[0]['url'])
        self.assertEqual(request['headers'], self.calls[0]['headers'])
        self.respond(document('other'))
        self.assertIsNone(self.store.data['selected'])
        self.assertEqual('schedule', self.current['error'])

    def test_select_distinguishes_rejection_and_malformed_body(self):
        self.action('index')
        self.respond(index())
        self.action('select', supplier='poe', queue='4.2')
        self.respond(None, 403)
        self.assertEqual('http403', self.current['error'])
        self.action('select', supplier='poe', queue='4.2')
        resp = Response(None)
        resp.body = '<html></html>'
        self.respond_raw(resp)
        self.assertEqual('json', self.current['error'])
        self.assertIsNone(self.store.data['selected'])

    def test_queue_save_does_not_require_iterable_native_headers(self):
        self.action('index')
        self.respond(index())
        self.action('select', supplier='poe', queue='4.2')
        resp = Response(document())
        resp.headers = object()
        self.respond_raw(resp)
        self.assertEqual('4.2', self.store.data['selected']['queue'])
        self.assertEqual('', self.current['error'])
        self.assertIsNone(self.app.tag)
        self.action('refresh')
        self.respond(None, 304)
        self.assertEqual('', self.current['problem'])
        self.assertEqual('offSoon', self.current['view']['state'])
        self.assertEqual(1, len(self.messages))

    def test_not_modified_cannot_confirm_a_new_selection(self):
        self.enroll()
        self.action('select', supplier='other', queue='4.2')
        self.respond(None, 304)
        self.assertEqual('http304', self.current['error'])
        self.assertEqual('poe', self.store.data['selected']['supplier'])

    def test_replacement_is_atomic_and_obsolete_requests_are_ignored(self):
        self.enroll()
        self.assertEqual('4-2', self.store.data['selected']['label'])
        self.action('select', supplier='other', queue='4.2')
        self.action('cancel')
        self.respond(document('other'))
        self.assertEqual('poe', self.store.data['selected']['supplier'])
        self.action('select', supplier='other', queue='4.2')
        self.store.fail = True
        self.respond(document('other'))
        self.assertEqual('write', self.current['error'])
        self.assertEqual('poe', self.app.config['selected']['supplier'])
        self.store.fail = False
        self.action('refresh')
        old = self.calls.pop()['callback']
        self.action('select', supplier='other', queue='4.2')
        self.respond(document('other'))
        old(Response(document()))
        self.assertEqual('other', self.app.document['supplier'])
        self.assertEqual(self.app.config, self.store.data)

    def test_leads_use_one_surface_and_survive_reconnect(self):
        self.enroll()
        self.assertEqual('hangar', self.messages[0][0])
        self.assertIn('15 min', self.messages[0][1])
        self.app.leave()
        self.app.enter('battle')
        self.now += 600
        self.app.tick()
        self.assertIn(('If-None-Match', '"sample"'), self.calls[0]['headers'])
        self.respond(None, 304)
        self.app.disconnect()
        self.app.enter('hangar')
        self.assertEqual(2, len(self.messages))
        self.assertEqual('battle', self.messages[1][0])
        self.assertIn('5 min', self.messages[1][1])
        self.assertNotIn('4.2', self.messages[1][1])

    def test_leads_upgrade_and_validation_preserve_other_settings(self):
        self.enroll()
        legacy = self.store.read()
        del legacy['leadMinutes']
        self.assertEqual(self.store.data, settings.decode(legacy))
        for invalid in (None, '10', [True], [10.5], [90], ['5']):
            self.assertEqual(self.store.data, settings.decode(dict(legacy, leadMinutes=invalid)))
            self.action('leadMinutes', value=invalid)
        self.assertEqual([15, 5], self.current['config']['leadMinutes'])
        self.store.fail = True
        self.action('leadMinutes', value=10)
        self.assertEqual('write', self.current['error'])
        self.assertEqual(self.store.data, self.current['config'])

    def test_selected_leads_fire_once_in_either_channel(self):
        self.assertEqual([15, 10, 5], self.current['offeredLeads'])
        self.action('leadMinutes', value=10)
        self.assertEqual([15, 10, 5], self.store.read()['leadMinutes'])
        self.enroll()
        self.app.enter('battle')
        self.now += 300
        self.app.tick()
        self.respond(None, 304)
        self.app.enter('hangar')
        self.action('leadMinutes', value=10)
        self.action('leadMinutes', value=10)
        self.now += 300
        self.app.tick()
        self.assertEqual(['hangar', 'battle', 'hangar'], [c for c, _ in self.messages])
        for minutes, (_, text) in zip([15, 10, 5], self.messages):
            self.assertIn('in %d min' % minutes, text)

    def test_only_ten_minutes_for_outage_and_restoration(self):
        for minutes in (15, 10, 5):
            self.action('leadMinutes', value=minutes)
        self.assertEqual([10], self.store.read()['leadMinutes'])
        self.enroll()
        self.now += 300
        self.app.tick()
        self.respond(None, 304)
        self.now += 300
        self.app.tick()
        self.respond(None, 304)
        self.assertEqual(1, len(self.messages))
        self.assertIn('Scheduled outage at 16:00 Kyiv time, in 10 min', self.messages[0][1])
        self.now = calendar.timegm((2026, 12, 12, 17, 50, 0))
        self.app.enter('battle')
        updated = document()
        updated['lastSuccessAt'] = '2026-12-12T17:50:00Z'
        self.respond(updated)
        self.assertEqual('battle', self.messages[-1][0])
        self.assertIn('Power expected back at 20:00 Kyiv time, in 10 min', self.messages[-1][1])

    def test_no_leads_keeps_schedule_and_emergency_alerts(self):
        self.action('leadMinutes', value=15)
        self.action('leadMinutes', value=5)
        self.enroll()
        self.assertEqual([], self.store.read()['leadMinutes'])
        self.assertEqual([], self.messages)
        updated = document()
        updated['hash'] = 'sha256:' + 'f' * 64
        self.action('refresh')
        self.respond(updated)
        self.assertIn('schedule has changed', self.messages[-1][1])
        updated['emergency']['active'] = True
        self.action('refresh')
        self.respond(updated)
        self.assertIn('Emergency', self.messages[-1][1])

    def test_chat_unavailable_catches_up_only_while_relevant(self):
        self.enroll()
        self.app.enter('battle')
        self.available = False
        self.now += 600
        self.app.tick()
        self.now += 60
        self.available = True
        self.app.enter('hangar')
        self.app.tick()
        self.assertEqual(2, len(self.messages))
        self.assertIn('4 min', self.messages[-1][1])

    def test_suppressed_channel_and_pending_request_timeout(self):
        self.enroll()
        self.action('battle')
        self.app.enter('battle')
        self.now += 600
        self.app.tick()
        self.now += 16
        self.app.tick()
        self.assertEqual('timeout', self.current['problem'])
        self.respond(document('other'))
        self.assertEqual('poe', self.app.document['supplier'])
        self.assertEqual(1, len(self.messages))
        self.now += 600
        self.app.tick()
        self.assertEqual('stale', self.current['view']['state'])

    def test_revisions_and_emergency_override_countdown(self):
        self.enroll()
        updated = document()
        updated['days'][0]['outages'][0]['from'] = '16:30'
        updated['hash'] = 'sha256:' + 'a' * 64
        self.action('refresh')
        self.respond(updated)
        self.assertIn('16:00 to 16:30', self.messages[-1][1])
        self.now += 600
        self.app.tick()
        self.respond(updated)
        self.assertEqual(2, len(self.messages))
        updated['emergency']['active'] = True
        for _ in range(2):
            self.action('refresh')
            self.respond(updated)
        self.assertEqual(3, len(self.messages))
        self.assertIn('Emergency', self.messages[-1][1])
        self.action('refresh')
        self.respond(None, 404)
        self.assertIsNone(self.current['view'])
        self.assertEqual('removed', self.current['problem'])

    def test_positions_are_per_placement_and_survive_a_reload(self):
        for value, offset in zip(settings.PLACEMENTS, (400, 900, 1400)):
            self.action('placement', value=value)
            self.action('move', value=value, x=offset, y=8500)
        self.action('reset', value='statusBar')
        self.action('language', value='uk')
        self.assertRaises(ValueError, self.action, 'move', value='statusBar', x=-1, y=2)
        self.assertEqual(dict(underBattle=[400, 8500], scheduleCard=[900, 8500]),
                         self.store.read()['positions'])
        self.assertEqual('uk', self.store.data['language'])

    def test_language_auto_and_override_survive_restarts(self):
        self.action('language', value='uk')
        self.action('language', value='invalid')
        self.assertEqual('uk', self.store.data['language'])
        self.app = Controller(self.store, self.fetch, self.publish, self.notify,
                              lambda: self.now, client_language='pt-BR')
        self.app.enter('hangar')
        self.assertEqual('uk', self.current['language'])
        self.assertEqual('pt_br', self.current['clientLanguage'])
        self.action('language', value='auto')
        self.assertEqual('pt_br', self.current['language'])
        self.assertEqual('auto', self.store.read()['language'])
        self.app = Controller(self.store, self.fetch, self.publish, self.notify,
                              lambda: self.now, client_language='de-DE')
        self.app.enter('hangar')
        self.assertEqual('de', self.current['language'])
        self.enroll()
        self.assertIn(ALERTS['de']['offSoon'].format(time='16:00', lead=15), self.messages[-1][1])
        self.action('language', value='ja')
        self.app.enter('battle')
        self.now += 600
        self.app.tick()
        self.assertEqual('battle', self.messages[-1][0])
        self.assertIn(ALERTS['ja']['offSoon'].format(time='16:00', lead=5), self.messages[-1][1])

    def test_all_language_choices_and_templates(self):
        self.assertEqual(set(UI), set(ALERTS))
        self.assertEqual(len(UI), len(set(strings['label'] for strings in UI.values())))
        for code, words in UI.items():
            self.assertEqual(code, settings.client_language(code))
            self.action('language', value=code)
            self.assertEqual(code, self.current['language'])
            self.assertEqual(code, self.store.read()['language'])
            self.assertEqual(set(UI['en']), set(words))
            for event, template in ALERTS[code].items():
                text = template.format(time='16:00', old='14:00', lead=10)
                self.assertTrue(text.encode('utf-8'), (code, event))
        self.assertEqual([], self.calls)

    def test_regional_language_ids(self):
        for code, expected in ((None, 'en'), ('unknown', 'en'), ('en_ZW', 'en'), ('uk-UA', 'uk'),
                               ('RU', 'ru'), ('sr-Latn', 'sr'), ('es_AR', 'es_419'), ('es-MX', 'es_419'),
                               ('es-ES', 'es'), ('PT_BR', 'pt_br'), ('pt-PT', 'pt'), ('nb_NO', 'no'),
                               ('zh', 'zh_cn'), ('zh-Hant-HK', 'zh_tw'), ('zh-SG', 'zh_cn'),
                               ('zh_TW', 'zh_tw'), ('ja_JP', 'ja'), ('ko-KR', 'ko')):
            self.assertEqual(expected, settings.client_language(code), code)
        self.assertEqual('auto', settings.decode(dict(schemaVersion=1, language='other'))['language'])
        for code in ('en', 'uk'):
            self.assertEqual(code, settings.decode(dict(schemaVersion=1, language=code))['language'])

    def test_supplier_labels_preserve_available_translations(self):
        data = index()
        data['suppliers'][0]['region'].update(en='Region', pl=u'Obwód')
        selected = settings.select(settings.catalog(data), 'poe', '4.2')
        saved = settings.decode(dict(schemaVersion=1, selected=selected, language='pl'))
        self.assertEqual(u'Obwód', saved['selected']['region']['pl'])
        self.assertEqual('Region', saved['selected']['region']['en'])
        self.assertEqual('POE', saved['selected']['provider']['en'])

    def test_invalid_index_and_disconnected_callback(self):
        data = index()
        data['suppliers'][0]['queues'][0]['id'] = '0/1'
        self.action('index')
        self.respond(data)
        self.assertEqual([], self.providers)
        self.action('index')
        self.app.disconnect()
        self.respond(index())
        self.assertEqual([], self.app.providers)


if __name__ == '__main__':
    unittest.main()
