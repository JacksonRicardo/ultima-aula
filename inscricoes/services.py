import secrets
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F

from .models import CAPACITY, MIN_DRAW_PARTICIPANTS, Draw, DrawState, Participant, RosterPerson
from .validators import normalize_cpf, normalize_phone


class RegistrationClosed(Exception):
    pass


class DuplicateCPF(Exception):
    pass


class DrawUnavailable(Exception):
    pass


def _lock_draw_state(generation=None):
    # Acquire the same write lock for draws, resets and removals, including SQLite.
    DrawState.objects.filter(pk=1).update(generation=F('generation'))
    state = DrawState.objects.get(pk=1)
    if generation and str(state.generation) != str(generation):
        raise DrawUnavailable('Os sorteios foram reiniciados em outra tela. Atualize os dados antes de continuar.')
    return state


def _require_organizer(user):
    if not user.is_active or not user.is_staff:
        raise DrawUnavailable('Somente organizadores podem realizar esta ação.')


@transaction.atomic
def register_participant(*, cpf, phone='', generation=None):
    cpf = normalize_cpf(cpf)
    phone = normalize_phone(phone) if phone != '' else ''
    _lock_draw_state(generation)
    person = RosterPerson.objects.filter(cpf=cpf).first()
    if person is None:
        raise ValidationError('Aluno não matriculado.')
    # Each unique slot is bounded by a database CHECK. Even concurrent inserts
    # cannot create a 46th participant. Retry if another request takes the slot.
    for _ in range(CAPACITY + 1):
        if Participant.objects.filter(cpf=cpf).exists():
            raise DuplicateCPF('Este CPF já está inscrito.')
        occupied = set(Participant.objects.values_list('slot', flat=True))
        slot = next((n for n in range(1, CAPACITY + 1) if n not in occupied), None)
        if slot is None:
            raise RegistrationClosed('As 45 vagas já foram preenchidas.')
        try:
            with transaction.atomic():
                return Participant.objects.create(name=person.name, cpf=cpf, phone=phone, slot=slot)
        except IntegrityError:
            continue
    raise RegistrationClosed('Não foi possível reservar a vaga. Tente novamente.')


@transaction.atomic
def perform_draw(*, number, user, generation=None):
    _require_organizer(user)
    if number not in (1, 2):
        raise DrawUnavailable('Sorteio inválido.')
    _lock_draw_state(generation)
    existing = Draw.objects.select_related('winner').filter(number=number).first()
    if existing:
        return existing, False  # Repeated POSTs preserve the original result.
    if Participant.objects.count() < MIN_DRAW_PARTICIPANTS:
        raise DrawUnavailable(f'Os sorteios precisam de pelo menos {MIN_DRAW_PARTICIPANTS} inscritos.')
    if number == 2 and not Draw.objects.filter(number=1).exists():
        raise DrawUnavailable('Realize o primeiro sorteio antes do segundo.')
    for _ in range(3):
        candidates = list(Participant.objects.exclude(draw__isnull=False).values_list('pk', flat=True))
        if not candidates:
            raise DrawUnavailable('Não há participantes disponíveis.')
        try:
            with transaction.atomic():
                draw = Draw.objects.create(number=number, winner_id=secrets.choice(candidates), performed_by=user)
            return draw, True
        except IntegrityError:
            existing = Draw.objects.select_related('winner').filter(number=number).first()
            if existing:
                return existing, False
    raise DrawUnavailable('Outro sorteio está sendo processado. Atualize a página.')


@transaction.atomic
def restart_draws(*, user, generation):
    _require_organizer(user)
    if not generation:
        raise DrawUnavailable('Atualize a página antes de reiniciar os sorteios.')
    state = _lock_draw_state(generation)
    Draw.objects.all().delete()
    state.generation = uuid.uuid4()
    state.save(update_fields=['generation'])


@transaction.atomic
def reset_event(*, user, generation, scope):
    _require_organizer(user)
    if not generation or scope not in ('registrations', 'roster'):
        raise DrawUnavailable('Selecione o que deseja reiniciar e atualize a página antes de continuar.')
    state = _lock_draw_state(generation)
    if scope == 'registrations':
        Draw.objects.all().delete()
        Participant.objects.all().delete()
    else:
        RosterPerson.objects.all().delete()
    state.generation = uuid.uuid4()
    state.save(update_fields=['generation'])


@transaction.atomic
def remove_participant(*, participant_id, user, generation):
    _require_organizer(user)
    if not generation:
        raise DrawUnavailable('Atualize a página antes de excluir um participante.')
    _lock_draw_state(generation)
    participant = Participant.objects.filter(pk=participant_id).first()
    if participant is None:
        raise DrawUnavailable('Este participante já foi excluído. Atualize a lista.')
    if Draw.objects.filter(winner=participant).exists():
        raise DrawUnavailable('Este participante já foi sorteado. Reinicie os sorteios antes de excluí-lo.')
    name = participant.name
    participant.delete()
    return name
