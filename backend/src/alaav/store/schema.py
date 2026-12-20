"""The table's shape, for creating it locally and in tests.

The deployed table is defined in infra/template.yaml. A test
(tests/unit/test_schema_matches_template.py) fails if the two drift apart.
"""

from __future__ import annotations

from typing import Any

KEY_ATTRIBUTES = ("pk", "sk", "gsi1pk", "gsi1sk", "gsi2pk", "gsi2sk")
TTL_ATTRIBUTE = "ttl"


def table_definition(name: str) -> dict[str, Any]:
    return {
        "TableName": name,
        "BillingMode": "PAY_PER_REQUEST",
        "AttributeDefinitions": [
            {"AttributeName": attribute, "AttributeType": "S"} for attribute in KEY_ATTRIBUTES
        ],
        "KeySchema": _key_schema("pk", "sk"),
        "GlobalSecondaryIndexes": [
            {
                "IndexName": "gsi1",
                "KeySchema": _key_schema("gsi1pk", "gsi1sk"),
                # Only used to find ids; the items are re-read from the table.
                "Projection": {"ProjectionType": "KEYS_ONLY"},
            },
            {
                "IndexName": "gsi2",
                "KeySchema": _key_schema("gsi2pk", "gsi2sk"),
                "Projection": {"ProjectionType": "ALL"},
            },
        ],
    }


def _key_schema(partition: str, sort: str) -> list[dict[str, str]]:
    return [
        {"AttributeName": partition, "KeyType": "HASH"},
        {"AttributeName": sort, "KeyType": "RANGE"},
    ]
