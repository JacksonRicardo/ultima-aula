from io import StringIO
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, models, transaction
from django.test import TestCase

from .db_security import inspect_database
from .models import Participant, RosterPerson


@skipUnless(connection.vendor == 'postgresql', 'Exige um PostgreSQL de testes separado.')
class DatabaseSecurityTests(TestCase):
    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
            if {row[0] for row in cursor.fetchall()} != {'anon', 'authenticated'}:
                self.skipTest('O PostgreSQL de testes precisa dos papéis anon e authenticated.')
        call_command('secure_database', stdout=StringIO())

    def test_anonymous_roles_cannot_read_or_modify_django_data(self):
        RosterPerson.objects.create(name='Pessoa Fictícia', cpf='52998224725')
        for role in ('anon', 'authenticated'):
            for statement in (
                'SELECT cpf FROM inscricoes_rosterperson',
                "UPDATE inscricoes_rosterperson SET name = 'alterado'",
                'DELETE FROM inscricoes_rosterperson',
                "INSERT INTO inscricoes_rosterperson (name, cpf, imported_at) VALUES ('invasor', '123', now())",
                'SELECT password FROM auth_user',
                'SELECT session_data FROM django_session',
            ):
                with self.subTest(role=role, statement=statement):
                    with self.assertRaises(DatabaseError), transaction.atomic():
                        with connection.cursor() as cursor:
                            cursor.execute(f'SET LOCAL ROLE {role}')
                            cursor.execute(statement)
        self.assertEqual(RosterPerson.objects.get().name, 'Pessoa Fictícia')
        organizer = get_user_model().objects.create_user('security_qa', password='qa-password', is_staff=True)
        self.assertTrue(self.client.login(username=organizer.username, password='qa-password'))
        self.assertEqual(self.client.get('/organizador/').status_code, 200)

    def test_check_detects_exposure_without_changing_it_and_apply_repairs_it(self):
        with connection.cursor() as cursor:
            cursor.execute('ALTER TABLE inscricoes_participant DISABLE ROW LEVEL SECURITY')
            cursor.execute('GRANT ALL ON TABLE inscricoes_participant TO anon, PUBLIC')
        with self.assertRaises(CommandError) as raised:
            call_command('secure_database', check=True, stdout=StringIO())
        self.assertIn('RLS desativada', str(raised.exception))
        self.assertIn('acesso efetivo para anon', str(raised.exception))
        with connection.cursor() as cursor:
            cursor.execute("SELECT relrowsecurity FROM pg_class WHERE oid = 'inscricoes_participant'::regclass")
            self.assertFalse(cursor.fetchone()[0])
            cursor.execute("SELECT has_table_privilege('anon', 'inscricoes_participant', 'SELECT')")
            self.assertTrue(cursor.fetchone()[0])
        call_command('secure_database', stdout=StringIO())
        call_command('secure_database', check=True, stdout=StringIO())

    def test_column_and_sequence_grants_are_also_removed(self):
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT (cpf) ON inscricoes_participant TO anon, PUBLIC')
            cursor.execute("SELECT pg_get_serial_sequence('inscricoes_participant', 'id')")
            sequence = cursor.fetchone()[0]
            cursor.execute(f'GRANT USAGE ON SEQUENCE {sequence} TO authenticated, PUBLIC')
        self.assertTrue(inspect_database(connection)[1])
        call_command('secure_database', stdout=StringIO())
        self.assertEqual(inspect_database(connection)[1], [])

    def test_new_table_is_private_immediately_and_gets_rls_on_preparation(self):
        # Register a future Django model to exercise the same discovery used after
        # a deployment introduces a new model/migration.
        class FuturePrivate(models.Model):
            secret = models.TextField()

            class Meta:
                app_label = 'inscricoes'
                db_table = 'inscricoes_security_future'

        registry = FuturePrivate._meta.apps
        try:
            with connection.schema_editor() as editor:
                editor.create_model(FuturePrivate)
            with connection.cursor() as cursor:
                for role in ('anon', 'authenticated'):
                    cursor.execute("SELECT has_table_privilege(%s, 'inscricoes_security_future', 'SELECT,INSERT,UPDATE,DELETE')", [role])
                    self.assertFalse(cursor.fetchone()[0])
            self.assertIn('public.inscricoes_security_future: RLS desativada.', inspect_database(connection)[1])
            call_command('secure_database', stdout=StringIO())
            self.assertEqual(inspect_database(connection)[1], [])
        finally:
            with connection.schema_editor() as editor:
                editor.delete_model(FuturePrivate)
            del registry.all_models['inscricoes']['futureprivate']
            registry.clear_cache()

    def test_reintroduced_default_grants_are_detected_and_closed(self):
        with connection.cursor() as cursor:
            cursor.execute('ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO PUBLIC')
            cursor.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO anon')
        self.assertIn('Novas tabelas ou sequências ainda recebem permissões públicas por padrão.', inspect_database(connection)[1])
        call_command('secure_database', stdout=StringIO())
        self.assertEqual(inspect_database(connection)[1], [])

    def test_inherited_access_is_reported_instead_of_claiming_success(self):
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE security_qa_inherited NOLOGIN')
            cursor.execute('GRANT SELECT ON inscricoes_participant TO security_qa_inherited')
            cursor.execute('GRANT security_qa_inherited TO anon')
        with self.assertRaisesMessage(CommandError, 'acesso efetivo para anon'):
            call_command('secure_database', stdout=StringIO())

    def test_unrelated_tables_and_rows_are_preserved(self):
        with connection.cursor() as cursor:
            cursor.execute('CREATE TABLE security_qa_other (value text)')
            cursor.execute("INSERT INTO security_qa_other VALUES ('preservado')")
            cursor.execute('GRANT SELECT ON security_qa_other TO anon')
        Participant.objects.create(name='Pessoa Fictícia', cpf='52998224725', slot=1)
        call_command('secure_database', stdout=StringIO())
        call_command('secure_database', stdout=StringIO())
        self.assertEqual(Participant.objects.get().name, 'Pessoa Fictícia')
        with connection.cursor() as cursor:
            cursor.execute("SELECT has_table_privilege('anon', 'security_qa_other', 'SELECT')")
            self.assertTrue(cursor.fetchone()[0])
            cursor.execute('SELECT value FROM security_qa_other')
            self.assertEqual(cursor.fetchone()[0], 'preservado')
