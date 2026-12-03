from django.db import migrations


def private_defaults(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute('''
            DO $protection$
            DECLARE recipient text; kind text;
            BEGIN
                FOR recipient IN
                    SELECT 'PUBLIC' UNION ALL
                    SELECT quote_ident(rolname) FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
                LOOP
                    FOREACH kind IN ARRAY ARRAY['TABLES', 'SEQUENCES'] LOOP
                        EXECUTE format('ALTER DEFAULT PRIVILEGES REVOKE ALL ON %s FROM %s', kind, recipient);
                        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON %s FROM %s', current_schema(), kind, recipient);
                    END LOOP;
                END LOOP;
            END $protection$;
        ''')


class Migration(migrations.Migration):
    dependencies = [('inscricoes', '0005_protect_postgres_tables')]
    operations = [migrations.RunPython(private_defaults, migrations.RunPython.noop)]
