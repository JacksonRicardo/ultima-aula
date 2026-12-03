$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível criar o ambiente Python.' }
}
$aulaPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
& $aulaPython -c "import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(name) for name in ('django', 'openpyxl', 'reportlab', 'tzdata', 'waitress')) else 1)"
if ($LASTEXITCODE -ne 0) {
    & $aulaPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível instalar as dependências.' }
}
& $aulaPython manage.py migrate
if ($LASTEXITCODE -ne 0) { throw 'Não foi possível preparar o banco de dados.' }
& $aulaPython manage.py shell -c 'from django.contrib.auth import get_user_model; import sys; sys.exit(0 if get_user_model().objects.filter(is_staff=True, is_active=True).exists() else 1)'
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Crie sua conta de organizador. A senha não aparece enquanto você digita.'
    & $aulaPython manage.py createsuperuser
    if ($LASTEXITCODE -ne 0) { throw 'Crie um organizador antes de iniciar o sistema.' }
}
Write-Host 'Inscrições: http://127.0.0.1:8001/'
Write-Host 'Organizador: http://127.0.0.1:8001/organizador/'
& $aulaPython manage.py runserver 127.0.0.1:8001
