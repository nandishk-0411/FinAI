"""Hide PAN, Aadhaar, GSTIN, email and the name after 'Owner:' using Presidio rules only. Usage: python hide.py [in.md out.md]"""
import sys, tldextract
from presidio_analyzer import AnalyzerEngine, PatternRecognizer, Pattern, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import EmailRecognizer, InPanRecognizer, InAadhaarRecognizer, InGstinRecognizer
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

tldextract.tldextract.TLD_EXTRACTOR = tldextract.TLDExtract(suffix_list_urls=())  # use the built-in list, no download
src, dst = (sys.argv[1:] + ["statement.md", "statement-safe.md"][len(sys.argv) - 1:])[:2]
LABELS = {"IN_PAN": "[PAN]", "IN_AADHAAR": "[Aadhaar]", "IN_GSTIN": "[GSTIN]", "EMAIL_ADDRESS": "[email]", "OWNER_NAME": "[name]"}

registry = RecognizerRegistry(supported_languages=["en"])
for r in (EmailRecognizer(), InPanRecognizer(), InAadhaarRecognizer(), InGstinRecognizer(),  # Indian ones are off by default; adding them here switches them on
          PatternRecognizer("OWNER_NAME", patterns=[Pattern("owner", r"(?<=Owner: )[^\[\n][^\n]*", 1.0)])):
    registry.add_recognizer(r)
nlp = NlpEngineProvider(nlp_configuration={"nlp_engine_name": "no_op", "models": [{"lang_code": "en", "model_name": "none"}]}).create_engine()
analyzer = AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])
ops = {k: OperatorConfig("replace", {"new_value": v}) for k, v in LABELS.items()}

def hide(text):
    found = analyzer.analyze(text, language="en", entities=list(LABELS))
    return AnonymizerEngine().anonymize(text, found, ops).text

text = open(src, encoding="utf-8").read()
safe = hide(text)
assert not analyzer.analyze(safe, language="en", entities=list(LABELS)), "something still visible"  # shortcut: only re-checks what the rules can see
open(dst, "w", encoding="utf-8").write(safe)
