"""Wargaming EU mod entry point. Loading the game must never depend on our UI."""
import logging

from kahanets_wot import client


def init():
    try:
        client.start()
    except Exception:
        logging.getLogger('Kahanets').exception('Could not initialize Kahanets')
        client.stop()


def fini():
    client.stop()
