import os, threading, time, ctypes as c

def windows_load():
    """Coarse host totals only. Unavailable metrics do not block inference."""
    if os.name != 'nt':
        return {}
    import ctypes as c
    k = c.windll.kernel32
    totals = {}
    mem = (c.c_ulonglong * 8)()
    mem[0] = c.sizeof(mem)
    if k.GlobalMemoryStatusEx(c.byref(mem)):
        totals['memory'] = mem[0] >> 32
    idle, kernel, user = (c.c_ulonglong() for _ in range(3))
    if k.GetSystemTimes(c.byref(idle), c.byref(kernel), c.byref(user)):
        now = (idle.value, kernel.value + user.value)
        old = getattr(windows_load, 'previous', now)
        windows_load.previous = now
        if now[1] > old[1]:
            totals['cpu'] = round(100 * (1 - (now[0]-old[0])/(now[1]-old[1])))
    return totals


# English PDH counters work on localized Windows. Each engine has one
# instance per process. Combine processes, then take the busiest engine.
class Value(c.Structure):
    _fields_ = [('status', c.c_uint32), ('value', c.c_double)]

class Item(c.Structure):
    _fields_ = [('name', c.c_wchar_p), ('data', Value)]

def busiest(rows):
    engines = {}
    for name, value in rows:
        _, sep, engine = name.partition('_luid_')
        if sep and value >= 0:
            engines[engine] = engines.get(engine, 0) + value
    if engines:
        return round(min(100, max(engines.values())))

_query = None
def gpu():
    global _query
    pdh = c.windll.pdh
    if _query is None:
        query, counter = c.c_void_p(), c.c_void_p()
        if pdh.PdhOpenQueryW(None, 0, c.byref(query)): return
        if pdh.PdhAddEnglishCounterW(query, r'\GPU Engine(*)\Utilization Percentage', 0, c.byref(counter)):
            pdh.PdhCloseQuery(query)
            return
        _query = query, counter
        pdh.PdhCollectQueryData(query)
        return
    query, counter = _query
    if pdh.PdhCollectQueryData(query): return
    size, count = c.c_uint32(), c.c_uint32()
    args = counter, 0x200, c.byref(size), c.byref(count)
    pdh.PdhGetFormattedCounterArrayW(*args, None)
    if not 0 < size.value <= 8*1024*1024: return
    buf = c.create_string_buffer(size.value)
    if pdh.PdhGetFormattedCounterArrayW(*args, buf): return
    items = c.cast(buf, c.POINTER(Item))
    return busiest((items[i].name, items[i].data.value) for i in range(count.value)
                   if items[i].data.status in (0,1))

_lock = threading.Lock()
_last = -100
_cache = {}
def sample():
    global _last, _cache
    if os.name != 'nt': return {}
    with _lock:
        if time.monotonic()-_last >= 1:
            _last = time.monotonic()
            _cache = {}
            try:
                _cache.update(windows_load())
                value = gpu()
                if value is not None: _cache['gpu'] = value
            except Exception:
                pass
        return dict(_cache)


def power():
    """Report only charge percent and whether the machine is plugged in."""
    try:
        if os.name=='nt':
            import ctypes
            buf=(ctypes.c_ubyte*12)()
            if ctypes.windll.kernel32.GetSystemPowerStatus(buf):
                out={'ac':bool(buf[0])} if buf[0] in (0,1) else {}
                if 0<=buf[2]<=100:out['battery']=buf[2]
                return out
        else:
            from pathlib import Path
            batteries=list(Path('/sys/class/power_supply').glob('BAT*'))
            if batteries:
                state=[(b/'status').read_text().strip() for b in batteries]
                level=min(int((b/'capacity').read_text()) for b in batteries)
                out={'battery':level} if 0<=level<=100 else {}
                if 'Discharging' in state:out['ac']=False
                elif all(s in ('Charging','Full') for s in state):out['ac']=True
                return out
    except (OSError,ValueError,AttributeError):pass
    return {}
