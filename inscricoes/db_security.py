"""Protect Django-owned data from the browser-facing Supabase roles."""
from django.apps import apps
from django.core.management.base import CommandError


def require_postgres(connection):
    if connection.vendor != 'postgresql':
        raise CommandError('Esta verificação exige PostgreSQL; o SQLite local não é alterado.')


def api_roles(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT oid, rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated') ORDER BY rolname")
        return cursor.fetchall()


def protect_default_privileges(connection):
    require_postgres(connection)
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute('SELECT current_schema()')
        schema = quote(cursor.fetchone()[0])
        recipients = ['PUBLIC', *(quote(name) for _, name in api_roles(connection))]
        for recipient in recipients:
            for kind in ('TABLES', 'SEQUENCES'):
                # Schema defaults add to global defaults, so revoke both.
                cursor.execute(f'ALTER DEFAULT PRIVILEGES REVOKE ALL ON {kind} FROM {recipient}')
                cursor.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON {kind} FROM {recipient}')


def project_objects(connection):
    require_postgres(connection)
    names = {model._meta.db_table for model in apps.get_models(include_auto_created=True)
             if model._meta.managed and not model._meta.proxy}
    names.add('django_migrations')
    with connection.cursor() as cursor:
        cursor.execute('''
            SELECT c.oid, n.nspname, c.relname, c.relrowsecurity
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema() AND c.relname = ANY(%s)
              AND c.relkind IN ('r', 'p') ORDER BY c.relname
        ''', [sorted(names)])
        tables = cursor.fetchall()
        cursor.execute('''
            SELECT DISTINCT s.oid, n.nspname, s.relname
            FROM pg_class s JOIN pg_namespace n ON n.oid = s.relnamespace
            JOIN pg_depend d ON d.objid = s.oid AND d.classid = 'pg_class'::regclass
            WHERE s.relkind = 'S' AND d.refclassid = 'pg_class'::regclass
              AND d.deptype IN ('a', 'i') AND d.refobjid = ANY(%s::oid[])
            ORDER BY s.relname
        ''', [[row[0] for row in tables]])
        return tables, cursor.fetchall()


def object_name(connection, schema, name):
    quote = connection.ops.quote_name
    return f'{quote(schema)}.{quote(name)}'


def protect_database(connection):
    protect_default_privileges(connection)
    tables, sequences = project_objects(connection)
    recipients = ', '.join(['PUBLIC', *(connection.ops.quote_name(name) for _, name in api_roles(connection))])
    with connection.cursor() as cursor:
        for oid, schema, name, _ in tables:
            table = object_name(connection, schema, name)
            cursor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
            cursor.execute(f'REVOKE ALL ON TABLE {table} FROM {recipients}')
            # Column-specific grants survive a table-level REVOKE.
            cursor.execute('SELECT attname FROM pg_attribute WHERE attrelid = %s AND attnum > 0 AND NOT attisdropped', [oid])
            columns = ', '.join(connection.ops.quote_name(row[0]) for row in cursor.fetchall())
            if columns:
                cursor.execute(f'REVOKE ALL ({columns}) ON TABLE {table} FROM {recipients}')
        for _, schema, name in sequences:
            sequence = object_name(connection, schema, name)
            cursor.execute(f'REVOKE ALL ON SEQUENCE {sequence} FROM {recipients}')


def inspect_database(connection):
    """Read catalogs and effective privileges only; never read application rows."""
    tables, sequences = project_objects(connection)
    roles = api_roles(connection)
    issues = []
    if not tables:
        issues.append('Nenhuma tabela do Django encontrada. Execute as migrações primeiro.')
    with connection.cursor() as cursor:
        for oid, schema, name, rls in tables:
            label = f'{schema}.{name}'
            if not rls:
                issues.append(f'{label}: RLS desativada.')
            cursor.execute('''
                SELECT EXISTS (
                    SELECT 1 FROM pg_class c, LATERAL aclexplode(c.relacl) a
                    WHERE c.oid = %s AND a.grantee = 0
                ) OR EXISTS (
                    SELECT 1 FROM pg_attribute c, LATERAL aclexplode(c.attacl) a
                    WHERE c.attrelid = %s AND a.grantee = 0
                )
            ''', [oid, oid])
            if cursor.fetchone()[0]:
                issues.append(f'{label}: permissões concedidas a PUBLIC.')
            for _, role in roles:
                cursor.execute('''
                    SELECT has_table_privilege(%s, %s::oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                        OR has_any_column_privilege(%s, %s::oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                ''', [role, oid, role, oid])
                if cursor.fetchone()[0]:
                    issues.append(f'{label}: acesso efetivo para {role}.')
        for oid, schema, name in sequences:
            cursor.execute('SELECT EXISTS (SELECT 1 FROM pg_class c, LATERAL aclexplode(c.relacl) a WHERE c.oid = %s AND a.grantee = 0)', [oid])
            if cursor.fetchone()[0]:
                issues.append(f'{schema}.{name}: permissões concedidas a PUBLIC.')
            for _, role in roles:
                cursor.execute("SELECT has_sequence_privilege(%s, %s::oid, 'USAGE,SELECT,UPDATE')", [role, oid])
                if cursor.fetchone()[0]:
                    issues.append(f'{schema}.{name}: acesso efetivo para {role}.')
        cursor.execute('''
            SELECT DISTINCT d.defaclobjtype
            FROM pg_default_acl d, LATERAL aclexplode(d.defaclacl) a
            WHERE d.defaclrole = (SELECT oid FROM pg_roles WHERE rolname = current_user)
              AND d.defaclnamespace IN (0, (SELECT oid FROM pg_namespace WHERE nspname = current_schema()))
              AND d.defaclobjtype IN ('r', 'S') AND a.grantee::bigint = ANY(%s)
        ''', [[0, *(oid for oid, _ in roles)]])
        if cursor.fetchall():
            issues.append('Novas tabelas ou sequências ainda recebem permissões públicas por padrão.')
    return len(tables), issues
