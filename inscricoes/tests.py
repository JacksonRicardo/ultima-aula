from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .forms import RegistrationForm
from .models import CAPACITY, Draw, DrawState, Participant, RosterPerson
from .services import (DrawUnavailable, DuplicateCPF, RegistrationClosed,
                       perform_draw, register_participant, remove_participant, restart_draws)
from .validators import normalize_cpf, normalize_phone


def example_cpf(number):
    digits = f'{number:09d}'
    for length in (9, 10):
        total = sum(int(digits[i]) * (length + 1 - i) for i in range(length))
        digits += str((total * 10 % 11) % 10)
    return digits


def example_phone(number):
    return f'119{number:08d}'


class RegistrationTests(TestCase):
    def setUp(self):
        RosterPerson.objects.bulk_create([
            RosterPerson(name='Maria da Silva', cpf='52998224725'),
            RosterPerson(name='Pessoa da Base', cpf=example_cpf(1)),
            RosterPerson(name='Última Pessoa', cpf=example_cpf(999)),
        ])

    def test_cpf_checks_digits_format_and_repetitions(self):
        self.assertEqual(normalize_cpf('529.982.247-25'), '52998224725')
        for value in ['11111111111', '00000000000', '52998224724', '123', 'a52998224725', '５２９９８２２４７２５']:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_cpf(value)

    def test_phone_validation_and_normalization(self):
        self.assertEqual(normalize_phone('(11) 98765-4321'), '11987654321')
        self.assertEqual(normalize_phone('11 3456-7890'), '1134567890')
        self.assertEqual(normalize_phone('+55 (11) 98765-4321'), '11987654321')
        self.assertEqual(normalize_phone('55991234567'), '55991234567')
        for value in ['', '123', '11111111111', '11999999999', '01987654321', '11887654321', '1198765432a', '１１９８７６５４３２１']:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_phone(value)

    def test_registration_renders_phone_below_cpf_and_uses_imported_name(self):
        page = self.client.get(reverse('home')).content.decode()
        self.assertLess(page.index('name="cpf"'), page.index('name="phone"'))
        response = self.client.post(reverse('home'), {'cpf': '529.982.247-25', 'phone': '(11) 98765-4321', 'name': 'Nome adulterado'})
        self.assertRedirects(response, reverse('home'))
        participant = Participant.objects.get()
        self.assertEqual((participant.name, participant.cpf, participant.phone, participant.slot), ('Maria da Silva', '52998224725', '11987654321', 1))
        self.assertEqual(participant.formatted_phone, '(11) 98765-4321')

    def test_confirmation_survives_last_slot_without_showing_personal_data(self):
        self.fill(44)
        response = self.client.post(reverse('home'), {'name': 'Última Pessoa', 'cpf': example_cpf(999), 'phone': '(11) 91234-5678'}, follow=True)
        self.assertContains(response, 'Seu lugar está garantido!')
        self.assertContains(response, 'nº 45')
        self.assertNotContains(response, 'Última Pessoa')
        self.assertNotContains(response, example_cpf(999))
        self.assertNotContains(response, '11912345678')
        self.assertNotContains(response, '(11) 91234-5678')
        self.assertContains(self.client.get(reverse('home')), 'Turma completa!')

    def fill(self, count=CAPACITY):
        Participant.objects.bulk_create([Participant(name=f'Pessoa Fictícia {i}', cpf=example_cpf(i), phone=example_phone(i), slot=i) for i in range(1, count + 1)])

    def test_46th_participant_blocked_by_service_and_http(self):
        self.fill()
        with self.assertRaises(RegistrationClosed):
            register_participant(cpf=example_cpf(999), phone=example_phone(999))
        response = self.client.post(reverse('home'), {'name': 'Pessoa excedente', 'cpf': example_cpf(999), 'phone': example_phone(999)})
        self.assertContains(response, 'Inscrições encerradas')
        self.assertEqual(Participant.objects.count(), 45)

    def test_database_rejects_slot_46_and_duplicate_slots(self):
        Participant.objects.create(name='Pessoa Um', cpf=example_cpf(1), phone=example_phone(1), slot=1)
        for slot in [0, 46, 1]:
            with self.subTest(slot=slot), self.assertRaises(IntegrityError), transaction.atomic():
                Participant.objects.create(name='Outra Pessoa', cpf=example_cpf(2), phone=example_phone(2), slot=slot)

    def test_duplicate_cpf_punctuated_and_unpunctuated(self):
        register_participant(cpf='529.982.247-25', phone='11987654321')
        with self.assertRaises(DuplicateCPF):
            register_participant(cpf='52998224725', phone='11987654321')
        form = RegistrationForm({'name': 'Outro nome', 'cpf': '529.982.247-25', 'phone': '11987654321'})
        self.assertFalse(form.is_valid())
        self.assertIn('cpf', form.errors)
        self.assertEqual(Participant.objects.count(), 1)

    def test_invalid_fields_not_saved(self):
        for data in [
            {},
            {'cpf': example_cpf(777), 'phone': example_phone(777)},
            {'cpf': '11111111111', 'phone': example_phone(1)},
            {'cpf': '52998224725'},
            {'cpf': '52998224725', 'phone': '123'},
        ]:
            self.client.post(reverse('home'), data)
        self.assertEqual(Participant.objects.count(), 0)

    def test_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse('home'), {'name': 'Pessoa Fictícia', 'cpf': example_cpf(1), 'phone': example_phone(1)})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Participant.objects.count(), 0)


class OrganizerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organizer = get_user_model().objects.create_user('organizador', password='SenhaDeTeste!123', is_staff=True)
        cls.visitor = get_user_model().objects.create_user('visitante', password='SenhaDeTeste!123')

    def login_organizer(self):
        self.client.force_login(self.organizer)

    def fill(self, count=CAPACITY):
        Participant.objects.bulk_create([Participant(name=f'Pessoa Fictícia {i}', cpf=example_cpf(i), phone=example_phone(i), slot=i) for i in range(1, count + 1)])

    def test_management_and_exports_require_staff(self):
        urls = ['dashboard', 'draws', 'live_draw', 'live_draw_state', 'export_excel', 'export_pdf']
        for name in urls:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)
        self.client.force_login(self.visitor)
        for name in urls:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.assertEqual(self.client.post(reverse('run_draw', args=[1])).status_code, 403)

    def test_draws_blocked_with_zero_or_one_participant(self):
        self.login_organizer()
        for count in (0, 1):
            if count:
                self.fill(count)
            with self.subTest(count=count):
                for number in (1, 2):
                    with self.subTest(number=number), self.assertRaisesMessage(DrawUnavailable, 'pelo menos 2 inscritos'):
                        perform_draw(number=number, user=self.organizer)
                    response = self.client.post(reverse('run_draw', args=[number]), follow=True)
                    self.assertContains(response, 'pelo menos 2 inscritos')
                    self.assertFalse(response.context['ready'])
                self.assertEqual(Draw.objects.count(), 0)

    def test_two_participants_allow_both_draws_with_distinct_persisted_winners(self):
        self.fill(2)
        self.login_organizer()
        response = self.client.get(reverse('draws'))
        self.assertTrue(response.context['ready'])
        self.assertNotContains(response, 'Aguardando participantes')
        for number in (1, 2):
            response = self.client.post(reverse('run_draw', args=[number]), follow=True)
            self.assertContains(response, f'{number}º sorteio concluído')
        winners = dict(Draw.objects.values_list('number', 'winner_id'))
        self.assertEqual(len(set(winners.values())), 2)
        self.assertEqual(set(winners.values()), set(Participant.objects.values_list('pk', flat=True)))
        for number in (1, 2):
            response = self.client.post(reverse('run_draw', args=[number]), follow=True)
            self.assertContains(response, 'resultado foi preservado')
        self.assertEqual(dict(Draw.objects.values_list('number', 'winner_id')), winners)

    def test_draws_allowed_with_partially_filled_class(self):
        self.fill(10)
        first, _ = perform_draw(number=1, user=self.organizer)
        second, _ = perform_draw(number=2, user=self.organizer)
        self.assertNotEqual(first.winner_id, second.winner_id)

    def test_live_state_exposes_participant_names_and_results_without_cpf(self):
        self.fill(2)
        self.login_organizer()
        response = self.client.get(reverse('live_draw_state'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['eligible_slots'], [1, 2])
        self.assertEqual(response.json()['draws'], [])
        self.assertTrue(response.json()['ready'])
        self.assertEqual(response.json()['next_number'], 1)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual([person['slot'] for person in response.json()['participants']], [1, 2])
        self.assertEqual(response.json()['generation'], str(DrawState.objects.get(pk=1).generation))
        first, _ = perform_draw(number=1, user=self.organizer)
        state = self.client.get(reverse('live_draw_state')).json()
        self.assertEqual(state['draws'], [{'number': 1, 'winner': {'name': first.winner.name, 'slot': first.winner.slot}}])
        self.assertNotIn(first.winner.slot, state['eligible_slots'])
        for participant in Participant.objects.all():
            self.assertNotIn(participant.cpf, str(state))
            self.assertNotIn(participant.formatted_cpf, str(state))
            self.assertNotIn(participant.phone, str(state))
            self.assertNotIn(participant.formatted_phone, str(state))

    def test_live_json_draws_are_idempotent_and_limited_to_two_distinct_winners(self):
        self.fill(2)
        self.login_organizer()
        saved = []
        for number in (1, 2):
            response = self.client.post(reverse('run_draw', args=[number]), HTTP_ACCEPT='application/json')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['created'])
            saved.append(response.json()['draw'])
            repeated = self.client.post(reverse('run_draw', args=[number]), HTTP_ACCEPT='application/json')
            self.assertFalse(repeated.json()['created'])
            self.assertEqual(repeated.json()['draw'], saved[-1])
        self.assertNotEqual(saved[0]['winner']['slot'], saved[1]['winner']['slot'])
        rejected = self.client.post(reverse('run_draw', args=[3]), HTTP_ACCEPT='application/json')
        self.assertEqual(rejected.status_code, 409)
        state = self.client.get(reverse('live_draw_state')).json()
        self.assertIsNone(state['next_number'])
        self.assertEqual(state['eligible_slots'], [])
        self.assertEqual(state['draws'], saved)
        for _ in range(2):
            response = self.client.get(reverse('live_draw'))
            self.assertEqual(response.context['live_state']['draws'], saved)
        self.assertEqual(Draw.objects.count(), 2)

    def test_live_json_draw_requires_minimum_order_and_csrf(self):
        self.login_organizer()
        response = self.client.post(reverse('run_draw', args=[1]), HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertIn('pelo menos 2 inscritos', response.json()['error'])
        self.fill(2)
        response = self.client.post(reverse('run_draw', args=[2]), HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertIn('primeiro sorteio', response.json()['error'])
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.organizer)
        self.assertEqual(client.post(reverse('run_draw', args=[1]), HTTP_ACCEPT='application/json').status_code, 403)
        self.assertEqual(Draw.objects.count(), 0)

    def test_reset_clears_results_preserves_participants_and_rejects_stale_requests(self):
        self.fill(2)
        self.login_organizer()
        generation = str(DrawState.objects.get(pk=1).generation)
        for number in (1, 2):
            perform_draw(number=number, user=self.organizer, generation=generation)
        participants = list(Participant.objects.values())
        response = self.client.post(reverse('reset_draws'), {'generation': generation}, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 200)
        state = response.json()['state']
        self.assertNotEqual(state['generation'], generation)
        self.assertEqual(state['draws'], [])
        self.assertEqual(state['eligible_slots'], [1, 2])
        self.assertEqual(state['next_number'], 1)
        self.assertEqual(list(Participant.objects.values()), participants)
        stale = self.client.post(reverse('run_draw', args=[1]), HTTP_ACCEPT='application/json', HTTP_X_DRAW_GENERATION=generation)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(Draw.objects.count(), 0)
        perform_draw(number=1, user=self.organizer, generation=state['generation'])
        repeated_reset = self.client.post(reverse('reset_draws'), {'generation': generation}, HTTP_ACCEPT='application/json')
        self.assertEqual(repeated_reset.status_code, 409)
        self.assertEqual(Draw.objects.count(), 1)

    def test_remove_participant_frees_cpf_and_slot_without_renumbering_others(self):
        self.fill(3)
        self.login_organizer()
        participant = Participant.objects.get(slot=2)
        generation = str(DrawState.objects.get(pk=1).generation)
        response = self.client.post(reverse('delete_participant', args=[participant.pk]), {'generation': generation}, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['state']['total'], 2)
        self.assertEqual(list(Participant.objects.values_list('slot', flat=True)), [1, 3])
        RosterPerson.objects.create(name='Participante recadastrado', cpf=participant.cpf)
        replacement = register_participant(cpf=participant.cpf, phone=example_phone(2))
        self.assertEqual(replacement.slot, 2)
        self.assertNotEqual(replacement.pk, participant.pk)

    def test_winner_can_be_removed_after_reset_and_fewer_than_two_blocks_next_draw(self):
        self.fill(2)
        self.login_organizer()
        generation = str(DrawState.objects.get(pk=1).generation)
        first, _ = perform_draw(number=1, user=self.organizer)
        url = reverse('delete_participant', args=[first.winner_id])
        response = self.client.post(url, {'generation': generation}, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertIn('Reinicie os sorteios', response.json()['error'])
        self.assertEqual(Draw.objects.count(), 1)
        self.assertEqual(Participant.objects.count(), 2)
        restart_draws(user=self.organizer, generation=generation)
        generation = str(DrawState.objects.get(pk=1).generation)
        response = self.client.post(url, {'generation': generation}, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['state']['ready'])
        with self.assertRaises(DrawUnavailable):
            perform_draw(number=1, user=self.organizer)

    def test_management_mutations_require_staff_post_csrf_and_current_generation(self):
        self.fill(2)
        participant = Participant.objects.first()
        urls = [reverse('reset_draws'), reverse('delete_participant', args=[participant.pk]), reverse('add_participant')]
        for url in urls:
            self.assertEqual(self.client.post(url).status_code, 302)
        self.client.force_login(self.visitor)
        for url in urls:
            self.assertEqual(self.client.post(url).status_code, 403)
        self.login_organizer()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.organizer)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(client.post(url).status_code, 403)
        for url in urls[:2]:
            self.assertEqual(self.client.post(url, HTTP_ACCEPT='application/json').status_code, 409)
        generation = str(DrawState.objects.get(pk=1).generation)
        for action in (lambda: restart_draws(user=self.visitor, generation=generation),
                       lambda: remove_participant(participant_id=participant.pk, user=self.visitor, generation=generation)):
            with self.assertRaises(DrawUnavailable):
                action()
        self.assertEqual(Participant.objects.count(), 2)

    def test_integrated_registration_validates_cpf_and_updates_live_list(self):
        self.login_organizer()
        RosterPerson.objects.create(name='Maria da Silva', cpf='52998224725')
        response = self.client.post(reverse('add_participant'), {'cpf': '529.982.247-25', 'phone': '(11) 98765-4321'})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['state']['participants'][0]['name'], 'Maria da Silva')
        self.assertFalse(response.json()['state']['ready'])
        duplicate = self.client.post(reverse('add_participant'), {'name': 'Outro nome', 'cpf': '52998224725', 'phone': '(11) 98765-4321'})
        self.assertEqual(duplicate.status_code, 400)
        invalid = self.client.post(reverse('add_participant'), {'name': 'Outra Pessoa', 'cpf': '11111111111', 'phone': '(11) 98765-4321'})
        self.assertEqual(invalid.status_code, 400)
        missing_phone = self.client.post(reverse('add_participant'), {'cpf': '52998224725'})
        self.assertEqual(missing_phone.status_code, 400)
        self.assertEqual(Participant.objects.count(), 1)

    def test_second_draw_cannot_happen_first(self):
        self.fill(2)
        with self.assertRaises(DrawUnavailable):
            perform_draw(number=2, user=self.organizer)

    def test_two_distinct_persisted_winners_and_no_redraw(self):
        self.fill()
        first, created = perform_draw(number=1, user=self.organizer)
        second, _ = perform_draw(number=2, user=self.organizer)
        repeated, repeated_created = perform_draw(number=1, user=self.organizer)
        self.assertTrue(created)
        self.assertFalse(repeated_created)
        self.assertEqual(repeated.pk, first.pk)
        self.assertEqual(repeated.winner_id, first.winner_id)
        self.assertNotEqual(first.winner_id, second.winner_id)
        self.assertEqual(Draw.objects.count(), 2)
        self.assertEqual(first.performed_by, self.organizer)
        self.login_organizer()
        response = self.client.post(reverse('run_draw', args=[2]), follow=True)
        self.assertContains(response, 'resultado foi preservado')
        self.assertNotContains(response, second.winner.name)
        self.assertEqual(Draw.objects.get(number=2).winner_id, second.winner_id)

    def test_draw_mutations_require_post_and_csrf(self):
        self.login_organizer()
        self.assertEqual(self.client.get(reverse('run_draw', args=[1])).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.organizer)
        self.assertEqual(client.post(reverse('run_draw', args=[1])).status_code, 403)
        self.assertEqual(Draw.objects.count(), 0)

    def test_invalid_draw_and_nonstaff_rejected_by_service(self):
        self.fill()
        for number, user in [(3, self.organizer), (0, self.organizer), (1, self.visitor)]:
            with self.subTest(number=number, user=user.username), self.assertRaises(DrawUnavailable):
                perform_draw(number=number, user=user)

    def test_database_limits_draw_count_and_winner_reuse(self):
        self.fill()
        first = Participant.objects.first()
        Draw.objects.create(number=1, winner=first, performed_by=self.organizer)
        for number, winner in [(2, first), (3, Participant.objects.last())]:
            with self.subTest(number=number), self.assertRaises(IntegrityError), transaction.atomic():
                Draw.objects.create(number=number, winner=winner, performed_by=self.organizer)

    def test_excel_preserves_cpf_and_disables_formula_names(self):
        self.fill()
        participant = Participant.objects.first()
        participant.name = '=HYPERLINK("https://example.com")'
        participant.save(update_fields=['name'])
        draw, _ = perform_draw(number=1, user=self.organizer)
        self.login_organizer()
        response = self.client.get(reverse('export_excel'))
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        sheet = workbook['Participantes']
        self.assertEqual(sheet.max_row, 46)
        self.assertEqual(sheet['C2'].value, participant.formatted_cpf)
        self.assertEqual(sheet['D2'].value, participant.formatted_phone)
        self.assertEqual(sheet['B2'].data_type, 's')
        self.assertEqual(sheet['D2'].data_type, 's')
        self.assertEqual(workbook['Sorteios'].max_row, 2)
        self.assertEqual(workbook['Sorteios']['E2'].value, draw.winner.formatted_phone)
        self.assertIn('no-store', response['Cache-Control'])

    def test_pdf_export_handles_45_names_markup_and_long_names(self):
        self.fill()
        participant = Participant.objects.first()
        participant.name = 'João & Ana <exemplo> ' + 'Sobrenome ' * 12
        participant.save(update_fields=['name'])
        self.login_organizer()
        response = self.client.get(reverse('export_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertGreater(len(response.content), 3000)
        self.assertIn('no-store', response['Cache-Control'])

    def test_empty_exports_work(self):
        self.login_organizer()
        for name in ['export_excel', 'export_pdf']:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_search_and_dashboard_mask_cpf(self):
        self.fill()
        participant = Participant.objects.get(slot=1)
        participant.name = 'João da Silva'
        participant.save(update_fields=['name'])
        self.login_organizer()
        response = self.client.get(reverse('dashboard'), {'q': 'João'})
        self.assertContains(response, participant.masked_cpf)
        self.assertContains(response, participant.formatted_phone)
        self.assertNotContains(response, participant.formatted_cpf)
        self.assertNotContains(response, 'Pessoa Fictícia 2')
        self.assertEqual(response.context['total'], 45)

    def test_public_home_never_lists_participants_or_winners(self):
        self.fill()
        perform_draw(number=1, user=self.organizer)
        response = self.client.get(reverse('home'))
        for participant in Participant.objects.all():
            self.assertNotContains(response, participant.name)
            self.assertNotContains(response, participant.cpf)
            self.assertNotContains(response, participant.phone)
            self.assertNotContains(response, participant.formatted_phone)
