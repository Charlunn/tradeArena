"""Disposable read-only recovery instrumentation; no production configuration.

Minimal/full modes share the load timer and post-load complete validation.
Full mode adds stage/solver/GC/memory telemetry; raw measured time includes it.
"""
import ctypes
import gc
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
from time import perf_counter,process_time,thread_time


def sample_system():
    row={'at':perf_counter(),'process_cpu':process_time()}
    if sys.platform=='win32':
        from ctypes import wintypes
        class Memory(ctypes.Structure):
            _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in ('peak_rss','rss','peak_paged','paged','peak_nonpaged','nonpaged','pagefile','peak_pagefile')]
        m=Memory();m.cb=ctypes.sizeof(m)
        ctypes.windll.kernel32.GetCurrentProcess.restype=wintypes.HANDLE
        query=ctypes.windll.psapi.GetProcessMemoryInfo;query.argtypes=[wintypes.HANDLE,ctypes.POINTER(Memory),wintypes.DWORD]
        if query(ctypes.windll.kernel32.GetCurrentProcess(),ctypes.byref(m),m.cb):row.update(rss=m.rss,peak_rss=m.peak_rss,page_faults=m.faults)
        idle,kernel,user=(ctypes.c_ulonglong() for _ in range(3))
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle),ctypes.byref(kernel),ctypes.byref(user)):
            row['system_ticks']={'idle':idle.value,'kernel':kernel.value,'user':user.value}
    else:
        import resource
        row['peak_rss']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=='darwin' else 1024)
        row['load_average']=os.getloadavg()
        statm=Path('/proc/self/statm')
        if statm.exists():row['rss']=int(statm.read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')
        stat=Path('/proc/stat')
        if stat.exists():row['system_ticks']={'cpu':list(map(int,stat.read_text().splitlines()[0].split()[1:]))}
        frequency=Path('/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq')
        if frequency.exists():row['visible_cpu0_khz']=int(frequency.read_text())
    return row


def array_hash(value):
    import numpy as np
    a=np.asarray(value,dtype='<f8');h=hashlib.sha256();h.update(str(a.shape).encode());h.update(a.tobytes(order='C'));return h.hexdigest()


def problem_hash(args,kwargs):
    import numpy as np
    h=hashlib.sha256()
    def add(name,value):
        h.update(name.encode())
        if value is None:h.update(b'none');return
        if hasattr(value,'tocsr'):
            a=value.tocsr(copy=False);h.update(str(a.shape).encode())
            for vector,dtype in ((a.data,'<f8'),(a.indices,'<i8'),(a.indptr,'<i8')):h.update(np.asarray(vector,dtype=dtype).tobytes())
        else:h.update(array_hash(value).encode())
    names=('c','A_ub','b_ub','A_eq','b_eq','bounds')
    for index,name in enumerate(names):
        value=args[index] if index<len(args) else kwargs.get(name)
        if name=='bounds':h.update(json.dumps(value,separators=(',',':'),allow_nan=False).encode())
        else:add(name,value)
    h.update(json.dumps(kwargs.get('options'),sort_keys=True,allow_nan=False).encode());h.update(str(kwargs.get('method')).encode())
    return h.hexdigest()


def install(api,room_class,profile_path,mode,validator):
    """Installed only by a temporary child-process wrapper, on both sources."""
    profile_path=Path(profile_path);stages={};solvers=[];collections=[];samples=[];active_gc={};stop=threading.Event()
    def measured(name,fn,setup=None):
        def call(*args,**kwargs):
            wall,cpu,thread=perf_counter(),process_time(),thread_time()
            try:
                if setup:setup()
                return fn(*args,**kwargs)
            finally:
                row=stages.setdefault(name,{'calls':0,'wall':0.,'cpu':0.,'thread_cpu':0.})
                row['calls']+=1;row['wall']+=perf_counter()-wall;row['cpu']+=process_time()-cpu;row['thread_cpu']+=thread_time()-thread
        return call
    attached=False
    def attach_solver():
        nonlocal attached
        if attached:return
        attached=True
        if mode=='startup':
            import importlib
            measured('numpy_import',lambda:importlib.import_module('numpy'))()
            optimize=measured('scipy_optimize_import',lambda:importlib.import_module('scipy.optimize'))()
            measured('scipy_sparse_import',lambda:importlib.import_module('scipy.sparse'))()
        else:
            import scipy.optimize as optimize
        original=optimize.linprog
        def solve(*args,**kwargs):
            hstart=perf_counter();fingerprint=problem_hash(args,kwargs);hash_seconds=perf_counter()-hstart
            wall,cpu,thread=perf_counter(),process_time(),thread_time();result=original(*args,**kwargs)
            elapsed=perf_counter()-wall;cpu_elapsed=process_time()-cpu;thread_elapsed=thread_time()-thread
            solvers.append({'index':len(solvers),'input_sha256':fingerprint,'hash_seconds':hash_seconds,'wall':elapsed,'cpu':cpu_elapsed,'thread_cpu':thread_elapsed,'nit':int(result.nit),'crossover_nit':int(getattr(result,'crossover_nit',0)),'status':int(result.status),'success':bool(result.success),'solution_sha256':array_hash(result.x) if result.x is not None else None})
            return result
        optimize.linprog=solve
    def gc_event(event,info):
        if event=='start':active_gc[info['generation']]=perf_counter()
        else:collections.append({'generation':info['generation'],'seconds':perf_counter()-active_gc.pop(info['generation']),'collected':info['collected']})
    def sampler():
        while not stop.wait(.5):samples.append(sample_system())
    detailed=mode in ('full','startup')
    if mode=='startup':
        # Inclusive nested spans; never sum these as disjoint work. Preserve
        # natural room initialization and the full observer's import location.
        from arena import day_ahead,physical_world
        for owner,attribute,name in ((room_class,'__init__','room_state_init'),(physical_world.PhysicalWorld,'__init__','physical_state_init'),(room_class,'_open_day','open_day'),(room_class,'_commit_interval','commit_interval'),(day_ahead,'clear_day','day_ahead_clear'),(physical_world,'dc_dispatch','dispatch_build_solve_validate')):
            setattr(owner,attribute,measured(name,getattr(owner,attribute)))
        day_ahead.dc_dispatch=physical_world.dc_dispatch
        attach_solver=measured('solver_import_and_attach',attach_solver)
    if detailed:
        for owner,attribute,name in ((api,'_room_from_archive','construct'),(api,'_prepare_export_records','freeze_export'),(room_class,'start','start'),(room_class,'advance_day','advance_day')):
            setattr(owner,attribute,measured(name,getattr(owner,attribute),attach_solver if name=='start' else None))
    original=api.load_room
    def load(*args,**kwargs):
        samples.append(sample_system());thread=None
        if detailed:
            gc.callbacks.append(gc_event);thread=threading.Thread(target=sampler,daemon=True);thread.start()
        gc_before=gc.get_stats();gc_settings={'enabled':gc.isenabled(),'thresholds':gc.get_threshold()}
        wall,cpu,own=perf_counter(),process_time(),thread_time()
        try:room=original(*args,**kwargs)
        finally:
            load_timing={'wall':perf_counter()-wall,'cpu':process_time()-cpu,'thread_cpu':thread_time()-own}
            gc_after=gc.get_stats()
            if detailed:gc.callbacks.remove(gc_event);stop.set();thread.join()
            samples.append(sample_system())
        wall,cpu=perf_counter(),process_time();validated=validator(room)
        validation={'wall':perf_counter()-wall,'cpu':process_time()-cpu}
        profile_path.write_text(json.dumps({'mode':mode,'gc_settings':gc_settings,'gc_count_deltas':[{k:after[k]-before[k] for k in before} for before,after in zip(gc_before,gc_after)],'load':load_timing,'validation':validation,'validated':validated,'stages':stages,'solvers':solvers,'gc':collections,'samples':samples},indent=2),encoding='utf-8')
        return room
    api.load_room=load
