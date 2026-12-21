"""Validate query parameters before dispatch."""
SUPPORTED_MAJORS = frozenset({22, 26})
CONTRACT_VERSION = '2026-11-04.1'


def admit_request(major, command, params):
    if major not in SUPPORTED_MAJORS:
        raise ValueError('ADAPTER_NOT_VALIDATED: new AD version requires common regression acceptance')
    if not isinstance(command, str) or not isinstance(params, dict):
        raise ValueError('INVALID_REQUEST')
    # Old native JSON decoding cannot reconstruct escaped codepoints >255.
    # Pass such values through a registered scoped-file adapter instead.
    def inspect(value):
        if isinstance(value, str):
            if not value.isascii():
                raise ValueError('UNICODE_TRANSPORT_UNVERIFIED: use the scoped-file adapter')
        elif isinstance(value, dict):
            for key, item in value.items():
                inspect(key); inspect(item)
        elif isinstance(value, (tuple, list)):
            for item in value:
                inspect(item)
    inspect(params)
