"""Translate a text file with Sarvam.

  python language.py in  <file>               -> any Indian language into English (en-IN)
  python language.py out <file> <lang-code>   -> English into e.g. mr-IN
"""
import json
import os
import sys

from dotenv import load_dotenv
from sarvamai import SarvamAI

MODEL = "sarvam-translate:v1"
MAX_CHARS = 1000
RS_PER_1000 = 2.0
RS_IDENTIFY_PER_1000 = 0.35  # extra, charged only for "in"


def fail(message):
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # so Windows can show every script
    args = sys.argv[1:]
    if (args[:1] == ["in"] and len(args) == 2) or (args[:1] == ["out"] and len(args) == 3):
        mode, path = args[0], args[1]
    else:
        fail("usage: python language.py in <file>  |  python language.py out <file> <language-code>")

    try:
        with open(path, encoding="utf-8") as f:
            text = f.read().strip()
    except FileNotFoundError:
        fail(f"file not found: {path}")
    except UnicodeDecodeError:
        fail(f"{path} is not valid UTF-8 text")
    except OSError as e:
        fail(f"cannot read {path}: {e.strerror}")
    if not text:
        fail(f"{path} is empty")
    if len(text) > MAX_CHARS:
        fail(f"{path} has {len(text)} characters; the limit is {MAX_CHARS}")

    load_dotenv()
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        fail("SARVAM_API_KEY is missing or empty; put it in the .env file next to this script")
    client = SarvamAI(api_subscription_key=key)

    try:
        if mode == "in":
            source = client.text.identify_language(input=text).language_code
            if not source:
                fail("could not identify the language of the text")
            target, rate = "en-IN", RS_PER_1000 + RS_IDENTIFY_PER_1000
        else:
            source, target, rate = "en-IN", args[2], RS_PER_1000
        result = client.text.translate(
            input=text,
            source_language_code=source,
            target_language_code=target,
            model=MODEL,
        )
    except Exception as e:  # SDK raises ApiError (bad key, bad code, no network...)
        fail(f"Sarvam request failed: {getattr(e, 'body', None) or e}")

    print(json.dumps(
        {
            "language": source if mode == "in" else target,
            "original": text,
            "translation": result.translated_text,
            "cost_rupees": round(len(text) / 1000 * rate, 4),
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
