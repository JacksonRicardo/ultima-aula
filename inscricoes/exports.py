from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import Draw, Participant


def excel_response():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Participantes'
    sheet.append(['Inscrição', 'Nome completo', 'CPF', 'Telefone', 'Data do cadastro'])
    for participant in Participant.objects.all():
        sheet.append([participant.slot, participant.name, participant.formatted_cpf,
                      participant.formatted_phone or '—',
                      timezone.localtime(participant.created_at).strftime('%d/%m/%Y %H:%M')])
        # User-controlled strings must remain text, even if they start with '='.
        sheet.cell(sheet.max_row, 2).data_type = 's'
        sheet.cell(sheet.max_row, 3).number_format = '@'
        sheet.cell(sheet.max_row, 4).data_type = 's'
        sheet.cell(sheet.max_row, 4).number_format = '@'
    draws = workbook.create_sheet('Sorteios')
    draws.append(['Sorteio', 'Inscrição', 'Ganhador', 'CPF', 'Telefone', 'Realizado em', 'Organizador'])
    for draw in Draw.objects.select_related('winner', 'performed_by'):
        draws.append([draw.number, draw.winner.slot, draw.winner.name, draw.winner.formatted_cpf,
                      draw.winner.formatted_phone or '—',
                      timezone.localtime(draw.created_at).strftime('%d/%m/%Y %H:%M'), draw.performed_by.get_username()])
        draws.cell(draws.max_row, 3).data_type = 's'
        draws.cell(draws.max_row, 5).data_type = 's'
        draws.cell(draws.max_row, 5).number_format = '@'
        draws.cell(draws.max_row, 7).data_type = 's'
    for ws, widths in [(sheet, [14, 55, 22, 20, 24]), (draws, [14, 14, 55, 22, 20, 24, 28])]:
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='173F35')
            cell.alignment = Alignment(vertical='center')
        for column, width in zip(ws.columns, widths):
            ws.column_dimensions[column[0].column_letter].width = width
        ws.row_dimensions[1].height = 26
    output = BytesIO()
    workbook.save(output)
    response = HttpResponse(output.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="participantes-ultima-aula.xlsx"'
    return response


def pdf_response():
    output = BytesIO()
    font_name = 'Helvetica'
    # Windows font for names with Unicode; Helvetica is the portable fallback.
    font_path = Path('C:/Windows/Fonts/arial.ttf')
    if font_path.exists():
        if 'AulaArial' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('AulaArial', str(font_path)))
        font_name = 'AulaArial'
    styles = getSampleStyleSheet()
    body = ParagraphStyle('AulaBody', fontName=font_name, fontSize=9, leading=13)
    title = ParagraphStyle('AulaTitle', fontName=font_name, fontSize=22, leading=28, textColor=colors.HexColor('#173f35'))
    small = ParagraphStyle('AulaSmall', parent=body, fontSize=8, textColor=colors.HexColor('#64736c'))
    participants = list(Participant.objects.all())
    elements = [Paragraph('Última aula presencial', title), Spacer(1, .25 * cm),
                Paragraph(f'Lista de participantes · {len(participants)} de 45 vagas', body),
                Paragraph('Emitido em ' + timezone.localtime().strftime('%d/%m/%Y às %H:%M'), small), Spacer(1, .6 * cm)]
    rows = [['Nº', 'Nome completo', 'CPF', 'Telefone', 'Inscrito em']]
    for participant in participants:
        rows.append([f'{participant.slot:02d}', Paragraph(escape(participant.name), body),
                     participant.formatted_cpf, participant.formatted_phone or '—',
                     timezone.localtime(participant.created_at).strftime('%d/%m/%Y %H:%M')])
    table = Table(rows, colWidths=[1 * cm, 6.8 * cm, 3.3 * cm, 3.3 * cm, 3.6 * cm], repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), font_name), ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#173f35')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#f1f5f2'), colors.white]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('TOPPADDING', (0, 0), (-1, -1), 9),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
    ]))
    elements.extend([table, Spacer(1, .6 * cm), Paragraph('Resultados dos sorteios', styles['Heading2'])])
    draws = list(Draw.objects.select_related('winner'))
    for draw in draws:
        elements.append(Paragraph(f'{draw.number}º sorteio: {escape(draw.winner.name)} · inscrição {draw.winner.slot:02d} · '
                                  + timezone.localtime(draw.created_at).strftime('%d/%m/%Y às %H:%M'), body))
    if not draws:
        elements.append(Paragraph('Nenhum sorteio realizado até esta emissão.', body))

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(font_name, 8)
        canvas.setFillColor(colors.HexColor('#64736c'))
        canvas.drawString(1.5 * cm, 1 * cm, 'Uso do organizador · contém dados pessoais')
        canvas.drawRightString(A4[0] - 1.5 * cm, 1 * cm, f'Página {document.page}')
        canvas.restoreState()

    SimpleDocTemplate(output, pagesize=A4, title='Participantes · Última aula presencial',
                      leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.8 * cm).build(
                          elements, onFirstPage=footer, onLaterPages=footer)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="participantes-ultima-aula.pdf"'
    return response
