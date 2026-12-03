from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from inscricoes.db_security import inspect_database, protect_database


class Command(BaseCommand):
    help = 'Protege tabelas do Django contra acesso público no Supabase; --check apenas inspeciona.'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true', help='Somente leitura; falha se encontrar exposição.')
        parser.add_argument('--database', default='default', choices=tuple(connections))

    def handle(self, *args, **options):
        connection = connections[options['database']]
        if options['check']:
            count, issues = inspect_database(connection)
        else:
            with transaction.atomic(using=connection.alias):
                protect_database(connection)
                count, issues = inspect_database(connection)
                if issues:
                    raise CommandError('\n'.join(issues))
        if issues:
            raise CommandError('\n'.join(issues))
        self.stdout.write(self.style.SUCCESS(
            f'{count} tabelas do Django verificadas: RLS ativa e sem acesso de PUBLIC, anon ou authenticated. '
            'Permissões padrão de novas tabelas e sequências verificadas.'
        ))
