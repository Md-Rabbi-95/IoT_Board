from django.core.management.base import BaseCommand

class Command(BaseCommand):
    help = 'Show port summary for project and Tuya LAN control'

    def handle(self, *args, **opts):
        self.stdout.write('HTTP/WebSocket: 8000 (Django dev server)')
        self.stdout.write('Tuya LAN discovery/control (device side): TCP/UDP 6668 (plus 6667 on some firmwares)')
        self.stdout.write('Tunnels: ngrok/localtunnel maps a public URL → localhost:8000')