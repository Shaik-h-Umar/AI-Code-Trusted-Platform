"""CLI entry point for ct-agent."""

import argparse
import json
import os
import sys

from ct_agent.hardening import harden_process
from ct_agent.protocol import SandboxRequest, SandboxResult


def main() -> int:
    parser = argparse.ArgumentParser(description="ct-agent - CodeTrust in-sandbox agent")
    parser.add_argument("op", choices=["triage", "scan", "prepare", "run-tests", "mutate", "patch-check"])
    args = parser.parse_args()

    # Harden the process
    harden_process()

    # Read request from stdin
    try:
        request_data = json.load(sys.stdin)
        request = SandboxRequest(**request_data)
    except Exception as e:
        result = SandboxResult(
            outcome="PROTOCOL_ERROR",
            exit_code=1,
            duration_ms=0,
            result=None,
            stdout_tail="",
            stderr_tail=f"Failed to parse request: {e}",
            image_digest=os.getenv("SANDBOX_IMAGE_DIGEST", "unknown"),
        )
        print(f"@@CT:{os.getenv('CT_NONCE', 'unknown')}@@{result.model_dump_json()}")
        return 1

    # TODO: Implement actual operations
    # For now, return a minimal success response
    result = SandboxResult(
        outcome="OK",
        exit_code=0,
        duration_ms=0,
        result={"status": "not_implemented", "op": args.op},
        stdout_tail="",
        stderr_tail="",
        image_digest=os.getenv("SANDBOX_IMAGE_DIGEST", "unknown"),
    )

    # Output nonce-framed result
    nonce = os.getenv("CT_NONCE", "unknown")
    print(f"@@CT:{nonce}@@{result.model_dump_json()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
