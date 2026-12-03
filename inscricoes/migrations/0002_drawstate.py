import uuid

from django.db import migrations, models


def create_draw_state(apps, schema_editor):
    apps.get_model('inscricoes', 'DrawState').objects.using(schema_editor.connection.alias).create(pk=1)


class Migration(migrations.Migration):
    dependencies = [('inscricoes', '0001_initial')]

    operations = [
        migrations.CreateModel(
            name='DrawState',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('generation', models.UUIDField(default=uuid.uuid4, editable=False)),
            ],
        ),
        migrations.RunPython(create_draw_state, migrations.RunPython.noop),
    ]
