import json
from channels.generic.websocket import AsyncWebsocketConsumer
from asgiref.sync import sync_to_async
from .models import Device, SiteConfig

class DevicesConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.channel_layer.group_add('devices', self.channel_name)
        await self.accept()

        # send initial snapshot (include full fields to hydrate edit form + grid)
        async def _fetch_devices():
            def _inner():
                return list(Device.objects.all().values(
                    'id','name','is_dummy','is_online','is_on',
                    'last_power_w','last_voltage_v','last_current_ma',
                    'last_energy_kwh','last_updated',
                    'device_id','uuid','ip','local_key','version',
                    'category','unit_price_override_tk'
                ))
            return await sync_to_async(_inner)()

        devices = await _fetch_devices()
        price = await sync_to_async(lambda: SiteConfig.get().unit_price_tk)()
        await self.send_json({
            'type': 'init',
            'devices': devices,
            'unit_price_tk': price,
        })

    async def disconnect(self, code):
        await self.channel_layer.group_discard('devices', self.channel_name)

    async def send_json(self, content):
        await self.send(text_data=json.dumps(content, default=str))

    # Forwarded by poller/views
    async def device_update(self, event):
        await self.send_json({'type': 'device_update', 'payload': event['payload']})

    async def price_update(self, event):
        await self.send_json({'type': 'price_update', 'unit_price_tk': event['unit_price_tk']})

    async def device_deleted(self, event):
        await self.send_json({'type': 'device_deleted', 'id': event['id']})
