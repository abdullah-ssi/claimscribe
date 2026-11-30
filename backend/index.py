"""Vercel entrypoint: Vercel loads the top-level `app` from index.py."""

from claimscribe import main

app = main.app
