from dataclasses import dataclass

from proof.layouts import require_placement
from proof.steps import PrintStep, parse_step, step_payload
from runtime import Problem, array, text


MAX_OPERATIONS = 8


@dataclass(frozen=True)
class ProcessOperation:
    id: str
    step: PrintStep
    after: tuple[str, ...]


def parse_operation(value):
    if not isinstance(value, dict):
        raise Problem('invalid_operation', 'A process operation must be an object', 400)
    after = tuple(dict.fromkeys(text(part, 'after') for part in array(value.get('after'), 'after')))
    return ProcessOperation(text(value.get('id'), 'id'), parse_step(value.get('step')), after)


def parse_operations(value):
    return tuple(parse_operation(item) for item in array(value, 'operations'))


def operation_payload(operation):
    return {'id': operation.id, 'step': step_payload(operation.step), 'after': list(operation.after)}


def validate_operations(db, layout, operations):
    if not operations:
        raise Problem('empty_operations', 'A process draft needs at least one operation', 400)
    if len(operations) > MAX_OPERATIONS:
        raise Problem('too_many_operations', 'A process draft freezes at most eight operations', 400)
    ids = [operation.id for operation in operations]
    if len(set(ids)) != len(ids):
        raise Problem('duplicate_operation', 'An operation number was listed twice in this draft', 400)
    for operation in operations:
        require_placement(db, layout, operation.step)
    known = set(ids)
    for operation in operations:
        for predecessor in operation.after:
            if predecessor not in known:
                raise Problem('unknown_operation',
                              f'No operation {predecessor} in this draft', 400)
    settled = set()
    while len(settled) < len(operations):
        ready = [operation.id for operation in operations
                 if operation.id not in settled and set(operation.after) <= settled]
        if not ready:
            raise Problem('cyclic_dependency', 'Cyclic dependencies cannot be frozen', 400)
        settled.update(ready)
    return operations


def find_attribution(operations, steps, confirmed):
    """Attribute actual impressions (1-based positions) to distinct operations.

    `confirmed` maps an actual position to the operation it was signed for.
    Returns a position -> operation id mapping satisfying step shapes, direct
    predecessor order, and the signed attributions, or None when impossible.
    The first solution follows the draft's operation order, so the choice is
    stable across restarts.
    """
    if len(steps) > len(operations):
        return None
    by_id = {operation.id: operation for operation in operations}
    assignment = {}
    used = set()

    def extend(index):
        if index == len(steps):
            return dict(assignment)
        position = index + 1
        forced = confirmed.get(position)
        if forced is not None:
            if forced not in by_id:
                return None
            candidates = (by_id[forced],)
        else:
            candidates = operations
        for operation in candidates:
            if operation.id in used or operation.step != steps[index]:
                continue
            if any(predecessor not in used for predecessor in operation.after):
                continue
            assignment[position] = operation.id
            used.add(operation.id)
            result = extend(index + 1)
            if result is not None:
                return result
            used.remove(operation.id)
            del assignment[position]
        return None

    return extend(0)


def continuable_steps(operations, steps, confirmed):
    """Distinct whole steps that may be pressed next on a process paper."""
    result = []
    for operation in operations:
        if operation.step in result:
            continue
        if find_attribution(operations, tuple(steps) + (operation.step,), confirmed) is not None:
            result.append(operation.step)
    return tuple(result)
