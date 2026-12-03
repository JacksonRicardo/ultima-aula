from django import forms

from .models import Participant, RosterPerson
from .validators import normalize_cpf, normalize_phone


class TelInput(forms.TextInput):
    input_type = 'tel'


class RegistrationForm(forms.Form):
    cpf = forms.CharField(label='CPF', max_length=14, widget=forms.TextInput(attrs={
        'class': 'form-control', 'placeholder': '000.000.000-00', 'inputmode': 'numeric',
        'autocomplete': 'off', 'aria-describedby': 'cpf-help',
    }))
    phone = forms.CharField(label='Telefone', max_length=20, widget=TelInput(attrs={
        'class': 'form-control', 'placeholder': '(00) 00000-0000', 'inputmode': 'tel',
        'autocomplete': 'tel', 'aria-describedby': 'phone-help',
    }))

    def clean_cpf(self):
        value = normalize_cpf(self.cleaned_data['cpf'])
        if Participant.objects.filter(cpf=value).exists():
            raise forms.ValidationError('Este CPF já está inscrito. Cada pessoa pode se cadastrar uma vez.')
        if not RosterPerson.objects.filter(cpf=value).exists():
            raise forms.ValidationError('Aluno não matriculado.')
        return value

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])


class RosterImportForm(forms.Form):
    spreadsheet = forms.FileField(label='Planilha de nomes e CPFs (.xlsx)', widget=forms.ClearableFileInput(attrs={
        'class': 'form-control', 'accept': '.xlsx',
    }))

    def clean_spreadsheet(self):
        file = self.cleaned_data['spreadsheet']
        if not file.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('Selecione uma planilha no formato .xlsx.')
        if file.size > 5 * 1024 * 1024:
            raise forms.ValidationError('A planilha deve ter no máximo 5 MB.')
        return file
