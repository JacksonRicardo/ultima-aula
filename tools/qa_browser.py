"""Browser checks in installed Chrome, with disposable database and credentials."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader

    artifacts = ROOT / 'artifacts'
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ultima-aula-browser-') as directory:
        os.environ['AULA_DB_PATH'] = str(Path(directory) / 'browser.sqlite3')
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
        subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], cwd=ROOT, check=True, capture_output=True)
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.db import connections
        from inscricoes.models import Draw, Participant
        from inscricoes.tests import example_cpf, example_phone

        password = secrets.token_urlsafe(24)
        get_user_model().objects.create_user('qa-organizador', password=password, is_staff=True)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        server = subprocess.Popen([sys.executable, 'manage.py', 'runserver', f'127.0.0.1:{port}', '--noreload'],
                                  cwd=ROOT, env=os.environ.copy(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            for attempt in range(100):
                try:
                    if urllib.request.urlopen(origin, timeout=1).status == 200:
                        break
                except (urllib.error.URLError, TimeoutError):
                    time.sleep(.1)
            else:
                raise AssertionError('Servidor não iniciou')
            # Playwright's synchronous API keeps an event loop on this QA thread.
            # ORM assertions are sequential; this flag is not passed to the server.
            os.environ['DJANGO_ALLOW_ASYNC_UNSAFE'] = 'true'
            with sync_playwright() as playwright, ExitStack() as cleanup:
                cleanup.callback(connections.close_all)
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1080}, device_scale_factor=1)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)

                def visit(path):
                    response = page.goto(origin + path)
                    assert response and response.status == 200, path
                    page.wait_for_load_state('networkidle')
                    if not page.evaluate('document.documentElement.scrollWidth <= innerWidth'):
                        page.screenshot(path=str(artifacts / 'falha-layout.png'), full_page=True)
                        offenders = page.evaluate('''() => [...document.querySelectorAll('body *')]
                            .filter(el => el.getBoundingClientRect().right > innerWidth + 1)
                            .map(el => ({tag: el.tagName, css: el.className,
                            right: el.getBoundingClientRect().right})).slice(0, 15)''')
                        raise AssertionError((path, offenders))

                visit('/')
                page.screenshot(path=str(artifacts / 'inscricao-desktop.png'), full_page=True)
                page.set_viewport_size({'width': 390, 'height': 844})
                visit('/')
                page.screenshot(path=str(artifacts / 'inscricao-celular.png'), full_page=True)
                from inscricoes.models import RosterPerson
                RosterPerson.objects.create(name='Ana Fictícia da Silva', cpf=example_cpf(1))
                page.get_by_label('CPF', exact=True).fill(example_cpf(1))
                phone_input = page.get_by_label('Telefone', exact=True)
                phone_input.press_sequentially('84987654321999')
                assert phone_input.input_value() == '(84) 98765-4321', phone_input.input_value()
                page.get_by_role('button', name='Confirmar minha presença').click()
                page.get_by_role('heading', name='Seu lugar está garantido!').wait_for()
                assert Participant.objects.count() == 1
                assert Participant.objects.get().phone == '84987654321'
                page.reload()
                assert Participant.objects.count() == 1
                page.get_by_label('CPF', exact=True).fill(example_cpf(1))
                page.get_by_label('Telefone', exact=True).fill('84987654321')
                assert page.get_by_label('Telefone', exact=True).input_value() == '(84) 98765-4321'
                page.get_by_role('button', name='Confirmar minha presença').click()
                page.get_by_text('Este CPF já está inscrito.', exact=False).wait_for()
                assert Participant.objects.count() == 1

                visit('/organizador/entrar/')
                page.get_by_label('Usuário', exact=True).fill('qa-organizador')
                page.get_by_label('Senha', exact=True).fill(password)
                page.get_by_role('button', name='Entrar no painel').click()
                page.wait_for_url(origin + '/organizador/')
                visit('/organizador/sorteios/')
                page.wait_for_timeout(1300)
                assert page.locator('.draw-card, .draw-status, .draw-rules, .reset-form').count() == 0
                assert page.get_by_role('link', name='Entrar no sorteador', exact=True).count() == 1
                for width, height in ((1920, 1080), (1440, 900), (1280, 720), (1024, 600), (844, 390), (390, 844), (320, 568)):
                    page.set_viewport_size({'width': width, 'height': height})
                    page.wait_for_timeout(80)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight')
                    assert page.evaluate('''() => ['.entry-header', '.entry-copy h1', '.entry-button', '.entry-footer'].every(selector => {
                        const r = document.querySelector(selector).getBoundingClientRect();
                        return r.top >= -1 && r.left >= -1 && r.right <= innerWidth + 1 && r.bottom <= innerHeight + 1;
                    })'''), (width, height)
                    page.screenshot(path=str(artifacts / f'entrada-sorteador-{width}.png'), full_page=True)
                page.set_viewport_size({'width': 390, 'height': 844})
                page.get_by_role('link', name='Entrar no sorteador', exact=True).click()
                assert page.locator('#draw-button').is_disabled()
                Participant.objects.create(name='Participante Fictício 02', cpf=example_cpf(2), phone=example_phone(2), slot=2)
                page.reload()
                assert page.locator('#draw-button').is_enabled()
                assert page.locator('#prepare-button').is_hidden()
                page.locator('#draw-button').click()
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=15000)
                page.locator('#prepare-button').click()
                page.locator('#draw-button').click()
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=15000)
                assert Participant.objects.count() == 2
                assert Draw.objects.count() == 2
                assert len(set(Draw.objects.values_list('winner_id', flat=True))) == 2
                page.screenshot(path=str(artifacts / 'sorteios-dois-inscritos.png'), full_page=True)
                Participant.objects.bulk_create([Participant(name=f'Participante Fictício {i:02d}', cpf=example_cpf(i), phone=example_phone(i), slot=i) for i in range(3, 46)])
                page.set_viewport_size({'width': 1440, 'height': 1000})
                visit('/organizador/')
                page.screenshot(path=str(artifacts / 'painel-desktop.png'), full_page=True)
                page.get_by_role('searchbox').fill('Ana')
                page.get_by_role('button', name='Buscar', exact=True).click()
                assert page.locator('tbody tr').count() == 1
                page.get_by_role('link', name='Limpar', exact=True).click()
                page.set_viewport_size({'width': 390, 'height': 844})
                visit('/organizador/')
                page.screenshot(path=str(artifacts / 'painel-celular.png'), full_page=True)
                visit('/organizador/sorteios/')
                assert page.get_by_role('link', name='Entrar no sorteador', exact=True).is_visible()
                assert page.locator('.draw-card, .draw-status, .draw-rules, .reset-form').count() == 0
                assert Draw.objects.count() == 2
                assert len(set(Draw.objects.values_list('winner_id', flat=True))) == 2
                page.screenshot(path=str(artifacts / 'sorteios-celular.png'), full_page=True)
                page.set_viewport_size({'width': 1440, 'height': 1000})
                visit('/organizador/sorteios/')
                page.screenshot(path=str(artifacts / 'sorteios-desktop.png'), full_page=True)

                for extension in ('excel', 'pdf'):
                    response = page.request.get(origin + f'/organizador/exportar/{extension}/')
                    assert response.status == 200
                    content = response.body()
                    filename = 'exemplo-participantes.' + ('xlsx' if extension == 'excel' else 'pdf')
                    (artifacts / filename).write_bytes(content)
                    if extension == 'pdf':
                        reader = PdfReader(BytesIO(content))
                        text = '\n'.join(p.extract_text() for p in reader.pages)
                        for participant in Participant.objects.all():
                            assert participant.name in text, participant.name
                            assert participant.formatted_cpf in text, participant.slot
                        assert 'Resultados dos sorteios' in text
                        assert len(reader.pages) >= 2

                visit('/')
                assert page.get_by_role('heading', name='Turma completa!').is_visible()
                assert page.locator('input[name="cpf"]').count() == 0
                assert not errors, errors
                browser.close()
            print('OK: cadastro, CPF duplicado, login, busca, bloqueio de vagas e dois sorteios com apenas 2 inscritos no Chrome.')
            print('OK: telas desktop/celular sem transbordamento; nenhum erro JavaScript; PDF com os 45 nomes e CPFs.')
            print(f'Evidências: {artifacts}')
        finally:
            server.terminate()
            server.wait(timeout=10)
            connections.close_all()


if __name__ == '__main__':
    main()
