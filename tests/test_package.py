from importlib.metadata import version

import reply_canary


def test_installed_version():
    assert version("reply-canary") == reply_canary.__version__
