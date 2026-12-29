"""Stand-in for ComfyUI: same routes and events, no models. The prompt picks the behaviour."""
import argparse
import asyncio
import os
from pathlib import Path

from aiohttp import web
from PIL import Image

p = argparse.ArgumentParser()
p.add_argument("--port", type=int)
p.add_argument("--input-directory", type=Path)
p.add_argument("--output-directory", type=Path)
args, _ = p.parse_known_args()

DELAY = float(os.environ.get("FAKE_STEP_SECONDS", "0.02"))
sockets, history, running, interrupted, tasks = {}, {}, [], set(), set()


async def run(pid, nodes, client):
    async def send(kind, **data):
        await sockets[client].send_json({"type": kind, "data": {"prompt_id": pid, **data}})

    text = nodes["2"]["inputs"]["text"].split("\n")[0]  # ignore added guidance
    try:
        await send("executing", node="1")
        source = Image.open(args.input_directory / nodes["1"]["inputs"]["image"])
        await send("executing", node="3")
        steps = 100 if text == "slow" else 3
        for i in range(steps):
            await asyncio.sleep(DELAY)
            if text == "crash":
                os._exit(9)
            if text == "error":
                print("The operator 'aten::fake_op' is not currently implemented for the MPS device")
                await send("execution_error", node_type="Sampler",
                           exception_type="NotImplementedError", exception_message="aten::fake_op")
                return
            if pid in interrupted:
                await send("execution_interrupted")
                return
            await send("progress", node="3", value=i + 1, max=steps)
        red, green, blue = source.convert("RGB").split()  # a visible change
        Image.merge("RGB", (blue, green, red)).save(args.output_directory / f"{pid}.png")
        history[pid] = {"status": {"status_str": "success"}, "outputs": {"4": {"images": [
            {"filename": f"{pid}.png", "subfolder": "", "type": "output"}]}}}
        if text != "lost event":
            await send("execution_success")
    finally:
        running.remove(pid)


async def ws(request):
    sock = web.WebSocketResponse()
    await sock.prepare(request)
    sockets[request.query["clientId"]] = sock
    async for _ in sock:
        pass
    return sock


async def prompt(request):
    body = await request.json()
    pid = f"job{len(history) + len(interrupted)}_{os.urandom(3).hex()}"
    running.append(pid)
    task = asyncio.create_task(run(pid, body["prompt"], body["client_id"]))
    tasks.add(task)
    return web.json_response({"prompt_id": pid, "number": 1})


async def interrupt(request):
    interrupted.add((await request.json())["prompt_id"])
    return web.Response()


async def reply(data):
    return web.json_response(data)


INFO = {
    "LoadImage": {"input": {"required": {"image": [["x.png"]]}}},
    "Text": {"input": {"required": {"text": ["STRING"]}}},
    "Sampler": {"input": {"required": {"model": [["real.safetensors"]], "seed": ["INT"]}}},
    "KSampler": {"input": {"required": {"model": [["real.safetensors"]], "seed": ["INT"]}}},
    "SaveImage": {"input": {"required": {}}},
}
app = web.Application()
app.add_routes([
    web.get("/ws", ws), web.post("/prompt", prompt), web.post("/interrupt", interrupt),
    web.post("/queue", lambda r: reply({})),
    web.get("/queue", lambda r: reply(
        {"queue_running": [[0, pid] for pid in running], "queue_pending": []})),
    web.get("/system_stats", lambda r: reply({})),
    web.get("/object_info", lambda r: reply(INFO)),
    web.get("/history/{id}", lambda r: reply(
        {k: v for k, v in history.items() if k == r.match_info["id"]})),
])
web.run_app(app, host="127.0.0.1", port=args.port)
