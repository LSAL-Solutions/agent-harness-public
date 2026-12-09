# platform/nmstate — the fabric as Kubernetes objects

Owner decision 2026-10-01 (relayed): the spark1↔spark3 link is Kubernetes-native. The staged
netplan files in `k3s-ha/netplan/` are superseded by this directory: kubernetes-nmstate v0.87.0
(operator + per-node handler driving NetworkManager 1.46) and one `NodeNetworkConfigurationPolicy`
per node. NetworkManager owns the new ports (today: NM-eligible, no carrier); the in-use fabric
ports stay with systemd-networkd/netplan untouched.

| File | What |
|---|---|
| `upstream/*.yaml` | the v0.87.0 release manifests, vendored (Flux needs no remote bases) |
| `kustomization.yaml` | images from [internal], handler image patched into the operator |
| `nmstate.yaml` | the `NMState` object that starts the handler DaemonSet and webhook |
| `nncp-spark1-cx7-triangle.yaml`, `nncp-spark3-cx7-triangle.yaml` | the link, one policy per node |

## Design note: why the node IP sits on the link

The netplan draft numbered the link [internal] and pinned the route source to the node IP
(`from:`). nmstate routes have no source field, so the native equivalent is the node IP itself on
the link as a /32 and the peer's node IP routed over the interface (no gateway). Every packet
between spark1 and spark3 keeps the addresses the cluster already knows (etcd peer URLs, flannel's
public IPs, the NetworkPolicies' and firewall's allow lists), and the /32 wins over the
[internal]-via-spark2 route by prefix length; with the link down NetworkManager withdraws the
/32 and the via-spark2 path carries on. [internal] stays reserved in the policies and the host
firewall but unused. Link health: `ping -I enp1s0f0np0 [internal]` on spark1.

## Rollout (owner's go; the cable first)

```
sudo -n k3s kubectl apply -k ~/infra/platform/nmstate              # CRDs, operator, NMState, policies
sudo -n k3s kubectl -n nmstate get pods -o wide                      # handler on spark1 + spark3 (not spark2: taint)
sudo -n k3s kubectl get nncp,nnce                                    # policies Available; enactments per node
ssh spark1 'ip route get [internal]; ping -c2 -M do -s 8972 [internal]'
sudo -n k3s kubectl get --raw /readyz/etcd
```

Before the cable is in, both policies stay `Progressing`/`Failing` (no carrier → NetworkManager
cannot bring the port up); apply them after cabling, or apply now and let the enactment turn
Available when the link comes up. Rollback is nmstate's own: if the API server or the default
gateway stops answering within the probe window the handler reverts the node. The console shows
each node's enactment state next to its readiness (ops `k8s.nodes[*].net`).

## Then

- No WiFi backup routes: node-to-node traffic stays on the CX7 fabric (owner 2026-10-08).
- Hub-loss test in an owner window (`systemctl stop k3s` on spark2 → cluster and site stay up).
- Later native items (not urgent): NVIDIA Network Operator (`NicClusterPolicy`) replacing the
  hand-deployed rdma-shared-dp-ds plus Multus for pod fabric interfaces; csi-driver-nfs with an
  RDMA StorageClass served from spark1 or spark3; NACK for JetStream resources with NATS.
