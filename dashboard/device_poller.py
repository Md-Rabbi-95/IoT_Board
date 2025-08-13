# dashboard/device_poller.py
import threading
import time
from datetime import datetime, timezone as dt_timezone

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.utils import timezone

from .models import Device
from .utils.csv_logger import CsvLogger

try:
    import tinytuya
except Exception:
    tinytuya = None


# Tuya DP codes
_DP = {
    'switch': 1,
    'add_ele': 17,      # kWh (scale 3)
    'cur_current': 18,  # mA (scale 0)
    'cur_power': 19,    # W  (scale 1)
    'cur_voltage': 20,  # V  (scale 1)
}
_SCALES = {'add_ele': 3, 'cur_current': 0, 'cur_power': 1, 'cur_voltage': 1}


# -------------------- Discovery cache (rate-limited scan) --------------------
class DiscoveryCache:
    """Rate-limited LAN scan cache so we don't flood the network."""
    _last_scan = 0.0
    _map = {}
    _lock = threading.Lock()

    @classmethod
    def get_map(cls, max_age_sec: int = 30):
        now = time.time()
        with cls._lock:
            if now - cls._last_scan < max_age_sec and cls._map:
                return cls._map
            try:
                found = tinytuya.deviceScan(False, 6) if tinytuya else {}
            except Exception:
                found = {}
            m = {}
            if isinstance(found, dict):
                for gwid, info in found.items():
                    if isinstance(info, dict):
                        m[str(gwid)] = {'ip': info.get('ip'), 'version': info.get('version')}
            elif isinstance(found, list):
                for it in found:
                    if isinstance(it, dict) and it.get('gwId'):
                        m[str(it['gwId'])] = {'ip': it.get('ip'), 'version': it.get('version')}
            cls._map = m
            cls._last_scan = now
            return cls._map


# -------------------- TinyTuya client with auto-discovery --------------------
class TinyClient:
    def __init__(self, dev: Device):
        self.dev = dev
        self.cli = None
        if tinytuya and not dev.is_dummy and dev.local_key and dev.device_id:
            self._connect(dev.ip, initial=True)

    def _connect(self, ip, initial=False):
        """Try to connect with given IP; if it fails and this is initial, try discovery."""
        if not ip:
            if initial:
                self._discover_and_update_ip()
            return
        try:
            self.cli = tinytuya.OutletDevice(self.dev.device_id, ip, self.dev.local_key)
            # Version can be "3.3"/"3.4"/"3.5" etc. Ensure float.
            try:
                self.cli.set_version(float(self.dev.version or 3.5))
            except Exception:
                self.cli.set_version(3.5)
            self.cli.set_socketPersistent(True)
            self.cli.set_socketTimeout(3)
            # quick probe
            resp = self.cli.status()
            if isinstance(resp, dict) and resp.get('Error') and initial:
                self._discover_and_update_ip()
        except Exception:
            if initial:
                self._discover_and_update_ip()

    def _discover_and_update_ip(self):
        """Scan LAN, update DB IP/version if found, then connect."""
        try:
            m = DiscoveryCache.get_map(max_age_sec=30)
            info = m.get(str(self.dev.device_id))
            if info and info.get('ip'):
                new_ip = info['ip']
                fields = []
                if new_ip and new_ip != self.dev.ip:
                    self.dev.ip = new_ip
                    fields.append('ip')
                ver = info.get('version')
                if ver:
                    vstr = str(ver)
                    if vstr != (self.dev.version or ''):
                        self.dev.version = vstr
                        fields.append('version')
                if fields:
                    self.dev.save(update_fields=fields)
                self._connect(new_ip, initial=False)
        except Exception:
            pass

    def get_status(self):
        if not self.cli:
            self._discover_and_update_ip()
            if not self.cli:
                return {'is_online': False}
        try:
            data = self.cli.status() or {}
            dps = data.get('dps', {}) or {}
            def g(code, scale):
                v = dps.get(str(code))
                if v is None:
                    return None
                try:
                    return float(v) / (10 ** scale)
                except Exception:
                    try:
                        return float(v)
                    except Exception:
                        return None
            return {
                'is_on': bool(dps.get(str(_DP['switch']))),
                'power_w': g(_DP['cur_power'], _SCALES['cur_power']),
                'voltage_v': g(_DP['cur_voltage'], _SCALES['cur_voltage']),
                'current_ma': g(_DP['cur_current'], _SCALES['cur_current']),
                'energy_kwh': g(_DP['add_ele'], _SCALES['add_ele']),
                'is_online': True,
            }
        except Exception:
            self._discover_and_update_ip()
            return {'is_online': False}

    def set_switch(self, want_on: bool) -> bool:
        if not self.cli:
            self._discover_and_update_ip()
            if not self.cli:
                return False
        try:
            return bool(self.cli.set_status(bool(want_on), _DP['switch']))
        except Exception:
            # rediscover and retry once
            self._discover_and_update_ip()
            if not self.cli:
                return False
            try:
                return bool(self.cli.set_status(bool(want_on), _DP['switch']))
            except Exception:
                return False


# -------------------- Poller (dummy devices are always OFFLINE) --------------------
_started = False


def poll_once_and_broadcast():
    """Poll all devices once, persist to DB/CSV, and broadcast WS updates."""
    channel_layer = get_channel_layer()
    now_utc = datetime.now(dt_timezone.utc)

    # Fresh queryset each tick so edits/deletes are reflected quickly
    for dev in Device.objects.all():
        if dev.is_dummy:
            # Dummy devices: always offline/off, no simulation
            status = {
                'is_online': False,
                'is_on': False,
                'power_w': 0.0,
                'voltage_v': None,
                'current_ma': None,
                'energy_kwh': dev.last_energy_kwh,  # keep last recorded energy
            }
        else:
            cli = TinyClient(dev)
            status = cli.get_status() if cli else {'is_online': False}

        # If row was deleted since the queryset was materialized, skip safe-guard
        if not Device.objects.filter(pk=dev.pk).exists():
            continue

        is_online  = bool(status.get('is_online'))
        is_on      = bool(status.get('is_on', dev.is_on)) if is_online else False
        power_w    = status.get('power_w') if is_online else 0.0
        voltage_v  = status.get('voltage_v') if is_online else None
        current_ma = status.get('current_ma') if is_online else None
        energy_kwh = status.get('energy_kwh') if is_online else dev.last_energy_kwh

        # Save snapshot to DB (only dynamic fields to avoid clobbering edits like name)
        dev.is_online = is_online
        dev.is_on = is_on
        dev.last_power_w = power_w
        dev.last_voltage_v = voltage_v
        dev.last_current_ma = current_ma
        dev.last_energy_kwh = energy_kwh
        dev.last_updated = timezone.now()
        try:
            dev.save(update_fields=[
                'is_online', 'is_on', 'last_power_w', 'last_voltage_v',
                'last_current_ma', 'last_energy_kwh', 'last_updated'
            ])
        except Exception:
            # if save fails (e.g., race), skip this device this tick
            continue

        # CSV log (UTC ISO ts; rotates at MAX_CSV_BYTES)
        try:
            CsvLogger(dev.id).write(
                ts=now_utc,
                power_w=power_w if power_w is not None else 0,
                voltage_v=voltage_v if voltage_v is not None else 0,
                current_ma=current_ma if current_ma is not None else 0,
                is_on=is_on,
            )
        except Exception:
            # never let disk/logging issues break the poller
            pass

        # Broadcast minimal payload
        payload = {
            'id': dev.id,
            'is_online': is_online,
            'is_on': is_on,
            'power_w': power_w,
            'voltage_v': voltage_v,
            'current_ma': current_ma,
            'energy_kwh': energy_kwh,
            'last_updated': dev.last_updated.isoformat(),
            'unit_price_tk': dev.unit_price_tk(),
        }
        try:
            async_to_sync(channel_layer.group_send)('devices', {
                'type': 'device_update',
                'payload': payload
            })
        except Exception:
            pass


def _poll_loop():
    interval = float(getattr(settings, 'POLL_INTERVAL_SEC', 0.5))
    while True:
        try:
            poll_once_and_broadcast()
        except Exception:
            # swallow to keep the loop alive
            pass
        time.sleep(interval)


def start_poller_once():
    """Start the background poller thread once per process."""
    global _started
    if _started:
        return
    _started = True
    t = threading.Thread(target=_poll_loop, daemon=True)
    t.start()
