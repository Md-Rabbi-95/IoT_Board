from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),
    # APIs
    path('api/devices', views.devices_list, name='devices_list'),
    path('api/device/<int:pk>/toggle', views.device_toggle, name='device_toggle'),
    path('api/device/create', views.device_create, name='device_create'),
    path('api/device/<int:pk>/update', views.device_update, name='device_update'),
    path('api/device/<int:pk>/delete', views.device_delete, name='device_delete'),
    path('api/history/<int:pk>', views.history, name='history'),
    path('api/unit_price', views.update_unit_price, name='update_unit_price'),
    path('api/device/<int:pk>/rediscover', views.rediscover, name='rediscover'),
    path('api/discover', views.discover, name='discover'),  
    path('api/device/<int:pk>/snapshot', views.device_snapshot, name='device_snapshot'),

                   # ← NEW
]
