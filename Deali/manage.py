#!/usr/bin/env python
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env.team", override=False)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "DealiMain.settings")

from django.core.management import execute_from_command_line


if __name__ == "__main__":
    execute_from_command_line(sys.argv)
