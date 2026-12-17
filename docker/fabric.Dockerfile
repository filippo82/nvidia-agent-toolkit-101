FROM ghcr.io/astral-sh/uv:0.13.8 AS uv
FROM ghcr.io/nvidia/nemoclaw/v1/hermes@sha256:afc4eef5866e2d717fd9a2e7d2d28368b8adde107770af030f9863140a1a2359 AS harness
USER root
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends curl ripgrep \
    && rm -rf /var/lib/apt/lists/*
ARG HERMES_REF
ARG RELAY_VERSION
ARG SWITCHYARD_PLUGIN_VERSION
# Keep the bundle's Fabric runtime and adapter. Replace only the harness and
# its locked dependencies, using the upstream lock without re-resolution.
ADD --checksum=sha256:74a572952b64f66dda701d1caf3e171edc224dd52574158b6665427747bcc274 https://codeload.github.com/NousResearch/hermes-agent/tar.gz/${HERMES_REF} /tmp/hermes.tar.gz
RUN uv pip uninstall --python /opt/fabric/bin/python hermes-agent \
    && rm -rf /opt/hermes \
    && mkdir /opt/hermes && cd /opt/hermes \
    && tar xzf /tmp/hermes.tar.gz --strip-components=1 \
    && uv export --locked --no-dev --extra anthropic --extra mcp --extra messaging \
        --no-emit-project --format requirements-txt --output-file /tmp/hermes.txt >/dev/null \
    && uv pip install --python /opt/fabric/bin/python --require-hashes --no-deps -r /tmp/hermes.txt \
    && uv pip install --python /opt/fabric/bin/python --no-deps --config-settings editable_mode=compat -e . \
    && /opt/fabric/bin/python -c 'from importlib.metadata import version; import sys, aiohttp; from agent.relay_runtime import current_turn, resolve_plugin_sources; from nemo_fabric_adapters.hermes import adapter; assert version("nemo-relay")==sys.argv[1]' "$RELAY_VERSION" \
    && uv pip install --python /opt/fabric/bin/python "nemo-relay-cli-bin==$RELAY_VERSION"
COPY docker/install_artifact.py /tmp/install_artifact.py
RUN rm -rf /opt/nemo-relay/plugins/switchyard \
    && python /tmp/install_artifact.py switchyard "$SWITCHYARD_PLUGIN_VERSION" /opt/nemo-relay/plugins/switchyard
# The pinned source archive lacks .git. Use Hermes's packaging tool to expose
# the release and commit to the CLI without modifying the upstream source.
RUN cd /opt/hermes && python scripts/write_install_stamp.py \
    --output /opt/hermes/install-stamp.json --commit "$HERMES_REF" \
    --base-version 1.0.4 --display-version 1.0.4 --distance 0 --source docker \
    --distribution docker --update-mechanism external --commit-date "$(stat -c %Y uv.lock)"
COPY docker/stack_accounting /opt/stack-accounting
COPY docker/fabric_runtime /opt/stack-runtime
ENV HERMES_YOLO_MODE=0
LABEL org.opencontainers.image.revision="$HERMES_REF"
USER node
FROM harness AS agent
COPY --from=settings /config.yaml /etc/hermes/config.yaml
COPY --from=settings /pricing.json /etc/hermes/pricing.json
COPY --from=settings /switchyard.toml /etc/hermes/switchyard.toml
