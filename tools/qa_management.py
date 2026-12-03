"""Exercise integrated registration, removals, resets and live reveals in an isolated DB."""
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    from playwright.sync_api import sync_playwright
    from openpyxl import Workbook

    artifacts = ROOT / 'artifacts'
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ultima-aula-management-') as directory:
        os.environ['AULA_DB_PATH'] = str(Path(directory) / 'management.sqlite3')
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
        subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], cwd=ROOT, check=True, capture_output=True)
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.db import connections
        from inscricoes.models import Draw, DrawState, Participant, RosterPerson
        from inscricoes.tests import example_cpf, example_phone

        roster_file = Path(directory) / 'base-teste.xlsx'
        workbook = Workbook()
        workbook.active.append(['Nome', 'CPF'])
        for i, name in enumerate(['Ana Beatriz de Oliveira Santos', 'João Pedro de Almeida Costa',
                                  'Participante para exclusão', 'Participante do painel'], 1):
            workbook.active.append([name, example_cpf(i)])
        workbook.save(roster_file)
        workbook.close()

        password = secrets.token_urlsafe(24)
        get_user_model().objects.create_user('qa-gestao', password=password, is_staff=True)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        server = subprocess.Popen([sys.executable, 'manage.py', 'runserver', f'127.0.0.1:{port}', '--noreload'],
                                  cwd=ROOT, env=os.environ.copy(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            for _ in range(100):
                try:
                    if urllib.request.urlopen(origin, timeout=1).status == 200:
                        break
                except (urllib.error.URLError, TimeoutError):
                    time.sleep(.1)
            else:
                raise AssertionError('Servidor não iniciou')
            os.environ['DJANGO_ALLOW_ASYNC_UNSAFE'] = 'true'
            with sync_playwright() as playwright, ExitStack() as cleanup:
                cleanup.callback(connections.close_all)
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                context = browser.new_context(viewport={'width': 1440, 'height': 900}, screen={'width': 1440, 'height': 900}, reduced_motion='reduce')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda failure: errors.append(str(failure)))
                page.goto(origin + '/organizador/entrar/')
                page.get_by_label('Usuário', exact=True).fill('qa-gestao')
                page.get_by_label('Senha', exact=True).fill(password)
                page.get_by_role('button', name='Entrar no painel').click()
                page.wait_for_url(origin + '/organizador/')
                page.locator('#id_spreadsheet').set_input_files(str(roster_file))
                page.get_by_role('button', name='Importar planilha', exact=True).click()
                page.get_by_text('Importação concluída:', exact=False).wait_for()
                assert RosterPerson.objects.count() == 4
                assert Participant.objects.count() == 0
                page.screenshot(path=str(artifacts / 'importacao-base-desktop.png'), full_page=True)
                page.locator('.live-launch').click()
                assert page.locator('#draw-button').is_visible()
                assert page.locator('#draw-button').is_disabled()
                page.locator('#participants-button').click()

                def add(name, cpf):
                    assert RosterPerson.objects.get(cpf=cpf).name == name
                    page.locator('#participant-cpf').fill(cpf)
                    page.locator('#participant-phone').fill('(11) 98765-4321')
                    with page.expect_response(lambda response: '/participantes/adicionar/' in response.url and response.request.method == 'POST') as pending:
                        page.locator('#add-participant-button').click()
                    assert pending.value.status == 201, pending.value.text()
                    page.wait_for_function('!document.querySelector("#add-participant-button").disabled')

                add('Ana Beatriz de Oliveira Santos', example_cpf(1))
                add('João Pedro de Almeida Costa', example_cpf(2))
                add('Participante para exclusão', example_cpf(3))
                assert page.locator('.participant-roster li').count() == 3
                page.locator('#participant-search').fill('joao')
                assert page.locator('.participant-roster li').count() == 1
                assert 'João' in page.locator('.participant-roster').inner_text()
                page.locator('#participant-search').fill('')
                page.get_by_role('button', name='Excluir Participante para exclusão', exact=True).click()
                page.locator('#cancel-action').click()
                assert Participant.objects.count() == 3
                page.get_by_role('button', name='Excluir Participante para exclusão', exact=True).click()
                page.locator('#confirm-action').click()
                page.wait_for_function('!document.querySelector("#action-dialog").open')
                assert Participant.objects.count() == 2
                assert page.locator('.participant-roster li').count() == 2
                page.screenshot(path=str(artifacts / 'gestao-participantes-integrada.png'), full_page=True)
                page.locator('#panel-start-button').click()
                page.wait_for_function('document.fullscreenElement !== null')
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=15000)
                first = Draw.objects.select_related('winner').get(number=1)
                assert page.locator('#stage-title').inner_text() == first.winner.name
                page.locator('#participants-button').click()
                assert page.get_by_role('button', name=f'Excluir {first.winner.name}', exact=True).is_disabled()
                page.locator('#close-participants').click()

                # Keep a second screen on the old generation; it must not restore reset results.
                stale = context.new_page()
                stale.add_init_script('''(() => { const native = window.setInterval;
                    window.setInterval = (fn, ms, ...args) => ms === 8000 ? 0 : native(fn, ms, ...args); })();''')
                stale.on('pageerror', lambda failure: errors.append(str(failure)))
                stale.goto(origin + '/organizador/sorteios/ao-vivo/')
                stale.locator('#prepare-button').click()
                page.bring_to_front()
                generation = str(DrawState.objects.get(pk=1).generation)
                page.locator('#reset-button').click()
                page.locator('#cancel-action').click()
                assert Draw.objects.count() == 1
                page.locator('#reset-button').click()
                page.screenshot(path=str(artifacts / 'gestao-confirmar-reinicio.png'), full_page=True)
                page.locator('#confirm-action').click()
                page.wait_for_function('!document.querySelector("#action-dialog").open')
                assert Draw.objects.count() == 0
                assert Participant.objects.count() == 2
                assert str(DrawState.objects.get(pk=1).generation) != generation
                assert page.locator('#stage').get_attribute('data-phase') == 'waiting'
                stale.bring_to_front()
                with stale.expect_response(lambda response: '/sorteios/2/' in response.url and response.request.method == 'POST') as old_post:
                    stale.locator('#draw-button').click()
                assert old_post.value.status == 409
                stale.wait_for_function('document.querySelector("#stage").dataset.phase === "waiting"', timeout=10000)
                assert Draw.objects.count() == 0
                stale.close()
                page.bring_to_front()

                page.locator('#participants-button').click()
                page.get_by_role('button', name=f'Excluir {first.winner.name}', exact=True).click()
                page.locator('#confirm-action').click()
                page.wait_for_function('!document.querySelector("#action-dialog").open')
                assert Participant.objects.count() == 1
                assert page.locator('#panel-start-button').is_disabled()
                add(first.winner.name, first.winner.cpf)
                assert Participant.objects.count() == 2
                assert page.locator('#panel-start-button').is_enabled()
                page.locator('#close-participants').click()

                # A reset on another screen during suspense must cancel the obsolete reveal.
                with page.expect_response(lambda response: '/sorteios/1/' in response.url and response.request.method == 'POST') as draw_response:
                    page.locator('#draw-button').click()
                assert draw_response.value.status == 200
                token = page.locator('#csrf-form input').input_value()
                response = context.request.post(origin + '/organizador/sorteios/reiniciar/', headers={
                    'Accept': 'application/json', 'X-CSRFToken': token,
                    'X-Draw-Generation': draw_response.value.json()['generation']})
                assert response.status == 200
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "waiting"', timeout=10000)
                assert Draw.objects.count() == 0
                assert page.locator('#stage-error').is_visible()

                page.locator('#draw-button').click()
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=15000)
                page.locator('#prepare-button').click()
                page.locator('#draw-button').click()
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=15000)
                assert Draw.objects.count() == 2
                assert len(set(Draw.objects.values_list('winner_id', flat=True))) == 2
                page.locator('#participants-button').click()
                add('Participante do painel', example_cpf(4))
                page.locator('#close-participants').click()
                if page.evaluate('Boolean(document.fullscreenElement)'):
                    page.locator('#fullscreen-button').click()
                page.goto(origin + '/organizador/')
                page.get_by_role('button', name='Excluir Participante do painel', exact=True).click()
                page.locator('#confirmation-accept').click()
                page.wait_for_url(origin + '/organizador/')
                assert Participant.objects.count() == 2
                page.goto(origin + '/organizador/sorteios/ao-vivo/')

                # An old confirmation must not clear a new round started elsewhere.
                page.locator('#reset-button').click()
                token = page.locator('#csrf-form input').input_value()
                response = context.request.post(origin + '/organizador/sorteios/reiniciar/', headers={
                    'Accept': 'application/json', 'X-CSRFToken': token,
                    'X-Draw-Generation': str(DrawState.objects.get(pk=1).generation)})
                assert response.status == 200
                response = context.request.post(origin + '/organizador/sorteios/1/', headers={
                    'Accept': 'application/json', 'X-CSRFToken': token,
                    'X-Draw-Generation': response.json()['state']['generation']})
                assert response.status == 200
                page.locator('#confirm-action').click()
                page.wait_for_function('!document.querySelector("#action-dialog").open')
                assert Draw.objects.count() == 1
                assert page.locator('#stage-error').is_visible()
                page.set_viewport_size({'width': 390, 'height': 844})
                page.locator('#participants-button').click()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert page.locator('#participant-panel').evaluate('(el) => el.getBoundingClientRect().right <= innerWidth')
                page.screenshot(path=str(artifacts / 'gestao-participantes-celular.png'), full_page=True)

                page.goto(origin + '/organizador/')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(artifacts / 'importacao-base-celular.png'), full_page=True)
                assert page.locator('.reset-data select, .reset-data input:not([type="hidden"])').count() == 0
                assert page.locator('.reset-data button').count() == 2
                page.locator('.reset-data').screenshot(path=str(artifacts / 'reiniciar-botoes-celular.png'))
                page.set_viewport_size({'width': 1440, 'height': 900})
                page.locator('.reset-data').screenshot(path=str(artifacts / 'reiniciar-botoes-desktop.png'))
                page.get_by_role('button', name='Reiniciar inscrições e confirmações', exact=True).click()
                assert page.locator('#confirmation-title').inner_text() == 'Reiniciar inscrições?'
                assert page.locator('#confirmation-cancel').evaluate('(el) => el === document.activeElement')
                page.screenshot(path=str(artifacts / 'confirmacao-inscricoes-desktop.png'), animations='disabled')
                page.locator('#confirmation-cancel').click()
                assert Participant.objects.count() == 2
                page.get_by_role('button', name='Reiniciar inscrições e confirmações', exact=True).click()
                page.locator('#confirmation-accept').click()
                page.get_by_text('Inscrições e sorteios apagados.', exact=False).wait_for()
                assert Participant.objects.count() == 0 and Draw.objects.count() == 0
                assert RosterPerson.objects.count() == 4
                page.goto(origin + '/')
                assert page.locator('input[name="name"]').count() == 0
                page.locator('#id_cpf').fill(example_cpf(1))
                page.locator('#id_phone').fill(example_phone(1))
                page.get_by_role('button', name='Confirmar minha presença', exact=False).click()
                page.get_by_role('heading', name='Seu lugar está garantido!', exact=True).wait_for()
                assert Participant.objects.get().name == 'Ana Beatriz de Oliveira Santos'
                page.goto(origin + '/organizador/')
                page.get_by_role('button', name='Limpar base importada', exact=True).click()
                assert page.locator('#confirmation-title').inner_text() == 'Limpar base importada?'
                page.screenshot(path=str(artifacts / 'confirmacao-base-desktop.png'), animations='disabled')
                for width, height in ((390, 844), (320, 568)):
                    page.set_viewport_size({'width': width, 'height': height})
                    assert page.locator('#confirmation-dialog').evaluate('''(el) => {
                        const r = el.getBoundingClientRect();
                        return r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
                    }''')
                    assert page.locator('#confirmation-accept').is_visible()
                    page.screenshot(path=str(artifacts / f'confirmacao-base-{width}.png'), animations='disabled')
                page.keyboard.press('Escape')
                page.wait_for_function('!document.querySelector("#confirmation-dialog").open')
                assert not page.locator('html').evaluate('(el) => el.classList.contains("confirmation-open")')
                assert page.get_by_role('button', name='Limpar base importada', exact=True).evaluate('(el) => el === document.activeElement')
                assert RosterPerson.objects.count() == 4
                assert Participant.objects.count() == 1
                page.get_by_role('button', name='Limpar base importada', exact=True).click()
                page.locator('#confirmation-close').click()
                assert RosterPerson.objects.count() == 4
                page.get_by_role('button', name='Limpar base importada', exact=True).click()
                page.mouse.click(1, 1)
                page.wait_for_function('!document.querySelector("#confirmation-dialog").open')
                assert RosterPerson.objects.count() == 4
                page.get_by_role('button', name='Limpar base importada', exact=True).click()
                page.locator('#confirmation-accept').click()
                page.get_by_text('Base importada apagada.', exact=False).wait_for()
                assert RosterPerson.objects.count() == 0
                assert Participant.objects.get().name == 'Ana Beatriz de Oliveira Santos'
                page.get_by_role('button', name='Reiniciar inscrições e confirmações', exact=True).click()
                page.locator('#confirmation-accept').click()
                page.get_by_text('Inscrições e sorteios apagados.', exact=False).wait_for()
                assert RosterPerson.objects.count() == Participant.objects.count() == Draw.objects.count() == 0
                page.locator('#id_spreadsheet').set_input_files(str(roster_file))
                page.get_by_role('button', name='Importar planilha', exact=True).click()
                page.get_by_text('Importação concluída:', exact=False).wait_for()
                assert RosterPerson.objects.count() == 4
                assert not errors, errors
                browser.close()
            print('OK: cadastro, busca e exclusão integrados ao sorteador; início direto revela o ganhador em tela cheia.')
            print('OK: reiniciar mantém participantes, permite nova rodada e exclusão de ex-ganhadores; cancelamento preserva dados.')
            print('OK: telas desatualizadas e reinício durante suspense não restauram resultados antigos; exclusão no painel e layout no celular verificados.')
            print('OK: upload XLSX, cadastro por CPF e dois botões com confirmação; cancelar mantém dados, cada limpeza preserva o outro grupo e é possível importar novamente.')
            print('OK: confirmação personalizada em desktop e celulares de 390 e 320 px; cancelar, Escape, fechar e fundo preservam dados; foco retorna ao botão e confirmar executa a ação.')
        finally:
            server.terminate()
            server.wait(timeout=10)
            connections.close_all()


if __name__ == '__main__':
    main()
