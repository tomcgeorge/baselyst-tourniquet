# Real-cluster sandbox (v0.3, planned; untested)

The goal is to take the bench from the simulator to a real Kubernetes cluster with real telemetry and real fault injection.

| Component | Purpose |
|---|---|
| [kind](https://kind.sigs.k8s.io/) | Local Kubernetes cluster |
| [OpenTelemetry Demo](https://opentelemetry.io/docs/demo/) | Realistic microservices shop with built-in feature-flag faults |
| kube-prometheus-stack, Loki | Metrics and logs for `prometheus` / `loki` toolsets and the `PrometheusProbe` |
| [Chaos Mesh](https://chaos-mesh.org/) | Pod kill, network delay, CPU and memory stress |

Planned flow:

```bash
kind create cluster --config deploy/sandbox/kind.yaml
./deploy/sandbox/up.sh                         # installs the stack above
kubectl apply -f deploy/sandbox/chaos/latency-checkout.yaml
tourniquet run --alert deploy/sandbox/alerts/checkout-latency.json --config deploy/sandbox/tourniquet.yaml
```

`kind.yaml` is included as a starting point. The install script, chaos experiments and sandbox config are tracked on the [roadmap](../../docs/roadmap.md). Contributions welcome.
