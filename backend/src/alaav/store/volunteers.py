"""Reading and writing volunteers and the offers in their inboxes."""

from __future__ import annotations

from dataclasses import asdict, fields

from alaav.domain import geo
from alaav.domain.models import Offer, Volunteer, VolunteerStatus
from alaav.store import keys
from alaav.store.table import Delete, Item, Key, Put, Table, put_if_version, put_new

_VOLUNTEER_FIELDS = {f.name for f in fields(Volunteer)}
_OFFER_FIELDS = {f.name for f in fields(Offer)}
_OFFER_CLEANUP_S = 24 * 3600


def to_item(volunteer: Volunteer, version: int) -> Item:
    item = asdict(volunteer)
    pk, sk = keys.volunteer(volunteer.volunteer_id)
    item.update(pk=pk, sk=sk, entity="volunteer", version=version)

    # The index attributes are only present when they should be found, so the
    # indexes hold exactly the volunteers on duty and the ones free to dispatch.
    if volunteer.status is not VolunteerStatus.OFF_DUTY:
        item["gsi2pk"] = keys.on_duty(volunteer.realm)
        item["gsi2sk"] = pk
    if (
        volunteer.status is VolunteerStatus.AVAILABLE
        and volunteer.lat is not None
        and volunteer.lon is not None
    ):
        cell = geo.geohash(volunteer.lat, volunteer.lon, geo.VOLUNTEER_CELL)
        item["gsi1pk"] = keys.available_in_cell(volunteer.realm, cell)
        item["gsi1sk"] = pk
    return item


def from_item(item: Item) -> Volunteer:
    data = {name: value for name, value in item.items() if name in _VOLUNTEER_FIELDS}
    data["status"] = VolunteerStatus(data["status"])
    return Volunteer(**data)


def load(table: Table, volunteer_id: str) -> Volunteer | None:
    item = table.get(keys.volunteer(volunteer_id))
    return from_item(item) if item else None


def insert(volunteer: Volunteer) -> Put:
    return put_new(to_item(volunteer, version=1))


def save(volunteer: Volunteer) -> Put:
    """Replace the stored volunteer, but only if it is still the version we read."""
    return put_if_version(to_item(volunteer, version=volunteer.version + 1), volunteer.version)


def available_near(table: Table, realm: str, lat: float, lon: float) -> list[Volunteer]:
    """Free volunteers in the point's cell and the eight cells around it.

    The index finds candidates; the table confirms them. The index can be a
    moment out of date, and offering a case to someone who just became busy
    would waste a whole round.
    """
    candidates: list[Key] = []
    for cell in geo.cell_and_neighbours(lat, lon, geo.VOLUNTEER_CELL):
        for row in table.query(keys.available_in_cell(realm, cell), index="gsi1"):
            candidates.append((row["pk"], row["sk"]))
    confirmed = [from_item(item) for item in table.get_many(candidates)]
    return [
        volunteer
        for volunteer in confirmed
        if volunteer.status is VolunteerStatus.AVAILABLE
        and volunteer.lat is not None
        and volunteer.lon is not None
    ]


def on_duty(table: Table, realm: str) -> list[Volunteer]:
    return [from_item(row) for row in table.query(keys.on_duty(realm), index="gsi2")]


# -- offers ----------------------------------------------------------------------


def offer(new_offer: Offer) -> Put:
    item = asdict(new_offer)
    pk, sk = keys.offer(new_offer.volunteer_id, new_offer.case_id)
    item.update(pk=pk, sk=sk, entity="offer", ttl=new_offer.expires_at + _OFFER_CLEANUP_S)
    return Put(item)


def withdraw_offer(volunteer_id: str, case_id: str) -> Delete:
    return Delete(keys.offer(volunteer_id, case_id))


def inbox(table: Table, volunteer_id: str) -> list[Offer]:
    rows = table.query(keys.volunteer_partition(volunteer_id), sort_prefix=keys.OFFER_PREFIX)
    return [Offer(**{k: v for k, v in row.items() if k in _OFFER_FIELDS}) for row in rows]
