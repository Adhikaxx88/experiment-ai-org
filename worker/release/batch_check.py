"""Pinned declarative check interpreter for bounded released JSON documents."""
import ctypes
import hashlib
import json
import os
import resource
import sys


def restrict():
    resource.setrlimit(resource.RLIMIT_AS, (96 << 20, 96 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    ctx = lib.seccomp_init(0x80000000)  # KILL_PROCESS unless explicitly allowed
    if not ctx:
        raise RuntimeError("seccomp initialization failed")
    for name in ("read","write","close","brk","mmap","munmap","mremap","madvise",
                 "futex","clock_gettime","rt_sigreturn","exit","exit_group"):
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number >= 0 and lib.seccomp_rule_add(ctx,0x7fff0000,number,0):
            raise RuntimeError("seccomp rule setup failed")
    if lib.seccomp_load(ctx):
        raise RuntimeError("seccomp installation failed")


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON field")
    return result


def reject_constant(value):
    raise ValueError("nonfinite JSON constant")


def evaluate(profile, rows):
    # The parent supplies topologically ordered, digest-verified Git blobs.
    if not 1 <= len(rows) <= 128:
        raise ValueError("invalid cohort size")
    closure, values, parents = {}, {}, {}
    for row in rows:
        key = row["task"]
        deps = row["dependencies"]
        if key in closure or any(dep not in closure for dep in deps):
            raise ValueError("invalid dependency ordering")
        parents[key] = deps
        closure[key] = {key}.union(*(closure[d] for d in deps))
        raw = row["content"].encode()
        if len(raw)>65536 or hashlib.sha256(raw).hexdigest()!=row["sha256"]:
            raise ValueError("invalid bounded artifact")
        doc = json.loads(raw,object_pairs_hook=unique_fields,parse_constant=reject_constant)
        if not isinstance(doc,dict):
            raise ValueError("expected JSON object")
        if profile["rule"] == "bytes-v1":
            values[key] = len(raw)
        elif profile["rule"] == "sum-v1":
            value = doc.get(profile["field"])
            values[key] = value if type(value) is int and 0<=value<=2**53 else None
        else:
            raise ValueError("unknown profile")
    if type(profile["limit"]) is not int or not 1<=profile["limit"]<=2**53:
        raise ValueError("invalid check limit")
    attempts, excluded, unresolved, cache = [], {}, [], {}
    def check(keys):
        closed = tuple(sorted(set().union(*(closure[k] for k in keys))))
        if closed not in cache:
            passed = all(values[k] is not None for k in closed) and sum(values[k] for k in closed)<=profile["limit"]
            cache[closed] = passed
            attempts.append({"tasks":closed,"passed":passed})
        return cache[closed]
    def split(keys):
        if check(keys):
            return True
        if len(keys)==1:
            k, = keys
            if any(dep in excluded for dep in closure[k]-{k}):
                excluded[k]="excluded_dependency"
            elif values[k] is None or values[k]>profile["limit"]:
                excluded[k]="profile_violation"
            else:
                unresolved.append(sorted(closure[k]))
            return False
        mid=len(keys)//2
        left=split(keys[:mid])
        right=split(keys[mid:])
        if left and right:
            unresolved.append(sorted(set().union(*(closure[k] for k in keys))))
        return False
    passed=split(list(closure))
    for key,deps in parents.items():
        if any(dep in excluded for dep in deps):
            excluded[key]="excluded_dependency"
    return {"passed":passed,"attempts":attempts,"excluded":excluded,"unresolved":unresolved}


if __name__ == "__main__":
    restrict()
    raw = sys.stdin.buffer.read(20*1024*1024+1)
    if len(raw)>20*1024*1024:
        raise ValueError("batch too large")
    request=json.loads(raw)
    print(json.dumps(evaluate(request["profile"],request["rows"]),allow_nan=False),flush=True)
    os._exit(0)
