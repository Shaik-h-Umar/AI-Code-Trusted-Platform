"""Derive the sandbox seccomp profile from Docker's default profile by REMOVING extra syscalls.
Usage: gen_seccomp.py <moby-default.json> <out.json>
Removing a syscall from every `names` list makes it fall through to defaultAction (SCMP_ACT_ERRNO)."""

import json
import sys

EXTRA_DENY = {
    "ptrace",
    "process_vm_readv",
    "process_vm_writev",  # cross-process memory access
    "io_uring_setup",
    "io_uring_enter",
    "io_uring_register",  # large kernel attack surface
    "bpf",
    "perf_event_open",
    "userfaultfd",  # LPE-prone
    "unshare",
    "setns",
    "mount",
    "umount2",
    "pivot_root",  # namespace/mount manipulation
    "kexec_load",
    "kexec_file_load",
    "init_module",
    "finit_module",
    "delete_module",
    "reboot",
    "swapon",
    "swapoff",
    "acct",
    "quotactl",
    "keyctl",
    "add_key",
    "request_key",
}


def main(src: str, dst: str) -> None:
    profile = json.load(open(src))
    assert profile.get("defaultAction") == "SCMP_ACT_ERRNO", "unexpected base profile"
    removed = set()
    for block in profile["syscalls"]:
        kept = [n for n in block["names"] if n not in EXTRA_DENY]
        removed |= set(block["names"]) - set(kept)
        block["names"] = kept
    profile["syscalls"] = [b for b in profile["syscalls"] if b["names"]]
    json.dump(profile, open(dst, "w"), indent=2)
    print(f"wrote {dst}; removed {len(removed)} syscalls: {sorted(removed)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
