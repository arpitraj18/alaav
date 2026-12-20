"""A thin layer over one DynamoDB table.

Two ideas carry the whole system's consistency:

1. Every change is one transaction. All of its writes happen, or none do.
2. Writes are conditional. A write states what it expects to find, for example
   "this case is still at version 7". If something else changed the item
   first, DynamoDB refuses, we raise Conflict, and the caller reads again and
   decides again with fresh facts (see engine/locking.py).

Nothing in here knows what a case or a volunteer is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

Item = dict[str, Any]
Key = tuple[str, str]  # (partition key, sort key)

_BATCH_GET_LIMIT = 100


class Conflict(Exception):
    """The table changed under us. Read again and decide again."""


@dataclass(frozen=True)
class Put:
    """Write a whole item, optionally only if a condition holds."""

    item: Item
    only_if: str | None = None
    names: dict[str, str] = field(default_factory=dict)
    values: Item = field(default_factory=dict)


@dataclass(frozen=True)
class Delete:
    key: Key


@dataclass(frozen=True)
class Increment:
    """Add to number attributes in place. Safe to run concurrently with itself."""

    key: Key
    amounts: dict[str, int]
    only_if: str | None = None
    names: dict[str, str] = field(default_factory=dict)
    values: Item = field(default_factory=dict)


Write = Put | Delete | Increment


def put_new(item: Item) -> Put:
    """Create an item; refuse if one with the same key already exists."""
    return Put(item, only_if="attribute_not_exists(pk)")


def put_if_version(item: Item, expected_version: int) -> Put:
    """Replace an item only if nobody has changed it since we read it."""
    return Put(
        item,
        only_if="#version = :expected",
        names={"#version": "version"},
        values={":expected": expected_version},
    )


class Table:
    def __init__(self, client: Any, name: str) -> None:
        self._client = client
        self.name = name

    # -- reads ---------------------------------------------------------------

    def get(self, key: Key) -> Item | None:
        response = self._client.get_item(
            TableName=self.name, Key=_wire_key(key), ConsistentRead=True
        )
        raw = response.get("Item")
        return _decode(raw) if raw else None

    def get_many(self, keys: Sequence[Key]) -> list[Item]:
        """Strongly consistent read of several items. Missing ones are left out."""
        items: list[Item] = []
        unique = list(dict.fromkeys(keys))
        for start in range(0, len(unique), _BATCH_GET_LIMIT):
            pending = [_wire_key(key) for key in unique[start : start + _BATCH_GET_LIMIT]]
            while pending:
                response = self._client.batch_get_item(
                    RequestItems={self.name: {"Keys": pending, "ConsistentRead": True}}
                )
                items += [_decode(raw) for raw in response["Responses"].get(self.name, [])]
                pending = response.get("UnprocessedKeys", {}).get(self.name, {}).get("Keys", [])
        return items

    def query(
        self,
        partition: str,
        *,
        sort_prefix: str | None = None,
        index: str | None = None,
        newest_first: bool = False,
        limit: int | None = None,
    ) -> list[Item]:
        """All items in one partition of the table, or of an index (gsi1, gsi2).

        Index reads are eventually consistent: they can lag the table by a
        moment. Callers that must be sure re-read the items with get_many.
        """
        pk_name, sk_name = (f"{index}pk", f"{index}sk") if index else ("pk", "sk")
        condition = "#pk = :pk"
        names = {"#pk": pk_name}
        values: Item = {":pk": partition}
        if sort_prefix is not None:
            condition += " AND begins_with(#sk, :sk)"
            names["#sk"] = sk_name
            values[":sk"] = sort_prefix

        request: dict[str, Any] = {
            "TableName": self.name,
            "KeyConditionExpression": condition,
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": _encode(values),
            "ScanIndexForward": not newest_first,
        }
        if index:
            request["IndexName"] = index
        else:
            request["ConsistentRead"] = True

        items: list[Item] = []
        while True:
            if limit is not None:
                request["Limit"] = limit - len(items)
            response = self._client.query(**request)
            items += [_decode(raw) for raw in response["Items"]]
            last_key = response.get("LastEvaluatedKey")
            if not last_key or (limit is not None and len(items) >= limit):
                return items
            request["ExclusiveStartKey"] = last_key

    def scan(self) -> list[Item]:
        """Every item in the table. For audits and tests only; the app never scans."""
        items: list[Item] = []
        request: dict[str, Any] = {"TableName": self.name, "ConsistentRead": True}
        while True:
            response = self._client.scan(**request)
            items += [_decode(raw) for raw in response["Items"]]
            if "LastEvaluatedKey" not in response:
                return items
            request["ExclusiveStartKey"] = response["LastEvaluatedKey"]

    # -- writes --------------------------------------------------------------

    def commit(self, writes: Sequence[Write]) -> None:
        """Apply all the writes as one transaction, or none of them."""
        if not writes:
            return
        try:
            self._client.transact_write_items(
                TransactItems=[self._transact_item(write) for write in writes]
            )
        except ClientError as error:
            if _is_conflict(error):
                raise Conflict(str(error)) from error
            raise

    def _transact_item(self, write: Write) -> dict[str, Any]:
        if isinstance(write, Delete):
            return {"Delete": {"TableName": self.name, "Key": _wire_key(write.key)}}

        if isinstance(write, Put):
            body: dict[str, Any] = {"TableName": self.name, "Item": _encode(write.item)}
            operation = "Put"
            names = dict(write.names)
            values = dict(write.values)
        else:
            names = dict(write.names)
            values = dict(write.values)
            additions = []
            for number, (attribute, amount) in enumerate(write.amounts.items()):
                names[f"#add{number}"] = attribute
                values[f":add{number}"] = amount
                additions.append(f"#add{number} :add{number}")
            body = {
                "TableName": self.name,
                "Key": _wire_key(write.key),
                "UpdateExpression": "ADD " + ", ".join(additions),
            }
            operation = "Update"

        if write.only_if:
            body["ConditionExpression"] = write.only_if
        if names:
            body["ExpressionAttributeNames"] = names
        if values:
            body["ExpressionAttributeValues"] = _encode(values)
        return {operation: body}


# -- helpers -------------------------------------------------------------------

# Reasons a transaction was turned away that mean "try again with fresh data".
_RETRYABLE_REASONS = {
    "ConditionalCheckFailed",  # an only_if did not hold
    "TransactionConflict",  # another transaction was touching the same item
    "ThrottlingError",
    "ProvisionedThroughputExceeded",
}
_RETRYABLE_ERRORS = {
    "TransactionConflictException",
    "TransactionInProgressException",
    "ConditionalCheckFailedException",
}


def _is_conflict(error: ClientError) -> bool:
    code = error.response.get("Error", {}).get("Code", "")
    if code in _RETRYABLE_ERRORS:
        return True
    if code != "TransactionCanceledException":
        return False
    reasons = [
        reason.get("Code", "None")
        for reason in error.response.get("CancellationReasons", [])
        if reason.get("Code", "None") != "None"
    ]
    # A reason outside the list (a malformed expression, say) is a bug in our
    # request. Retrying would only hide it.
    return all(reason in _RETRYABLE_REASONS for reason in reasons)


_serializer = TypeSerializer()
_deserializer = TypeDeserializer()


def _wire_key(key: Key) -> dict[str, Any]:
    return {"pk": {"S": key[0]}, "sk": {"S": key[1]}}


def _encode(item: Item) -> dict[str, Any]:
    """Python values to DynamoDB's wire format. Attributes that are None are left out."""
    return {
        name: _serializer.serialize(_storable(value))
        for name, value in item.items()
        if value is not None
    }


def _decode(raw: dict[str, Any]) -> Item:
    return {name: _plain(_deserializer.deserialize(value)) for name, value in raw.items()}


def _storable(value: Any) -> Any:
    """DynamoDB wants Decimal for numbers and plain strings for enums."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _storable(inner) for key, inner in value.items() if inner is not None}
    if isinstance(value, list | tuple):
        return [_storable(inner) for inner in value]
    return value


def _plain(value: Any) -> Any:
    """Decimal back to int or float, all the way down."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: _plain(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [_plain(inner) for inner in value]
    return value
