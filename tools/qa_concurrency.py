"""Exercise real parallel writes using an isolated, disposable SQLite file."""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    with tempfile.TemporaryDirectory(prefix='ultima-aula-qa-') as directory:
        os.environ['AULA_DB_PATH'] = str(Path(directory) / 'concurrency.sqlite3')
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
        subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], cwd=ROOT, check=True, capture_output=True)
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.db import OperationalError, connections
        from inscricoes.models import Draw, Participant, RosterPerson
        from inscricoes.services import RegistrationClosed, perform_draw, register_participant
        from inscricoes.tests import example_cpf, example_phone

        RosterPerson.objects.bulk_create([
            RosterPerson(name=f'Pessoa Fictícia {index}', cpf=example_cpf(index)) for index in range(1, 61)
        ])

        def register(index):
            try:
                for attempt in range(30):
                    try:
                        register_participant(cpf=example_cpf(index), phone=example_phone(index))
                        return 'registered'
                    except RegistrationClosed:
                        return 'closed'
                    except OperationalError:
                        time.sleep(.02 * (attempt + 1))
                raise AssertionError('Excesso de tentativas de cadastro')
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(register, range(1, 61)))
        assert results.count('registered') == 45, results
        assert results.count('closed') == 15, results
        assert Participant.objects.count() == 45
        assert set(Participant.objects.values_list('slot', flat=True)) == set(range(1, 46))
        organizer = get_user_model().objects.create_user('qa', is_staff=True)

        def draw(_):
            try:
                for attempt in range(30):
                    try:
                        result, _ = perform_draw(number=1, user=organizer)
                        return result.pk, result.winner_id
                    except OperationalError:
                        time.sleep(.02 * (attempt + 1))
                raise AssertionError('Excesso de tentativas de sorteio')
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=8) as pool:
            draws = list(pool.map(draw, range(8)))
        assert len(set(draws)) == 1, draws
        assert Draw.objects.count() == 1
        second, _ = perform_draw(number=2, user=organizer)
        assert second.winner_id != draws[0][1]
        connections.close_all()
        print('OK: 60 cadastros concorrentes, 45 inscritos e 15 bloqueados.')
        print('OK: 8 pedidos simultâneos preservaram um único primeiro resultado; segundo ganhador diferente.')


if __name__ == '__main__':
    main()
