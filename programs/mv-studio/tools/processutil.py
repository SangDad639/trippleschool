"""Launch noninteractive helpers without a Windows console, preserving logs and errors."""
import os
import subprocess as _subprocess


def hidden_options(options):
    options = dict(options)
    if os.name == "nt":
        flags = options.get("creationflags", 0)
        # DETACHED_PROCESS suppresses CREATE_NO_WINDOW and lets descendants flash consoles.
        options["creationflags"] = (flags & ~_subprocess.DETACHED_PROCESS) | _subprocess.CREATE_NO_WINDOW
    return options


def run(*args, **kwargs):
    return _subprocess.run(*args, **hidden_options(kwargs))


def call(*args, **kwargs):
    return _subprocess.call(*args, **hidden_options(kwargs))


def check_output(*args, **kwargs):
    return _subprocess.check_output(*args, **hidden_options(kwargs))


def check_call(*args, **kwargs):
    return _subprocess.check_call(*args, **hidden_options(kwargs))


class Popen(_subprocess.Popen):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **hidden_options(kwargs))


def __getattr__(name):
    return getattr(_subprocess, name)
