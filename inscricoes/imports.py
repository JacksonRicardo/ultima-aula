"""Read the name/CPF roster without enrolling people or evaluating formulas."""
import unicodedata
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

from django.core.exceptions import ValidationError
from django.db import transaction
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .models import RosterPerson
from .services import _lock_draw_state, _require_organizer
from .validators import normalize_cpf

MAX_ROWS = 20000


def _header(value):
    value = unicodedata.normalize('NFKD', str(value or ''))
    return ' '.join(''.join(c for c in value if not unicodedata.combining(c)).lower().split())


def read_roster(source):
    try:
        with ZipFile(source) as archive:
            if sum(item.file_size for item in archive.infolist()) > 50 * 1024 * 1024:
                raise ValidationError('A planilha descompactada é muito grande. Limite: 50 MB.')
        source.seek(0)
        workbook = load_workbook(source, read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, OSError, ValueError, KeyError, ParseError) as exc:
        raise ValidationError('Não foi possível ler o arquivo. Envie uma planilha .xlsx válida.') from exc
    people = {}
    errors = []
    total_rows = 0
    repeated = 0
    try:
        for sheet in workbook:
            columns = None
            for row_number, row in enumerate(sheet.iter_rows(), 1):
                total_rows += 1
                if total_rows > MAX_ROWS:
                    raise ValidationError(f'A planilha deve ter no máximo {MAX_ROWS} linhas ao todo.')
                if all(cell.value is None or str(cell.value).strip() == '' for cell in row):
                    continue
                if columns is None:
                    labels = [_header(cell.value) for cell in row]
                    names = [i for i, label in enumerate(labels) if label in ('nome', 'nome completo')]
                    cpfs = [i for i, label in enumerate(labels) if label == 'cpf']
                    if len(names) != 1 or len(cpfs) != 1:
                        raise ValidationError(f'Aba “{sheet.title}”: a primeira linha preenchida deve conter as colunas Nome e CPF.')
                    columns = (names[0], cpfs[0])
                    continue
                try:
                    name_cell, cpf_cell = (row[i] for i in columns)
                    if name_cell.data_type == 'f' or cpf_cell.data_type == 'f':
                        raise ValidationError('Nome e CPF devem ser valores, sem fórmulas.')
                    if not isinstance(name_cell.value, str):
                        raise ValidationError('Informe um nome válido.')
                    name = ' '.join(name_cell.value.split())
                    if len(name) < 3 or len(name) > 150 or not any(c.isalpha() for c in name):
                        raise ValidationError('O nome deve ter entre 3 e 150 caracteres.')
                    value = cpf_cell.value
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        if not 0 <= value < 100000000000 or int(value) != value:
                            raise ValidationError('Informe um CPF válido.')
                        value = str(int(value)).zfill(11)
                    cpf = normalize_cpf(value)
                    if cpf in people:
                        if people[cpf] != name:
                            raise ValidationError('O mesmo CPF aparece com nomes diferentes.')
                        repeated += 1
                    people[cpf] = name
                except ValidationError as exc:
                    if len(errors) < 8:
                        errors.append(f'Aba “{sheet.title}”, linha {row_number}: {" ".join(exc.messages)}')
        if errors:
            raise ValidationError(['Nenhum dado foi importado. Corrija as linhas indicadas e envie novamente.', *errors])
        if not people:
            raise ValidationError('A planilha não contém pessoas para importar.')
    except (BadZipFile, OSError, ValueError, KeyError, ParseError, IndexError) as exc:
        raise ValidationError('Não foi possível ler as linhas. Confira o arquivo .xlsx.') from exc
    finally:
        workbook.close()
    return people, repeated


@transaction.atomic
def import_roster(*, people, repeated=0, user, generation):
    _require_organizer(user)
    if not generation:
        raise ValidationError('Atualize a página antes de importar.')
    _lock_draw_state(generation)
    existing = dict(RosterPerson.objects.values_list('cpf', 'name'))
    conflicts = sum(1 for cpf, name in people.items() if cpf in existing and existing[cpf] != name)
    if conflicts:
        raise ValidationError(f'{conflicts} CPF(s) já estão na base com outro nome. Nenhum dado foi importado. Confira a planilha antes de continuar.')
    additions = [RosterPerson(cpf=cpf, name=name) for cpf, name in people.items() if cpf not in existing]
    RosterPerson.objects.bulk_create(additions)
    return len(additions), len(people) - len(additions) + repeated
