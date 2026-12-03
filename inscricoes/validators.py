import re
from django.core.exceptions import ValidationError


def normalize_cpf(value):
    value = str(value).strip()
    if not re.fullmatch(r'(?:[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2})', value):
        raise ValidationError('Informe um CPF com 11 dígitos, com ou sem pontuação.')
    digits = re.sub(r'[^0-9]', '', value)
    if len(set(digits)) == 1:
        raise ValidationError('Informe um CPF válido.')
    for length in (9, 10):
        total = sum(int(digits[i]) * (length + 1 - i) for i in range(length))
        check = (total * 10 % 11) % 10
        if check != int(digits[length]):
            raise ValidationError('Informe um CPF válido.')
    return digits


def validate_cpf(value):
    normalize_cpf(value)


def normalize_phone(value):
    value = str(value).strip()
    if not re.fullmatch(r'(?:\+55\s*)?[0-9()\s.-]+', value):
        raise ValidationError('Informe um telefone válido com DDD (10 ou 11 dígitos).')
    digits = re.sub(r'[^0-9]', '', value)
    if value.startswith('+55') or (len(digits) in (12, 13) and digits.startswith('55')):
        digits = digits[2:]
    if len(digits) not in (10, 11):
        raise ValidationError('Informe um telefone com DDD (10 ou 11 dígitos).')
    if digits[0] == '0' or digits[1] == '0':
        raise ValidationError('Informe um DDD válido.')
    if len(digits) == 11 and digits[2] != '9':
        raise ValidationError('Celular com 11 dígitos deve começar com 9 após o DDD.')
    if len(set(digits)) == 1 or len(set(digits[2:])) == 1:
        raise ValidationError('Informe um telefone válido.')
    return digits


def validate_phone(value):
    normalize_phone(value)
