import json
from dataclasses import dataclass

from proof.layouts import read_layout
from proof.process import (ProcessOperation, operation_payload, parse_operations,
                           validate_operations)
from proof.sequences import validate_sequences
from proof.steps import PrintStep, parse_sequences, sequence_payload
from runtime import Problem, encode, text


SCHEMA = '''CREATE TABLE IF NOT EXISTS editions (
    edition TEXT PRIMARY KEY, layout TEXT NOT NULL, sequences TEXT NOT NULL
)'''

PROCESS_SCHEMA = '''CREATE TABLE IF NOT EXISTS process_editions (
    edition TEXT PRIMARY KEY REFERENCES editions(edition), operations TEXT NOT NULL
)'''


@dataclass(frozen=True)
class FrozenEdition:
    edition: str
    layout: str
    sequences: tuple[tuple[PrintStep, ...], ...]
    operations: tuple[ProcessOperation, ...] | None = None


def edition_payload(value):
    if value.operations is None:
        return {'edition': value.edition, 'layout': value.layout,
                'sequences': sequence_payload(value.sequences)}
    return {'edition': value.edition, 'layout': value.layout,
            'operations': [operation_payload(operation) for operation in value.operations]}


def decode_edition(value):
    operations = value.get('operations')
    if operations is None:
        return FrozenEdition(value['edition'], value['layout'], parse_sequences(value['sequences']))
    return FrozenEdition(value['edition'], value['layout'], (), parse_operations(operations))


def freeze_edition(db, layout, edition):
    edition = text(edition, 'edition')
    draft = read_layout(db, layout)
    frozen = FrozenEdition(edition, layout, validate_sequences(db, draft))
    existing = _find(db, edition)
    if existing is not None:
        if existing != frozen:
            raise Problem('edition_conflict', 'This number already names a different fixed edition')
        return existing
    db.execute('INSERT INTO editions VALUES (?, ?, ?)',
               (edition, layout, encode(sequence_payload(frozen.sequences))))
    return frozen


def freeze_process_edition(db, layout, edition, operations):
    edition = text(edition, 'edition')
    draft = read_layout(db, layout)
    frozen = FrozenEdition(edition, layout, (),
                           validate_operations(db, draft, parse_operations(operations)))
    existing = _find(db, edition)
    if existing is not None:
        if existing != frozen:
            raise Problem('edition_conflict', 'This number already names a different fixed edition')
        return existing
    db.execute('INSERT INTO editions VALUES (?, ?, ?)', (edition, layout, encode([])))
    db.execute('INSERT INTO process_editions VALUES (?, ?)',
               (edition, encode([operation_payload(operation) for operation in frozen.operations])))
    return frozen


def _find(db, edition):
    row = db.execute('SELECT * FROM editions WHERE edition = ?', (edition,)).fetchone()
    if row is None:
        return None
    operations = _read_operations(db, edition)
    sequences = () if operations is not None else parse_sequences(json.loads(row['sequences']))
    return FrozenEdition(row['edition'], row['layout'], sequences, operations)


def _read_operations(db, edition):
    row = db.execute('SELECT operations FROM process_editions WHERE edition = ?',
                     (edition,)).fetchone()
    return None if row is None else parse_operations(json.loads(row['operations']))


def read_frozen_edition(db, edition):
    frozen = _find(db, edition)
    if frozen is None:
        raise Problem('unknown_edition', f'No frozen edition {edition}', 404)
    return frozen
