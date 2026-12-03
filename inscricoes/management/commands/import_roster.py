from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from inscricoes.imports import import_roster, read_roster
from inscricoes.models import DrawState
from inscricoes.services import DrawUnavailable


class Command(BaseCommand):
    help = 'Importa a base Nome/CPF de um arquivo .xlsx sem ocupar vagas.'

    def add_arguments(self, parser):
        parser.add_argument('file', type=Path)
        parser.add_argument('--organizer', help='Usuário organizador; por padrão usa o primeiro ativo.')

    def handle(self, *args, **options):
        users = get_user_model().objects.filter(is_staff=True, is_active=True).order_by('pk')
        if options['organizer']:
            users = users.filter(username=options['organizer'])
        user = users.first()
        if user is None:
            raise CommandError('Crie uma conta de organizador ativa antes de importar.')
        path = options['file']
        try:
            if path.suffix.lower() != '.xlsx' or path.stat().st_size > 5 * 1024 * 1024:
                raise CommandError('Use um arquivo .xlsx de até 5 MB.')
            generation = str(DrawState.objects.get(pk=1).generation)
            with path.open('rb') as source:
                people, repeated = read_roster(source)
            created, skipped = import_roster(people=people, repeated=repeated, user=user, generation=generation)
        except (OSError, ValidationError, DrawUnavailable) as exc:
            message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            raise CommandError(message) from exc
        self.stdout.write(self.style.SUCCESS(f'{created} pessoas importadas; {skipped} já existentes ou repetidas. Nenhuma inscrição criada.'))
