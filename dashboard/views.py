import json
import os
from datetime import datetime, timezone as dt_timezone

from django.http import JsonResponse, HttpResponseBadRequest
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_http_methods, require_GET
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone as tz

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .models import Device, SiteConfig
from .forms import DeviceForm
from .utils.history_reader import HistoryReader
from .device_poller import TinyClient, DiscoveryCache  # Dummy removed (not needed)

# Optional tinytuya import (used by discover)
try:
    import tinytuya
except Exception:
    tinytuya = None


@require_GET
def device_snapshot(request, pk):
    """
    Returns the latest, minimal snapshot for a single device.
    Used by the Details modal to update ~every 500ms.
    """
    dev = get_object_or_404(Device, pk=pk)
    data = {
        'id': dev.id,
        'name': dev.name,
        'is_online': bool(dev.is_online),
        'is_on': bool(dev.is_on),
        'power_w': dev.last_power_w,
        'voltage_v': dev.last_voltage_v,
        'current_ma': dev.last_current_ma,
        'energy_kwh': dev.last_energy_kwh,
        'last_updated': (dev.last_updated or tz.now()).isoformat(),
        'unit_price_tk': dev.unit_price_tk(),
    }
    return JsonResponse({'ok': True, 'device': data})


def _broadcast_device_update(dev, extra=None):
    """
    Send a minimal device snapshot over WS so the UI updates instantly,
    without waiting for the next poller tick.
    """
    payload = {
        'id': dev.id,
        'is_online': bool(dev.is_online),
        'is_on': bool(dev.is_on),
        'power_w': dev.last_power_w,
        'voltage_v': dev.last_voltage_v,
        'current_ma': dev.last_current_ma,
        'energy_kwh': dev.last_energy_kwh,
        'last_updated': (dev.last_updated or tz.now()).isoformat(),
        'unit_price_tk': dev.unit_price_tk(),
        # identifiers for edit form hydration
        'name': dev.name,
        'device_id': dev.device_id,
        'uuid': dev.uuid,
        'ip': dev.ip,
        'local_key': dev.local_key,
        'version': dev.version,
        'category': dev.category,
        'is_dummy': dev.is_dummy,
    }
    if extra:
        payload.update(extra)
    channel = get_channel_layer()
    async_to_sync(channel.group_send)('devices', {
        'type': 'device_update',
        'payload': payload,
    })


def index(request):
    cfg = SiteConfig.get()
    return render(request, 'dashboard/index.html', {
        'unit_price_tk': cfg.unit_price_tk,
    })


@require_http_methods(["GET"])
def devices_list(request):
    # Return full fields so Edit form can be pre-filled
    qs = Device.objects.all().order_by('name')
    data = list(qs.values(
        'id', 'name', 'is_dummy', 'is_online', 'is_on',
        'last_power_w', 'last_voltage_v', 'last_current_ma',
        'last_energy_kwh', 'last_updated',
        'device_id', 'uuid', 'ip', 'local_key', 'version',
        'category', 'unit_price_override_tk'
    ))
    return JsonResponse({'devices': data})


@require_http_methods(["POST"])
@csrf_exempt
def rediscover(request, pk):
    dev = get_object_or_404(Device, pk=pk)
    if dev.is_dummy:
        return JsonResponse({'ok': False, 'error': 'Dummy device does not need discovery'}, status=400)

    try:
        # small max_age so we likely rescan
        m = DiscoveryCache.get_map(max_age_sec=1)
        info = m.get(dev.device_id)
        if info and info.get('ip'):
            new_ip = info['ip']
            changed = (dev.ip != new_ip)
            dev.ip = new_ip
            ver = info.get('version')
            if ver:
                dev.version = str(ver)
            dev.last_updated = tz.now()
            dev.save(update_fields=['ip', 'version', 'last_updated'])
            _broadcast_device_update(dev)
            return JsonResponse({'ok': True, 'ip': new_ip, 'version': dev.version, 'changed': changed})
        return JsonResponse({'ok': False, 'error': 'Device not found on LAN during scan'}, status=404)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f'{type(e).__name__}: {e}'}, status=500)


@require_http_methods(["POST"])
@csrf_exempt
def device_toggle(request, pk):
    dev = get_object_or_404(Device, pk=pk)

    # Dummies stay offline/off; accept the click but force off (no TinyClient).
    if dev.is_dummy:
        dev.is_on = False
        dev.is_online = False
        dev.last_updated = tz.now()
        dev.save(update_fields=['is_on', 'is_online', 'last_updated'])
        _broadcast_device_update(dev)
        return JsonResponse({'ok': True})

    try:
        body = json.loads(request.body.decode('utf-8'))
        want_on = bool(body.get('on'))
    except Exception:
        return HttpResponseBadRequest('Invalid body')

    cli = TinyClient(dev)
    try:
        ok = cli.set_switch(want_on)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f'{type(e).__name__}: {e}'}, status=500)

    if not ok:
        return JsonResponse({'ok': False, 'error': 'Toggle failed'}, status=500)

    # optimistic apply + broadcast
    dev.is_on = want_on
    dev.last_updated = tz.now()
    dev.save(update_fields=['is_on', 'last_updated'])

    # Try to pull a fresh status snapshot for immediate UI accuracy (best-effort)
    try:
        status = cli.get_status() or {}
        if status.get('is_online') is not None:
            dev.is_online = bool(status['is_online'])
        if status.get('power_w') is not None:
            dev.last_power_w = status['power_w']
        if status.get('voltage_v') is not None:
            dev.last_voltage_v = status['voltage_v']
        if status.get('current_ma') is not None:
            dev.last_current_ma = status['current_ma']
        if status.get('energy_kwh') is not None:
            dev.last_energy_kwh = status['energy_kwh']
        dev.last_updated = tz.now()
        dev.save(update_fields=[
            'is_online', 'last_power_w', 'last_voltage_v',
            'last_current_ma', 'last_energy_kwh', 'last_updated'
        ])
    except Exception:
        pass

    _broadcast_device_update(dev)
    return JsonResponse({'ok': True})


@require_http_methods(["POST"])
@csrf_exempt
def device_create(request):
    form = DeviceForm(json.loads(request.body.decode('utf-8')))
    if form.is_valid():
        dev = form.save()
        dev.last_updated = tz.now()
        dev.save(update_fields=['last_updated'])
        _broadcast_device_update(dev)
        return JsonResponse({'ok': True, 'id': dev.id})
    return JsonResponse({'ok': False, 'errors': form.errors}, status=400)


@require_http_methods(["POST"])
@csrf_exempt
def device_update(request, pk):
    dev = get_object_or_404(Device, pk=pk)
    form = DeviceForm(json.loads(request.body.decode('utf-8')), instance=dev)
    if form.is_valid():
        dev = form.save()
        dev.last_updated = tz.now()
        dev.save(update_fields=['last_updated'])
        _broadcast_device_update(dev)
        return JsonResponse({'ok': True})
    return JsonResponse({'ok': False, 'errors': form.errors}, status=400)


@require_http_methods(["POST"])
@csrf_exempt
def device_delete(request, pk):
    dev = get_object_or_404(Device, pk=pk)
    dev_id = dev.id
    dev.delete()

    # Tell all clients to remove it immediately
    channel = get_channel_layer()
    async_to_sync(channel.group_send)('devices', {
        'type': 'device_deleted',
        'id': dev_id,
    })
    return JsonResponse({'ok': True})


@require_http_methods(["GET"])
def history(request, pk):
    # /api/history/<id>?start=YYYY-MM-DDTHH:MM&end=YYYY-MM-DDTHH:MM
    start = request.GET.get('start')
    end = request.GET.get('end')
    if not start or not end:
        return HttpResponseBadRequest('start and end required')
    try:
        start_dt = datetime.fromisoformat(start)  # may be naive
        end_dt = datetime.fromisoformat(end)      # may be naive
    except Exception:
        return HttpResponseBadRequest("Invalid datetime format")

    # Normalize to aware using server's timezone, then to UTC
    if start_dt.tzinfo is None:
        start_dt = tz.make_aware(start_dt, tz.get_current_timezone())
    if end_dt.tzinfo is None:
        end_dt = tz.make_aware(end_dt, tz.get_current_timezone())
    start_dt = start_dt.astimezone(dt_timezone.utc)
    end_dt = end_dt.astimezone(dt_timezone.utc)

    hr = HistoryReader(pk)
    points = hr.range(start_dt, end_dt, decimate_every=3)

    # Accumulate kWh within range for cost calculation
    kwh = 0.0
    if points:
        for p in points:
            kwh += (p['power_w'] or 0) / 1000.0 * (1.0 / 3600.0) * 3  # decimation factor

    price = SiteConfig.get().unit_price_tk
    cost = round(kwh * price, 4)
    return JsonResponse({'points': points, 'kwh': round(kwh, 5), 'cost_tk': cost, 'unit_price_tk': price})


# -------- Discover API (preview + commit) ----------
@require_http_methods(["POST"])
@csrf_exempt
def discover(request):
    """
    POST /api/discover
    Body: {"commit": false}  -> preview (no DB writes)
          {"commit": true}   -> create/update devices
    Tries to merge LAN scan results with TinyTuya wizard devices.json (for local_key).
    """
    if not tinytuya:
        return JsonResponse({'ok': False, 'error': 'tinytuya not installed'}, status=500)

    try:
        body = json.loads(request.body.decode('utf-8')) if request.body else {}
    except Exception:
        body = {}
    commit = bool(body.get('commit', False))

    # 1) Run a slightly longer scan for better results
    try:
        lan = tinytuya.deviceScan(False, 10) or {}
    except Exception:
        lan = {}

    # Normalize scan dict -> {gwId: {"ip":..., "version":...}}
    scan_map = {}
    if isinstance(lan, dict):
        for gwid, info in lan.items():
            if isinstance(info, dict):
                scan_map[str(gwid)] = {
                    'ip': info.get('ip'),
                    'version': str(info.get('version') or '')
                }
    elif isinstance(lan, list):
        for it in lan:
            if isinstance(it, dict) and it.get('gwId'):
                scan_map[str(it['gwId'])] = {'ip': it.get('ip'), 'version': str(it.get('version') or '')}

    # 2) Try to read devices.json (TinyTuya wizard output) to get local_key, uuid, name, category
    candidates = []
    devjson_paths = [
        os.path.join(os.getcwd(), 'devices.json'),
        os.path.join(os.getcwd(), 'tinytuya', 'devices.json'),
        os.path.join(os.path.expanduser('~'), 'devices.json'),
    ]
    loaded = []
    for p in devjson_paths:
        if os.path.exists(p):
            try:
                with open(p, 'r', encoding='utf-8') as fh:
                    arr = json.load(fh)
                    if isinstance(arr, list):
                        loaded.extend(arr)
            except Exception:
                pass

    # Build a mapping from ID -> wizard info
    wizard_map = {}
    for it in loaded:
        try:
            gwid = str(it.get('id') or '')
            if not gwid:
                continue
            wizard_map[gwid] = {
                'name': it.get('name') or 'Tuya Device',
                'local_key': it.get('key') or it.get('local_key') or '',
                'uuid': it.get('uuid') or '',
                'category': it.get('category') or '',
                'version': str(it.get('version') or ''),
                'product_name': it.get('product_name') or '',
            }
        except Exception:
            pass

    # 3) Merge results
    for gwid, sinfo in scan_map.items():
        w = wizard_map.get(gwid, {})
        item = {
            'device_id': gwid,
            'ip': sinfo.get('ip') or '',
            'version': sinfo.get('version') or w.get('version') or '3.5',
            'name': w.get('name') or f'Device {gwid[-4:]}',
            'uuid': w.get('uuid') or '',
            'local_key': w.get('local_key') or '',
            'category': w.get('category') or '',
            'has_key': bool(w.get('local_key')),
        }
        candidates.append(item)

    # 4) If commit: create/update devices that have a local_key (so they are controllable)
    added = 0
    updated = 0
    touched = []
    if commit:
        for c in candidates:
            if not c.get('local_key'):
                continue
            obj, created = Device.objects.update_or_create(
                device_id=c['device_id'],
                defaults={
                    'name': c['name'],
                    'is_dummy': False,
                    'ip': c['ip'] or None,
                    'local_key': c['local_key'],
                    'version': str(c['version'] or '3.5'),
                    'uuid': c.get('uuid', ''),
                    'category': c.get('category', '')
                }
            )
            touched.append(obj)
            if created:
                added += 1
            else:
                updated += 1

        # Push immediate updates to all clients
        for dev in touched:
            dev.last_updated = tz.now()
            dev.save(update_fields=['last_updated'])
            _broadcast_device_update(dev)

    return JsonResponse({
        'ok': True,
        'preview': not commit,
        'found': len(candidates),
        'added': added,
        'updated': updated,
        'missing_keys': [c for c in candidates if not c.get('local_key')],
        'candidates': candidates  # shown in preview so the UI can confirm
    })


@require_http_methods(["POST"])
@csrf_exempt
def update_unit_price(request):
    data = json.loads(request.body.decode('utf-8'))
    try:
        val = float(data.get('unit_price_tk'))
    except Exception:
        return HttpResponseBadRequest('unit_price_tk must be a number')
    cfg = SiteConfig.get()
    cfg.unit_price_tk = val
    cfg.save(update_fields=['unit_price_tk'])
    # broadcast to sockets
    channel = get_channel_layer()
    async_to_sync(channel.group_send)('devices', {
        'type': 'price_update',
        'unit_price_tk': val,
    })
    return JsonResponse({'ok': True, 'unit_price_tk': val})
