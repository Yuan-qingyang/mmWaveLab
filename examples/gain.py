"""Load explicitly with --plugin examples/gain.py."""
API = 1


def register(api):
    api.algorithm("lab.gain", "增益", lambda x, fs, gain: x * gain, {"gain": ("倍数", 1.0, 0.0, 5.0, 0.1)})
