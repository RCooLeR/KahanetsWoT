"""Read catalogs for tests and builds. The game receives precompiled strings."""
import json
import os
import string


LANGUAGES = (
    'bg', 'cs', 'da', 'de', 'el', 'en', 'es', 'es_419', 'fi', 'fr', 'hr', 'hu',
    'it', 'ja', 'ko', 'lt', 'lv', 'nl', 'no', 'pl', 'pt', 'pt_br', 'ro', 'ru',
    'sr', 'sv', 'th', 'tr', 'uk', 'vi', 'zh_cn', 'zh_tw',
)
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'locales')


def unique_keys(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('Duplicate translation key')
    return data


def read(code):
    with open(os.path.join(ROOT, code + '.json'), 'rb') as stream:
        return json.load(stream, object_pairs_hook=unique_keys)


def fields(value):
    return sorted(name for _, name, _, _ in string.Formatter().parse(value) if name is not None)


def validate(code, data, reference):
    if set(data) != set(reference) or not data['label'].strip():
        raise ValueError('Invalid catalog: ' + code)
    for section in ('ui', 'alerts'):
        expected = reference[section]
        if set(data[section]) != set(expected):
            raise ValueError('Mismatched %s keys in %s' % (section, code))
        for key, value in data[section].items():
            if (not isinstance(value, basestring) or not value or value != value.strip() or
                    fields(value) != fields(expected[key])):
                raise ValueError('Invalid translation: %s.%s.%s' % (code, section, key))


def load():
    reference = read('en')
    ui, alerts = {}, {}
    for code in LANGUAGES:
        data = reference if code == 'en' else read(code)
        validate(code, data, reference)
        ui[code] = dict(data['ui'], label=data['label'])
        alerts[code] = dict(data['alerts'], brand=u'[%s] ' % data['ui']['name'])
    return ui, alerts


UI, ALERTS = load()
