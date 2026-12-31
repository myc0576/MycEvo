# ToolUniverse protocol preview

[mims-harvard/ToolUniverse at 5109af4a0bed](https://github.com/mims-harvard/ToolUniverse/tree/5109af4a0bed) · Apache-2.0. Review the deployed version and any solver or data terms separately.

Offline mapping only. No live connection has been tested. 离线协议映射，未宣称在线已跑通。
Keep each SDK in its own interpreter, process and lockfile. The [openPASO dependency](https://github.com/open-PASO/openPASO/blob/02ba3fd22dfd/pyproject.toml) needs mcp<2 and [Jacobian](https://github.com/morluto/jacobian/blob/4ce5f9353943/pyproject.toml) pins mcp==2.2.0.

Run `mycevo arsenal doctor --environment-id tooluniverse --json` to inspect the external profile. Read [bridge.json](bridge.json) for the allowed mappings. Pass the decoded [plan fixture](fixtures/request_valid.json) to [mapper.py](mapper.py) via `map_request(request)`. Supply a SHA-256 reference to previously validated local inputs. The fixture uses the digest of an empty JSON object to illustrate the envelope. The adapter never fetches it. Operation names describe local protocol intent and carry no authority to call providers.

The [execution request](fixtures/request_invalid.json) raises ValueError. Use `map_response(plan, response)` with the [sample](fixtures/response_sample.json) for a pending observation only. Never accept commands, URLs, credentials or self-approval. A matching digest alone cannot establish trust.

Use a local catalog snapshot for provenance only. A search match cannot establish accuracy or execution.

## External package template

In the isolated ToolUniverse environment, a package author can declare the following entry point.

```toml
[project.entry-points."tooluniverse.plugins"]
mycevo_arsenal = "mycevo_tu_bridge"
```

Place [profile.yaml](profile.yaml) next to that package's __init__.py and [tools.json](tools.json) in its data/ directory. The external package must supply and register MycEvoParetoPlan with a handler that passes only a frozen digest into map_request. The template does not install a class. [Upstream discovery](https://github.com/mims-harvard/ToolUniverse/blob/5109af4a0bed/src/tooluniverse/tool_registry.py) imports Python modules. Never load those entry points inside MycEvo.
