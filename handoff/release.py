import json
from dataclasses import asdict, dataclass

from handoff.completion import require_ready_for_release
from handoff.provenance import PieceSource, build_provenance
from press.confirmations import confirmation_positions
from proof.process import find_attribution
from proof.steps import PrintStep, parse_step
from runtime import Problem, encode


SCHEMA = '''CREATE TABLE IF NOT EXISTS pieces (
    piece_id TEXT PRIMARY KEY, paper TEXT NOT NULL UNIQUE REFERENCES sheets(paper), body TEXT NOT NULL
)'''


@dataclass(frozen=True)
class FinishedPiece:
    piece_id: str
    paper: str
    edition: str
    mount_id: str
    sequence: tuple[PrintStep, ...]
    sources: tuple[PieceSource, ...]
    operation_sources: dict[str, PieceSource] | None = None


def release_piece(db, paper):
    existing = db.execute('SELECT piece_id FROM pieces WHERE paper = ?', (paper,)).fetchone()
    if existing is not None:
        return read_frozen_piece(db, existing['piece_id'])
    ready = require_ready_for_release(db, paper)
    progress = ready.progress
    sources = build_provenance(db, progress.impressions)
    operation_sources = None
    if progress.edition.operations is not None:
        attribution = find_attribution(progress.edition.operations,
                                       tuple(impression.step for impression in progress.impressions),
                                       confirmation_positions(db, paper))
        if attribution is None:
            raise Problem('incomplete', 'Actual impressions cannot be attributed to the operations')
        by_position = {source.position: source for source in sources}
        operation_sources = {operation_id: by_position[position]
                             for position, operation_id in attribution.items()}
    piece = FinishedPiece(f'piece:{paper}', paper, progress.sheet.edition, progress.sheet.mount_id,
                          tuple(impression.step for impression in progress.impressions), sources,
                          operation_sources)
    db.execute('INSERT INTO pieces VALUES (?, ?, ?)', (piece.piece_id, paper, encode(asdict(piece))))
    return piece


def read_frozen_piece(db, piece_id):
    row = db.execute('SELECT body FROM pieces WHERE piece_id = ?', (piece_id,)).fetchone()
    if row is None:
        raise Problem('unknown_piece', f'No finished piece {piece_id}', 404)
    value = json.loads(row['body'])
    value['sequence'] = tuple(parse_step(step) for step in value['sequence'])
    value['sources'] = tuple(PieceSource(**{**source, 'step': parse_step(source['step'])})
                             for source in value['sources'])
    stored = value.get('operation_sources')
    value['operation_sources'] = None if stored is None else {
        operation_id: PieceSource(**{**source, 'step': parse_step(source['step'])})
        for operation_id, source in stored.items()}
    return FinishedPiece(**value)
