"""Validated schemas for structured document extraction."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
import re
from paperpilot.localized_numbers import parse_decimal
from typing import Annotated, Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    WithJsonSchema,
    ValidationInfo,
    field_validator,
)


class FinancialDocumentType(StrEnum):
    """Supported financial document categories."""

    INVOICE = "invoice"
    RECEIPT = "receipt"
    UTILITY_BILL = "utility_bill"
    UNKNOWN = "unknown"

MoneyAmount = Annotated[
    Decimal | None,
    WithJsonSchema(
        {
            "anyOf": [
                {"type": "number"},
                {"type": "null"},
            ]
        }
    ),
]

class FinancialDocumentExtractionV1(BaseModel):
    """Version 1 structured extraction for financial documents."""

    model_config = ConfigDict(
        extra="forbid",
    )

    schema_version: Literal["1.0"] = "1.0"

    document_type: FinancialDocumentType

    supplier_name: str | None = None
    document_number: str | None = None

    issue_date: date | None = None
    due_date: date | None = None

    currency: str | None = None

    subtotal: MoneyAmount = None
    tax: MoneyAmount = None
    total: MoneyAmount = None

    @field_validator(
        "supplier_name",
        "document_number",
        mode="before",
    )
    @classmethod
    def normalize_optional_text(
        cls,
        value: object,
    ) -> object:
        """Strip text and convert blank values to null."""
        if not isinstance(value, str):
            return value

        normalized = value.strip()

        return normalized or None

    @field_validator(
        "currency",
        mode="before",
    )
    @classmethod
    def normalize_currency(
        cls,
        value: object,
    ) -> object:
        """Normalize three-letter currency codes."""
        if not isinstance(value, str):
            return value

        normalized = value.strip().upper()

        if not normalized:
            return None

        if (
            len(normalized) != 3
            or not normalized.isalpha()
        ):
            raise ValueError(
                "Currency must be a three-letter code."
            )

        return normalized

    @field_validator("subtotal", "tax", "total", mode="before")
    @classmethod
    def normalize_localized_amount(cls, value: object, info: ValidationInfo) -> object:
        """Accept unambiguous comma/space formatting, not guessed currency or dates.

        This older schema has no evidence fields, so no document locale is assumed.
        The procurement adapter performs the stronger evidence-based checks.
        """
        if not isinstance(value, str):
            return value
        text = value.strip()
        if not any(c in text for c in (',', ' ', '\u00a0', '\u202f', '€')):
            return value  # retain legacy canonical decimal handling
        match = re.fullmatch(r'(?:(?P<prefix>[A-Z]{3}|€)\s*)?(?P<number>-?[0-9][0-9., \u00a0\u202f]*?)(?:\s*(?P<suffix>[A-Z]{3}|€))?', text)
        if not match:
            raise ValueError('Unsupported localized amount.')
        codes = [c for c in (match['prefix'], match['suffix']) if c]
        if codes and (len(codes) != 1 or ('EUR' if codes[0] == '€' else codes[0]) != info.data.get('currency')):
            raise ValueError('Amount currency disagrees with or lacks document currency.')
        number = match['number']
        return (-1 if number.startswith('-') else 1) * parse_decimal(number.lstrip('-'))
