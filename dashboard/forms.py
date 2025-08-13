from django import forms
from .models import Device, SiteConfig

class DeviceForm(forms.ModelForm):
    class Meta:
        model = Device
        fields = [
            'name','is_dummy','device_id','uuid','ip','local_key','version','category',
            'unit_price_override_tk'
        ]

class PriceForm(forms.ModelForm):
    class Meta:
        model = SiteConfig
        fields = ['unit_price_tk']