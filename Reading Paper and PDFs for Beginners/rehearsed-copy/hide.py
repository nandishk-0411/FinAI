"""Reads statement.md, swaps five private things for labels, saves statement-safe.md."""
from collections import Counter
from pathlib import Path

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NoOpNlpEngine
from presidio_analyzer.predefined_recognizers import (
    InAadhaarRecognizer, InGstinRecognizer, InPanRecognizer)
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

# Our own email rule: Presidio's built-in one goes online for a list of web addresses.
email = PatternRecognizer("EMAIL", patterns=[
    Pattern("email", r"[^\s|<>():,;]+@[^\s|<>():,;]+\.\w+", 0.9)])
# The rest of the line after "Owner:", stopping at a table edge or the next "Label:".
owner = PatternRecognizer("OWNER NAME", patterns=[
    Pattern("owner", r"(?<=\bOwner:[\s*|]*)\w[^\n|]*?(?=\s+\w+:|\s*\||\s*$)", 0.9)])

# Only these five checks exist, so nothing else is looked for.
checks = [
    InPanRecognizer(supported_entity="PAN"),
    InAadhaarRecognizer(supported_entity="AADHAAR"),
    InGstinRecognizer(supported_entity="GSTIN"),
    email,
    owner,
]
labels = [c.supported_entities[0] for c in checks]

engine = NoOpNlpEngine([{"lang_code": "en", "model_name": "no_op"}])  # rules only
engine.load()
analyzer = AnalyzerEngine(registry=RecognizerRegistry(recognizers=checks), nlp_engine=engine)

text = Path("statement.md").read_text(encoding="utf-8")
# 0.05 skips Presidio's loosest PAN rule, which also matches dates and bill numbers.
found = analyzer.analyze(text, language="en", entities=labels, score_threshold=0.05)
safe = AnonymizerEngine().anonymize(
    text, found, {name: OperatorConfig("replace", {"new_value": f"[{name}]"}) for name in labels})
Path("statement-safe.md").write_text(safe.text, encoding="utf-8")

counts = Counter(item.entity_type for item in safe.items)
for name in labels:
    print(f"{name}: {counts[name]} hidden" + ("" if counts[name] else "  <-- NOT FOUND, check before sharing"))
