"""Real Chrome verification of the live presentation, using only a disposable DB."""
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

    artifacts = ROOT / 'artifacts'
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ultima-aula-live-') as directory:
        os.environ['AULA_DB_PATH'] = str(Path(directory) / 'live.sqlite3')
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
        subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], cwd=ROOT, check=True, capture_output=True)
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.db import connections
        from inscricoes.models import Draw, Participant
        from inscricoes.tests import example_cpf

        password = secrets.token_urlsafe(24)
        get_user_model().objects.create_user('qa-apresentacao', password=password, is_staff=True)
        Participant.objects.create(name='Ana Beatriz de Oliveira Santos', cpf=example_cpf(1), slot=1)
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
            os.environ['DJANGO_ALLOW_ASYNC_UNSAFE'] = 'true'
            with sync_playwright() as playwright, ExitStack() as cleanup:
                cleanup.callback(connections.close_all)
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                context = browser.new_context(viewport={'width': 1920, 'height': 1080}, screen={'width': 1920, 'height': 1080})
                context.add_init_script('''(() => {
                    const NativeAudioContext = window.AudioContext;
                    window.AudioContext = class extends NativeAudioContext {
                        constructor(...args) {
                            super(...args);
                            window.__qaAudio = this;
                            const analyser = this.createAnalyser();
                            analyser.fftSize = 1024;
                            this.__qaAnalyser = analyser;
                            const original = this.createDynamicsCompressor.bind(this);
                            this.createDynamicsCompressor = (...params) => {
                                const node = original(...params);
                                node.connect(analyser);
                                return node;
                            };
                        }
                    };
                })();''')
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                def assert_presentation_fits():
                    page.wait_for_timeout(80)
                    metrics = page.evaluate('''() => {
                        const root = document.querySelector('#broadcast');
                        const selectors = ['.broadcast-header', '#stage-layout', '.broadcast-footer', '.presentation-controls'];
                        return {width: innerWidth, height: innerHeight,
                            documentWidth: document.documentElement.scrollWidth,
                            documentHeight: document.documentElement.scrollHeight,
                            rootWidth: root.scrollWidth, rootHeight: root.scrollHeight,
                            boxes: selectors.map(selector => {
                                const r = document.querySelector(selector).getBoundingClientRect();
                                return {selector, top:r.top, bottom:r.bottom, left:r.left, right:r.right};
                            })};
                    }''')
                    assert metrics['documentWidth'] <= metrics['width'] + 1, metrics
                    assert metrics['documentHeight'] <= metrics['height'] + 1, metrics
                    assert metrics['rootWidth'] <= metrics['width'] + 1, metrics
                    assert metrics['rootHeight'] <= metrics['height'] + 1, metrics
                    for box in metrics['boxes']:
                        assert box['top'] >= -1 and box['bottom'] <= metrics['height'] + 1, metrics
                        assert box['left'] >= -1 and box['right'] <= metrics['width'] + 1, metrics
                    assert page.locator('#participant-count').count() == 0
                    assert page.locator('#stage-hint').is_hidden()

                def watch_rolling_names():
                    page.evaluate('''() => {
                        window.__qaNameObserver?.disconnect();
                        window.__qaRollingNames = [];
                        const name = document.querySelector('#rolling-name');
                        window.__qaNameObserver = new MutationObserver(() => {
                            if (name.textContent) window.__qaRollingNames.push(name.textContent);
                        });
                        window.__qaNameObserver.observe(name, {childList:true, characterData:true, subtree:true});
                    }''')

                page.goto(origin + '/organizador/entrar/')
                page.get_by_label('Usuário', exact=True).fill('qa-apresentacao')
                page.get_by_label('Senha', exact=True).fill(password)
                page.get_by_role('button', name='Entrar no painel').click()
                page.wait_for_url(origin + '/organizador/')
                page.goto(origin + '/organizador/sorteios/')
                page.get_by_role('link', name='Entrar no sorteador', exact=True).click()
                page.wait_for_load_state('networkidle')
                page.screenshot(path=str(artifacts / 'ao-vivo-entrada.png'), full_page=True)
                page.get_by_role('button', name='Iniciar apresentação').click()
                page.wait_for_function('document.fullscreenElement !== null')
                assert page.locator('#draw-button').is_disabled()
                page.wait_for_function('window.__qaAudio?.state === "running"')

                def audible():
                    return page.evaluate('''() => {
                        const audio = window.__qaAudio;
                        const data = new Float32Array(audio.__qaAnalyser.fftSize);
                        audio.__qaAnalyser.getFloatTimeDomainData(data);
                        return Math.sqrt(data.reduce((sum, value) => sum + value * value, 0) / data.length);
                    }''')

                page.wait_for_timeout(750)
                assert audible() > .0001, 'A trilha de espera deve gerar áudio'
                page.locator('#sound-button').click()
                page.wait_for_timeout(500)
                assert audible() < .00005, 'O botão de silêncio deve cortar o áudio'
                page.locator('#sound-button').click()
                page.wait_for_timeout(600)
                assert audible() > .0001
                page.locator('#volume').fill('0')
                page.wait_for_timeout(500)
                assert audible() < .00005, 'O volume zero deve cortar o áudio'
                page.locator('#volume').fill('45')

                Participant.objects.create(name='João Pedro de Almeida Costa', cpf=example_cpf(2), slot=2)
                page.wait_for_function('!document.querySelector("#draw-button").disabled', timeout=12000)
                page.wait_for_timeout(300)
                assert_presentation_fits()
                page.screenshot(path=str(artifacts / 'ao-vivo-espera.png'), full_page=True)

                # A rejected request must restore the waiting screen without a winner.
                page.route('**/organizador/sorteios/1/', lambda route: route.fulfill(
                    status=503, content_type='application/json', body='{"error":"Tente novamente em alguns segundos."}'))
                page.locator('#draw-button').click()
                page.locator('#stage-error').wait_for(state='visible', timeout=15000)
                assert Draw.objects.count() == 0
                assert page.locator('#draw-button').is_enabled()
                assert page.locator('#stage').get_attribute('data-phase') == 'waiting'
                page.unroute('**/organizador/sorteios/1/')

                # Simulate a lost response after the server has saved the first winner.
                posts = []
                def lose_response(route):
                    posts.append(route.request.url)
                    route.fetch()
                    route.abort('failed')
                page.route('**/organizador/sorteios/1/', lose_response)
                watch_rolling_names()
                page.locator('#draw-button').evaluate('(button) => { button.click(); button.click(); }')
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "drawing"')
                page.wait_for_timeout(1000)
                names = page.evaluate('window.__qaRollingNames')
                self_names = set(Participant.objects.values_list('name', flat=True))
                assert len(set(names)) == 2, names
                assert set(names) <= self_names, names
                assert_presentation_fits()
                page.screenshot(path=str(artifacts / 'ao-vivo-suspense.png'), full_page=True)
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=20000)
                page.wait_for_timeout(400)
                first = Draw.objects.select_related('winner').get(number=1)
                assert page.locator('#stage-title').inner_text() == first.winner.name
                assert len(posts) == 1, 'Cliques repetidos não podem enviar dois pedidos'
                assert Draw.objects.count() == 1
                assert audible() > .0001, 'A vitória deve gerar áudio'
                assert page.locator('#fireworks').evaluate('''canvas => {
                    const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
                    return pixels.some((value, index) => index % 4 === 3 && value > 0);
                }'''), 'A revelação deve desenhar fogos'
                page.wait_for_timeout(800)
                page.screenshot(path=str(artifacts / 'ao-vivo-primeiro-sorteado.png'), full_page=True)

                page.locator('#prepare-button').click()
                assert page.locator('#stage').get_attribute('data-phase') == 'waiting'
                assert first.winner.name not in page.locator('#stage').inner_text()
                assert Draw.objects.count() == 1
                watch_rolling_names()
                page.locator('#draw-button').click()
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "drawing"')
                page.wait_for_timeout(1000)
                names = page.evaluate('window.__qaRollingNames')
                assert names and first.winner.name not in names, names
                assert set(names) <= self_names - {first.winner.name}, names
                assert_presentation_fits()
                page.screenshot(path=str(artifacts / 'ao-vivo-nomes-segundo-sorteio.png'), full_page=True)
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=20000)
                second = Draw.objects.select_related('winner').get(number=2)
                assert first.winner_id != second.winner_id
                assert page.locator('#stage-title').inner_text() == second.winner.name
                assert first.winner.name not in page.locator('#stage').inner_text()
                assert page.locator('#draw-button').is_hidden()
                assert page.locator('#prepare-button').is_hidden()
                page.wait_for_timeout(1200)
                assert_presentation_fits()
                page.screenshot(path=str(artifacts / 'ao-vivo-segundo-sorteado.png'), full_page=True)
                for number, draw in ((1, first), (2, second)):
                    page.locator(f'[data-round="{number}"]').click()
                    assert page.locator('#stage-title').inner_text() == draw.winner.name
                assert Draw.objects.count() == 2

                page.reload()
                page.get_by_role('button', name='Iniciar apresentação').click()
                assert page.locator('#stage-title').inner_text() == second.winner.name
                assert Draw.objects.count() == 2
                if page.evaluate('Boolean(document.fullscreenElement)'):
                    page.locator('#fullscreen-button').click()
                for width, height in ((1920, 1080), (1440, 900), (1366, 768), (1280, 720), (1024, 600), (844, 390), (390, 844), (320, 700)):
                    page.set_viewport_size({'width': width, 'height': height})
                    assert_presentation_fits()
                    page.locator('#fullscreen-button').click()
                    page.wait_for_function('document.fullscreenElement !== null')
                    assert_presentation_fits()
                    page.mouse.wheel(0, 800)
                    assert page.evaluate('window.scrollY === 0 && document.querySelector("#broadcast").scrollTop === 0')
                    page.screenshot(path=str(artifacts / f'ao-vivo-{width}.png'), full_page=True)
                    page.locator('#fullscreen-button').click()

                # A full-length participant name must remain visible without crossing the stage.
                second.winner.name = ('Maria de Oliveira ' * 9)[:150]
                second.winner.save(update_fields=['name'])
                page.reload()
                page.get_by_role('button', name='Iniciar apresentação').click()
                assert page.locator('#stage-title').inner_text() == second.winner.name.strip()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert_presentation_fits()
                assert page.locator('#stage-title').bounding_box()['y'] >= page.locator('.broadcast-header').bounding_box()['height']
                assert page.locator('.stage-actions').evaluate('(el) => el.getBoundingClientRect().bottom <= document.querySelector(".broadcast-footer").getBoundingClientRect().top')
                page.screenshot(path=str(artifacts / 'ao-vivo-nome-longo.png'), full_page=True)

                fallback = context.new_page()
                fallback.on('pageerror', lambda error: errors.append(str(error)))
                fallback.emulate_media(reduced_motion='reduce')
                fallback.add_init_script('''Element.prototype.requestFullscreen = undefined;
                    window.AudioContext = undefined; window.webkitAudioContext = undefined;''')
                fallback.goto(origin + '/organizador/sorteios/ao-vivo/')
                fallback.get_by_role('button', name='Iniciar apresentação').click()
                assert fallback.locator('#enter-button').is_hidden()
                assert fallback.locator('#stage-title').inner_text() == second.winner.name.strip()
                assert Draw.objects.count() == 2

                # Check full-length names while cycling, as well as at the final reveal.
                for index, participant in enumerate(Participant.objects.all()):
                    participant.name = (('Maria de Oliveira ' if index == 0 else 'João de Albuquerque ') * 12)[:150]
                    participant.save(update_fields=['name'])
                state = context.request.get(origin + '/organizador/sorteios/estado/').json()
                response = context.request.post(origin + '/organizador/sorteios/reiniciar/', headers={
                    'Accept': 'application/json', 'X-CSRFToken': page.locator('#csrf-form input').input_value(),
                    'X-Draw-Generation': state['generation']})
                assert response.status == 200
                page.reload()
                watch_rolling_names()
                page.locator('#draw-button').click()
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "drawing"')
                page.wait_for_timeout(900)
                rolling_name = page.locator('#rolling-name').text_content()
                assert rolling_name in set(Participant.objects.values_list('name', flat=True)), repr(rolling_name)
                assert len(rolling_name) == 150, repr(rolling_name)
                assert page.locator('#rolling-name').evaluate('(name) => name.offsetHeight <= name.parentElement.clientHeight')
                assert_presentation_fits()
                page.screenshot(path=str(artifacts / 'ao-vivo-nomes-longos.png'), full_page=True)
                page.wait_for_function('document.querySelector("#stage").dataset.phase === "winner"', timeout=15000)
                assert not errors, errors
                browser.close()
            print('OK: tela cheia, música audível, silêncio e volume; suspense, fogos e som de vitória.')
            print('OK: dois ganhadores diferentes, um nome por vez; resultado recuperado após perda de resposta; cliques repetidos e atualização preservam resultados.')
            print('OK: apresentação normal e em tela cheia em oito resoluções, sem contagem de inscritos nem rolagem; nome, logos e controles visíveis; sem erros JavaScript.')
        finally:
            server.terminate()
            server.wait(timeout=10)
            connections.close_all()


if __name__ == '__main__':
    main()
