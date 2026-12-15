# Drop any extracted value that is not found in its cited text

After the LLM extracts a Field, plain Python checks that the value appears in the redacted text at its Citation, ignoring only case and whitespace. If it does not, the Field is set to null and the Page is marked UNREADABLE_NEEDS_RESCAN. We lose some correct-looking answers (for example, an inferred date) to guarantee that a guessed value never reaches Agent 2.

## Considered Options

- **Trust the model's own confidence score**: rejected, since self-reported confidence is not a dependable guard against a wrong KYC value.
- **Fuzzy matching**: rejected, since near-matches hide exactly the typo and mismatch cases Agent 2 exists to catch.
