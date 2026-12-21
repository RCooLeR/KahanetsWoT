"""Build the uncompressed mod and optionally a versioned installation bundle."""
from __future__ import print_function

import argparse
import hashlib
import imp
import io
import json
import marshal
import os
import pprint
import re
import struct
import sys
import types
import xml.etree.ElementTree as ET
import zipfile


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INJECTOR = 'net.openwg.gameface_1.2.2.wotmod'
INJECTOR_SHA256 = '2bb65f28663e3ab34b5a1102a1bbd1f6e17a65e1f6a898a8645c4ab732b50184'
PACKAGE = 'com.rcooler.kahanets_wot'
ASSETS = 'res/gui/gameface/mods/rcooler/kahanets_wot/'
SCRIPTS = 'res/scripts/client/'
MODULES = ('__init__', 'settings', 'schedule', 'alerts', 'controller', 'client')


def read(path):
    with open(path, 'rb') as stream:
        return stream.read()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def module(source, path):
    code = compile(source, path, 'exec', 0, True)
    return imp.get_magic() + struct.pack('<I', 0) + marshal.dumps(code)


def package(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_STORED) as archive:
        for path in sorted(entries):
            archive.writestr(zipfile.ZipInfo(path), entries[path])
    with zipfile.ZipFile(buffer) as archive:
        require(archive.testzip() is None, 'ZIP integrity failure')
        for info in archive.infolist():
            require(info.compress_type == zipfile.ZIP_STORED, 'WoT requires stored entries')
            require(archive.read(info) == entries[info.filename], 'Package round-trip failed')
    return buffer.getvalue()


def code_objects(code):
    yield code
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            for child in code_objects(value):
                yield child


def inspect_client(root):
    """Read only the installed game scripts. Never import or execute them."""
    version = ET.parse(os.path.join(root, 'version.xml')).getroot()
    match = re.search(r'\bv\.(2\.\d+\.\d+\.\d+)\b', version.findtext('version') or '')
    require(match and (version.findtext('meta/realm') or '').strip() == 'EU', 'Expected a WoT 2.x EU client')
    with zipfile.ZipFile(os.path.join(root, 'res', 'packages', 'scripts.pkg')) as archive:
        def inspect(path, name, arguments, required=()):
            payload = archive.read('scripts/client/' + path + '.pyc')
            require(payload[:4] == imp.get_magic(), 'Unsupported client bytecode')
            for code in code_objects(marshal.loads(payload[8:])):
                if code.co_name == name and code.co_varnames[:code.co_argcount] == arguments:
                    if set(required).issubset(code.co_names):
                        return code
            raise ValueError('Client API has changed: ' + path + ' / ' + name)

        model = 'gui/impl/gen/view_models/views/lobby/hangar/sub_views/vehicle_statistics_model'
        owner = inspect(model, 'VehicleStatisticsModel', (), ('__init__', '_initialize'))
        require(tuple(c for c in owner.co_consts if type(c) is int) == (1, 0), 'Review model capacity')
        inspect(model, '__init__', ('self', 'properties', 'commands'))
        inspect(model, '_initialize', ('self',), ('_addMapProperty',))
        inspect('gui/impl/lobby/hangar/presenters/vehicle_statistics_presenter', '__init__',
                ('self', 'vehiclesComponent', 'accountStyles'), ('VehicleStatisticsModel',))
        inspect('gui/SystemMessages', 'pushMessage', ('text', 'type', 'priority', 'messageData', 'savedData'))
        inspect('messenger/gui/entry_decorator', 'getEntry', ('self', 'scope'))
        inspect('messenger/gui/Scaleform/battle_entry', 'addClientMessage',
                ('self', 'message', 'isCurrentPlayer'), ('_BattleEntry__view', 'addMessage'))
        inspect('gui/platform/base/request', '_urlFetcher',
                ('url', 'callback', 'headers', 'timeout', 'method', 'postData'), ('fetchURL',))
        inspect('PlayerEvents', '__init__', ('self',), ('onAccountShowGUI', 'onAvatarReady',
                'onAccountBecomeNonPlayer', 'onAvatarBecomeNonPlayer', 'onDisconnected'))
    return match.group(1)


def build():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-root', help='Read-only EU client verification')
    parser.add_argument('--gameface', help='Pinned unmodified OpenWG package for the install ZIP')
    args = parser.parse_args()
    require(sys.version_info[:3] == (2, 7, 18), 'Use Python 2.7.18')
    require(not args.gameface or args.game_root, '--gameface requires --game-root')
    game = inspect_client(args.game_root) if args.game_root else None
    if game:
        print('Checked client API signatures for EU ' + game)
    meta = read(os.path.join(ROOT, 'meta.xml'))
    tree = ET.fromstring(meta)
    version = tree.findtext('version')
    require(tree.findtext('id') == PACKAGE and re.match(r'^\d+\.\d+\.\d+\Z', version), 'Invalid metadata')
    entries = {'meta.xml': meta}
    # Build Gameface and native strings from the same checked catalogs. The game
    # needs no file access or external translation service at runtime.
    sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))
    from kahanets_wot.translations import ALERTS, UI
    translation_path = 'kahanets_wot/translations.py'
    entries[SCRIPTS + translation_path + 'c'] = module(
        'ALERTS = ' + pprint.pformat(ALERTS), 'scripts/client/' + translation_path)
    locales = 'const copy = ' + json.dumps(UI, sort_keys=True, separators=(',', ':')) + ';\n'
    paths = ['kahanets_wot/' + name + '.py' for name in MODULES]
    for path in paths + ['mod_kahanets_wot.py']:
        filename = path if '/' in path else 'gui/mods/' + path
        src = read(os.path.join(ROOT, 'src', 'python', path))
        entries[SCRIPTS + filename + 'c'] = module(src, 'scripts/client/' + filename)
    entries[ASSETS + 'hangar.js'] = locales + read(os.path.join(ROOT, 'src', 'gameface', 'hangar.js'))
    entries[ASSETS + 'hangar.css'] = read(os.path.join(ROOT, 'src', 'gameface', 'hangar.css'))
    name = PACKAGE + '_' + version + '.wotmod'
    outputs = {name: package(entries)}
    if args.gameface:
        gameface = read(args.gameface)
        require(hashlib.sha256(gameface).hexdigest() == INJECTOR_SHA256, 'Unexpected Gameface package')
        prefix = 'mods/' + game + '/'
        outputs['KahanetsWoT_' + version + '_EU_' + game + '.zip'] = package({
            prefix + name: outputs[name],
            prefix + 'net.openwg/' + INJECTOR: gameface,
        })
    destination = os.path.join(ROOT, 'dist')
    if not os.path.isdir(destination):
        os.makedirs(destination)
    with open(os.path.join(destination, 'locales.js'), 'wb') as stream:
        stream.write(locales)
    for filename, data in sorted(outputs.items()):
        with open(os.path.join(destination, filename), 'wb') as stream:
            stream.write(data)
        print('%s  %s' % (hashlib.sha256(data).hexdigest(), filename))


if __name__ == '__main__':
    build()
