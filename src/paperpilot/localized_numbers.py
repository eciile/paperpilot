"""Conservative decimal syntax for English and French procurement documents."""
import re
from decimal import Decimal

# Consume entire numeric-looking tokens before checking boundaries. A rejected
# grouped amount must not be reinterpreted as a smaller amount in its suffix.
_NUMBER = re.compile(r'(?<![\w.,+\-])[-+]?[0-9]+(?:(?:[ \u00a0\u202f]+[0-9]+)|(?:[.,][0-9]+))*')
_PLAIN = re.compile(r'[0-9]+(?:\.[0-9]{1,4})?')
_FRENCH = re.compile(r'(?:[0-9]+|[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+)(?:,[0-9]{1,4})?')


def parse_decimal(text: str, *, french: bool = False) -> Decimal:
    text = text.strip()
    if _PLAIN.fullmatch(text):
        return Decimal(text)
    if _FRENCH.fullmatch(text):
        if ',' in text and not french:
            # Without a known French heading, 1,250 can mean 1.250 or 1250.
            if len(text.rsplit(',', 1)[1]) == 3 and not re.search(r'[ \u00a0\u202f]', text):
                raise ValueError('Ambiguous decimal separator.')
        return Decimal(re.sub(r'[ \u00a0\u202f]', '', text).replace(',', '.'))
    raise ValueError('Unsupported or ambiguous numeric format.')


def evidence_numbers(text: str, *, french: bool = False):
    for match in _NUMBER.finditer(text):
        # Do not accept partial numeric identifiers, e.g. 123ABC.
        if re.match(r'\w|[.,][0-9]', text[match.end():]):
            continue
        try:
            yield parse_decimal(match.group(), french=french)
        except ValueError:
            continue
