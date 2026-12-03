from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('organizador/entrar/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('organizador/sair/', auth_views.LogoutView.as_view(), name='logout'),
    path('', include('inscricoes.urls')),
]
admin.site.site_header = 'Última aula · Administração'
admin.site.site_title = 'Última aula'
