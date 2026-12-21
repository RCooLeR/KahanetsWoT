import unittest
import json
import sys
from kahanets_wot import schedule as s


class ScheduleTest(unittest.TestCase):
    def document(self):
        return dict(schema='kahanets.queue/1', supplier='poe', queue='1.1',
                    version=1, hash='sha256:' + 'a'*64, status='ok', source='example',
                    checkedAt='2026-12-12T12:00:00Z', changedAt='2026-12-12T12:00:00Z',
                    lastSuccessAt='2026-12-12T12:00:00Z',
                    emergency=dict(active=False, since=None, text=None),
                    days=[dict(date='2026-12-12', state='planned', outages=[
                        dict(kind='planned', **{'from': '14:15', 'to': '16:00'})])])

    def test_reminder(self):
        doc = self.document()
        s.validate(doc, 'poe', '1.1')
        view = s.evaluate(doc, s._utc('2026-12-12T12:00:45Z'))
        self.assertEqual(('offSoon', 15, 15), (view['state'], view['minutes'], s.reminder(view, [15, 5])))
        self.assertIsNone(s.reminder(view, [10, 5]))

    def test_stale_and_emergency(self):
        doc = self.document()
        now = s._utc('2026-12-12T12:20:00Z')
        self.assertEqual('stale', s.evaluate(doc, now)['state'])
        doc['emergency']['active'] = True
        self.assertIsNone(s.reminder(s.evaluate(doc, now), [15, 10, 5]))
        self.assertEqual('emergency', s.evaluate(doc, now)['state'])

    def test_missing_and_invalid(self):
        doc = self.document()
        doc['days'] = []
        self.assertEqual('unknown', s.evaluate(doc, s._utc('2026-12-12T12:00:00Z'))['state'])
        doc['version'] = True
        self.assertRaises(ValueError, s.validate, doc, 'poe', '1.1')

    def test_unicode_and_five_minutes(self):
        doc = json.loads(json.dumps(self.document()))
        s.validate(doc, 'poe', '1.1')
        view = s.evaluate(doc, s._utc('2026-12-12T12:10:59Z'))
        self.assertEqual(5, s.reminder(view, [5]))

    def test_numeric_dates_do_not_need_embedded_locale_tables(self):
        doc = json.loads(json.dumps(self.document()))
        doc['lastSuccessAt'] = u'2026-12-12T14:00:00.010+02:00'
        old = sys.modules.get('_strptime')
        sys.modules['_strptime'] = None
        try:
            s.validate(doc, 'poe', '1.1')
            view = s.evaluate(doc, s._utc(doc['lastSuccessAt']))
            self.assertEqual(('14:00', '14:15', 15), (view['now'], view['time'], view['minutes']))
        finally:
            if old is None:
                sys.modules.pop('_strptime', None)
            else:
                sys.modules['_strptime'] = old

    def test_numeric_dates_reject_invalid_values(self):
        for invalid in ('2026-02-30T00:00:00Z', '2026-12-21T24:00:00Z', '2026-12-21T00:00:00+25:30'):
            self.assertRaises(ValueError, s._utc, invalid)

    def test_possible_and_none(self):
        doc = self.document()
        doc['days'][0]['outages'][0]['kind'] = 'possible'
        view = s.evaluate(doc, s._utc('2026-12-12T12:00:00Z'))
        self.assertEqual('possible', view['state'])
        self.assertIsNone(s.reminder(view, [15, 10, 5]))
        doc['days'][0].update(state='none', outages=[])
        self.assertEqual('none', s.evaluate(doc, s._utc('2026-12-12T12:00:00Z'))['state'])

    def test_unknown_midnight(self):
        doc = self.document()
        doc['lastSuccessAt'] = '2026-12-12T21:55:00Z'
        doc['days'][0]['outages'] = [dict(kind='planned', **{'from': '23:00', 'to': '24:00'})]
        view = s.evaluate(doc, s._utc('2026-12-12T21:55:00Z'))
        self.assertEqual('unknown', view['state'])
        self.assertIsNone(view['target'])
        self.assertIsNone(s.reminder(view, [15, 10, 5]))

    def test_dst(self):
        self.assertEqual(7200, s._offset(s._utc('2026-03-29T00:59:59Z')))
        self.assertEqual(10800, s._offset(s._utc('2026-03-29T01:00:00Z')))
        self.assertEqual(7200, s._offset(s._utc('2026-10-25T01:00:00Z')))

    def test_midnight_continuity(self):
        doc = self.document()
        doc['lastSuccessAt'] = '2026-12-12T21:55:00Z'
        doc['days'][0]['outages'] = [dict(kind='planned', **{'from': '23:00', 'to': '24:00'})]
        doc['days'].append(dict(date='2026-12-13', state='planned', outages=[dict(kind='planned', **{'from': '00:00', 'to': '01:00'})]))
        view = s.evaluate(doc, s._utc('2026-12-12T21:55:00Z'))
        self.assertEqual(('onSoon', '01:00', 65), (view['state'], view['time'], view['minutes']))


if __name__ == '__main__':
    unittest.main()
