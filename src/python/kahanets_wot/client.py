"""WoT-specific adapters for the hangar, clock and local notification surfaces."""
import json
import logging
import weakref

import BattleReplay
import BigWorld
from PlayerEvents import g_playerEvents
from frameworks.wulf import ViewModel
from gui import SystemMessages
from helpers import getClientLanguage

from kahanets_wot import settings
from kahanets_wot.controller import Controller


LOG = logging.getLogger('Kahanets')
ASSETS = 'coui://gui/gameface/mods/rcooler/kahanets_wot/'
_models = weakref.WeakSet()
_controller = None
_callback = None
_events = []
_presenter = None
_original = None
_extension = None
_index_json = '[]'
_state_json = '{}'


def _replaying():
    return bool(getattr(BattleReplay.g_replayCtrl, 'isPlaying', False))


def _notify(context, message):
    if _replaying():
        return False
    try:
        if context == 'hangar':
            SystemMessages.pushMessage(message.encode('utf-8'), type=SystemMessages.SM_TYPE.Information)
            return True
        if context == 'battle':
            # Use only the local battle view. Never use an active chat channel.
            from messenger import MessengerEntry
            from messenger.m_constants import MESSENGER_SCOPE

            entry = MessengerEntry.g_instance.gui.getEntry(MESSENGER_SCOPE.BATTLE)
            view = getattr(entry, '_BattleEntry__view', None)
            if not callable(view) or view() is None:
                return False
            entry.addClientMessage(message.encode('utf-8'))
            return True
    except Exception:
        LOG.warning('Local notification unavailable')
    return False


def _publish(snapshot, providers):
    global _state_json, _index_json
    _state_json = snapshot
    _index_json = json.dumps(providers, separators=(',', ':'))
    for model in list(_models):
        try:
            model.sync()
        except Exception:
            _models.discard(model)


class KahanetsModel(ViewModel):
    __slots__ = ('onAction',)

    def __init__(self):
        super(KahanetsModel, self).__init__(properties=2, commands=1)
        self.onAction += self._action
        _models.add(self)

    def _initialize(self):
        super(KahanetsModel, self)._initialize()
        self._addStringProperty('stateJson', _state_json)
        self._addStringProperty('indexJson', _index_json)
        self.onAction = self._addCommand('onAction')

    def sync(self):
        if self._getString(1) != _index_json:
            self._setString(1, _index_json)
        self._setString(0, _state_json)

    def _action(self, args):
        if not _controller or _replaying() or not args or _controller.context != 'hangar':
            return
        try:
            if args.get('action') == 'feedback':
                selected = _controller.config['selected']
                if selected and selected.get('feedback') in settings.FEEDBACK:
                    BigWorld.wg_openWebBrowser(str(selected['feedback']))
            else:
                _controller.command(args)
            self.sync()
        except (ValueError, TypeError, KeyError):
            LOG.warning('Ignored invalid hangar action')
        except Exception:
            LOG.exception('Could not update hangar UI')


def _attach():
    global _original, _presenter, _extension
    from gui.impl.lobby.hangar.presenters import vehicle_statistics_presenter as presenter
    from openwg_gameface import gf_mod_inject

    original = presenter.VehicleStatisticsModel
    defaults = original.__init__.im_func.func_defaults
    if defaults != (1, 0):
        raise RuntimeError('Unsupported hangar statistics model')

    # Only replace the presenter's factory reference, leaving the generated
    # class, native properties and HCP's VehicleFilterModel untouched.
    class HangarModel(original):
        __slots__ = ()

        def __init__(self, properties=1, commands=0):
            super(HangarModel, self).__init__(properties=properties + 2, commands=commands)

        def _initialize(self):
            super(HangarModel, self)._initialize()
            gf_mod_inject(self, 'KahanetsWoT', styles=[ASSETS + 'hangar.css'],
                          modules=[ASSETS + 'hangar.js'])
            self._addViewModelProperty('kahanetsWot', KahanetsModel())

    _presenter, _original, _extension = presenter, original, HangarModel
    presenter.VehicleStatisticsModel = HangarModel


def _poll():
    global _callback
    _callback = None
    if not _controller:
        return
    try:
        if _replaying():
            _controller.disconnect()
        else:
            _controller.tick()
    except Exception:
        LOG.exception('Unable to update the schedule')
    if _controller and _controller.online:
        _callback = BigWorld.callback(3.0, _poll)


def _enter(context):
    if not _controller or _replaying():
        return
    try:
        _controller.enter(context)
    except Exception:
        LOG.exception('Could not refresh Kahanets on entering %s', context)
    if _callback is None:
        _poll()


def _hangar(*args, **kwargs):
    _enter('hangar')


def _battle(*args, **kwargs):
    _enter('battle')


def _leave(*args, **kwargs):
    if _controller:
        _controller.leave()


def _disconnect(*args, **kwargs):
    global _callback
    if _controller:
        _controller.disconnect()
    if _callback is not None:
        BigWorld.cancelCallback(_callback)
        _callback = None


def start():
    global _controller
    if _controller:
        return
    _controller = Controller(settings.SettingsFile(), BigWorld.fetchURL, _publish, _notify,
                             client_language=getClientLanguage())
    _attach()
    for event, handler in (
            (g_playerEvents.onAccountShowGUI, _hangar),
            (g_playerEvents.onAvatarReady, _battle),
            (g_playerEvents.onAccountBecomeNonPlayer, _leave),
            (g_playerEvents.onAvatarBecomeNonPlayer, _leave),
            (g_playerEvents.onDisconnected, _disconnect)):
        event += handler
        _events.append((event, handler))
    LOG.info('Kahanets loaded')


def stop():
    global _controller, _presenter, _extension, _original
    _disconnect()
    while _events:
        event, handler = _events.pop()
        event -= handler
    if _presenter and _presenter.VehicleStatisticsModel is _extension:
        _presenter.VehicleStatisticsModel = _original
    _models.clear()
    _controller = _presenter = _extension = _original = None
