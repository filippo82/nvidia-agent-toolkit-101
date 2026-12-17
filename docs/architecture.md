# Architecture and glossary

The goal is to understand who runs the agent, what controls access to files
and the network, and how a request reaches a hosted model. Start with a
single interactive session. Evaluation is a separate, optional workflow.

## Agent Configs deployment

The host resolves local values in your [NemoClaw Agent Config](agent-configs.md).
NemoClaw manages the gateway and OpenShell sandbox. Fabric starts the Hermes
API and generates its credential. Hermes owns the agent loop and tools.
The host uses scoped OpenShell commands for access and passes Gym requests
to an authenticated loopback forward. The agent, Gym and verifier build locally.
The viewer runs separately and reads saved reports.

![Deployment, agent, routing and reporting responsibilities](assets/stack.svg)

## Components and boundaries

| Component | Responsibility | Where it runs |
| --- | --- | --- |
| `agent-stack` | Validate settings, build images and run checks | Host Python environment |
| NemoClaw | Reconcile Agent Configs with a managed gateway and sandbox | Verified host bundle |
| OpenShell | Enforce sandbox policy and manage provider credentials | Gateway, supervisor and sandbox runtime |
| NeMo Fabric | Configure and launch the Hermes API with a per-start token | Inside the sandbox |
| Hermes | Choose tools and continue the conversation | Sandbox API or separate interactive session |
| NeMo Relay | Record calls and load the native routing plugin | Inside Hermes |
| NeMo Switchyard | Select the actual model for a request | Plugin inside Relay |
| Inference endpoint | Generate model responses | External hosted service |
| NeMo Gym | Submit cases and collect verification results | Container with networking disabled |
| Host bridge | Forward requests through OpenShell and attach the temporary API credential | Host, during evaluation |
| Artifact verifier | Execute candidate Python without the answers | Separate restricted container |
| Report viewer | Serve saved reports, selected downloads and guides | nginx on host loopback |

The gateway controls the engine. The host starts the separate verifier and Gym
containers. The agent never needs to run Docker.

## Security model

- **Host.** The user running the deployment controls the engine. Treat access
  to its socket as privileged. Keep the API, gateway and dashboard on loopback.
  Use an [SSH tunnel](remote.md#open-the-private-viewer) for a remote browser.
- **Sandbox.** The [default policy](policies.md) requires Landlock, runs the
  agent as UID 10001 and limits writable paths. It allows no general outbound
  destinations. NemoClaw adds the selected provider grant. Inspect both the
  base and effective policy [after startup](first-run.md#inspect-the-loaded-policy).
- **Agent.** Hermes decides which tools to call. Its smart approvals complement
  OpenShell enforcement. An approved command can still be denied by policy.
  A tool can change files it is allowed to write. Keep private files outside
  the workspace and review commands before approving them.
- **Provider.** A prompt and any tool output included in it can leave the
  sandbox through the configured inference endpoint. Use synthetic inputs for
  the walkthrough. Keep credentials and private artifacts off GitHub.

## An interactive request

1. `agent-stack connect` starts the Hermes terminal inside the managed sandbox.
2. Hermes sends a prompt through its configured route. Embedded Relay records
   calls and Switchyard selects a model. Neither needs a separate server.
3. OpenShell mediates access to the hosted provider. Hermes receives the
   response and can run tools under the sandbox policy before responding.
4. Exit the terminal to end that session. The API remains available.
   [Try this workflow](hermes.md) after verifying the deployment.

## A request through the stack

The optional [Gym evaluation](evaluation.md) uses the Hermes API.

1. NemoClaw reads the resolved Agent Config. The agent image contains Switchyard and pricing settings from `toolkit.yaml`. OpenShell attaches provider
   grants, and Fabric starts Hermes using the deployment settings.
2. Gym sends a request to its local compatibility bridge, which exchanges one
   buffered request at a time with the host through a private directory. The
   host adds authentication and sends it to the forwarded Hermes API.
3. The API alias selects a configured Switchyard route. The fixed baseline route
   uses the capable target; the routed condition uses the configured algorithm.
4. Relay captures calls and routing evidence. Smart command approvals can make
   additional model calls through Hermes's native auxiliary client. Those calls
   bypass Relay inside tool callbacks to avoid deadlock, so a native observer
   records their usage separately without changing the approval decision.
5. The host snapshots evidence and, for campaigns, exports declared outputs for
   independent grading. Gym receives the actual grade and records its result.
6. The report processor joins results with recorded usage and saved prices,
   reconciles overlapping records, and atomically publishes JSON/Markdown and a
   shared index under file locks. Each completed task attempt publishes a snapshot.
   The static viewer polls saved snapshots every five seconds while visible; it
   makes no agent requests and needs no database or event service. Matching task
   attempts with complete costs supply interim savings separately from total spend.

The terminal UI is a separate interactive Hermes process sharing sandbox
configuration and traces. Avoid running it alongside a comparison. The dedicated
API Hermes process is reused between evaluation cases, with fresh conversations
and a reset evaluation workspace.

## Configuration and data ownership

| Location | Owner / contents | Lifetime |
| --- | --- | --- |
| `nemoclaw.yaml` | Native deployment, provider and [sandbox policies](policies.md) | Local, ignored by Git |
| `toolkit.yaml` | Build pins, routing, pricing and evaluation | Local, ignored by Git |
| `.env` | Local provider credentials | Local, ignored by Git |
| `.runtime/nemoclaw/PROJECT/` | Generated settings, fingerprint, UID, images and workspace | Retain across rebuilds and shutdown |
| Managed gateway storage | Gateway database, provider credentials, runtime state | Retained across normal down/up |
| `/sandbox` | Hermes home, conversations, workspace, native traces | Retained until explicit sandbox deletion |
| `artifacts/RUN_ID/` | Saved experiment configuration, results, usage, exported outputs | Host files retained across shutdown |

Provider profiles keep real inference credentials in OpenShell; the workload uses
credential placeholders that OpenShell substitutes for approved bindings. The
Hermes API has its own credential. Host API and dashboard ports bind to loopback.
The example policy requires Landlock support and grants the configured endpoints.

Artifacts can contain prompts, tool commands, outputs, and conversations, even
though the auxiliary usage ledger deliberately excludes their text. Backups can
also contain credentials. Keep these files private unless reviewed for sharing.
The viewer serves allowlisted reports and trace downloads on localhost. See [data handling](operations.md#credentials-and-artifacts).

## Glossary

| Term | Meaning in this repository |
| --- | --- |
| Agent / harness | Hermes's loop that requests model responses and executes tools |
| Target | A real model ID plus its configured inference client |
| Route | A Switchyard policy selecting a target, identified by a route ID |
| Alias | Hermes API name `baseline` or `routed`, mapped to an exact route ID |
| Condition | One side of the comparison: fixed baseline or routed |
| Rollout / agent run | One attempt at a task under one condition |
| Task family | Related coding/data problems with variants; not unrelated benchmarks |
| Repeat | Another attempt at the same task; results are averaged, not best-of-three |
| Smart approval / guardian | Native model check of a flagged command; can escalate to a human |
| Routing judge | A model used by some routing algorithms; the default route has none |
| ATOF | Agent Trajectory Observability Format: detailed events used for accounting |
| ATIF | Agent Trajectory Interchange Format: exported trajectory representation for inspection |
| Auxiliary ledger | Observer records for native helper calls, including approval checks |
| Deployment fingerprint | Hash of config, replacements, and selected runtime sources used to reject stale sandboxes |
| Complete accounting | Captured calls can be reconciled and priced; not a guarantee of provider invoice equivalence |

Next: [configure the stack](configuration.md), [interpret results](evaluation.md),
or [maintain it with a coding agent](development.md).
