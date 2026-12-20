"""Alaav: cold-night rescue dispatch.

Layout
------
domain/    Plain data and pure rules. No AWS, no I/O.
store/     DynamoDB access. Knows about keys and items, not about rules.
engine/    The rules that change state: intake, dispatch, fieldwork, reconcile.
api/       HTTP routes, request checks, session tokens.
handlers/  Lambda entry points. Thin.
"""
