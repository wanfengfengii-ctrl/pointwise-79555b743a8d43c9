import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from day import arrive, editions, finish, mount, open_workshop, print_step, step, steps, ticket
from runtime import Problem


SAMPLE = json.loads((Path(__file__).resolve().parent.parent / 'process_sample.json').read_text())
LAYOUT = SAMPLE['layout']
FREEZE = SAMPLE['process.freeze']
OPERATIONS = FREEZE['operations']


def step_of(plate):
    placement = {item['plate']: item['placement'] for item in LAYOUT['placements']}[plate]
    return {'plate': plate, 'placement': placement}


def steps_of(plates):
    return [step_of(plate) for plate in plates]


class ProcessCase(unittest.TestCase):
    scope = 'selected'

    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())

    def workshop(self, **kwargs):
        return open_workshop(self.root, sample=True,
                             confirmation_scope=kwargs.pop('scope', self.scope), **kwargs)

    def freeze(self, work, **overrides):
        work.issue('layout', **LAYOUT)
        request = {**FREEZE, **overrides}
        return work.issue('process.freeze', **request)

    def prepare(self, work, paper='course'):
        self.freeze(work)
        work.issue('issue', paper=paper, edition=FREEZE['edition'])
        work.press('stage', action='arrive', paper=paper, label=paper)
        work.press('stage', action='mount', paper=paper, mount_id=f'mount:{paper}')

    def process_ticket(self, work, paper, plate):
        return work.issue('ticket', paper=paper, step=step_of(plate))['ticket_id']

    def press(self, work, paper, plate):
        return work.press('press', paper=paper, ticket_id=self.process_ticket(work, paper, plate))

    def confirm(self, work, paper, receipt, operation_id):
        return work.press('process.confirm', paper=paper, ticket_id=receipt['ticket_id'],
                          operation_id=operation_id)


class FreezeTests(ProcessCase):
    def test_freeze_and_read_back(self):
        with self.workshop() as work:
            frozen = self.freeze(work)
            self.assertEqual(frozen['edition'], 'course-edition')
            self.assertEqual(frozen['layout'], 'process-lesson')
            self.assertEqual(frozen['operations'], OPERATIONS)
            self.assertEqual(work.issue('edition', edition='course-edition'), frozen)
            self.assertEqual(self.freeze(work), frozen)
            draft = dict(LAYOUT, sequences=[steps_of('D')])
            work.issue('layout', **draft)
            self.assertEqual(work.issue('edition', edition='course-edition'), frozen)

    def test_shared_edition_numbers(self):
        with self.workshop() as work:
            first, _ = editions(work)
            with self.assertRaises(Problem) as error:
                self.freeze(work, edition='E0')
            self.assertEqual(error.exception.code, 'edition_conflict')
            self.assertEqual(work.issue('edition', edition='E0'), first)
            self.freeze(work)
            with self.assertRaises(Problem) as error:
                work.issue('freeze', layout='lesson', edition='course-edition')
            self.assertEqual(error.exception.code, 'edition_conflict')

    def test_validation(self):
        nine = [{'id': f'op{i}', 'step': step_of('A'), 'after': []} for i in range(9)]
        cyclic = [{'id': 'X', 'step': step_of('A'), 'after': ['Y']},
                  {'id': 'Y', 'step': step_of('B'), 'after': ['X']}]
        self_loop = [{'id': 'X', 'step': step_of('A'), 'after': ['X']}]
        missing = [{'id': 'X', 'step': step_of('A'), 'after': ['Z']}]
        repeated = [{'id': 'X', 'step': step_of('A'), 'after': []},
                    {'id': 'X', 'step': step_of('B'), 'after': []}]
        misplaced = [{'id': 'X', 'step': {'plate': 'A', 'placement': 'corner'}, 'after': []}]
        cases = [(nine, 'too_many_operations'), (cyclic, 'cyclic_dependency'),
                 (self_loop, 'cyclic_dependency'), (missing, 'unknown_operation'),
                 (repeated, 'duplicate_operation'), (misplaced, 'unknown_placement'),
                 ([], 'empty_operations')]
        with self.workshop() as work:
            work.issue('layout', **LAYOUT)
            for operations, code in cases:
                with self.subTest(code=code):
                    with self.assertRaises(Problem) as error:
                        self.freeze(work, operations=operations)
                    self.assertEqual(error.exception.code, code)
                    with self.assertRaises(Problem) as error:
                        work.issue('edition', edition='course-edition')
                    self.assertEqual(error.exception.code, 'unknown_edition')

    def test_order_carries_operations(self):
        with self.workshop() as work:
            self.freeze(work)
            work.issue('issue', paper='course', edition='course-edition')
            order = work.issue('order', paper='course')
            self.assertEqual(order['edition']['operations'], OPERATIONS)
            self.assertNotIn('sequences', order['edition'])

    def test_process_editions_do_not_amend(self):
        with self.workshop() as work:
            first, _ = editions(work)
            self.freeze(work)
            work.issue('issue', paper='course', edition='course-edition')
            work.issue('issue', paper='plain', edition='E0')
            for original, candidate in (('course-edition', 'E1'), ('E0', 'course-edition')):
                with self.subTest(original=original):
                    with self.assertRaises(Problem) as error:
                        work.issue('amend', paper='plain', original=original,
                                   candidate=candidate, request_id=f'change-{original}')
                    self.assertEqual(error.exception.code, 'process_amendment')


class TicketTests(ProcessCase):
    def test_process_ticket_omits_position(self):
        with self.workshop() as work:
            self.prepare(work)
            number = self.process_ticket(work, 'course', 'A')
            for payload in (work.issue('ticket.read', ticket_id=number),):
                self.assertIsNone(payload['position'])
                self.assertEqual(payload['step'], step_of('A'))
                self.assertEqual(payload['edition'], 'course-edition')
                self.assertEqual(payload['paper'], 'course')

    def test_process_ticket_rejects_position_and_unknown_step(self):
        with self.workshop() as work:
            self.prepare(work)
            with self.assertRaises(Problem) as error:
                work.issue('ticket', paper='course', position=1, step=step_of('A'))
            self.assertEqual(error.exception.code, 'invalid_input')
            with self.assertRaises(Problem) as error:
                work.issue('ticket', paper='course',
                           step={'plate': 'A', 'placement': 'corner'})
            self.assertEqual(error.exception.code, 'step_not_in_edition')

    def test_regular_ticket_still_needs_position(self):
        with self.workshop() as work:
            editions(work)
            work.issue('issue', paper='plain', edition='E0')
            with self.assertRaises(Problem) as error:
                work.issue('ticket', paper='plain', step=step('A'))
            self.assertEqual(error.exception.code, 'invalid_input')


class CourseTests(ProcessCase):
    def test_course_v(self):
        with self.workshop() as work:
            self.prepare(work, 'course-v')
            first_a = self.press(work, 'course-v', 'A')
            self.press(work, 'course-v', 'D')
            signed = self.confirm(work, 'course-v', first_a, 'V')
            self.assertEqual(signed['confirmed'], {'V': first_a['ticket_id']})
            progress = work.press('process.progress', paper='course-v')
            self.assertEqual(progress['confirmed'], {'V': first_a['ticket_id']})
            self.assertEqual(progress['confirmation_scope'], 'selected')
            self.assertEqual([row['step'] for row in progress['impressions']], steps_of('AD'))
            c = self.press(work, 'course-v', 'C')
            self.assertEqual(c['position'], 3)
            second_a = self.press(work, 'course-v', 'A')
            b = self.press(work, 'course-v', 'B')
            piece = finish(work, 'course-v')
            self.assertEqual(piece['sequence'], steps_of('ADCAB'))
            self.assertEqual(piece['edition'], 'course-edition')
            origins = {key: source['position'] for key, source in piece['operation_sources'].items()}
            self.assertEqual(origins, {'V': 1, 'D': 2, 'C': 3, 'U': 4, 'B': 5})
            self.assertEqual(piece['operation_sources']['V']['ticket_id'], first_a['ticket_id'])
            self.assertEqual(piece['operation_sources']['U']['ticket_id'], second_a['ticket_id'])
            self.assertEqual(piece['operation_sources']['B']['receipt_id'], b['receipt_id'])
        with open_workshop(self.root, sample=True) as work:
            self.assertEqual(work.press('pickup', piece_id=piece['piece_id']), piece)
            self.assertEqual(work.press('press', paper='course-v', ticket_id=c['ticket_id']), c)

    def test_course_u_waits_for_second_base(self):
        with self.workshop() as work:
            self.prepare(work, 'course-u')
            first_a = self.press(work, 'course-u', 'A')
            self.press(work, 'course-u', 'D')
            self.confirm(work, 'course-u', first_a, 'U')
            progress = work.press('process.progress', paper='course-u')
            self.assertEqual(progress['next_steps'], steps_of('AB'))
            c_ticket = self.process_ticket(work, 'course-u', 'C')
            with self.assertRaises(Problem) as error:
                work.press('press', paper='course-u', ticket_id=c_ticket)
            self.assertEqual(error.exception.code, 'out_of_order')
            self.assertEqual(len(work.press('impressions', paper='course-u')), 2)
            with self.assertRaises(Problem) as error:
                work.press('receipt', paper='course-u', ticket_id=c_ticket)
            self.assertEqual(error.exception.code, 'unknown_receipt')
            self.press(work, 'course-u', 'A')
            self.press(work, 'course-u', 'C')
            self.press(work, 'course-u', 'B')
            piece = finish(work, 'course-u')
            self.assertEqual(piece['sequence'], steps_of('ADACB'))
            origins = {key: source['position'] for key, source in piece['operation_sources'].items()}
            self.assertEqual(origins, {'U': 1, 'D': 2, 'V': 3, 'C': 4, 'B': 5})

    def test_course_d_selected_scope(self):
        with self.workshop() as work:
            self.prepare(work, 'course-d')
            self.press(work, 'course-d', 'A')
            d = self.press(work, 'course-d', 'D')
            signed = self.confirm(work, 'course-d', d, 'D')
            self.assertEqual(signed['confirmed'], {'D': d['ticket_id']})
            progress = work.press('process.progress', paper='course-d')
            self.assertEqual(progress['next_steps'], steps_of('ABC'))
            self.press(work, 'course-d', 'B')
            self.press(work, 'course-d', 'A')
            self.press(work, 'course-d', 'C')
            piece = finish(work, 'course-d')
            self.assertEqual(piece['sequence'], steps_of('ADBAC'))
            origins = {key: source['position'] for key, source in piece['operation_sources'].items()}
            self.assertEqual(origins, {'U': 1, 'D': 2, 'B': 3, 'V': 4, 'C': 5})

    def test_same_step_operations_use_distinct_tickets(self):
        with self.workshop() as work:
            self.prepare(work, 'course')
            first = self.process_ticket(work, 'course', 'A')
            second = self.process_ticket(work, 'course', 'A')
            self.assertNotEqual(first, second)
            one = work.press('press', paper='course', ticket_id=first)
            two = work.press('press', paper='course', ticket_id=second)
            self.assertEqual((one['position'], two['position']), (1, 2))
            self.assertEqual(work.press('press', paper='course', ticket_id=first), one)
            with self.assertRaises(Problem) as error:
                self.press(work, 'course', 'A')
            self.assertEqual(error.exception.code, 'out_of_order')

    def test_unmount_needs_all_operations(self):
        with self.workshop() as work:
            self.prepare(work, 'course')
            for plate in 'ADAB':
                self.press(work, 'course', plate)
            with self.assertRaises(Problem) as error:
                work.press('stage', action='unmount', paper='course', mount_id='mount:course')
            self.assertEqual(error.exception.code, 'incomplete')
            self.press(work, 'course', 'C')
            piece = finish(work, 'course')
            self.assertEqual(piece['sequence'], steps_of('ADABC'))

    def test_received_positions_are_actual(self):
        with self.workshop() as work:
            self.prepare(work, 'course')
            a = self.press(work, 'course', 'A')
            d = self.press(work, 'course', 'D')
            self.assertEqual(work.issue('receive', paper='course', ticket_id=a['ticket_id']), a)
            self.assertEqual(work.issue('receive', paper='course', ticket_id=d['ticket_id']), d)
            received = work.issue('received', paper='course')
            self.assertEqual([row['position'] for row in received], [1, 2])
            self.assertEqual([row['ticket_id'] for row in received],
                             [a['ticket_id'], d['ticket_id']])

    def test_reopen_continues_course(self):
        with self.workshop() as work:
            self.prepare(work, 'course')
            first_a = self.press(work, 'course', 'A')
            self.confirm(work, 'course', first_a, 'V')
        with open_workshop(self.root, sample=True) as work:
            progress = work.press('process.progress', paper='course')
            self.assertEqual(progress['confirmed'], {'V': first_a['ticket_id']})
            self.assertEqual([row['step'] for row in progress['impressions']], steps_of('A'))
            for plate in 'DCAB':
                self.press(work, 'course', plate)
            piece = finish(work, 'course')
            self.assertEqual(piece['sequence'], steps_of('ADCAB'))
        with open_workshop(self.root, sample=True) as work:
            self.assertEqual(work.press('pickup', piece_id=piece['piece_id']), piece)


class ConfirmTests(ProcessCase):
    def test_confirm_requires_pressed_ticket_and_known_operation(self):
        with self.workshop() as work:
            self.prepare(work, 'course')
            a = self.press(work, 'course', 'A')
            pending = self.process_ticket(work, 'course', 'D')
            with self.assertRaises(Problem) as error:
                work.press('process.confirm', paper='course', ticket_id=pending, operation_id='D')
            self.assertEqual(error.exception.code, 'unknown_receipt')
            with self.assertRaises(Problem) as error:
                work.press('process.confirm', paper='course', ticket_id=a['ticket_id'],
                           operation_id='Z')
            self.assertEqual(error.exception.code, 'unknown_operation')

    def test_confirm_must_fit_attributions(self):
        with self.workshop() as work:
            self.prepare(work, 'course')
            a = self.press(work, 'course', 'A')
            with self.assertRaises(Problem) as error:
                self.confirm(work, 'course', a, 'B')
            self.assertEqual(error.exception.code, 'confirmation_conflict')
            self.assertEqual(work.press('process.progress', paper='course')['confirmed'], {})
            signed = self.confirm(work, 'course', a, 'U')
            self.assertEqual(signed['confirmed'], {'U': a['ticket_id']})
            self.assertEqual(self.confirm(work, 'course', a, 'U'), signed)
            with self.assertRaises(Problem) as error:
                self.confirm(work, 'course', a, 'V')
            self.assertEqual(error.exception.code, 'confirmation_conflict')

    def test_confirm_window_and_regular_papers(self):
        with self.workshop() as work:
            editions(work)
            arrive(work, 'plain')
            mount(work, 'plain')
            receipt = print_step(work, 'plain', 1, 'A')
            with self.assertRaises(Problem) as error:
                work.press('process.confirm', paper='plain', ticket_id=receipt['ticket_id'],
                           operation_id='U')
            self.assertEqual(error.exception.code, 'not_process_paper')
            with self.assertRaises(Problem) as error:
                work.press('process.progress', paper='plain')
            self.assertEqual(error.exception.code, 'not_process_paper')
            print_step(work, 'plain', 2, 'B')
            print_step(work, 'plain', 3, 'C')
            finish(work, 'plain')
            self.prepare(work, 'course')
            a = self.press(work, 'course', 'A')
            self.press(work, 'course', 'D')
            self.press(work, 'course', 'A')
            self.press(work, 'course', 'C')
            self.press(work, 'course', 'B')
            finish(work, 'course')
            with self.assertRaises(Problem) as error:
                self.confirm(work, 'course', a, 'U')
            self.assertEqual(error.exception.code, 'already_unmounted')

    def test_confirm_before_mount_is_unknown(self):
        with self.workshop() as work:
            self.freeze(work)
            work.issue('issue', paper='course', edition='course-edition')
            work.press('stage', action='arrive', paper='course', label='course')
            with self.assertRaises(Problem) as error:
                work.press('process.confirm', paper='course', ticket_id=1, operation_id='U')
            self.assertEqual(error.exception.code, 'unknown_sheet')
            progress = work.press('process.progress', paper='course')
            self.assertEqual(progress['confirmed'], {})
            self.assertEqual(progress['next_steps'], steps_of('AD'))


class PrefixScopeTests(ProcessCase):
    scope = 'prefix'

    def test_prefix_signs_whole_prefix(self):
        with self.workshop() as work:
            self.prepare(work, 'course-d')
            first_a = self.press(work, 'course-d', 'A')
            d = self.press(work, 'course-d', 'D')
            signed = self.confirm(work, 'course-d', d, 'D')
            self.assertEqual(signed['confirmed'], {'U': first_a['ticket_id'], 'D': d['ticket_id']})
            progress = work.press('process.progress', paper='course-d')
            self.assertEqual(progress['confirmation_scope'], 'prefix')
            self.assertEqual(progress['next_steps'], steps_of('AB'))
            c_ticket = self.process_ticket(work, 'course-d', 'C')
            with self.assertRaises(Problem) as error:
                work.press('press', paper='course-d', ticket_id=c_ticket)
            self.assertEqual(error.exception.code, 'out_of_order')
            self.press(work, 'course-d', 'A')
            self.press(work, 'course-d', 'C')
            self.press(work, 'course-d', 'B')
            piece = finish(work, 'course-d')
            self.assertEqual(piece['sequence'], steps_of('ADACB'))
            origins = {key: source['position'] for key, source in piece['operation_sources'].items()}
            self.assertEqual(origins, {'U': 1, 'D': 2, 'V': 3, 'C': 4, 'B': 5})


if __name__ == '__main__':
    unittest.main()
