# srp-simulations

Simulates the SimBa boards: offers every SOME/IP service in `system_definition`, sends the events
in `input.json`, and answers every method (`true` for bool, else zero).

## Quick start

Needs Python 3.10+ and git. Work in the folder that contains this repo:

```bash
git clone https://github.com/Simba-Avionic/system_definition.git
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r srp-simulations/requirements.txt
cd srp-simulations
python3 -m app.main --loop
```

On Windows use `python` and `.venv\Scripts\activate`. It serves on `127.0.0.2` (macOS: first
`sudo ifconfig lo0 alias 127.0.0.2`) and replays `input.json` forever. If the bridge is in the
same folder, reuse its `.venv`: skip the `venv` line.

## Options

```bash
python3 -m app.main --interface-ip 192.168.10.50 --loop  # serve on a real network
python3 -m app.main --services FcRadioService            # only some services
python3 -m app.main --interface-ip 192.168.10.50 --no-multicast  # bridge on another network (--board-ip)
```

| Option | config.json | Meaning |
| --- | --- | --- |
| `--interface-ip` | `INTERFACE_IP` | IP, interface or host name to serve on |
| `--no-multicast` | `MULTICAST` | Unicast discovery only |
| `--advertised-ip` | `ADVERTISED_IP` | Public IP to offer behind NAT |
| `--input`, `--loop` | | Events file; replay it forever |

## input.json

Per service, events with a value (structs as objects) and when to send them:

```json
{
  "FcRadioService": [
    {"event": "GSEOxidizerTankPressEvent", "value": 1234, "seconds_after_start": 2}
  ]
}
```

Services, events and types are read from `system_definition` at start: nothing to regenerate.
How it works: [docs/simulator.md](docs/simulator.md).
