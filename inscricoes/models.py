import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from .validators import validate_cpf, validate_phone

CAPACITY = 45
MIN_DRAW_PARTICIPANTS = 2


class DrawState(models.Model):
    generation = models.UUIDField(default=uuid.uuid4, editable=False)


class RosterPerson(models.Model):
    name = models.CharField('nome completo', max_length=150)
    cpf = models.CharField('CPF', max_length=11, unique=True, validators=[validate_cpf])
    imported_at = models.DateTimeField('importado em', auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'pessoa da base importada'
        verbose_name_plural = 'pessoas da base importada'

    def __str__(self):
        return self.name


class Participant(models.Model):
    name = models.CharField('nome completo', max_length=150)
    cpf = models.CharField('CPF', max_length=11, unique=True, validators=[validate_cpf])
    phone = models.CharField('telefone', max_length=11, blank=True, default='', validators=[validate_phone])
    slot = models.PositiveSmallIntegerField('número da inscrição', unique=True)
    created_at = models.DateTimeField('inscrito em', auto_now_add=True)

    class Meta:
        ordering = ['slot']
        verbose_name = 'participante'
        verbose_name_plural = 'participantes'
        constraints = [models.CheckConstraint(condition=Q(slot__gte=1, slot__lte=CAPACITY), name='participant_slot_1_to_45')]

    def __str__(self):
        return f'{self.slot:02d} · {self.name}'

    @property
    def formatted_cpf(self):
        return f'{self.cpf[:3]}.{self.cpf[3:6]}.{self.cpf[6:9]}-{self.cpf[9:]}'

    @property
    def masked_cpf(self):
        return f'***.{self.cpf[3:6]}.{self.cpf[6:9]}-**'

    @property
    def formatted_phone(self):
        if not self.phone:
            return ''
        if len(self.phone) == 11:
            return f'({self.phone[:2]}) {self.phone[2:7]}-{self.phone[7:]}'
        if len(self.phone) == 10:
            return f'({self.phone[:2]}) {self.phone[2:6]}-{self.phone[6:]}'
        return self.phone


class Draw(models.Model):
    number = models.PositiveSmallIntegerField('sorteio', unique=True)
    winner = models.OneToOneField(Participant, on_delete=models.PROTECT, verbose_name='ganhador')
    created_at = models.DateTimeField('realizado em', auto_now_add=True)
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name='organizador')

    class Meta:
        ordering = ['number']
        verbose_name = 'sorteio'
        verbose_name_plural = 'sorteios'
        constraints = [models.CheckConstraint(condition=Q(number__gte=1, number__lte=2), name='draw_number_1_or_2')]

    def __str__(self):
        return f'{self.number}º sorteio · {self.winner.name}'
