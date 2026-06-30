from django.contrib import admin
from django.urls import include, path

from .health import livez, readyz

urlpatterns = [
    path('admin/', admin.site.urls),
    path('healthz', livez, name='healthz'),
    path('livez', livez, name='livez'),
    path('readyz', readyz, name='readyz'),
    path('', include('apps.accounts.urls')),
    path('', include('apps.classroom.urls')),
    path('', include('apps.analytics.urls')),
    path('', include('learning.urls')),
]
