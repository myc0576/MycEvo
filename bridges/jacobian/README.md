# Jacobian protocol preview

[morluto/jacobian at 4ce5f9353943](https://github.com/morluto/jacobian/tree/4ce5f9353943) · MIT. Review the deployed version and any solver or data terms separately.

Offline mapping only. No live connection has been tested. 离线协议映射，未宣称在线已跑通。
Keep each SDK in its own interpreter, process and lockfile. The [openPASO dependency](https://github.com/open-PASO/openPASO/blob/02ba3fd22dfd/pyproject.toml) needs mcp<2 and [Jacobian](https://github.com/morluto/jacobian/blob/4ce5f9353943/pyproject.toml) pins mcp==2.2.0.

Run `mycevo arsenal doctor --environment-id jacobian --json` to inspect the external profile. Read [bridge.json](bridge.json) for the allowed mappings. Pass the decoded [plan fixture](fixtures/request_valid.json) to [mapper.py](mapper.py) via `map_request(request)`. Supply a SHA-256 reference to previously validated local inputs. The fixture uses the digest of an empty JSON object to illustrate the envelope. The adapter never fetches it. Operation names describe local protocol intent and carry no authority to call providers.

The [execution request](fixtures/request_invalid.json) raises ValueError. Use `map_response(plan, response)` with the [sample](fixtures/response_sample.json) for a pending observation only. Never accept commands, URLs, credentials or self-approval. A matching digest alone cannot establish trust.

Use math.find to check the variance operation and its input convention before any separately authorized math.run. No mesh Jacobians are requested.
