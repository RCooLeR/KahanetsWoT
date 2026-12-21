# -*- coding: utf-8 -*-
"""Keep alerts local, deduplicated, and independent of UI creation/destruction."""
from __future__ import unicode_literals

from kahanets_wot import schedule
from kahanets_wot.translations import ALERTS


class Alerts(object):
    def __init__(self):
        self.sent = set()
        self.pending = None
        self.missed = None
        self.previous_state = None

    def revision(self, previous, current, now):
        # Evaluate both plans at the same instant so a refresh crossing a
        # minute boundary does not look like a reschedule.
        old = schedule.evaluate(previous, now) if previous else None
        new = schedule.evaluate(current, now)
        if new['state'] == 'emergency':
            if not previous or not previous['emergency']['active']:
                self.pending = ('emergency', '')
        elif previous and previous['emergency']['active']:
            self.pending = ('cleared', '')
        elif previous and previous['hash'] != current['hash']:
            moved = (old['state'] == new['state'] == 'offSoon' and
                     old['tomorrow'] == new['tomorrow'] and old['time'] != new['time'])
            self.pending = ('moved', old['time']) if moved else ('changed', '')
        if self.pending:
            self.missed = None

    def dispatch(self, view, now, context, config, language, notify):
        state = view['state']
        if state == 'stale' and self.previous_state != 'stale':
            self.pending = ('stale', '')
        elif self.pending and self.pending[0] == 'stale' and state != 'stale':
            self.pending = None
        self.previous_state = state
        leads = config['leadMinutes']
        lead = schedule.reminder(view, leads)
        key = (state, view['target'], lead)
        self.sent = set(k for k in self.sent if k[1] > now)
        if self.missed and (self.missed[:2] != key[:2] or self.missed[1] <= now or self.missed[2] not in leads):
            self.missed = None
        if not context:
            if lead and key not in self.sent:
                self.missed = key
            return
        words = ALERTS[language]
        event, old = self.pending or (None, '')
        self.pending = None
        if lead and key not in self.sent:
            event = state
            self.sent.add(key)
            self.missed = None
        elif self.missed and context == 'hangar':
            self.sent.add(self.missed)
            self.missed = None
            event = state
        if not event or not config[context]:
            return
        message = words[event].format(old=old, time=view['time'], lead=view['minutes'])
        delivered = notify(context, words['brand'] + message)
        if not delivered and context == 'battle':
            if event in ('offSoon', 'onSoon'):
                self.missed = key
            else:
                self.pending = (event, old)
