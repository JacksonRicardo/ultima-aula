from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .exports import excel_response, pdf_response
from .forms import RegistrationForm, RosterImportForm
from .imports import import_roster, read_roster
from .models import CAPACITY, MIN_DRAW_PARTICIPANTS, Draw, DrawState, Participant, RosterPerson
from .services import (DrawUnavailable, DuplicateCPF, RegistrationClosed,
                       perform_draw, register_participant, remove_participant, restart_draws, reset_event)


def organizer_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_active or not request.user.is_staff:
            raise PermissionDenied('Acesso exclusivo do organizador.')
        return view(request, *args, **kwargs)
    return never_cache(wrapped)


@never_cache
@require_http_methods(['GET', 'POST'])
def home(request):
    form = RegistrationForm(request.POST if request.method == 'POST' else None)
    generation = str(DrawState.objects.get(pk=1).generation)
    registered_slot = request.session.pop('registered_slot', None)
    registered_generation = request.session.pop('registered_generation', None)
    if request.method != 'GET' or registered_generation != generation:
        registered_slot = None
    total = Participant.objects.count()
    if request.method == 'POST':
        if total >= CAPACITY:
            form.add_error(None, 'Inscrições encerradas. As 45 vagas já foram preenchidas.')
        elif form.is_valid():
            try:
                participant = register_participant(**form.cleaned_data, generation=request.POST.get('generation'))
            except DuplicateCPF as exc:
                form.add_error('cpf', str(exc))
            except RegistrationClosed as exc:
                form.add_error(None, str(exc))
            except ValidationError as exc:
                form.add_error('cpf', exc)
            except DrawUnavailable as exc:
                form.add_error(None, str(exc))
            except OperationalError:
                form.add_error(None, 'O sistema está ocupado. Aguarde alguns segundos e tente novamente.')
            else:
                request.session['registered_slot'] = participant.slot
                request.session['registered_generation'] = generation
                return redirect('home')
        total = Participant.objects.count()
    return render(request, 'inscricoes/home.html', {
        'form': form, 'total': total, 'capacity': CAPACITY,
        'remaining': max(0, CAPACITY - total), 'progress': round(total / CAPACITY * 100),
        'registered_slot': registered_slot, 'generation': generation,
    })


@organizer_required
@require_GET
def dashboard(request):
    return _dashboard(request)


def _dashboard(request, import_form=None):
    participants = Participant.objects.all()
    query = request.GET.get('q', '').strip()[:150]
    if query:
        participants = participants.filter(name__icontains=query)
    total = Participant.objects.count()
    return render(request, 'inscricoes/dashboard.html', {
        'participants': participants, 'query': query, 'total': total,
        'capacity': CAPACITY, 'remaining': CAPACITY - total,
        'draw_count': Draw.objects.count(),
        'generation': str(DrawState.objects.get(pk=1).generation),
        'winner_ids': set(Draw.objects.values_list('winner_id', flat=True)),
        'roster_total': RosterPerson.objects.count(),
        'import_form': import_form if import_form is not None else RosterImportForm(),
    })


@organizer_required
@require_GET
def draws(request):
    total = Participant.objects.count()
    results = {draw.number: draw for draw in Draw.objects.select_related('winner', 'performed_by')}
    return render(request, 'inscricoes/draws.html', {
        'total': total, 'ready': total >= MIN_DRAW_PARTICIPANTS,
        'min_draw_participants': MIN_DRAW_PARTICIPANTS,
        'first': results.get(1), 'second': results.get(2), 'draw_count': len(results),
        'generation': str(DrawState.objects.get(pk=1).generation),
    })


def _draw_data(draw):
    return {'number': draw.number, 'winner': {'name': draw.winner.name, 'slot': draw.winner.slot}}


@transaction.atomic
def _live_state():
    generation = str(DrawState.objects.get(pk=1).generation)
    results = list(Draw.objects.select_related('winner').order_by('number'))
    participants = list(Participant.objects.values('id', 'name', 'slot'))
    slots = [participant['slot'] for participant in participants]
    winner_slots = {draw.winner.slot for draw in results}
    return {
        'total': len(slots), 'ready': len(slots) >= MIN_DRAW_PARTICIPANTS,
        'minimum': MIN_DRAW_PARTICIPANTS,
        'draws': [_draw_data(draw) for draw in results],
        'eligible_slots': [slot for slot in slots if slot not in winner_slots],
        'next_number': len(results) + 1 if len(results) < 2 else None,
        'generation': generation, 'participants': participants,
    }


@organizer_required
@require_GET
def live_draw(request):
    return render(request, 'inscricoes/live_draw.html', {'live_state': _live_state()})


@organizer_required
@require_GET
def live_draw_state(request):
    return JsonResponse(_live_state())


@organizer_required
@require_POST
def run_draw(request, number):
    wants_json = 'application/json' in request.headers.get('Accept', '')
    generation = (request.headers.get('X-Draw-Generation') or request.POST.get('generation')
                  or str(DrawState.objects.get(pk=1).generation))
    try:
        result, created = perform_draw(number=number, user=request.user, generation=generation)
    except DrawUnavailable as exc:
        if wants_json:
            return JsonResponse({'error': str(exc)}, status=409)
        messages.error(request, str(exc))
    except OperationalError:
        if wants_json:
            return JsonResponse({'error': 'O sistema está ocupado. Aguarde alguns segundos e tente novamente.'}, status=503)
        messages.error(request, 'O sistema está ocupado. Atualize a página antes de tentar novamente.')
    else:
        if wants_json:
            return JsonResponse({'created': created, 'draw': _draw_data(result),
                                 'generation': generation})
        if created:
            messages.success(request, f'{number}º sorteio concluído. Ganhador: {result.winner.name}.')
        else:
            messages.info(request, f'O {number}º sorteio já foi realizado. O resultado foi preservado.')
    return redirect('draws')


@organizer_required
@require_POST
def reset_draws(request):
    wants_json = 'application/json' in request.headers.get('Accept', '')
    try:
        restart_draws(user=request.user, generation=request.headers.get('X-Draw-Generation') or request.POST.get('generation'))
    except (DrawUnavailable, OperationalError) as exc:
        message = str(exc) if isinstance(exc, DrawUnavailable) else 'O sistema está ocupado. Tente novamente.'
        if wants_json:
            return JsonResponse({'error': message}, status=409 if isinstance(exc, DrawUnavailable) else 503)
        messages.error(request, message)
    else:
        if wants_json:
            return JsonResponse({'message': 'Sorteios reiniciados. Os participantes foram mantidos.', 'state': _live_state()})
        messages.success(request, 'Sorteios reiniciados. Os participantes foram mantidos.')
    return redirect('draws')


@organizer_required
@require_POST
def delete_participant(request, participant_id):
    wants_json = 'application/json' in request.headers.get('Accept', '')
    try:
        name = remove_participant(participant_id=participant_id, user=request.user,
                                  generation=request.headers.get('X-Draw-Generation') or request.POST.get('generation'))
    except (DrawUnavailable, OperationalError) as exc:
        message = str(exc) if isinstance(exc, DrawUnavailable) else 'O sistema está ocupado. Tente novamente.'
        if wants_json:
            return JsonResponse({'error': message}, status=409 if isinstance(exc, DrawUnavailable) else 503)
        messages.error(request, message)
    else:
        if wants_json:
            return JsonResponse({'message': f'{name} foi excluído da lista.', 'state': _live_state()})
        messages.success(request, f'{name} foi excluído da lista.')
    return redirect('dashboard')


@organizer_required
@require_POST
def add_participant(request):
    form = RegistrationForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': ' '.join(str(error) for errors in form.errors.values() for error in errors)}, status=400)
    try:
        register_participant(**form.cleaned_data, generation=request.headers.get('X-Draw-Generation'))
    except (DuplicateCPF, RegistrationClosed) as exc:
        return JsonResponse({'error': str(exc)}, status=409)
    except (ValidationError, DrawUnavailable) as exc:
        message = ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
        return JsonResponse({'error': message}, status=409)
    except OperationalError:
        return JsonResponse({'error': 'O sistema está ocupado. Tente novamente.'}, status=503)
    return JsonResponse({'message': 'Participante cadastrado.', 'state': _live_state()}, status=201)


@organizer_required
@require_POST
def upload_roster(request):
    form = RosterImportForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            people, repeated = read_roster(form.cleaned_data['spreadsheet'])
            created, skipped = import_roster(people=people, repeated=repeated, user=request.user,
                                             generation=request.POST.get('generation'))
        except ValidationError as exc:
            form.add_error('spreadsheet', exc)
        except DrawUnavailable as exc:
            form.add_error(None, str(exc))
        except OperationalError:
            form.add_error(None, 'O sistema está ocupado. Tente novamente.')
        else:
            messages.success(request, f'Importação concluída: {created} pessoas adicionadas à base; {skipped} já existentes ou repetidas. As inscrições continuam separadas, limitadas a 45 pessoas.')
            return redirect('dashboard')
    # Reuse the dashboard context while preserving validation errors after a POST.
    return _dashboard(request, import_form=form)


@organizer_required
@require_POST
def reset_data(request):
    if request.POST.get('confirmation') != 'yes':
        messages.error(request, 'Confirme a limpeza dos dados no pop-up antes de continuar.')
        return redirect('dashboard')
    scope = request.POST.get('scope')
    try:
        reset_event(user=request.user, generation=request.POST.get('generation'), scope=scope)
    except (DrawUnavailable, OperationalError) as exc:
        messages.error(request, str(exc) if isinstance(exc, DrawUnavailable) else 'O sistema está ocupado. Tente novamente.')
    else:
        message = ('Base importada apagada. As inscrições confirmadas e os resultados dos sorteios foram mantidos.' if scope == 'roster'
                   else 'Inscrições e sorteios apagados. A base importada foi mantida para novas inscrições.')
        messages.success(request, message)
        request.session.pop('registered_slot', None)
    return redirect('dashboard')


@organizer_required
@require_GET
def export_excel(request):
    return excel_response()


@organizer_required
@require_GET
def export_pdf(request):
    return pdf_response()
