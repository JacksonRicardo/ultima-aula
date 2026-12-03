from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('organizador/', views.dashboard, name='dashboard'),
    path('organizador/importar/', views.upload_roster, name='upload_roster'),
    path('organizador/reiniciar-dados/', views.reset_data, name='reset_data'),
    path('organizador/sorteios/', views.draws, name='draws'),
    path('organizador/sorteios/ao-vivo/', views.live_draw, name='live_draw'),
    path('organizador/sorteios/estado/', views.live_draw_state, name='live_draw_state'),
    path('organizador/sorteios/reiniciar/', views.reset_draws, name='reset_draws'),
    path('organizador/sorteios/<int:number>/', views.run_draw, name='run_draw'),
    path('organizador/participantes/adicionar/', views.add_participant, name='add_participant'),
    path('organizador/participantes/<int:participant_id>/excluir/', views.delete_participant, name='delete_participant'),
    path('organizador/exportar/excel/', views.export_excel, name='export_excel'),
    path('organizador/exportar/pdf/', views.export_pdf, name='export_pdf'),
]
