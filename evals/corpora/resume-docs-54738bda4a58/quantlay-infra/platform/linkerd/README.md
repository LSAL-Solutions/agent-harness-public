# linkerd — control plane facts

- **Installed with the CLI**, `linkerd/cli edge-26.9.3` (`crds-edge-26.9.3.yaml` here is the CRD
  manifest it produced). There is **no Helm release**: `helm upgrade` does nothing; changes go
  through `linkerd upgrade … | kubectl apply -f -`.
- **controllerReplicas = 2**, not the HA default of 3. spark2 carries the
  `quantlay.world/no-workloads=true:NoSchedule` taint (k3s-ha/spark2-no-workloads), and HA mode's
  required anti-affinity on hostname means a third replica can never schedule on two nodes. Scaled
  by hand on 2026-10-01 ~22:35Z (`kubectl -n linkerd scale deploy linkerd-{identity,destination,proxy-injector} --replicas=2`,
  spark2 replicas deleted one at a time); `linkerd check` passes.
  **The live Deployments' last-applied config still says 3**, so every future upgrade or re-apply
  must carry the value or it scales back to 3 and leaves one Pending replica per deployment:

  ```
  linkerd upgrade --set controllerReplicas=2 | sudo -n k3s kubectl apply -f -
  ```

- **Injection**: namespaces `quantlay`, `quantlay-ops`, `infra`, `kube-system` carry
  `config.linkerd.io/admission-webhooks: disabled` (the cells must start without the injector).
  `llm` is injected (`linkerd.io/inject: enabled` on the namespace) so other namespaces reach the
  model arms through the mesh; the injector webhook is `failurePolicy: Fail`, so with all injector
  replicas down no pod can be created in `llm` until the annotation is removed.
- Issuer certificate expires 2028-09-29.
