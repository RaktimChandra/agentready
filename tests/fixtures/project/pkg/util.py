"""Small utilities."""

import re
import subprocess


def slug(text):
    return text.strip().lower().replace(" ", "-")


def run(command):
    return subprocess.run(command, check=True)
