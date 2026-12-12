# How the simulator works

| File | Does |
| --- | --- |
| `app/boards.py` | Reads `system_definition` at start; one `Board` per service; little-endian codec |
| `app/main.py` | Command line, starts the boards, plays `input.json` |
| `app/unicast_sd.py` | Service Discovery with optional multicast; answers unicast finds |
| `app/settings.py` | `config.json`, overridden by the command line |

- Port: `FIRST_PORT` + position when sorted by service id. A new service with a lower id shifts
  the ports after it.
- Event group ID: the service's lowest event ID, as in srp-app and the bridge.
- Offer TTL 5 s, offers every 1 s: a stopped simulator is noticed within 5 s.
- A malformed request gets `E_MALFORMED_MESSAGE`. Struct replies are all zeros.
- Behind NAT the offers carry `ADVERTISED_IP`.
- Unicast discovery: see `someip_ros2_bridge/docs/network.md`.
