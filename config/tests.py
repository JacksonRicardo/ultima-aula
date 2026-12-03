import json
import os
import subprocess
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from .database import database_config


ROOT = Path(__file__).resolve().parent.parent
POSTGRES_URL = 'postgresql://postgres.example:p%40ss%3Aword@pooler.example.com:6543/postgres'


class DatabaseConfigurationTests(SimpleTestCase):
    def test_local_database_and_qa_override_remain_sqlite(self):
        default = database_config(ROOT, {})
        self.assertEqual(default['ENGINE'], 'django.db.backends.sqlite3')
        self.assertEqual(default['NAME'], str(ROOT / 'db.sqlite3'))
        isolated = database_config(ROOT, {'AULA_DB_PATH': 'isolated.sqlite3'})
        self.assertEqual(isolated['NAME'], 'isolated.sqlite3')

    def test_vercel_cannot_silently_use_sqlite(self):
        with self.assertRaisesMessage(ImproperlyConfigured, 'Defina DATABASE_URL'):
            database_config(ROOT, {'VERCEL': '1'})

    def test_supabase_pooler_decodes_credentials_and_disables_session_features(self):
        config = database_config(ROOT, {'DATABASE_URL': POSTGRES_URL, 'VERCEL': '1'})
        self.assertEqual(config['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(config['USER'], 'postgres.example')
        self.assertEqual(config['PASSWORD'], 'p@ss:word')
        self.assertEqual(config['HOST'], 'pooler.example.com')
        self.assertEqual(config['PORT'], 6543)
        self.assertEqual(config['CONN_MAX_AGE'], 0)
        self.assertTrue(config['DISABLE_SERVER_SIDE_CURSORS'])
        self.assertIsNone(config['OPTIONS']['prepare_threshold'])
        self.assertEqual(config['OPTIONS']['sslmode'], 'require')

    def test_url_cannot_disable_ssl(self):
        config = database_config(ROOT, {'DATABASE_URL': POSTGRES_URL + '?sslmode=disable'})
        self.assertEqual(config['OPTIONS']['sslmode'], 'require')

    def test_rejects_incomplete_or_non_postgres_connections_without_disclosing_password(self):
        for url in ('sqlite:///tmp/data.sqlite3', 'postgresql://host/database',
                    'postgresql://user:private-password@host:invalid/database'):
            with self.subTest(url=url):
                with self.assertRaises(ImproperlyConfigured) as raised:
                    database_config(ROOT, {'DATABASE_URL': url})
                self.assertNotIn('private-password', str(raised.exception))


class VercelSettingsTests(SimpleTestCase):
    def load_settings(self, **values):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(('DJANGO_', 'VERCEL')) and key not in ('DATABASE_URL', 'DIRECT_DATABASE_URL')}
        env.update(DJANGO_SECRET_KEY='test-only-' + 'x' * 55, DATABASE_URL=POSTGRES_URL)
        env.update(values)
        script = (
            'import json; from config import settings as s; '
            'print(json.dumps({"debug": s.DEBUG, "hosts": s.ALLOWED_HOSTS, '
            '"origins": s.CSRF_TRUSTED_ORIGINS, '
            '"proxy": getattr(s, "SECURE_PROXY_SSL_HEADER", None), '
            '"secure_cookie": s.SESSION_COOKIE_SECURE}))'
        )
        result = subprocess.run([sys.executable, '-c', script], cwd=ROOT, env=env,
                                text=True, capture_output=True, check=True)
        return json.loads(result.stdout)

    def test_vercel_uses_exact_deployment_domains_and_secure_defaults(self):
        settings = self.load_settings(
            VERCEL='1', DJANGO_DEBUG='1', VERCEL_URL='ultima-aula-preview.vercel.app',
            VERCEL_PROJECT_PRODUCTION_URL='ultima-aula.vercel.app',
            VERCEL_BRANCH_URL='ultima-aula-main.vercel.app',
            DJANGO_ALLOWED_HOSTS=' evento.example.com ,',
            DJANGO_CSRF_TRUSTED_ORIGINS='https://evento.example.com',
        )
        self.assertFalse(settings['debug'])
        self.assertTrue(settings['secure_cookie'])
        self.assertEqual(settings['proxy'], ['HTTP_X_FORWARDED_PROTO', 'https'])
        self.assertCountEqual(settings['hosts'], [
            'evento.example.com', 'ultima-aula-preview.vercel.app',
            'ultima-aula.vercel.app', 'ultima-aula-main.vercel.app',
        ])
        self.assertCountEqual(settings['origins'], ['https://' + host for host in settings['hosts']])

    def test_production_requires_a_secret_key(self):
        with self.assertRaises(subprocess.CalledProcessError) as raised:
            self.load_settings(VERCEL='1', DJANGO_SECRET_KEY='')
        self.assertIn('Defina DJANGO_SECRET_KEY', raised.exception.stderr)
