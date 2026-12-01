#!/usr/bin/env python3

import re
from pathlib import Path

from setuptools import setup

APP = ["OnAir.py"]
_match = re.search(r'^VERSION = "([^"]+)"', Path("OnAir.py").read_text(), re.MULTILINE)
assert _match, "VERSION not found in OnAir.py"
VERSION = _match.group(1)
DATA_FILES = [".onair.ini", "onair.png", "onair-template.png"]
OPTIONS = {
    "argv_emulation": True,
    "iconfile": "onair.icns",
    "plist": {
        "CFBundleIdentifier": "no.synth.OnAir",
        "CFBundleShortVersionString": VERSION,
        "LSUIElement": True,
        "NSLocalNetworkUsageDescription": "OnAir looks for your Homey Pro on the local network.",
        "NSBonjourServices": ["_homey._tcp"],
    },
    # Apple Silicon only; the Makefile also strips Intel code from bundled libraries.
    "arch": "arm64",
    "packages": ["rumps", "zeroconf", "ifaddr"],
    # tkinter is unused but gets pulled in transitively; python.org's Tcl/Tk 9
    # frameworks contain static stub libs that make py2app's codesign fail.
    "excludes": ["tkinter", "_tkinter"],
}

# Dependencies are installed into the build venv by uv from pyproject.toml (see
# the Makefile), not via setup_requires/install_requires, which newer py2app rejects.
setup(
    app=APP,
    version=VERSION,
    data_files=DATA_FILES,  # type: ignore[arg-type]  # py2app accepts a flat file list
    options={"py2app": OPTIONS},
)
