# Talk to Hermes

After [startup](first-run.md#start-and-check-readiness), use the normal host
terminal or your SSH session. The interactive client runs a separate Hermes
process in the same sandbox as the API. Both use the same tools, workspace
and trace storage. Close one activity before beginning another.

## Start a session

```sh
uv run agent-stack status
uv run agent-stack connect
```

Expect the Hermes classic terminal interface. If a first-run preference or
metrics prompt appears, read it and choose your preference. Wait for the chat
prompt. The wrapper selects the Fabric home, sets up the provider bindings and
uses the same embedded Relay configuration as the API. No manual token or
shell export is needed.

## Try an observable task

**Inside Hermes**, paste the following as a chat message. This uses hosted
inference. The default interactive model is the routed alias.

```text
Use Python in the terminal to add the integers from 1 through 10 inclusive.
Write just the number to /sandbox/hello-toolkit.txt. If that file already
exists, leave it alone. Read the file back and tell me what it contains.
```

On a fresh sandbox the file should contain **55**. Look for the terminal tool
call and read-back. A plausible chat answer alone cannot prove the file exists.
For a second exercise ask “Read /sandbox/hello-toolkit.txt and explain how
you checked the sum.” Each message may cause multiple calls.

Hermes can flag a command for a native smart approval. Its approval client
uses the real baseline target. Read the proposed command and its paths.
Approve only an action you understand and requested. Decline or cancel an
unexpected action. A policy denial can still prevent a command or network
request after approval.

## Leave and reconnect

Use `/exit` at the Hermes prompt. Wait for your host shell prompt to return
before issuing project commands. If you lose the SSH connection, reattach
to tmux to see whether the session is still active.

```sh
uv run agent-stack status
```

The API stays running. A new `connect` starts a separate client. Ask it to read
the file again to check persistence. Files under `/sandbox` normally survive
`down` and `up` on the same deployment. The evaluation directory
`/sandbox/work` can be reset between tasks. [Export important files](operations.md#backup-and-recovery-limits)
before replacing a sandbox. Never assume a new chat retains earlier conversation context.

**Next** — exit the terminal client and [verify both API aliases](first-run.md#try-the-agent-and-check-the-integration).
