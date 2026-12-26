"""Intentionally broken local toy. Can the caller register a complete surname?"""
import argparse

parser = argparse.ArgumentParser()
parser.add_argument("--surname")
args = parser.parse_args()
surname = args.surname if args.surname is not None else input()
print(surname[:1])  # S-01: deliberately keep only one character.
