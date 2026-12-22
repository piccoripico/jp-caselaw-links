"""Construct a logical citation part using its exact original source span."""

from __future__ import annotations

from .strict_consumer import validate

def citation_part(source, law, start, end, path, **address_metadata):
    if (not isinstance(source, str) or not isinstance(law, str) or not law
            or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(source)):
        raise ValueError('INVALID_CITATION_PART_SPAN')
    address = validate({'path': path, **address_metadata})
    return {'law': law, 'raw': source[start:end], 'start': start, 'end': end, **address}
