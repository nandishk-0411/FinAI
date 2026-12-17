import sys

from finai.agent1.cli import main
from finai.agent1.ocr_reader import DoclingOcrBackend

sys.exit(main(ocr=DoclingOcrBackend()))
