from django.contrib import admin
from .models import Device, SiteConfig

@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ('name','is_dummy','is_online','is_on','ip','device_id','last_power_w','last_updated')
    search_fields = ('name','device_id','ip')

@admin.register(SiteConfig)
class SiteConfigAdmin(admin.ModelAdmin):
    list_display = ('unit_price_tk','updated')