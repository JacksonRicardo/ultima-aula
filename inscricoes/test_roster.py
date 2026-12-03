from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from openpyxl import Workbook

from .imports import import_roster, read_roster
from .models import Draw, DrawState, Participant, RosterPerson
from .services import DrawUnavailable, perform_draw, register_participant, reset_event
from .tests import example_cpf, example_phone


def spreadsheet(rows, headers=('Nome', 'CPF')):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    output.seek(0)
    return output


class RosterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('roster-organizer', is_staff=True)

    def setUp(self):
        self.client.force_login(self.user)
        self.generation = str(DrawState.objects.get(pk=1).generation)

    def upload(self, source, generation=None, name='pessoas.xlsx'):
        return self.client.post(reverse('upload_roster'), {
            'generation': generation or self.generation,
            'spreadsheet': SimpleUploadedFile(name, source.getvalue()),
        }, follow=True)

    def populate(self, count=2):
        for i in range(1, count + 1):
            RosterPerson.objects.create(cpf=example_cpf(i), name=f'Pessoa Importada {i}')
            register_participant(cpf=example_cpf(i), phone=example_phone(i))
        perform_draw(number=1, user=self.user)

    def test_import_more_than_capacity_and_idempotent_reimport_without_enrolling(self):
        rows = [(f'Pessoa Importada {i}', example_cpf(i)) for i in range(1, 61)]
        response = self.upload(spreadsheet(rows))
        self.assertContains(response, '60 pessoas adicionadas')
        self.assertEqual(RosterPerson.objects.count(), 60)
        self.assertEqual(Participant.objects.count(), 0)
        self.assertEqual(Draw.objects.count(), 0)
        response = self.upload(spreadsheet(rows))
        self.assertContains(response, '0 pessoas adicionadas')
        self.assertContains(response, '60 já existentes')
        self.assertEqual(RosterPerson.objects.count(), 60)

    def test_parser_normalizes_names_formats_numeric_cpf_and_skips_identical_duplicates(self):
        cpf = example_cpf(1)
        people, repeated = read_roster(spreadsheet([
            ('  Ana   da Silva  ', int(cpf)), ('Ana da Silva', cpf), (None, None),
        ]))
        self.assertEqual(people, {cpf: 'Ana da Silva'})
        self.assertEqual(repeated, 1)
        people, _ = read_roster(spreadsheet([('529.982.247-25', 'Maria da Silva')], headers=('CPF', 'Nome completo')))
        self.assertEqual(people, {'52998224725': 'Maria da Silva'})

    def test_invalid_rows_reject_whole_import_and_report_line_without_cpf(self):
        response = self.upload(spreadsheet([
            ('Pessoa Válida', example_cpf(1)), ('Pessoa Inválida', '11111111111'),
        ]))
        self.assertContains(response, 'linha 3')
        self.assertContains(response, 'Nenhum dado foi importado')
        self.assertNotContains(response, '11111111111')
        self.assertEqual(RosterPerson.objects.count(), 0)

    def test_bad_headers_empty_corrupt_and_formula_files_rejected(self):
        sources = [BytesIO(b'not an xlsx'), spreadsheet([]),
                   spreadsheet([('Ana Silva', example_cpf(1))], headers=('Aluno', 'Documento')),
                   spreadsheet([('=CONCAT("Ana", " Silva")', example_cpf(1))]),
                   spreadsheet([('Ana Silva', '=1+2')]),
                   spreadsheet([('Ana Silva', -1)]),
                   spreadsheet([('Ana Silva', 123.4)])]
        for source in sources:
            with self.subTest(source=source), self.assertRaises(ValidationError):
                read_roster(source)
        response = self.upload(BytesIO(b'not xlsx'), name='planilha.csv')
        self.assertContains(response, 'formato .xlsx')

    def test_conflicting_duplicate_names_rejected(self):
        with self.assertRaises(ValidationError):
            read_roster(spreadsheet([('Ana Silva', example_cpf(1)), ('Outra Pessoa', example_cpf(1))]))
        RosterPerson.objects.create(name='Ana Silva', cpf=example_cpf(1))
        response = self.upload(spreadsheet([('Pessoa Nova', example_cpf(2)), ('Outro Nome', example_cpf(1))]))
        self.assertContains(response, 'outro nome')
        self.assertEqual(RosterPerson.objects.count(), 1)
        self.assertEqual(RosterPerson.objects.get().name, 'Ana Silva')

    def test_only_imported_cpfs_can_enroll_and_posted_name_is_ignored(self):
        public = Client()
        self.assertNotContains(public.get(reverse('home')), 'name="name"')
        response = public.post(reverse('home'), {'cpf': example_cpf(1), 'phone': example_phone(1)})
        self.assertContains(response, 'Aluno não matriculado.')
        with self.assertRaises(ValidationError):
            register_participant(cpf=example_cpf(1), phone=example_phone(1))
        RosterPerson.objects.create(name='Nome da Planilha', cpf=example_cpf(1))
        response = public.post(reverse('home'), {'cpf': example_cpf(1), 'phone': example_phone(1), 'name': 'Nome adulterado'})
        self.assertRedirects(response, reverse('home'))
        self.assertEqual(Participant.objects.get().name, 'Nome da Planilha')
        response = public.post(reverse('home'), {'cpf': example_cpf(1), 'phone': example_phone(1)})
        self.assertContains(response, 'já está inscrito')

    def test_only_45_confirmed_people_are_draw_candidates(self):
        self.upload(spreadsheet([(f'Pessoa Importada {i}', example_cpf(i)) for i in range(1, 61)]))
        public = Client()
        for i in range(1, 46):
            self.assertEqual(public.post(reverse('home'), {'cpf': example_cpf(i), 'phone': example_phone(i)}).status_code, 302)
        response = public.post(reverse('home'), {'cpf': example_cpf(46), 'phone': example_phone(46)})
        self.assertContains(response, 'Inscrições encerradas')
        self.assertEqual(Participant.objects.count(), 45)
        self.assertEqual(RosterPerson.objects.count(), 60)
        draw, _ = perform_draw(number=1, user=self.user)
        self.assertEqual(draw.winner.name, RosterPerson.objects.get(cpf=draw.winner.cpf).name)
        self.assertIn(draw.winner.cpf, [example_cpf(i) for i in range(1, 46)])

    def test_import_preserves_existing_participants_and_results(self):
        self.populate()
        before = list(Participant.objects.values())
        winner = Draw.objects.get().winner_id
        self.upload(spreadsheet([('Outra Pessoa', example_cpf(3))]))
        self.assertEqual(list(Participant.objects.values()), before)
        self.assertEqual(Draw.objects.get().winner_id, winner)

    def test_reset_registrations_keeps_roster_and_allows_new_enrollment(self):
        self.populate()
        response = self.client.post(reverse('reset_data'), {
            'scope': 'registrations', 'generation': self.generation, 'confirmation': 'yes',
        }, follow=True)
        self.assertContains(response, 'A base importada foi mantida')
        self.assertEqual(Participant.objects.count(), 0)
        self.assertEqual(Draw.objects.count(), 0)
        self.assertEqual(RosterPerson.objects.count(), 2)
        self.assertNotEqual(str(DrawState.objects.get(pk=1).generation), self.generation)
        self.assertEqual(register_participant(cpf=example_cpf(1), phone=example_phone(1)).slot, 1)

    def test_roster_reset_preserves_registrations_results_and_accounts(self):
        self.populate()
        participants = list(Participant.objects.values())
        results = list(Draw.objects.values())
        self.client.post(reverse('reset_data'), {
            'scope': 'roster', 'generation': self.generation, 'confirmation': 'yes',
        })
        self.assertEqual(RosterPerson.objects.count(), 0)
        self.assertEqual(list(Participant.objects.values()), participants)
        self.assertEqual(list(Draw.objects.values()), results)
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())
        with self.assertRaises(ValidationError):
            register_participant(cpf=example_cpf(1), phone=example_phone(1))

    def test_reset_requires_confirmation_valid_scope_and_current_generation(self):
        self.populate()
        for data in [
            {'scope': 'roster', 'generation': self.generation},
            {'scope': 'registrations', 'generation': self.generation, 'confirmation': ''},
            {'scope': 'bad', 'generation': self.generation, 'confirmation': 'yes'},
            {'scope': 'roster', 'confirmation': 'yes'},
            {'scope': 'roster', 'generation': 'stale', 'confirmation': 'yes'},
        ]:
            with self.subTest(data=data):
                self.client.post(reverse('reset_data'), data)
                self.assertEqual((RosterPerson.objects.count(), Participant.objects.count(), Draw.objects.count()), (2, 2, 1))

    def test_two_confirmed_actions_allow_a_complete_reset(self):
        self.populate()
        for scope in ('registrations', 'roster'):
            generation = str(DrawState.objects.get(pk=1).generation)
            response = self.client.post(reverse('reset_data'), {
                'scope': scope, 'generation': generation, 'confirmation': 'yes',
            })
            self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual((RosterPerson.objects.count(), Participant.objects.count(), Draw.objects.count()), (0, 0, 0))

    def test_old_import_draw_and_live_registration_cannot_restore_reset_data(self):
        self.populate()
        reset_event(user=self.user, generation=self.generation, scope='roster')
        response = self.upload(spreadsheet([('Pessoa Importada', example_cpf(1))]))
        self.assertContains(response, 'reiniciados em outra tela')
        with self.assertRaises(DrawUnavailable):
            perform_draw(number=1, user=self.user, generation=self.generation)
        with self.assertRaises(DrawUnavailable):
            register_participant(cpf=example_cpf(1), phone=example_phone(1), generation=self.generation)
        self.assertEqual(RosterPerson.objects.count(), 0)

    def test_old_public_registration_is_rejected_after_reset(self):
        self.populate()
        reset_event(user=self.user, generation=self.generation, scope='registrations')
        response = Client().post(reverse('home'), {'cpf': example_cpf(1), 'phone': example_phone(1), 'generation': self.generation})
        self.assertContains(response, 'reiniciados em outra tela')
        self.assertEqual(Participant.objects.count(), 0)

    def test_reset_does_not_leave_a_stale_registration_confirmation_in_another_session(self):
        RosterPerson.objects.create(name='Pessoa Importada', cpf=example_cpf(1))
        public = Client()
        self.assertEqual(public.post(reverse('home'), {'cpf': example_cpf(1), 'phone': example_phone(1)}).status_code, 302)
        reset_event(user=self.user, generation=self.generation, scope='registrations')
        response = public.get(reverse('home'))
        self.assertNotContains(response, 'Seu lugar está garantido!')
        self.assertContains(response, 'Reserve seu lugar')

    def test_upload_and_reset_require_staff_post_and_csrf(self):
        visitor = get_user_model().objects.create_user('nonstaff')
        anonymous = Client()
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        for url in [reverse('upload_roster'), reverse('reset_data')]:
            self.assertEqual(anonymous.post(url).status_code, 302)
            self.client.force_login(visitor)
            self.assertEqual(self.client.post(url).status_code, 403)
            self.client.force_login(self.user)
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(csrf_client.post(url).status_code, 403)
        with self.assertRaises(DrawUnavailable):
            import_roster(people={}, user=visitor, generation=self.generation)
        with self.assertRaises(DrawUnavailable):
            reset_event(user=visitor, generation=self.generation, scope='roster')
