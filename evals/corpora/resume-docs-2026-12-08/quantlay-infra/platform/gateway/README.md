# platform/gateway — the Gateway API on the estate

[Kubernetes Gateway API](https://kubernetes.io/docs/concepts/services-networking/gateway/) with
[agentgateway](https://agentgateway.dev) v1.6.0 as the implementation (GatewayClass `agentgateway`). One shared,
private Gateway answers `*.platform.internal`; teams attach `HTTPRoute`s from their own namespaces.

| Name | Backend | Route |
|---|---|---|
| `http://[internal]` | the agent server (`agent-harness/agent-server:2026`: Agent Protocol, A2A, LangGraph SDK routes) | `platform/agent-harness/13-agent-server-route.yaml` |

## How a name reaches a backend

1. **DNS:** CoreDNS answers every `<name>.platform.internal` with the Gateway's Service `platform-gateway/platform`,
   pinned at `[internal]`. The rule is `platform.override` in `platform/kube-system/coredns-custom.yaml`. On the
   nodes, `k3s-ha/dns/llm-internal-route.service` routes the zone to CoreDNS. A new name is an `HTTPRoute`, never a
   DNS edit.
2. **Gateway:** the listener is HTTP on :80, with hostnames `*.platform.internal`. It takes routes only from namespaces
   labelled `platform-gateway-routes: "true"` (agent-harness today).
3. **Route → backend:** the backend's own admission still applies. The agent server checks its platform keys and its
   Cedar policy; the Gateway only routes. It reaches the server because `platform-gateway` carries
   `harness-platform-access: "true"`, which the agent server's NetworkPolicy admits on :2026.

## What runs

- **Gateway API v1.6.3 CRDs** (standard channel, `gateway-api-standard-v1.6.3.yaml`, unmodified upstream).
  - These were hand-applied from `k8s/gateway-api/` at v1.5.1 on 2026-09-30; Flux applies them now.
  - v1.6.3 serves every version v1.5.1 did, and adds TCPRoute and UDPRoute.
  - Linkerd (edge-26.9.3) reads HTTPRoute and GRPCRoute v1 and needs no upgrade for it.
  - The bundled `safe-upgrades` ValidatingAdmissionPolicy refuses experimental-channel CRDs and anything older
    than v1.5.0.
- **agentgateway CRDs** (`agentgateway-crds-v1.6.0.yaml`, rendered from the chart): AgentgatewayBackend, Model,
  Parameters and Policy.
- **Controller:** HelmRelease `agentgateway-system/agentgateway`, with images from [internal] (`IMAGES.md`).
  - Its RBAC writes only in `platform-gateway`. A Gateway in another namespace needs that namespace added to
    `rbac.gatewayNamespaces`.
- **Gateway `platform-gateway/platform`:** two proxy replicas, spread over nodes.
  - `AgentgatewayParameters platform` sets the mirrored image by digest, a ClusterIP Service, and the `restricted`
    seccomp profile.

## Rules

- **ClusterIP only.**
  - agentgateway's generated Service defaults to `LoadBalancer`. k3s's ServiceLB would answer that with a hostPort
    on every node address, the WiFi one included, which is banned (owner 2026-10-08).
  - Every Gateway sets `service.spec.type: ClusterIP` in its parameters.
  - Check: `kubectl get svc -n platform-gateway` and `kubectl get pods -A | grep svclb` (expect none).
- **Not meshed.** Both namespaces carry `linkerd.io/inject: disabled`, like agent-harness. Meshing them adds mTLS
  only once the backends are meshed too.
- **No public exposure.** Public paths stay on the Cloudflare tunnels. The GitHub webhook
  (`hooks.quantlay.world/webhooks/*`) still goes straight to the agent server.

## Later

- Move the agent server's clients (the résumé, the Desk, the console) from `[internal]` to
  `[internal]`. Each client namespace that restricts egress needs `platform-gateway:80`.
- Then point `APS_PUBLIC_URL` (the server's agent cards) at the Gateway name.
- The same Gateway can front the harness MCP servers and the model arms (`AgentgatewayBackend`), with policies
  (keys, rate limits, traces) in one place.

## Verify

```sh
kubectl get gatewayclass agentgateway                       # Accepted
kubectl -n platform-gateway get gateway platform            # Programmed, address [internal]
kubectl -n agent-harness get httproute agent-server -o jsonpath='{.status.parents[0].conditions}'
kubectl get pods -A | grep svclb                            # nothing: no LoadBalancer anywhere
kubectl -n agent-harness exec deploy/agent-server -- python3 -c \
  "import socket, urllib.request as u; print(socket.gethostbyname('[internal]')); print(u.urlopen('http://[internal]/agents/search', data=b'{}').status)"
resolvectl query [internal]                   # on a node with the DNS route: [internal]
```
