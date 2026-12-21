"""The UI and network boundary for one queue and three independent anchors."""
import errno
import json
import os
import re

from kahanets_wot.translations import ALERTS


PLACEMENTS = ('underBattle', 'scheduleCard', 'statusBar')
OFFERED_LEADS = (15, 10, 5)
LANGUAGES = ('auto',) + tuple(sorted(ALERTS))
FEEDBACK = (
    'https://t.me/OUTAGE_CHAT',
    'https://github.com/uapowerguardkit/outage-data-ua/issues',
    'https://github.com/vn-progr/gpv-voe-vinnytsia/issues',
    'https://github.com/oldevnet/eos_ua/issues',
)
PATH = os.path.join('mods', 'configs', 'RCooLeR', 'kahanets_wot.json')


def client_language(value):
    """Resolve WoT locale IDs and regional Windows/Steam forms."""
    code = (value or '').lower().replace('-', '_')
    if code in ALERTS:
        return code
    base, _, region = code.partition('_')
    if base == 'zh':
        return 'zh_tw' if region.startswith(('tw', 'hant', 'hk', 'mo')) else 'zh_cn'
    if base == 'es' and region and region not in ('es', 'eu'):
        return 'es_419'
    base = {'ua': 'uk', 'cz': 'cs', 'nb': 'no', 'nn': 'no', 'gr': 'el',
            'jp': 'ja', 'kr': 'ko', 'vn': 'vi', 'br': 'pt_br'}.get(base, base)
    return base if base in ALERTS else 'en'


def defaults():
    return dict(schemaVersion=1, language='auto', placement=PLACEMENTS[0],
                positions={}, selected=None, hangar=True, battle=True, leadMinutes=[15, 5])


def text(value, limit=160):
    if not isinstance(value, basestring) or not value or len(value) > limit:
        raise ValueError('Invalid text')
    if any(ord(c) < 32 for c in value):
        raise ValueError('Control character')
    return value


def identifier(value, supplier=False):
    pattern = r'^[a-z][a-z0-9-]*\Z' if supplier else r'^[a-zA-Z0-9]+(?:\.[a-zA-Z0-9]+)*\Z'
    if not re.match(pattern, text(value, 64)) or value == 'emergency':
        raise ValueError('Invalid identifier')
    return value


def localized(labels):
    uk = text(labels['uk'], 256)
    names = dict(uk=uk, en=text(labels.get('en') or uk, 256))
    for code, label in labels.items():
        if code in ALERTS and code not in names and label:
            names[code] = text(label, 256)
    return names


def catalog(document):
    if document['schema'] != 'kahanets.index/1' or not isinstance(document['suppliers'], list):
        raise ValueError('Invalid index')
    providers = []
    seen = set()
    for item in document['suppliers']:
        key = identifier(item['id'], True)
        if key in seen:
            raise ValueError('Duplicate supplier')
        seen.add(key)
        queues = []
        ids = set()
        for entry in item['queues']:
            queue = identifier(entry['id'])
            if queue in ids:
                raise ValueError('Duplicate queue')
            ids.add(queue)
            queues.append(dict(id=queue, name=text(entry['name'], 64)))
        if not queues:
            continue
        source = item.get('attribution') or {}
        providers.append(dict(id=key, name=localized(item['name']), region=localized(item['region']),
                              queues=queues, credit=localized(source['text']) if source else None,
                              feedback=source.get('feedbackUrl') if source.get('feedbackUrl') in FEEDBACK else None))
    if not providers:
        raise ValueError('Empty index')
    return providers


def select(providers, supplier_id, queue_id):
    for provider in providers:
        if provider['id'] == supplier_id:
            for queue in provider['queues']:
                if queue['id'] == queue_id:
                    return dict(supplier=supplier_id, queue=queue_id, label=queue['name'],
                                region=provider['region'], provider=provider['name'],
                                credit=provider['credit'], feedback=provider['feedback'])
    raise ValueError('Unknown queue')


def position(x, y):
    if any(type(n) not in (int, long, float) or not 0 <= n <= 10000 for n in (x, y)):
        raise ValueError('Invalid position')
    return [int(round(x)), int(round(y))]


def decode(raw):
    if raw['schemaVersion'] != 1:
        raise ValueError('Unsupported settings')
    result = defaults()
    for name, choices in (('placement', PLACEMENTS), ('language', LANGUAGES)):
        if raw.get(name) in choices:
            result[name] = raw[name]
    for name in ('hangar', 'battle'):
        if type(raw.get(name)) is bool:
            result[name] = raw[name]
    leads = raw.get('leadMinutes')
    if isinstance(leads, list) and all(type(n) in (int, long) and n in OFFERED_LEADS for n in leads):
        result['leadMinutes'] = [n for n in OFFERED_LEADS if n in leads]
    for name, point in raw.get('positions', {}).items():
        if name in PLACEMENTS and isinstance(point, list) and len(point) == 2:
            result['positions'][name] = position(*point)
    item = raw.get('selected')
    if item is not None:
        result['selected'] = dict(
            supplier=identifier(item['supplier'], True), queue=identifier(item['queue']),
            label=text(item['label'], 64), region=localized(item['region']),
            provider=localized(item['provider']),
            credit=localized(item['credit']) if item.get('credit') else None,
            feedback=item.get('feedback') if item.get('feedback') in FEEDBACK else None)
    return result


class SettingsFile(object):
    def __init__(self, path=PATH):
        self.path = path

    def read(self):
        for filename in (self.path, self.path + '.previous'):
            try:
                with open(filename, 'rb') as stream:
                    return decode(json.loads(stream.read(32768)))
            except (IOError, ValueError, TypeError, KeyError, AttributeError):
                continue
        return defaults()

    def write(self, values):
        payload = json.dumps(decode(values), sort_keys=True, indent=2)
        folder = os.path.dirname(self.path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        temporary = self.path + '.new'
        backup = self.path + '.previous'
        with open(temporary, 'wb') as stream:
            stream.write(payload)
            stream.flush()
            if hasattr(os, 'fsync'):
                os.fsync(stream.fileno())
        # Python 2 on Windows cannot rename over an existing file. Keep a readable
        # previous generation throughout the swap, including after a crash.
        if os.path.isfile(self.path):
            try:
                os.remove(backup)
            except OSError as error:
                if error.errno != errno.ENOENT:
                    raise
            os.rename(self.path, backup)
        try:
            os.rename(temporary, self.path)
        except OSError:
            if os.path.isfile(backup) and not os.path.exists(self.path):
                os.rename(backup, self.path)
            raise
        if os.path.isfile(backup):
            try:
                os.remove(backup)
            except OSError:
                # The new selection is committed even if cleanup is deferred.
                pass
