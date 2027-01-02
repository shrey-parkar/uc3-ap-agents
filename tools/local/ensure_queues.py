"""Create this laptop's queues if they are missing (python dev.py check runs it).
Only *-local queues: the Azure queues belong to the deployed agents."""
from __future__ import annotations

import sys

from azure.core.exceptions import ResourceExistsError
from azure.storage.queue import QueueClient
from uc3common import auth
from uc3common.settings import get_settings


def main() -> int:
    s = get_settings()
    names = (s.queue_name, f"{s.queue_name}-poison", s.payment_queue_name)
    if not all(n.endswith(("-local", "-local-poison")) for n in names):
        print("[dev] refusing: queue names in .env.local must end in -local", file=sys.stderr)
        return 1
    cred = auth.storage_credential(s.storage_account)
    for name in names:
        try:
            QueueClient(s.queue_url, name, credential=cred).create_queue()
            print(f"[dev] created queue {name}")
        except ResourceExistsError:
            print(f"[dev] queue {name} exists")
    return 0


if __name__ == "__main__":
    sys.exit(main())
