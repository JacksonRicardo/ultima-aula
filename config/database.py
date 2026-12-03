import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured


def database_config(base_dir, environ=None):
    env = os.environ if environ is None else environ
    url = env.get('DATABASE_URL', '').strip()
    if not url:
        if env.get('VERCEL') == '1':
            raise ImproperlyConfigured('Defina DATABASE_URL do Supabase antes de publicar na Vercel.')
        return {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': env.get('AULA_DB_PATH', str(base_dir / 'db.sqlite3')),
            'OPTIONS': {'timeout': 30},
        }

    try:
        config = dj_database_url.parse(url, conn_max_age=0, ssl_require=True)
    except (ValueError, KeyError):
        raise ImproperlyConfigured('DATABASE_URL deve ser uma URL PostgreSQL válida.') from None
    if config['ENGINE'] != 'django.db.backends.postgresql':
        raise ImproperlyConfigured('DATABASE_URL deve apontar para PostgreSQL.')
    if not all(config.get(key) for key in ('HOST', 'NAME', 'USER', 'PASSWORD')):
        raise ImproperlyConfigured('DATABASE_URL deve incluir servidor, banco, usuário e senha.')

    # Supavisor in transaction mode cannot retain prepared statements or cursors.
    config['OPTIONS'].update(sslmode='require', prepare_threshold=None, connect_timeout=10)
    config['DISABLE_SERVER_SIDE_CURSORS'] = True
    return config
