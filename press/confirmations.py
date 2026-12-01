from dataclasses import asdict

from bench.intake import read_arrival
from bench.unmount import read_unmount
from press.progress import read_progress
from press.receipts import find_receipt
from press.sheets import find_sheet, list_impressions, read_sheet_edition
from proof.process import continuable_steps, find_attribution
from proof.steps import step_payload
from runtime import Problem


SCHEMA = '''CREATE TABLE IF NOT EXISTS confirmations (
    paper TEXT NOT NULL, operation_id TEXT NOT NULL, ticket_id INTEGER NOT NULL,
    PRIMARY KEY (paper, operation_id), UNIQUE (paper, ticket_id)
)'''

SCOPES = ('selected', 'prefix')


def confirmation_positions(db, paper):
    """Signed attributions as actual position -> operation id."""
    rows = db.execute('''SELECT c.operation_id, i.position FROM confirmations AS c
                         JOIN impressions AS i ON i.paper = c.paper AND i.ticket_id = c.ticket_id
                         WHERE c.paper = ?''', (paper,))
    return {row['position']: row['operation_id'] for row in rows}


def confirmed_map(db, paper):
    rows = db.execute('SELECT operation_id, ticket_id FROM confirmations WHERE paper = ?',
                      (paper,))
    return {row['operation_id']: row['ticket_id'] for row in rows}


def _process_edition(db, paper):
    sheet = find_sheet(db, paper)
    edition_id = sheet.edition if sheet is not None else read_arrival(db, paper).original
    edition = read_sheet_edition(db, edition_id)
    if edition.operations is None:
        raise Problem('not_process_paper', 'This paper does not run a process edition', 409)
    return sheet, edition


def confirm_operation(db, paper, ticket_id, operation_id, scope):
    progress = read_progress(db, paper)
    edition = progress.edition
    if edition.operations is None:
        raise Problem('not_process_paper', 'This paper does not run a process edition', 409)
    if read_unmount(db, paper) is not None:
        raise Problem('already_unmounted', 'The paper has already left the bench', 409)
    receipt = find_receipt(db, paper, ticket_id)
    if receipt is None:
        raise Problem('unknown_receipt', 'No original receipt for this paper and ticket', 404)
    operations = {operation.id: operation for operation in edition.operations}
    if operation_id not in operations:
        raise Problem('unknown_operation', f'No operation {operation_id} in this edition', 404)
    steps = tuple(impression.step for impression in progress.impressions)
    confirmed = confirmation_positions(db, paper)
    position = receipt.position
    prior = confirmed.get(position)
    if prior is not None and prior != operation_id:
        raise Problem('confirmation_conflict',
                      'This impression is already signed for another operation', 409)
    trial = {**confirmed, position: operation_id}
    solution = find_attribution(edition.operations, steps, trial)
    if solution is None:
        raise Problem('confirmation_conflict',
                      'No attribution satisfies this confirmation', 409)
    chosen = solution if scope == 'prefix' else {position: operation_id}
    for signed_position, signed_operation in chosen.items():
        signed_ticket = progress.impressions[signed_position - 1].ticket_id
        db.execute('''INSERT INTO confirmations VALUES (?, ?, ?)
                      ON CONFLICT(paper, operation_id) DO NOTHING''',
                   (paper, signed_operation, signed_ticket))
    return {'confirmed': confirmed_map(db, paper)}


def process_progress(db, paper, scope):
    sheet, edition = _process_edition(db, paper)
    impressions = list_impressions(db, paper)
    steps = tuple(impression.step for impression in impressions)
    confirmed = confirmation_positions(db, paper)
    return {'confirmed': confirmed_map(db, paper),
            'next_steps': [step_payload(step)
                           for step in continuable_steps(edition.operations, steps, confirmed)],
            'impressions': [asdict(impression) for impression in impressions],
            'confirmation_scope': scope}
