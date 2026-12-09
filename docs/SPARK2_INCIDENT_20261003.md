# Spark2 connection outage and memory investigation

October 3, 2026 · All incident times below are EDT · Investigation status: application heap OOM confirmed; original connection failure remains unresolved.

**Pylance repeatedly exhausted its process heap. Spark2 retained substantial available RAM, with no recorded Linux OOM-killer event in the previous boot.** The user confirmed a manual recovery reboot and later clarified that the connection dropped and VS Code's developer refresh could not reconnect. The exact dropout time is unknown. The retained logs establish the language-server failure mechanism; they do not establish that this subprocess failure terminated SSH or the VS Code remote agent.

## Confirmed memory findings

| Observation | Evidence and meaning |
| --- | --- |
| No recorded Linux host/cgroup OOM kill in the previous boot. | Kernel journal inspected for OOM-killer, killed-process and memory-cgroup messages across boot `30fbf8ce594148458e2a5185db644e93`. NVIDIA allocator messages are classified separately below. |
| Host RAM remained available. | 15,479 retained 10-second memory observations. Lowest recorded `MemAvailable` across the boot: 43,348 MiB (42.3 GiB). |
| No approach to host RAM exhaustion in the incident window. | 200 observations between 12:35 and 13:08:22: available memory ranged from 48,933 to 55,261 MiB (47.8–54.0 GiB). The last observation had 50,611 MiB (49.4 GiB) available. |
| A large Dart process used about 10.2 GiB RSS. | The top-process telemetry repeatedly recorded 10,443 MiB during the incident window. This is a substantial editor-related allocation, but its stable recorded size does not demonstrate unbounded growth or establish an application leak. |
| Pylance had real process-level OOMs. | 1,690 fatal JavaScript heap OOM messages in the retained October 2–3 VS Code session; 40 between 12:35 and the reboot. Last recorded failure: 13:07:49.293. |
| NVIDIA allocation failures occurred earlier. | Seven `NV_ERR_NO_MEMORY` messages at four times on October 2: 08:58, 14:16, 14:52 and 15:36. These are driver allocation failures. They are not Linux OOM kills and do not coincide with the October 3 outage. |

Low `MemFree` alone would be misleading here: the last sample had 7.7 GiB free and 33.7 GiB cached, while `MemAvailable` was 49.4 GiB. RSS entries are per-process observations and must not be summed as unique physical memory. The 10-second sampling cannot exclude every short-lived spike, and current-boot cgroup counters cannot reconstruct destroyed previous-boot cgroups. No current cgroup OOM counters were observed during this investigation.

## Pylance failure mechanism

Pylance's log identifies the analysis workspace as `/home/leoc619`. Its repeated startup traces enumerate the large build and forensic trees under that directory. Each failing process reaches approximately 3.8 GB of live heap within a roughly 4.2 GB V8 heap footprint, then reports:

```text
2026-10-03 13:07:49.293 [error] FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory
2026-10-03 13:07:51.022 [info] Connection to server got closed. Server will restart.
```

This is an oversized analysis scope repeatedly reaching the language server's heap ceiling. Microsoft documents that Pylance's default VS Code Node executable has a roughly 4 GB limit and recommends reducing analysis scope or choosing a separate Node executable when appropriate. The installed Pylance version is `2026.4.1`; `nodeExecutable` defaults to the VS Code executable. The default `nodeArguments` value applies to a custom Node executable and does not by itself demonstrate a larger effective heap. [Pylance troubleshooting](https://github.com/microsoft/pylance-release/blob/main/TROUBLESHOOTING.md), [Python settings reference](https://code.visualstudio.com/docs/python/settings-reference).

The remote extension host continued logging through 13:07:03. That supports a language-server crash/restart loop rather than proving the entire remote agent died. The post-reboot session contained no recorded Pylance heap OOM at the time it was inspected; its workspace still covered the home directory. Editor settings and processes were not changed during this investigation.

The first remedy is to open the active project as the analysis root, or explicitly include active source directories and exclude generated builds, archived trees, data and caches. Preserve the default environment and dependency exclusions when setting custom exclusions. Imported files can still enter analysis despite an exclusion, and `openFilesOnly` is already the installed diagnostic default; setting it alone is insufficient evidence that broad enumeration stops. Validate reduced scope and a stable heap before considering a larger custom Node heap. [Python analysis settings](https://code.visualstudio.com/docs/python/settings-reference).

## Connection and recovery timeline

| Time | Recorded event |
| --- | --- |
| 12:47:32 | Wi-Fi `wlP9s9` loses association with AP `34:bc:5e:9c:4a:a5`; supplicant records `reason=4 locally_generated=1`. |
| 12:47:33–34 | Reassociates with a different AP and reacquires `192.168.4.85`. The cause of the initial radio loss and its relation to the reported VS Code outage are unproven. |
| 13:07:49 | Final retained Pylance heap OOM; its language-server connection closes and a new process starts. |
| 13:08:18 | Spark2 etcd completes a scheduled compaction. Background work is still running. |
| 13:08:22 | Last Spark2 memory heartbeat appears both locally and in Spark1's off-host UDP log. |
| 13:08:25 | Spark1 and Spark3 simultaneously record loss of their fabric links to Spark2. This is consistent with the confirmed manual recovery power cycle. |
| 13:08:31–43 | Peer nodes record etcd timeouts and k3s failures/restarts. Spark3 also reports that its embedded registry cannot bind the temporarily absent node address. |
| 13:08:59 | Spark2's new boot begins: `44309b368a7c4e85ad724c8b2c4f6ad1`. |

The root of the wider recovery disruption is the deployed network topology: Spark1 reaches Spark3 through Spark2, and Spark3 reaches Spark1 through Spark2. Removing Spark2 interrupts communication between the two remaining etcd members. A three-member etcd cluster requires two communicating members for quorum. Both peers remained booted throughout this event. The proposed direct-link nmstate configuration exists in infrastructure source, but no nmstate pods or `nncp` resource type were present in the live cluster during inspection. This separates the original connection outage from the wider disruption during recovery. [etcd quorum and failure tolerance](https://etcd.io/docs/v3.6/faq/).

At inspection, all three Kubernetes nodes were Ready. Omni on Spark1 and Lightning on Spark3 were both 2/2 Ready with zero container restarts. No panic, lockup, NVMe I/O failure or October 3 NVIDIA allocator failure was found in the retained previous-boot kernel records. NVMe SMART reported zero media/data-integrity errors and zero error-log entries. These findings support recovery and narrow the hypotheses; they do not prove the cause of the initial lost connection.

## Crash-capture defect

The effective command line contains `crashkernel=2G crashkernel=1G-:0M`. The later zero-size range comes from `/etc/default/grub.d/kdump-tools.cfg`, after the project's `99-crashkernel.cfg`. Linux's parser selects the last matching ordinary crash-kernel parameter. The kernel explicitly reports a zero reservation; `kexec_crash_size` and `kexec_crash_loaded` are both zero, and kdump logs that memory was not reserved. The systemd service's successful exit does not mean a capture kernel was loaded. [Linux crash-kernel parser](https://github.com/torvalds/linux/blob/master/kernel/crash_reserve.c), [kdump documentation](https://www.kernel.org/doc/html/v6.17/admin-guide/kdump/kdump.html).

This configuration defect explains why a kernel dump would be unavailable. It does not explain the reported connection drop. Netconsole and off-host memory logging did work: Spark1 retained the final heartbeats and current-boot kernel messages. No matching current incident dump was found in pstore or `/var/crash`.

## Follow-up and acceptance

1. Reduce home-wide editor analysis, inspect the large Dart allocation, and observe a representative editor session with no Pylance heap crash/restart loop. Confirm VS Code reconnect independently; the full connection cause remains open.
2. Correct the conflicting crash-kernel boot configuration. At a planned reboot, verify nonzero reserved memory and `kexec_crash_loaded=1`. Boot configuration, reboot and crash injection were not performed here.
3. Establish an independent Spark1–Spark3 path and verify peer node-address retention on link loss. Demonstrate quorum and model reachability during an approved Spark2 outage test before describing the cluster as tolerant of hub loss.

## Evidence location

The existing [harness SQLite store](/home/leoc619/agent_harness/var/tuning.sqlite3) contains scope `general-harness / spark2-incident-20261003 / controller`, record kind `node_incident`, ID `spark2-20261003`, version 2. The record preserves source payload references, original commands, memory summaries and the limits above. Seventeen diagnostic sources and the collection helper were preserved in SQL. All diagnostic collection commands completed successfully; stored bytes were read back, and the memory and OOM counts were recomputed from them. Raw incident evidence occupies approximately 8 MB in SQL. The temporary collection script was removed after its source was retained; no new evidence directory or temporary Git worktree was created.

The SQL status is `EDITOR_HEAP_OOM_CONFIRMED_CONNECTION_CAUSE_UNRESOLVED`.
