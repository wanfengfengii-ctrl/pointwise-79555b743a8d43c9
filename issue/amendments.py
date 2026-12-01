from dataclasses import dataclass

from issue.lookup import register_request, save_decision
from proof.freeze import read_frozen_edition
from runtime import Problem, text


@dataclass(frozen=True)
class AmendmentRequest:
    paper: str
    original: str
    candidate: str
    request_id: str


def submit_amendment(db, data):
    request = AmendmentRequest(*(text(data.get(key), key)
                                 for key in ('paper', 'original', 'candidate', 'request_id')))
    editions = (read_frozen_edition(db, request.original), read_frozen_edition(db, request.candidate))
    if any(edition.operations is not None for edition in editions):
        raise Problem('process_amendment', 'Process editions do not take part in amendments', 400)
    if request.original == request.candidate:
        raise Problem('same_edition', 'An amendment requires a different fixed edition', 400)
    return register_request(db, request)


def record_known_decision(db, record, decision):
    return save_decision(db, record, decision)
