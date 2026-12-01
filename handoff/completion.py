from dataclasses import dataclass

from bench.unmount import UnmountRecord, read_unmount
from press.confirmations import confirmation_positions
from press.progress import SheetProgress, read_progress
from proof.process import find_attribution
from runtime import Problem


@dataclass(frozen=True)
class CompletionCheck:
    progress: SheetProgress
    unmount: UnmountRecord | None


def check_completion(db, paper):
    progress = read_progress(db, paper)
    if progress.edition.operations is None:
        complete = progress.match.complete
    else:
        complete = (len(progress.impressions) == len(progress.edition.operations)
                    and find_attribution(progress.edition.operations,
                                         tuple(impression.step for impression in progress.impressions),
                                         confirmation_positions(db, paper)) is not None)
    if not complete:
        raise Problem('incomplete', 'Actual impressions do not equal a complete edition alternative')
    return CompletionCheck(progress, read_unmount(db, paper))


def require_ready_for_release(db, paper):
    completion = check_completion(db, paper)
    if completion.unmount is None or completion.unmount.mount_id != completion.progress.sheet.mount_id:
        raise Problem('not_unmounted', 'The completed paper has not been removed from its press mount')
    return completion
