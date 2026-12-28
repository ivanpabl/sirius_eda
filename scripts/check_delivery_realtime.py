import asyncio
import json
import sys
from urllib.parse import urlencode

import httpx
import websockets


async def main() -> int:
    api_url, order_id, token = sys.argv[1:4]
    ws_url = api_url.replace("http://", "ws://").replace("https://", "wss://")
    ws_url = f"{ws_url}/ws/orders/{order_id}?{urlencode({'access_token': token})}"
    async with websockets.connect(ws_url) as websocket:
        initial = json.loads(await asyncio.wait_for(websocket.recv(), timeout=10))
        print(json.dumps({"kind": "initial", "delivery_id": initial.get("delivery_id"), "status": initial.get("status")}))
        update = json.loads(await asyncio.wait_for(websocket.recv(), timeout=60))
        print(json.dumps({"kind": "update", "delivery_id": update.get("delivery_id"), "status": update.get("status")}))
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
