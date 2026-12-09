# Note 2. An SDK that infra owns

The harness extends Deep Agents and LangChain instead of wrapping them. Every class it adds subclasses one of theirs, so
it plugs in where the SDK expects it, and each carries a rule infra and SecOps want held for every agent: how files are
reached, which tool calls run, what retries, which model answers.

AgentBuilder assembles every agent. It always adds these layers before it calls Deep Agents' create_deep_agent, and a
tool no capability grants fails the build. A team writes the agent; it can't take a layer out.

## The harness's classes, what each extends, and what it holds for every agent

- HarnessBackend extends CompositeBackend. Every file operation is checked once, for an absolute path, the mount's write
  and delete rights and a 128 KiB write cap, then routed by path (Note 5).
- BoardBackend, VectorBackend, TensorBackend and AxisBackend implement BackendProtocol: storage Deep Agents doesn't have.
  The work board, pgvector search, read-only tensors, and Axis Learning's household data, which Axis seals with keys the
  harness never holds.
- AgentSandbox and TeamSandbox extend BaseSandbox. Commands run on sandbox pods with no egress and an output budget, and
  a command cut off mid-run is never run again.
- PolicyApprovalMiddleware extends HumanInTheLoopMiddleware. The server's Cedar policy decides every tool call: allow,
  deny, or ask a person (Note 4).
- ChangeManagement and ReadToolRetry extend AgentMiddleware and ToolRetryMiddleware. A mutating tool runs only inside a
  change a person approved, and never retries; read-only tools retry.
- SwitchyardRoutingMiddleware and EndpointCircuitBreaker extend AgentMiddleware. NeMo Switchyard picks the model for each
  call, and a model endpoint that keeps failing is skipped for five minutes.
- TypedResponseMiddleware and PlatformCalls extend AgentMiddleware. Endpoint adapters in the JEV style: a decision is read
  from one token's log probabilities instead of generated text, and only a confident reading fills its trusted template:
  a JSON body, or a tool call that still passes the policy.
- MemberWaits and TeamGrader extend AsyncSubAgentMiddleware and RubricMiddleware. Team members run as async subagents
  with bounded waits, and a workflow is graded against its rubric.

## Who owns what

Infra and SecOps own the image, the Cedar policy, the MCP servers, secrets, the sandbox pool, model routes and tool
grants. Secrets come from OpenBao and never reach a model. A new agent starts with no tool grants.

A team supplies the agent record, the prompt, skills, workflows, platform calls and team members. Today these files ship
inside the harness package; the split is drawn so they can move to a team's own repo.
