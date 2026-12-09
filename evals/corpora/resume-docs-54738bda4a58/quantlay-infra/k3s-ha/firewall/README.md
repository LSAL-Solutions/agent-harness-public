# Node firewall (nftables)

`estate.nft.in` allows inbound only from the estate's own networks (loopback, the fabric /30s, the
pod and service CIDRs, the LAN [internal] and its IPv6 ULA, docker's bridge) and from
Cloudflare's published ranges; everything else inbound is dropped and counted. Outbound and
forwarding are untouched, so k3s (VXLAN 8472/udp, etcd, kubelet), flannel and docker keep working.

Install on each node (spark1, spark2, spark3):

```
sudo ~/infra/k3s-ha/firewall/install.sh --dry-run   # renders and checks
sudo ~/infra/k3s-ha/firewall/install.sh             # loads and persists
sudo nft list table inet estate_fw                  # the counter shows what was dropped
```

`/etc/nftables.conf` never flushes the ruleset: k3s (kube-proxy, flannel) and docker keep their
rules in other nft tables, and a flush live would drop every NodePort for the minute they take to
rebuild (seen on spark3, 2026-09-30). `estate.nft` replaces only its own table, so reloads are safe. Re-run the install when
Cloudflare's ranges change (they publish them at cloudflare.com/ips).
