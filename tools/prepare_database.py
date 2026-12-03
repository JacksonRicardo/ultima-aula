"""Apply migrations to an explicitly configured PostgreSQL database, without importing local data."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    url = os.getenv('DIRECT_DATABASE_URL') or os.getenv('DATABASE_URL')
    if not url:
        raise SystemExit('Defina DIRECT_DATABASE_URL ou DATABASE_URL do Supabase no ambiente.')
    os.environ['DATABASE_URL'] = url
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    os.environ.setdefault('DJANGO_DEBUG', '0')

    import django
    django.setup()
    from django.core.management import call_command

    call_command('migrate', interactive=False)
    print('Estrutura do banco preparada. Nenhum dado local foi importado.')


if __name__ == '__main__':
    main()
