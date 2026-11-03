"""Use the backend's Windows Job Object to sample the whole worker tree."""
import ctypes
from ctypes import wintypes
import json
import os
import sys
import threading
import time


class JobAccounting(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_int64) for name in ('user_time', 'kernel_time', 'period_user_time', 'period_kernel_time')
    ] + [
        (name, wintypes.DWORD) for name in ('page_faults', 'total_processes', 'active_processes', 'terminated_processes')
    ]


class ProcessMemory(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('page_faults', wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in ('peak_working_set', 'working_set', 'peak_paged_pool', 'paged_pool',
                                            'peak_nonpaged_pool', 'nonpaged_pool', 'pagefile', 'peak_pagefile')
    ]


class WindowsJob:
    def __init__(self, name, root_pid):
        self.name = name
        self.root_pid = root_pid
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.open_job = kernel.OpenJobObjectW
        self.open_job.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
        self.open_job.restype = wintypes.HANDLE
        self.query = kernel.QueryInformationJobObject
        self.query.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
        self.query.restype = wintypes.BOOL
        self.open_process = kernel.OpenProcess
        self.open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self.open_process.restype = wintypes.HANDLE
        self.in_job = kernel.IsProcessInJob
        self.in_job.argtypes = (wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
        self.in_job.restype = wintypes.BOOL
        self.memory = kernel.K32GetProcessMemoryInfo
        self.memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD)
        self.memory.restype = wintypes.BOOL
        self.close = kernel.CloseHandle
        self.close.argtypes = (wintypes.HANDLE,)
        self.close.restype = wintypes.BOOL

    def process_ids(self, job, capacity):
        # JOBOBJECT_BASIC_PROCESS_ID_LIST has a variable-length ULONG_PTR array.
        while True:
            class ProcessIds(ctypes.Structure):
                _fields_ = [('assigned', wintypes.DWORD), ('listed', wintypes.DWORD),
                            ('ids', ctypes.c_size_t * capacity)]

            result = ProcessIds()
            if self.query(job, 3, ctypes.byref(result), ctypes.sizeof(result), None):
                return result.ids[:result.listed]
            error = ctypes.get_last_error()
            if error != 234:  # ERROR_MORE_DATA
                raise ctypes.WinError(error)
            capacity = max(capacity * 2, result.assigned)

    def working_set(self, job, pid):
        process = self.open_process(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return None
        try:
            member = wintypes.BOOL()
            memory = ProcessMemory(size=ctypes.sizeof(ProcessMemory))
            if (self.in_job(process, job, ctypes.byref(member)) and member.value
                    and self.memory(process, ctypes.byref(memory), memory.size)):
                return memory.working_set
            return None
        finally:
            self.close(process)

    def sample(self):
        # Keep the query handle only while sampling so backend ownership still
        # controls worker teardown, including when the backend exits early.
        job = self.open_job(4, False, self.name)  # JOB_OBJECT_QUERY
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            accounting = JobAccounting()
            if not self.query(job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                raise ctypes.WinError(ctypes.get_last_error())
            observed = time.perf_counter()
            pids = self.process_ids(job, max(1, accounting.active_processes))
            working_sets = {pid: self.working_set(job, pid) for pid in pids}
            root = working_sets.get(self.root_pid)
            missing = sum(value is None for value in working_sets.values()) + (self.root_pid not in working_sets)
            return observed, accounting.user_time + accounting.kernel_time, {
                'backend_working_set_bytes': root,
                'tree_working_set_bytes': None if missing else sum(working_sets.values()),
                'active_processes': len(pids),
                'total_processes': accounting.total_processes,
                'unreadable_processes': missing,
            }
        finally:
            self.close(job)


def observe(job, interval_ms):
    samples = []
    start_time, start_cpu, first = job.sample()
    if first['backend_working_set_bytes'] is None:
        raise RuntimeError('Cannot read the backend working set.')
    samples.append(dict(first, elapsed_ms=0, tree_cpu_seconds=0, cpu_cores=None))
    previous_time, previous_cpu = start_time, start_cpu
    stopped = threading.Event()

    def watch_stdin():
        os.read(sys.stdin.fileno(), 1)
        stopped.set()

    threading.Thread(target=watch_stdin, daemon=True).start()
    print('ready', flush=True)
    while True:
        finished = stopped.wait(interval_ms / 1000)
        now, cpu, sample = job.sample()
        samples.append(dict(sample, elapsed_ms=(now - start_time) * 1000,
                            tree_cpu_seconds=(cpu - start_cpu) / 10_000_000,
                            cpu_cores=(cpu - previous_cpu) / 10_000_000 / (now - previous_time)))
        previous_time, previous_cpu = now, cpu
        if finished:
            break
    last = samples[-1]
    print(json.dumps({
        'interval_ms': interval_ms,
        'tree_cpu_seconds': last['tree_cpu_seconds'],
        'mean_cpu_cores': last['tree_cpu_seconds'] * 1000 / last['elapsed_ms'],
        'peak_sample_cpu_cores': max(sample['cpu_cores'] for sample in samples[1:]),
        'peak_tree_working_set_bytes': max((sample['tree_working_set_bytes'] for sample in samples
                                           if sample['tree_working_set_bytes'] is not None), default=None),
        'peak_backend_working_set_bytes': max(sample['backend_working_set_bytes'] for sample in samples
                                             if sample['backend_working_set_bytes'] is not None),
        'peak_active_processes': max(sample['active_processes'] for sample in samples),
        'total_processes': last['total_processes'],
        'incomplete_memory_samples': sum(bool(sample['unreadable_processes']) for sample in samples),
        'samples': samples,
    }, separators=(',', ':')), flush=True)


if __name__ == '__main__':
    if os.name != 'nt':
        raise SystemExit('Windows Job Object sampling requires Windows.')
    mode, name, *args = sys.argv[1:]
    if mode == 'serve':
        from api.__main__ import main
        raise SystemExit(main(worker_job_name=name))
    if mode == 'sample':
        observe(WindowsJob(name, int(args[0])), int(args[1]))
    else:
        raise SystemExit('Unknown benchmark worker mode.')
