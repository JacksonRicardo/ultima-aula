from django.db import migrations


def protect_tables(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != 'postgresql':
        return

    # Django connects as the table owner; browser-facing Supabase roles must not
    # access registrations, imported CPFs, password hashes or Django sessions.
    tables = {model._meta.db_table for model in apps.get_models(include_auto_created=True)}
    tables.add('django_migrations')
    tables.intersection_update(connection.introspection.table_names())
    with connection.cursor() as cursor:
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        roles = [row[0] for row in cursor.fetchall()]

    for name in sorted(tables):
        table = schema_editor.quote_name(name)
        schema_editor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        for role in roles:
            schema_editor.execute(f'REVOKE ALL ON TABLE {table} FROM {schema_editor.quote_name(role)}')


class Migration(migrations.Migration):
    dependencies = [
        ('inscricoes', '0004_participant_phone'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('admin', '0003_logentry_add_action_flag_choices'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('sessions', '0001_initial'),
    ]

    # Rolling back application changes must not reopen database API access.
    operations = [migrations.RunPython(protect_tables, migrations.RunPython.noop)]
