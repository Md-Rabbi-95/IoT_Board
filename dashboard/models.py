from django.db import models
from django.utils import timezone

class Device(models.Model):
    name = models.CharField(max_length=100)
    device_id = models.CharField(max_length=64, blank=True, default='')  # Tuya id ("id")
    uuid = models.CharField(max_length=64, blank=True, default='')
    ip = models.GenericIPAddressField(null=True, blank=True)
    local_key = models.CharField(max_length=64, blank=True, default='')
    version = models.CharField(max_length=8, blank=True, default='3.5')
    category = models.CharField(max_length=32, blank=True, default='')

    is_dummy = models.BooleanField(default=False)
    is_online = models.BooleanField(default=False)
    is_on = models.BooleanField(default=False)

    # last telemetry snapshot (for fast grid rendering)
    last_power_w = models.FloatField(null=True, blank=True)
    last_voltage_v = models.FloatField(null=True, blank=True)
    last_current_ma = models.FloatField(null=True, blank=True)
    last_energy_kwh = models.FloatField(null=True, blank=True)
    last_updated = models.DateTimeField(null=True, blank=True)

    unit_price_override_tk = models.FloatField(null=True, blank=True)  # optional per-device override

    def unit_price_tk(self):
        from django.conf import settings
        return self.unit_price_override_tk or settings.DEFAULT_UNIT_PRICE_TK

    def __str__(self):
        return f"{self.name} ({'dummy' if self.is_dummy else 'real'})"

class SiteConfig(models.Model):
    unit_price_tk = models.FloatField(default=8.0)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj
