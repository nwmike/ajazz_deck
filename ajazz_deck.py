#!/usr/bin/env python3
"""Start the Ajazz AKP153E driver: python3 ajazz_deck.py [--open] [--verbose]

The code lives in the ajazz_deck/ package next to this file. This launcher keeps the
original one-command start (and existing start-at-login setups) working.
"""
from ajazz_deck.__main__ import main

if __name__ == "__main__":
    main()
