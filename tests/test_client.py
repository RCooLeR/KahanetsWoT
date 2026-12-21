"""Minimal client doubles, without importing any installed game scripts."""
import json
import sys
import types
import unittest
from contextlib import contextmanager


class Event(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self

    def __isub__(self, fn):
        self.remove(fn)
        return self

    def fire(self, *args):
        for handler in list(self):
            handler(*args)


class ViewModel(object):
    def __init__(self, properties, commands):
        self.data = []
        self._initialize()
        if properties != len(self.data):
            raise AssertionError('Wrong allocated property count')

    def _initialize(self):
        pass

    def _addViewModelProperty(self, name, value):
        self.data.append((name, value))

    _addStringProperty = _addViewModelProperty

    def _addCommand(self, name):
        return Event()

    def _getString(self, index):
        return self.data[index][1]

    def _setString(self, index, value):
        self.data[index] = self.data[index][0], value


class Original(ViewModel):
    __slots__ = ()

    def __init__(self, properties=1, commands=0):
        super(Original, self).__init__(properties, commands)

    def _initialize(self):
        self._addViewModelProperty('statistics', {})


@contextmanager
def stub_client():
    originals = {}

    def install(path, **attrs):
        parent, _, name = path.rpartition('.')
        if parent and parent not in originals:
            install(parent)
        originals[path] = sys.modules.get(path)
        mod = types.ModuleType(path)
        mod.__dict__.update(attrs)
        sys.modules[path] = mod
        if parent:
            setattr(sys.modules[parent], name, mod)
        return mod

    class Bag(object):
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class BattleEntry(object):
        def __init__(self):
            self.attached = True
            self.messages = []

        def __view(self):
            return self if self.attached else None

        def addClientMessage(self, text):
            self.messages.append(text)

    events = Bag(onAccountShowGUI=Event(), onAccountBecomeNonPlayer=Event(),
                 onAvatarReady=Event(), onAvatarBecomeNonPlayer=Event(), onDisconnected=Event())
    chat = BattleEntry()
    gui = Bag(getEntry=lambda scope: chat if scope == 'battle' else None)
    calls, timers, lobby = [], [], []
    install('BigWorld', callback=lambda seconds, fn: timers.append(fn) or fn,
            cancelCallback=timers.remove, fetchURL=lambda **kw: calls.append(kw))
    replay = install('BattleReplay', g_replayCtrl=Bag(isPlaying=False))
    install('PlayerEvents', g_playerEvents=events)
    install('frameworks.wulf', ViewModel=ViewModel)
    install('gui.SystemMessages', pushMessage=lambda text, type: lobby.append(text),
            SM_TYPE=Bag(Information=1))
    presenter = install('gui.impl.lobby.hangar.presenters.vehicle_statistics_presenter',
                        VehicleStatisticsModel=Original)
    install('messenger.MessengerEntry', g_instance=Bag(gui=gui))
    install('messenger.m_constants', MESSENGER_SCOPE=Bag(BATTLE='battle'))
    install('helpers', getClientLanguage=lambda: 'uk')
    install('openwg_gameface', gf_mod_inject=lambda model, name, **options:
            model._addViewModelProperty('ModInjectModel', options))
    try:
        from kahanets_wot import client
        yield Bag(client=client, events=events, timers=timers, chat=chat, lobby=lobby,
                  calls=calls, presenter=presenter, replay=replay.g_replayCtrl)
    finally:
        for path in ['mod_kahanets_wot', 'kahanets_wot.client']:
            sys.modules.pop(path, None)
        import kahanets_wot
        if hasattr(kahanets_wot, 'client'):
            delattr(kahanets_wot, 'client')
        for path, mod in originals.items():
            if mod is None:
                del sys.modules[path]
            else:
                sys.modules[path] = mod


class ClientTest(unittest.TestCase):
    def test_mod_lifecycle_and_model_actions(self):
        with stub_client() as game:
            import mod_kahanets_wot as mod
            from kahanets_wot import settings
            store = settings.SettingsFile
            writes = []
            settings.SettingsFile = lambda: type('Memory', (object,), {
                'read': lambda self: settings.defaults(),
                'write': lambda self, data: writes.append(data)})()
            try:
                mod.init()
                mod.init()
                self.assertEqual(1, len(game.events.onAccountShowGUI))
                game.events.onAccountShowGUI.fire(False)
                native = game.presenter.VehicleStatisticsModel()
                self.assertEqual(['statistics', 'ModInjectModel', 'kahanetsWot'],
                                 [entry[0] for entry in native.data])
                assets = native.data[1][1]
                self.assertTrue(assets['modules'][0].endswith('hangar.js'))
                ui = native.data[2][1]
                self.assertEqual('auto', json.loads(ui._getString(0))['config']['language'])
                self.assertEqual('uk', json.loads(ui._getString(0))['language'])
                ui.onAction.fire({'action': 'move', 'value': 'underBattle', 'x': 5500, 'y': 1200})
                self.assertEqual([5500, 1200], writes[0]['positions']['underBattle'])
                ui.onAction.fire({'action': 'index'})
                self.assertEqual(1, len(game.calls))
                game.events.onAccountBecomeNonPlayer.fire()
                game.events.onAvatarReady.fire()
                ui.onAction.fire({'action': 'language', 'value': 'en'})
                self.assertEqual(1, len(writes))
                self.assertEqual(1, len(game.timers))
                game.events.onDisconnected.fire()
                self.assertEqual([], game.timers)
            finally:
                mod.fini()
                settings.SettingsFile = store
            self.assertIs(game.presenter.VehicleStatisticsModel, Original)
            self.assertFalse(any(vars(game.events).values()))

    def test_client_only_notification_and_replay_guard(self):
        with stub_client() as game:
            notify = game.client._notify
            self.assertTrue(notify('hangar', u'schedule'))
            self.assertTrue(notify('battle', u'private'))
            game.chat.attached = False
            self.assertFalse(notify('battle', u'no view'))
            game.chat.attached = True
            game.replay.isPlaying = True
            self.assertFalse(notify('battle', u'replay'))
            self.assertFalse(notify('hangar', u'replay'))
            self.assertEqual(['private'], game.chat.messages)
            self.assertEqual(['schedule'], game.lobby)


if __name__ == '__main__':
    unittest.main()
