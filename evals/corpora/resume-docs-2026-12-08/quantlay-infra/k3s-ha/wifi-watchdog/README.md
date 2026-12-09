# WiFi watchdog

Every minute, on each node: if `wlP9s9` isn't connected, `nmcli --wait 60 con up SpectrumSetup-44 ifname wlP9s9`,
the fix that brought spark1 and spark3 back each time the mt7925e firmware dropped and NetworkManager stopped
retrying (2026-10-04, -05, -07, -08). Logged with tag `wifi-watchdog` (`journalctl -t wifi-watchdog`).

WiFi is a node's only way to the internet (CoreDNS's upstreams, Cloudflare's tunnels, GitHub for the runners); the
cluster's own traffic is the CX7 fabric. CoreDNS runs one replica per node (`platform/kube-system/coredns.yaml`),
so one node's WiFi drop costs a third of external lookups, and this brings that node back within a minute or two.

Install (per node, as root; a local deployment, nothing in the cluster):

```sh
install -m 755 wifi-watchdog.sh /usr/local/sbin/wifi-watchdog.sh
install -m 644 wifi-watchdog.service wifi-watchdog.timer /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now wifi-watchdog.timer
```

Remove: `systemctl disable --now wifi-watchdog.timer` and delete the three files.
